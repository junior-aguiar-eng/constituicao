"""Serviços de IA da S9: Treino por Banca (`questoes_ia`) e Panorama (`panoramas_ia`)."""

from __future__ import annotations

import contextlib
import secrets
from pathlib import Path
from typing import Any

from ..consultas import _formatar_data_br
from ..contas.modelos import (
    CacheGenericoIA,
    DireitosPlano,
    ErroTreino,
    FlashcardEstudo,
    ReporteQuestaoIA,
    Usuario,
    competencia_utc,
)
from ..contas.repositorio import RepositorioContas
from ..db import conectar
from .cliente_gemini import ClienteGeminiError, ClienteGeminiProtocol
from .schema_estudo_ia import (
    VERSAO_TEMPLATE_PANORAMA,
    ContextoFlashcardsIA,
    ContextoPanoramaIA,
    chave_cache_panorama,
    gerar_hash_panorama,
    validar_e_montar_panorama,
    validar_flashcards_ia,
)
from .schema_treino import (
    BANCAS_VALIDAS,
    VERSAO_TEMPLATE_TREINO,
    ContextoTreinoIA,
    chave_cache_treino,
    gerar_hash_treino,
    validar_bateria_treino,
)
from .servico_explicacao import LIMITE_GLOBAL_IA_PADRAO


class CacheIndisponivelError(RuntimeError):
    """Falha de leitura anterior à reserva de crédito de estudo."""


def carregar_contexto_treino(
    dispositivo_ident: str,
    julgado_id: str | None = None,
    *,
    caminho_banco: Path | None = None,
) -> ContextoTreinoIA | None:
    """Carrega contexto fechado (SQLite read-only) para treino de julgado ou dispositivo."""
    with conectar(caminho_banco, somente_leitura=True) as db:
        disp = db.execute(
            """
            SELECT id, slug, secao_id, rotulo_completo, texto
            FROM dispositivos
            WHERE id = ? OR slug = ?
            LIMIT 1
            """,
            (dispositivo_ident, dispositivo_ident),
        ).fetchone()
        if disp is None:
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

        if julgado_id:
            vinc = db.execute(
                """
                SELECT
                    v.categoria_stf, v.cat_curto, v.vinculante, v.sintese,
                    j.id_canonico, j.titulo, j.tema_rg, j.orgao, j.relator,
                    j.data_julgamento, j.ano
                FROM vinculos v
                JOIN julgados j ON j.id_canonico = v.julgado_id
                WHERE v.dispositivo_id = ? AND v.julgado_id = ?
                LIMIT 1
                """,
                (disp['id'], julgado_id),
            ).fetchone()
            if vinc is None:
                return None
            return ContextoTreinoIA(
                dispositivo_id=str(disp['id']),
                dispositivo_slug=str(disp['slug']),
                dispositivo_rotulo=str(disp['rotulo_completo']),
                dispositivo_texto=str(disp['texto']),
                secao_id=str(disp['secao_id']),
                marcos_emenda=marcos,
                julgado_id=str(vinc['id_canonico']),
                titulo_julgado=str(vinc['titulo']),
                categoria_stf=str(vinc['categoria_stf']),
                cat_curto=str(vinc['cat_curto']),
                vinculante=bool(vinc['vinculante']),
                orgao=vinc['orgao'],
                relator=vinc['relator'],
                julgamento=_formatar_data_br(vinc['data_julgamento']),
                ano=int(vinc['ano']) if vinc['ano'] is not None else None,
                tema=vinc['tema_rg'],
                sintese=str(vinc['sintese'] or ''),
            )

        vinc_rows = db.execute(
            """
            SELECT v.julgado_id, v.cat_curto, v.vinculante, v.sintese, j.titulo, j.ano
            FROM vinculos v
            JOIN julgados j ON j.id_canonico = v.julgado_id
            WHERE v.dispositivo_id = ? AND v.vinculante = 1
            ORDER BY COALESCE(j.ano, 0) DESC, v.ordem ASC
            LIMIT 5
            """,
            (disp['id'],),
        ).fetchall()
        precedentes = [
            {
                'julgado_id': str(r['julgado_id']),
                'titulo': str(r['titulo']),
                'cat_curto': str(r['cat_curto']),
                'ano': int(r['ano']) if r['ano'] is not None else None,
                'sintese': str(r['sintese'] or ''),
            }
            for r in vinc_rows
        ]
        return ContextoTreinoIA(
            dispositivo_id=str(disp['id']),
            dispositivo_slug=str(disp['slug']),
            dispositivo_rotulo=str(disp['rotulo_completo']),
            dispositivo_texto=str(disp['texto']),
            secao_id=str(disp['secao_id']),
            marcos_emenda=marcos,
            julgado_id=None,
            titulo_julgado=None,
            categoria_stf='Constituição Federal',
            cat_curto='Dispositivo CF/88',
            vinculante=bool(precedentes),
            orgao='STF' if precedentes else None,
            relator=None,
            julgamento=None,
            ano=None,
            tema=None,
            sintese='',
            precedentes_vinculantes=precedentes,
        )


