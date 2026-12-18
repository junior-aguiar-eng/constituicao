"""Serviço de explicação didática com cache compartilhado, cota atômica e circuit breaker (S5)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..consultas import _formatar_data_br
from ..contas.modelos import (
    DireitosPlano,
    ExplicacaoIACache,
    Usuario,
    competencia_utc,
)
from ..contas.repositorio import RepositorioContas
from ..db import conectar
from .cliente_gemini import ClienteGeminiError, ClienteGeminiProtocol
from .schema_explicacao import (
    VERSAO_TEMPLATE_EXPLICACAO,
    ContextoJulgadoIA,
    gerar_hash_fonte,
    validar_e_montar_explicacao,
)

LIMITE_GLOBAL_IA_PADRAO = 800


def carregar_contexto_julgado(
    dispositivo_ident: str,
    julgado_id: str,
    *,
    caminho_banco: Path | None = None,
) -> ContextoJulgadoIA | None:
    """Lê exclusivamente do SQLite read-only o contexto fechado para explicar um julgado."""
    with conectar(caminho_banco, somente_leitura=True) as db:
        disp = db.execute(
            """
            SELECT id, slug, rotulo_completo, texto
            FROM dispositivos
            WHERE id = ? OR slug = ?
            LIMIT 1
            """,
            (dispositivo_ident, dispositivo_ident),
        ).fetchone()
        if disp is None:
            return None

        vinc = db.execute(
            """
            SELECT
                v.categoria_stf,
                v.cat_curto,
                v.vinculante,
                v.sintese,
                v.citacao,
                v.divergencia_data,
                j.id_canonico,
                j.titulo,
                j.classe,
                j.tema_rg,
                j.orgao,
                j.relator,
                j.data_julgamento,
                j.data_publicacao,
                j.ano
            FROM vinculos v
            JOIN julgados j ON j.id_canonico = v.julgado_id
            WHERE v.dispositivo_id = ? AND v.julgado_id = ?
            LIMIT 1
            """,
            (disp['id'], julgado_id),
        ).fetchone()
        if vinc is None:
            return None

        marcos_rows = db.execute(
            """
            SELECT numero, ano, rotulo, acao, texto_original
            FROM marcos_emenda
            WHERE dispositivo_id = ?
            ORDER BY ano, numero
            """,
            (disp['id'],),
        ).fetchall()

    divergencia = json.loads(vinc['divergencia_data']) if vinc['divergencia_data'] else None
    marcos = [
        {
            'numero': int(mr['numero']),
            'ano': int(mr['ano']),
            'rotulo': str(mr['rotulo']),
            'acao': str(mr['acao']),
            'texto_original': str(mr['texto_original']),
        }
        for mr in marcos_rows
    ]
    return ContextoJulgadoIA(
        dispositivo_id=str(disp['id']),
        dispositivo_slug=str(disp['slug']),
        dispositivo_rotulo=str(disp['rotulo_completo']),
        dispositivo_texto=str(disp['texto']),
        marcos_emenda=marcos,
        julgado_id=str(vinc['id_canonico']),
        titulo=str(vinc['titulo']),
        classe=vinc['classe'],
        categoria_stf=str(vinc['categoria_stf']),
        cat_curto=str(vinc['cat_curto']),
        vinculante=bool(vinc['vinculante']),
        orgao=vinc['orgao'],
        relator=vinc['relator'],
        julgamento=_formatar_data_br(vinc['data_julgamento']),
        publicacao=vinc['data_publicacao'],
        ano=int(vinc['ano']) if vinc['ano'] is not None else None,
        tema=vinc['tema_rg'],
        sintese=str(vinc['sintese'] or ''),
        citacao=vinc['citacao'],
        divergencia_data=divergencia,
    )


class ServicoExplicacaoIA:
    """Orquestra cache compartilhado, débito atômico de cota, estorno em erro e circuit breaker."""

    def __init__(
        self,
        *,
        repo: RepositorioContas,
        cliente_gemini: ClienteGeminiProtocol | None,
        limite_global_mes: int = LIMITE_GLOBAL_IA_PADRAO,
    ) -> None:
        self._repo = repo
        self._cliente = cliente_gemini
        self._limite_global = max(0, int(limite_global_mes))

    def explicar(
        self,
        *,
        usuario: Usuario,
        direitos: DireitosPlano,
        ctx: ContextoJulgadoIA,
        competencia: str | None = None,
    ) -> dict[str, Any]:
        comp = competencia or competencia_utc()
        chave_julgado = f'{ctx.dispositivo_id}__{ctx.julgado_id}'
        chave_cache = f'{chave_julgado}__{VERSAO_TEMPLATE_EXPLICACAO}'
        hash_atual = gerar_hash_fonte(ctx)

        cache_item = self._repo.obter_explicacao_ia_cache(chave_cache)
        cache_valido = cache_item is not None and cache_item.hash_fonte == hash_atual

        resumo_uso, ja_desbloqueado = self._repo.reservar_cota_ia(
            usuario.uid,
            comp,
            chave_julgado,
            limite=direitos.cota_ia_mensal,
        )

        try:
            if cache_valido and cache_item is not None:
                self._repo.registrar_cache_hit_ia_global(comp)
                item = cache_item
            else:
                item = self._gerar(comp, ctx, chave_cache, hash_atual)
                self._repo.salvar_explicacao_ia_cache(item)
        except Exception:
            if not ja_desbloqueado:
                self._repo.estornar_cota_ia(
                    usuario.uid, comp, chave_julgado, limite=direitos.cota_ia_mensal
                )
            raise

        return {
            'explicacao': item.conteudo,
            'uso_ia': resumo_uso.to_dict(),
            'ja_desbloqueado': ja_desbloqueado,
            'origem': 'cache' if cache_valido else 'gerada',
            'modelo': item.modelo,
            'chave_cache': chave_cache,
        }

    def _gerar(
        self, comp: str, ctx: ContextoJulgadoIA, chave_cache: str, hash_atual: str
    ) -> ExplicacaoIACache:
        if self._cliente is None:
            raise ClienteGeminiError('Serviço de explicação com IA não configurado neste ambiente.')

        # Reserve a vaga na transação mensal antes de iniciar a chamada externa.
        self._repo.registrar_geracao_ia_global(
            comp, limite_global=self._limite_global, tokens_entrada=0, tokens_saida=0
        )
        try:
            gerado = self._cliente.gerar_explicacao(ctx)
        except Exception as exc:
            self._repo.concluir_geracao_ia_global(
                comp,
                falhou=True,
                tokens_entrada=exc.tokens_entrada if isinstance(exc, ClienteGeminiError) else 0,
                tokens_saida=exc.tokens_saida if isinstance(exc, ClienteGeminiError) else 0,
            )
            raise

        # Uma resposta recebida consumiu tokens mesmo se a validação ou o cache falhar.
        self._repo.concluir_geracao_ia_global(
            comp, tokens_entrada=gerado.tokens_entrada, tokens_saida=gerado.tokens_saida
        )
        explicacao_final = validar_e_montar_explicacao(ctx, gerado.saida, modelo=gerado.modelo)
        return ExplicacaoIACache(
            chave_cache=chave_cache,
            dispositivo_id=ctx.dispositivo_id,
            julgado_id=ctx.julgado_id,
            versao_template=VERSAO_TEMPLATE_EXPLICACAO,
            modelo=gerado.modelo,
            hash_fonte=hash_atual,
            conteudo=explicacao_final,
            tokens_entrada=gerado.tokens_entrada,
            tokens_saida=gerado.tokens_saida,
        )
