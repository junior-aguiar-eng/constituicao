"""Serviços de conta do usuário: dossiê jurisprudencial, alertas pós-revisão e utilitários."""

from __future__ import annotations

import datetime as dt
import math
import os
import smtplib
import unicodedata
from email.message import EmailMessage
from typing import Any, Protocol

from .modelos import (
    Nota,
    agora_utc_iso,
    calcular_direitos_plano,
    parse_iso_utc,
)
from .repositorio import RepositorioContas


def _normalizar_texto(texto: str) -> str:
    return (
        unicodedata.normalize('NFKD', texto)
        .encode('ascii', 'ignore')
        .decode('ascii')
        .lower()
        .strip()
    )


def dias_ate_reset_utc(reseta_em_iso: str, *, agora: dt.datetime | None = None) -> int:
    """Calcula quantos dias faltam até a data de reset da cota mensal de IA."""
    ref = agora.astimezone(dt.UTC) if agora else dt.datetime.now(dt.UTC)
    alvo = parse_iso_utc(reseta_em_iso)
    if alvo is None:
        return 0
    segundos = (alvo - ref).total_seconds()
    if segundos <= 0:
        return 0
    return max(1, math.ceil(segundos / 86400))


def gerar_dossie_markdown(
    timeline: dict[str, Any],
    *,
    nota: Nota | None = None,
    base_url: str = 'https://constituicaoeosupremo.com.br',
    filtros_resumo: str = '',
) -> str:
    """Gera dossiê jurisprudencial limpo em Markdown com dados oficiais do STF e nota pessoal."""
    disp = timeline['dispositivo']
    marcos = timeline.get('marcos_emenda') or []
    julgados = timeline.get('julgados') or []
    base = base_url.rstrip('/')
    url_disp = f'{base}/cf/{disp["slug"]}'
    gerado_em = agora_utc_iso()

    linhas: list[str] = [
        f'# Dossiê Jurisprudencial — {disp["rotulo_completo"]} (CF/88)',
        '',
        f'- **URL permanente:** {url_disp}',
        f'- **Total de julgados incluídos:** {len(julgados)} '
        f'(de {timeline["total_dispositivo"]} no dispositivo)',
        f'- **Gerado em (UTC):** {gerado_em}',
    ]
    if filtros_resumo:
        linhas.append(f'- **Filtros aplicados:** {filtros_resumo}')

    linhas.extend(
        [
            '',
            '## Texto constitucional',
            '',
            f'> {disp["texto"]}',
            '',
        ]
    )

    if marcos:
        linhas.append('## Marcos de Emendas Constitucionais')
        linhas.append('')
        for m in marcos:
            linhas.append(f'- **{m["rotulo"]}** ({m["ano"]}) — {m["texto_original"]}')
        linhas.append('')

    if nota and nota.conteudo_md.strip():
        linhas.extend(
            [
                '## Anotações pessoais do assinante',
                '',
                nota.conteudo_md.strip(),
                '',
            ]
        )

    linhas.extend(['## Linha do tempo de julgados oficiais do STF', ''])
    if not julgados:
        linhas.append('_Nenhum julgado encontrado para os critérios selecionados._')
        linhas.append('')
    else:
        for idx, j in enumerate(julgados, start=1):
            forca = 'Vinculante' if j.get('vinculante') else j.get('cat_curto', 'Correlato')
            cab = f'### {idx}. {j["titulo"]} ({forca})'
            linhas.append(cab)
            meta_partes = [
                p
                for p in (
                    j.get('orgao'),
                    j.get('relator'),
                    f'j. {j["julgamento"]}' if j.get('julgamento') else None,
                    j.get('publicacao'),
                    j.get('tema'),
                )
                if p
            ]
            if meta_partes:
                linhas.append(f'*{" · ".join(meta_partes)}*')
            linhas.append('')
            if j.get('sintese'):
                linhas.append(str(j['sintese']))
                linhas.append('')
            if j.get('citacao'):
                linhas.append(f'- **Citação oficial:** {j["citacao"]}')
            url_j = f'{url_disp}?julgado={j["julgado_id"]}'
            linhas.append(f'- **Link no site:** {url_j}')
            fontes = j.get('fontes') or []
            for f in fontes:
                if f.get('url'):
                    rot = f.get('rotulo') or f.get('texto') or 'Fonte oficial STF'
                    linhas.append(f'- **Fonte oficial STF ({rot}):** {f["url"]}')
            linhas.append('')

    linhas.extend(
        [
            '---',
            '_Gerado por Constituição e o Supremo a partir de dados públicos oficiais do STF, '
            'sem vínculo institucional com o Tribunal. Confira sempre o inteiro teor oficial._',
            '',
        ]
    )
    return '\n'.join(linhas)


class NotificadorAlertas(Protocol):
    """Interface de disparo de e-mail transacional para alertas personalizados do STF."""

    def enviar_alerta(self, *, destinatario: str, assunto: str, corpo: str) -> None: ...


class NotificadorAlertasMemoria:
    """Notificador em memória para testes determinísticos sem rede."""

    def __init__(self) -> None:
        self.enviados: list[dict[str, str]] = []

    def enviar_alerta(self, *, destinatario: str, assunto: str, corpo: str) -> None:
        self.enviados.append({'destinatario': destinatario, 'assunto': assunto, 'corpo': corpo})