def carregar_contexto_panorama(
    dispositivo_ident: str,
    *,
    limite_julgados: int = 12,
    caminho_banco: Path | None = None,
) -> ContextoPanoramaIA | None:
    """Carrega dispositivo + até 12 julgados prioritários (vinculantes/recentes) para panorama."""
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

        rows = db.execute(
            """
            SELECT v.julgado_id, v.cat_curto, v.vinculante, v.sintese, j.titulo, j.ano
            FROM vinculos v
            JOIN julgados j ON j.id_canonico = v.julgado_id
            WHERE v.dispositivo_id = ?
            ORDER BY v.vinculante DESC, COALESCE(j.ano, 0) DESC, v.ordem ASC
            LIMIT ?
            """,
            (disp['id'], max(2, min(20, limite_julgados))),
        ).fetchall()
        if len(rows) < 2:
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

    julgados = [
        {
            'julgado_id': str(r['julgado_id']),
            'titulo': str(r['titulo']),
            'cat_curto': str(r['cat_curto']),
            'vinculante': bool(r['vinculante']),
            'ano': int(r['ano']) if r['ano'] is not None else None,
            'sintese': str(r['sintese'] or ''),
        }
        for r in rows
    ]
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
    return ContextoPanoramaIA(
        dispositivo_id=str(disp['id']),
        dispositivo_slug=str(disp['slug']),
        dispositivo_rotulo=str(disp['rotulo_completo']),
        dispositivo_texto=str(disp['texto']),
        marcos_emenda=marcos,
        julgados=julgados,
        tem_vinculantes=any(j['vinculante'] for j in julgados),
    )


