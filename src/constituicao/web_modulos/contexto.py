"""Contexto compartilhado entre os módulos de rotas da aplicação Flask."""

from __future__ import annotations

import dataclasses
import hashlib
import hmac
import secrets
import sys
import time
from collections import deque
from pathlib import Path
from typing import Any

from flask import Flask, request, session, url_for

from ..billing.rotas_billing import GerenciadorBillingStripe
from ..contas.rotas_conta import GerenciadorSessaoFirebase
from ..ia.rotas_ia import GerenciadorIAExplicacao
from ..persistencia_gcs import sincronizar_se_configurado


@dataclasses.dataclass
class ContextoWeb:
    """Dependências e utilitários compartilhados pelos módulos de rotas de `web.py`."""

    app: Flask
    gerenciador_auth: GerenciadorSessaoFirebase
    gerenciador_billing: GerenciadorBillingStripe
    gerenciador_ia: GerenciadorIAExplicacao
    static_dir: Path
    cache_hashes_static: dict[str, str] = dataclasses.field(default_factory=dict)
    falhas_login_por_ip: dict[str, deque[float]] = dataclasses.field(default_factory=dict)
    max_tentativas_login: int = 10
    janela_login_seg: int = 15 * 60

    def hash_asset(self, filename: str) -> str:
        if filename in self.cache_hashes_static:
            return self.cache_hashes_static[filename]
        alvo = self.static_dir / filename
        if alvo.is_file():
            digest = hashlib.sha256(alvo.read_bytes()).hexdigest()[:10]
            self.cache_hashes_static[filename] = digest
            return digest
        return ''

    def asset_url(self, filename: str) -> str:
        base_static = url_for('static', filename=filename)
        v = self.hash_asset(filename)
        return f'{base_static}?v={v}' if v else base_static

    def ip_cliente(self) -> str:
        return (request.remote_addr or 'desconhecido').strip()

    def login_bloqueado(self, ip: str) -> bool:
        agora = time.monotonic()
        hist = self.falhas_login_por_ip.get(ip)
        if not hist:
            return False
        while hist and (agora - hist[0]) > self.janela_login_seg:
            hist.popleft()
        return len(hist) >= self.max_tentativas_login

    def registrar_falha_login(self, ip: str) -> None:
        agora = time.monotonic()
        hist = self.falhas_login_por_ip.setdefault(ip, deque())
        while hist and (agora - hist[0]) > self.janela_login_seg:
            hist.popleft()
        hist.append(agora)

    def limpar_falhas_login(self, ip: str) -> None:
        self.falhas_login_por_ip.pop(ip, None)

    def db_path(self) -> Path:
        return Path(self.app.config['DB_PATH'])

    def token_revisao_configurado(self) -> str:
        return str(self.app.config.get('REVISAO_TOKEN') or '').strip()

    def garantir_csrf(self) -> str:
        tok = session.get('csrf_token')
        if not tok:
            tok = secrets.token_urlsafe(32)
            session['csrf_token'] = tok
        return str(tok)

    def validar_csrf(self, recebido: str | None) -> bool:
        esperado = session.get('csrf_token')
        return bool(esperado and recebido and hmac.compare_digest(str(esperado), recebido))

    def bearer_valido(self, token_config: str) -> bool:
        auth = request.headers.get('Authorization', '')
        if not auth.startswith('Bearer '):
            return False
        fornecido = auth.removeprefix('Bearer ').strip()
        return bool(fornecido and hmac.compare_digest(token_config, fornecido))

    def revisor_editorial_atual(self) -> tuple[str, str] | None:
        """Retorna `(nome_revisor, origem)` para contas `editor`/`owner` ou sessão token."""
        ident = self.gerenciador_auth.obter_identidade_atual()
        if ident is not None and ident.role in {'editor', 'owner'}:
            return (ident.nome or ident.email, f'firebase:{ident.role}')
        if session.get('revisao_autenticado') is True:
            return (str(session.get('revisor') or 'Editor'), 'token')
        return None

    def base_url_publica(self) -> str:
        cfg = str(self.app.config.get('PUBLIC_BASE_URL') or '').strip().rstrip('/')
        if cfg:
            return cfg
        return request.url_root.rstrip('/')

    def seo_pagina_simples(self, caminho: str, titulo_curto: str, descricao: str) -> dict[str, Any]:
        base = self.base_url_publica()
        canonical_url = f'{base}{caminho}'
        og_image_url = f'{base}{self.asset_url("img/og-card.png")}'
        breadcrumb_ld = {
            '@context': 'https://schema.org',
            '@type': 'BreadcrumbList',
            'itemListElement': [
                {
                    '@type': 'ListItem',
                    'position': 1,
                    'name': 'Constituição e o Supremo',
                    'item': f'{base}/',
                },
                {
                    '@type': 'ListItem',
                    'position': 2,
                    'name': titulo_curto,
                    'item': canonical_url,
                },
            ],
        }
        return {
            'canonical_url': canonical_url,
            'seo_titulo': f'{titulo_curto} · Constituição e o Supremo',
            'seo_descricao': descricao,
            'og_image_url': og_image_url,
            'seo_jsonld': [breadcrumb_ld],
        }

    def sincronizar_gcs(self, caminho_banco: Path) -> Any:
        modulo_web = sys.modules.get('constituicao.web')
        fn = getattr(modulo_web, 'sincronizar_se_configurado', sincronizar_se_configurado)
        return fn(caminho_banco)