class NotificadorAlertasSMTP:
    """Envio real via SMTP configurável por variáveis `CONSTITUICAO_ALERTAS_SMTP_*`."""

    def __init__(
        self,
        *,
        host: str,
        port: int = 587,
        usuario: str = '',
        senha: str = '',
        remetente: str = 'alertas@constituicaoeosupremo.com.br',
        usar_tls: bool = True,
    ) -> None:
        self._host = host
        self._port = port
        self._usuario = usuario
        self._senha = senha
        self._remetente = remetente
        self._usar_tls = usar_tls

    def enviar_alerta(self, *, destinatario: str, assunto: str, corpo: str) -> None:
        msg = EmailMessage()
        msg['Subject'] = assunto
        msg['From'] = self._remetente
        msg['To'] = destinatario
        msg.set_content(corpo)
        with smtplib.SMTP(self._host, self._port, timeout=15) as smtp:
            if self._usar_tls:
                smtp.starttls()
            if self._usuario and self._senha:
                smtp.login(self._usuario, self._senha)
            smtp.send_message(msg)


def obter_notificador_alertas_env() -> NotificadorAlertas | None:
    """Instancia `NotificadorAlertasSMTP` quando `CONSTITUICAO_ALERTAS_SMTP_HOST` está definido."""
    host = (os.environ.get('CONSTITUICAO_ALERTAS_SMTP_HOST') or '').strip()
    if not host:
        return None
    port = int((os.environ.get('CONSTITUICAO_ALERTAS_SMTP_PORT') or '587').strip())
    usuario = (os.environ.get('CONSTITUICAO_ALERTAS_SMTP_USER') or '').strip()
    senha = (os.environ.get('CONSTITUICAO_ALERTAS_SMTP_PASSWORD') or '').strip()
    remetente = (
        os.environ.get('CONSTITUICAO_ALERTAS_SMTP_FROM') or 'alertas@constituicaoeosupremo.com.br'
    ).strip()
    usar_tls = (os.environ.get('CONSTITUICAO_ALERTAS_SMTP_TLS') or '1').strip() != '0'
    return NotificadorAlertasSMTP(
        host=host,
        port=port,
        usuario=usuario,
        senha=senha,
        remetente=remetente,
        usar_tls=usar_tls,
    )


def avaliar_alertas_pos_revisao(
    *,
    repo: RepositorioContas,
    notificador: NotificadorAlertas,
    base_url: str,
    dispositivo_slug: str,
    dispositivo_rotulo: str,
    secao_id: str,
    julgado_id: str,
    julgado_titulo: str,
    sintese: str,
    vinculante: bool = True,
) -> int:
    """Cruza decisão aprovada em `/revisao` com alertas ativos e estudo ativo Pro e envia e-mail."""
    slug_norm = _normalizar_texto(dispositivo_slug)
    secao_norm = _normalizar_texto(secao_id)
    corpus = _normalizar_texto(f'{dispositivo_rotulo} {julgado_titulo} {sintese}')
    link_direto = f'{base_url.rstrip("/")}/cf/{dispositivo_slug}?julgado={julgado_id}'
    agora = agora_utc_iso()

    usuarios = repo.listar_usuarios(limite=1000)
    total_enviados = 0

    for usuario in usuarios:
        direitos = calcular_direitos_plano(usuario)
        if direitos.limite_alertas <= 0:
            continue
        alertas = repo.listar_alertas(usuario.uid)
        correspondentes = []
        for al in alertas:
            if not al.ativo:
                continue
            alvo_norm = _normalizar_texto(al.alvo)
            if not alvo_norm:
                continue
            bateu = (
                (al.tipo == 'dispositivo' and alvo_norm == slug_norm)
                or (al.tipo == 'secao' and alvo_norm == secao_norm)
                or (al.tipo == 'termo' and alvo_norm in corpus)
            )
            if bateu:
                correspondentes.append(al)

        motivos_lista: list[str] = [a.rotulo for a in correspondentes]
        if vinculante:
            estudados_slugs = {
                _normalizar_texto(e.dispositivo_slug) for e in repo.listar_estudados(usuario.uid)
            }
            marcacoes_slugs = {
                _normalizar_texto(m.dispositivo_slug) for m in repo.listar_marcacoes(usuario.uid)
            }
            favoritos_slugs = {
                _normalizar_texto(f.dispositivo_slug) for f in repo.listar_favoritos(usuario.uid)
            }
            if slug_norm in estudados_slugs:
                motivos_lista.append('Dispositivo já estudado por você')
            if slug_norm in marcacoes_slugs:
                motivos_lista.append('Dispositivo com grifos seus')
            if slug_norm in favoritos_slugs:
                motivos_lista.append('Dispositivo nos seus favoritos')

        if not motivos_lista:
            continue

        motivos = ', '.join(motivos_lista)
        assunto = f'[STF · Alerta] {julgado_titulo} vinculado a {dispositivo_rotulo}'
        corpo = (
            f'Olá{f", {usuario.nome}" if usuario.nome else ""},\n\n'
            f'Uma nova decisão oficial do STF foi revisada e incorporada à CF/88 '
            f'correspondendo aos seus alertas ({motivos}):\n\n'
            f'- Dispositivo: {dispositivo_rotulo}\n'
            f'- Decisão: {julgado_titulo}\n'
            f'- Síntese oficial: {sintese}\n'
            f'- Abrir na linha do tempo: {link_direto}\n\n'
            f'Você pode gerenciar ou pausar seus alertas em {base_url.rstrip("/")}/conta/alertas.\n'
        )
        notificador.enviar_alerta(destinatario=usuario.email, assunto=assunto, corpo=corpo)
        for al in correspondentes:
            al.ultimo_envio_em = agora
            repo.salvar_alerta(usuario.uid, al, limite=direitos.limite_alertas)
        total_enviados += 1

    return total_enviados