class ServicoTreinoIA:
    """Orquestra treino por banca com cache `questoes_ia`, cota atômica e circuit breaker."""

    COLECAO_CACHE = 'questoes_ia'

    def __init__(
        self,
        *,
        repo: RepositorioContas,
        cliente_gemini: ClienteGeminiProtocol | None,
        limite_global_mes: int = LIMITE_GLOBAL_IA_PADRAO,
    ) -> None:
        self._repo = repo
        self._cliente = cliente_gemini
        self._limite_global_mes = max(0, int(limite_global_mes))

    def gerar_ou_obter_bateria(
        self,
        *,
        usuario: Usuario,
        direitos: DireitosPlano,
        ctx: ContextoTreinoIA,
        banca: str,
    ) -> dict[str, Any]:
        b = banca.strip().lower()
        if b not in BANCAS_VALIDAS:
            raise ValueError(f"Banca inválida: '{banca}'. Use: {', '.join(BANCAS_VALIDAS)}.")

        comp = competencia_utc()
        chave = chave_cache_treino(ctx.dispositivo_id, ctx.julgado_id, b)
        hash_atual = gerar_hash_treino(ctx, b)
        try:
            cache_item = self._repo.obter_cache_ia_generico(self.COLECAO_CACHE, chave)
        except Exception as exc:
            raise CacheIndisponivelError('Não foi possível consultar o cache de estudo.') from exc

        uso_atual, ja_desbloqueado = self._repo.reservar_cota_ia_tipo(
            usuario.uid, comp, chave, 'treinos', limite=direitos.cota_treino_mensal
        )
        if (
            cache_item is not None
            and cache_item.hash_fonte == hash_atual
            and cache_item.versao_template == VERSAO_TEMPLATE_TREINO
        ):
            with contextlib.suppress(Exception):
                self._repo.registrar_cache_hit_ia_global(comp)
            return {
                'bateria': cache_item.conteudo,
                'chave_cache': chave,
                'uso_treino': uso_atual.to_dict(),
                'ja_desbloqueado': ja_desbloqueado,
                'cache_hit': True,
            }

        if self._cliente is None:
            if not ja_desbloqueado:
                self._repo.estornar_cota_ia_tipo(
                    usuario.uid, comp, chave, 'treinos', limite=direitos.cota_treino_mensal
                )
            raise ClienteGeminiError('Camada de IA não configurada neste ambiente.')

        try:
            self._repo.registrar_geracao_ia_categoria(
                comp,
                categoria='compartilhada',
                operacao='treino',
                limite_global=self._limite_global_mes,
                tokens_entrada=0,
                tokens_saida=0,
            )
        except Exception:
            if not ja_desbloqueado:
                self._repo.estornar_cota_ia_tipo(
                    usuario.uid, comp, chave, 'treinos', limite=direitos.cota_treino_mensal
                )
            raise

        res = None
        try:
            res = self._cliente.gerar_treino(ctx, b)
            conteudo = validar_bateria_treino(ctx, res.saida, modelo=res.modelo, banca=b)
        except Exception as exc:
            # Uma resposta rejeitada pelo validador já consumiu tokens no provedor.
            consumo = res if res is not None else exc
            tok_in = int(getattr(consumo, 'tokens_entrada', 0) or 0)
            tok_out = int(getattr(consumo, 'tokens_saida', 0) or 0)
            with contextlib.suppress(Exception):
                self._repo.concluir_geracao_ia_global(
                    comp, tokens_entrada=tok_in, tokens_saida=tok_out, falhou=True
                )
            if not ja_desbloqueado:
                self._repo.estornar_cota_ia_tipo(
                    usuario.uid, comp, chave, 'treinos', limite=direitos.cota_treino_mensal
                )
            raise

        try:
            self._repo.salvar_cache_ia_generico(
                self.COLECAO_CACHE,
                CacheGenericoIA(
                    chave_cache=chave,
                    hash_fonte=hash_atual,
                    versao_template=VERSAO_TEMPLATE_TREINO,
                    modelo=res.modelo,
                    conteudo=conteudo,
                    tokens_entrada=res.tokens_entrada,
                    tokens_saida=res.tokens_saida,
                ),
            )
            self._repo.concluir_geracao_ia_global(
                comp,
                tokens_entrada=res.tokens_entrada,
                tokens_saida=res.tokens_saida,
                falhou=False,
            )
        except Exception:
            if not ja_desbloqueado:
                self._repo.estornar_cota_ia_tipo(
                    usuario.uid, comp, chave, 'treinos', limite=direitos.cota_treino_mensal
                )
            raise

        return {
            'bateria': conteudo,
            'chave_cache': chave,
            'uso_treino': uso_atual.to_dict(),
            'ja_desbloqueado': ja_desbloqueado,
            'cache_hit': False,
        }

    def registrar_erro_treino(
        self,
        *,
        uid: str,
        dispositivo_slug: str,
        dispositivo_rotulo: str,
        secao_id: str,
        banca: str,
        questao_hash: str,
        enunciado: str,
        resposta_usuario: str,
        gabarito: str,
        comentario: str,
        pegadinha: str = '',
        erro_causal: str = 'regra_desconhecida',
        julgado_id: str | None = None,
    ) -> ErroTreino:
        erro = ErroTreino(
            id=f'err-{secrets.token_hex(6)}',
            dispositivo_slug=dispositivo_slug,
            dispositivo_rotulo=dispositivo_rotulo,
            secao_id=secao_id,
            banca=banca,
            questao_hash=questao_hash,
            enunciado=enunciado,
            resposta_usuario=resposta_usuario,
            gabarito=gabarito,
            comentario=comentario,
            pegadinha=pegadinha,
            erro_causal=erro_causal,
            julgado_id=julgado_id,
        )
        return self._repo.salvar_erro_treino(uid, erro)

    def registrar_reporte(
        self,
        *,
        uid_autor: str,
        chave_cache: str,
        dispositivo_slug: str,
        banca: str,
        questao_indice: int,
        motivo: str,
        julgado_id: str | None = None,
    ) -> ReporteQuestaoIA:
        reporte = ReporteQuestaoIA(
            id=f'rep-{secrets.token_hex(6)}',
            chave_cache=chave_cache,
            dispositivo_slug=dispositivo_slug,
            banca=banca,
            questao_indice=questao_indice,
            motivo=motivo,
            uid_autor=uid_autor,
            julgado_id=julgado_id,
        )
        return self._repo.registrar_reporte_questao(reporte)


class ServicoPanoramaIA:
    """Orquestra síntese panorâmica do dispositivo com cache `panoramas_ia` e cota atômica."""

    COLECAO_CACHE = 'panoramas_ia'

    def __init__(
        self,
        *,
        repo: RepositorioContas,
        cliente_gemini: ClienteGeminiProtocol | None,
        limite_global_mes: int = LIMITE_GLOBAL_IA_PADRAO,
    ) -> None:
        self._repo = repo
        self._cliente = cliente_gemini
        self._limite_global_mes = max(0, int(limite_global_mes))

    def gerar_ou_obter_panorama(
        self,
        *,
        usuario: Usuario,
        direitos: DireitosPlano,
        ctx: ContextoPanoramaIA,
    ) -> dict[str, Any]:
        comp = competencia_utc()
        chave = chave_cache_panorama(ctx.dispositivo_id)
        hash_atual = gerar_hash_panorama(ctx)
        try:
            cache_item = self._repo.obter_cache_ia_generico(self.COLECAO_CACHE, chave)
        except Exception as exc:
            raise CacheIndisponivelError('Não foi possível consultar o cache de estudo.') from exc

        uso_atual, ja_desbloqueado = self._repo.reservar_cota_ia_tipo(
            usuario.uid, comp, chave, 'panoramas', limite=direitos.cota_panorama_mensal
        )
        if (
            cache_item is not None
            and cache_item.hash_fonte == hash_atual
            and cache_item.versao_template == VERSAO_TEMPLATE_PANORAMA
        ):
            with contextlib.suppress(Exception):
                self._repo.registrar_cache_hit_ia_global(comp)
            return {
                'panorama': cache_item.conteudo,
                'uso_panorama': uso_atual.to_dict(),
                'ja_desbloqueado': ja_desbloqueado,
                'cache_hit': True,
            }

        if self._cliente is None:
            if not ja_desbloqueado:
                self._repo.estornar_cota_ia_tipo(
                    usuario.uid, comp, chave, 'panoramas', limite=direitos.cota_panorama_mensal
                )
            raise ClienteGeminiError('Camada de IA não configurada neste ambiente.')

        try:
            self._repo.registrar_geracao_ia_categoria(
                comp,
                categoria='compartilhada',
                operacao='panorama',
                limite_global=self._limite_global_mes,
                tokens_entrada=0,
                tokens_saida=0,
            )
        except Exception:
            if not ja_desbloqueado:
                self._repo.estornar_cota_ia_tipo(
                    usuario.uid, comp, chave, 'panoramas', limite=direitos.cota_panorama_mensal
                )
            raise

        res = None
        try:
            res = self._cliente.gerar_panorama(ctx)
            conteudo = validar_e_montar_panorama(ctx, res.saida, modelo=res.modelo)
        except Exception as exc:
            # Uma resposta rejeitada pelo validador já consumiu tokens no provedor.
            consumo = res if res is not None else exc
            tok_in = int(getattr(consumo, 'tokens_entrada', 0) or 0)
            tok_out = int(getattr(consumo, 'tokens_saida', 0) or 0)
            with contextlib.suppress(Exception):
                self._repo.concluir_geracao_ia_global(
                    comp, tokens_entrada=tok_in, tokens_saida=tok_out, falhou=True
                )
            if not ja_desbloqueado:
                self._repo.estornar_cota_ia_tipo(
                    usuario.uid, comp, chave, 'panoramas', limite=direitos.cota_panorama_mensal
                )
            raise

        try:
            self._repo.salvar_cache_ia_generico(
                self.COLECAO_CACHE,
                CacheGenericoIA(
                    chave_cache=chave,
                    hash_fonte=hash_atual,
                    versao_template=VERSAO_TEMPLATE_PANORAMA,
                    modelo=res.modelo,
                    conteudo=conteudo,
                    tokens_entrada=res.tokens_entrada,
                    tokens_saida=res.tokens_saida,
                ),
            )
            self._repo.concluir_geracao_ia_global(
                comp,
                tokens_entrada=res.tokens_entrada,
                tokens_saida=res.tokens_saida,
                falhou=False,
            )
        except Exception:
            if not ja_desbloqueado:
                self._repo.estornar_cota_ia_tipo(
                    usuario.uid, comp, chave, 'panoramas', limite=direitos.cota_panorama_mensal
                )
            raise

        return {
            'panorama': conteudo,
            'uso_panorama': uso_atual.to_dict(),
            'ja_desbloqueado': ja_desbloqueado,
            'cache_hit': False,
        }


class ServicoFlashcardsIA:
    """Gera flashcards privados (dos grifos/dispositivo/julgado) com cota mensal atômica (S10)."""

    def __init__(
        self,
        *,
        repo: RepositorioContas,
        cliente_gemini: ClienteGeminiProtocol | None,
        limite_global_mes: int = LIMITE_GLOBAL_IA_PADRAO,
    ) -> None:
        self._repo = repo
        self._cliente = cliente_gemini
        self._limite_global_mes = max(0, int(limite_global_mes))

    def gerar_e_salvar(
        self,
        *,
        usuario: Usuario,
        direitos: DireitosPlano,
        ctx: ContextoFlashcardsIA,
        caderno_id: str | None = None,
    ) -> dict[str, Any]:
        comp = competencia_utc()
        chave_op = f'fc-{secrets.token_hex(6)}'

        existentes = self._repo.listar_flashcards(usuario.uid)
        if (
            direitos.limite_flashcards_ativos is not None
            and len(existentes) >= direitos.limite_flashcards_ativos
        ):
            from ..contas.repositorio import LimitePlanoExcedidoError

            raise LimitePlanoExcedidoError(
                f'Limite de {direitos.limite_flashcards_ativos} flashcards ativos do plano '
                'gratuito atingido.'
            )

        uso_atual, _ = self._repo.reservar_cota_ia_tipo(
            usuario.uid, comp, chave_op, 'flashcards', limite=direitos.cota_flashcards_mensal
        )

        if self._cliente is None:
            self._repo.estornar_cota_ia_tipo(
                usuario.uid, comp, chave_op, 'flashcards', limite=direitos.cota_flashcards_mensal
            )
            raise ClienteGeminiError('Camada de IA não configurada neste ambiente.')

        try:
            self._repo.registrar_geracao_ia_categoria(
                comp,
                categoria='compartilhada',
                operacao='flashcards',
                limite_global=self._limite_global_mes,
                tokens_entrada=0,
                tokens_saida=0,
            )
        except Exception:
            self._repo.estornar_cota_ia_tipo(
                usuario.uid, comp, chave_op, 'flashcards', limite=direitos.cota_flashcards_mensal
            )
            raise

        res = None
        try:
            res = self._cliente.gerar_flashcards(ctx)
            cards_dicts = validar_flashcards_ia(ctx, res.saida)
            cards_objs = [
                FlashcardEstudo(
                    id=f'fc-{secrets.token_hex(6)}',
                    frente=c['frente'],
                    verso=c['verso'],
                    tipo=c['tipo'],
                    dispositivo_slug=ctx.dispositivo_slug,
                    dispositivo_rotulo=ctx.dispositivo_rotulo,
                    julgado_id=ctx.julgado_id,
                    caderno_id=caderno_id,
                )
                for c in cards_dicts
            ]
            # Ajusta para não estourar limite_ativos do gratuito em lote parcial
            if direitos.limite_flashcards_ativos is not None:
                vagas = max(0, direitos.limite_flashcards_ativos - len(existentes))
                cards_objs = cards_objs[:vagas]
            salvos = self._repo.salvar_flashcards(
                usuario.uid, cards_objs, limite_ativos=direitos.limite_flashcards_ativos
            )
            with contextlib.suppress(Exception):
                self._repo.concluir_geracao_ia_global(
                    comp,
                    tokens_entrada=res.tokens_entrada,
                    tokens_saida=res.tokens_saida,
                    falhou=False,
                )
        except Exception as exc:
            # Uma resposta rejeitada pelo validador já consumiu tokens no provedor.
            consumo = res if res is not None else exc
            tok_in = int(getattr(consumo, 'tokens_entrada', 0) or 0)
            tok_out = int(getattr(consumo, 'tokens_saida', 0) or 0)
            with contextlib.suppress(Exception):
                self._repo.concluir_geracao_ia_global(
                    comp, tokens_entrada=tok_in, tokens_saida=tok_out, falhou=True
                )
            self._repo.estornar_cota_ia_tipo(
                usuario.uid, comp, chave_op, 'flashcards', limite=direitos.cota_flashcards_mensal
            )
            raise

        return {
            'cards': [c.to_dict() for c in salvos],
            'uso_flashcards': uso_atual.to_dict(),
        }
