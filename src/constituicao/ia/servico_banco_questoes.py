"""Banco de Questões e painel de desempenho sobre `questoes_ia`.

Reaproveita o índice já validado do simulado (`IndiceSimulado`) sem disparar
geração nova na Vertex AI nem consumir a cota mensal de IA do aluno.
"""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from typing import Any

from flask import Flask, Response, jsonify, request

from ..consultas import listar_secoes
from ..contas.modelos import ROTULOS_ERRO_CAUSAL, DireitosPlano, TentativaQuestao, Usuario
from ..contas.repositorio import RepositorioContas
from .schema_treino import BANCAS_VALIDAS, ROTULO_BANCA
from .servico_simulado import VALIDADE_INDICE_SEGUNDOS, BateriaDisponivel, IndiceSimulado
from .servico_treino import ServicoTreinoIA

ORDEM_BANCAS: tuple[str, ...] = ('cebraspe', 'fgv', 'fcc', 'vunesp')
SITUACOES_FILTRO_VALIDAS: frozenset[str] = frozenset({'inedita', 'acerto', 'erro', 'branco'})


def _rotulo_nivel(taxa: int | None) -> str:
    if taxa is None:
        return 'inedito'
    if taxa >= 80:
        return 'dominado'
    if taxa >= 50:
        return 'evolucao'
    return 'reforcar'


def _normalizar_questoes_bateria(
    bateria: BateriaDisponivel,
    questoes_brutas: list[dict[str, Any]],
    secoes_mapa: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    sec = secoes_mapa.get(bateria.secao_id, {})
    secao_rotulo = str(sec.get('rotulo') or bateria.secao_id or 'Constituição Federal')
    secao_curto = str(sec.get('rotulo_curto') or secao_rotulo)
    banca_rotulo = ROTULO_BANCA.get(bateria.banca, bateria.banca.upper())
    saida: list[dict[str, Any]] = []
    for indice, q in enumerate(questoes_brutas):
        qhash = str(q.get('questao_hash') or '').strip()
        enunciado = str(q.get('enunciado') or '').strip()
        if not qhash or not enunciado:
            continue
        saida.append(
            {
                'questao_hash': qhash,
                'chave_cache': bateria.chave,
                'indice': indice,
                'banca': bateria.banca,
                'banca_rotulo': banca_rotulo,
                'secao_id': bateria.secao_id,
                'secao_rotulo': secao_rotulo,
                'secao_curto': secao_curto,
                'dispositivo_slug': bateria.dispositivo_slug,
                'dispositivo_rotulo': bateria.dispositivo_rotulo,
                'julgado_id': bateria.julgado_id,
                'tipo': str(
                    q.get('tipo')
                    or ('certo_errado' if bateria.banca == 'cebraspe' else 'multipla_escolha')
                ),
                'enunciado': enunciado,
                'alternativas': list(q.get('alternativas') or []),
                'gabarito': str(q.get('gabarito') or '').strip().upper(),
                'comentario_gabarito': str(q.get('comentario_gabarito') or '').strip(),
                'pegadinha_explorada': str(q.get('pegadinha_explorada') or '').strip(),
                'fundamento_oficial': str(q.get('fundamento_oficial') or '').strip(),
                'erro_causal_tipico': str(
                    q.get('erro_causal_tipico') or 'regra_desconhecida'
                ).strip(),
            }
        )
    return saida


class IndiceBancoQuestoes:
    """Materializa e guarda em memória as questões válidas de `questoes_ia`."""

    def __init__(self, indice_simulado: IndiceSimulado, db_path: Callable[[], Path]) -> None:
        self._indice_simulado = indice_simulado
        self._db_path = db_path
        self._questoes: list[dict[str, Any]] = []
        self._assinatura: tuple[tuple[str, str], ...] = ()
        self._lido_em: float | None = None

    def obter(self, repo: RepositorioContas) -> list[dict[str, Any]]:
        baterias = self._indice_simulado.obter(repo)
        assinatura = tuple((b.chave, b.hash_fonte) for b in baterias)
        agora = time.monotonic()
        if (
            self._lido_em is not None
            and self._questoes
            and assinatura == self._assinatura
            and agora - self._lido_em <= VALIDADE_INDICE_SEGUNDOS
        ):
            return self._questoes

        secoes_mapa = {str(s['id']): s for s in listar_secoes(caminho_banco=self._db_path())}
        vistas: set[str] = set()
        materializadas: list[dict[str, Any]] = []
        for bateria in baterias:
            item = repo.obter_cache_ia_generico(ServicoTreinoIA.COLECAO_CACHE, bateria.chave)
            if item is None or item.hash_fonte != bateria.hash_fonte:
                continue
            brutas = item.conteudo.get('questoes') or []
            for q in _normalizar_questoes_bateria(bateria, brutas, secoes_mapa):
                if q['questao_hash'] in vistas:
                    continue
                vistas.add(q['questao_hash'])
                materializadas.append(q)

        self._questoes = materializadas
        self._assinatura = assinatura
        self._lido_em = agora
        return self._questoes


def anotar_questoes_usuario(
    questoes_base: list[dict[str, Any]],
    tentativas: list[TentativaQuestao],
) -> list[dict[str, Any]]:
    """Combina cada questão do banco compartilhado com o histórico privado do aluno."""
    por_hash = {t.questao_hash: t for t in tentativas}
    saida: list[dict[str, Any]] = []
    for q in questoes_base:
        t = por_hash.get(q['questao_hash'])
        if t is None:
            saida.append(
                {
                    **q,
                    'situacao': 'inedita',
                    'ultima_resposta': None,
                    'total_tentativas': 0,
                    'total_acertos': 0,
                    'total_erros': 0,
                    'ultima_em': None,
                }
            )
        else:
            saida.append(
                {
                    **q,
                    'situacao': t.ultimo_resultado,
                    'ultima_resposta': t.ultima_resposta,
                    'total_tentativas': t.total_tentativas,
                    'total_acertos': t.total_acertos,
                    'total_erros': t.total_erros,
                    'ultima_em': t.ultima_em,
                }
            )
    return saida


def _escolher_ponto_atencao(
    por_banca: list[dict[str, Any]],
    por_secao: list[dict[str, Any]],
    total_respostas: int,
    taxa_acerto: int | None,
    para_revisar: int,
) -> dict[str, str] | None:
    if total_respostas == 0:
        return None

    # Prioriza banca com erros e menor aproveitamento (quando há pelo menos 1 erro)
    bancas_com_erro = [b for b in por_banca if b['erros'] > 0 and b['taxa_acerto'] is not None]
    secoes_com_erro = [s for s in por_secao if s['erros'] > 0 and s['taxa_acerto'] is not None]

    pior_secao = (
        min(secoes_com_erro, key=lambda s: (s['taxa_acerto'], -s['erros']))
        if secoes_com_erro
        else None
    )
    pior_banca = (
        min(bancas_com_erro, key=lambda b: (b['taxa_acerto'], -b['erros']))
        if bancas_com_erro
        else None
    )

    if pior_banca and (
        pior_secao is None or pior_banca['taxa_acerto'] <= pior_secao['taxa_acerto']
    ):
        avaliadas = pior_banca['acertos'] + pior_banca['erros']
        return {
            'tipo': 'banca',
            'titulo': f'Reforce {pior_banca["rotulo"]}',
            'detalhe': (
                f'{pior_banca["taxa_acerto"]}% de acerto ({pior_banca["acertos"]} de {avaliadas}). '
                'Revise os erros dessa banca e pratique itens inéditos.'
            ),
            'filtro_banca': pior_banca['banca'],
            'filtro_secao': '',
            'filtro_situacao': 'erro' if pior_banca['erros'] > 0 else 'inedita',
            'acao_rotulo': f'Filtrar {pior_banca["rotulo"]}',
        }

    if pior_secao:
        avaliadas = pior_secao['acertos'] + pior_secao['erros']
        return {
            'tipo': 'secao',
            'titulo': f'Atenção em {pior_secao["rotulo_curto"]}',
            'detalhe': (
                f'{pior_secao["taxa_acerto"]}% de acerto ({pior_secao["acertos"]} de {avaliadas}). '
                'Vale reler os dispositivos marcados e refazer os erros desse título.'
            ),
            'filtro_banca': '',
            'filtro_secao': pior_secao['secao_id'],
            'filtro_situacao': 'erro' if pior_secao['para_revisar'] > 0 else 'inedita',
            'acao_rotulo': f'Praticar {pior_secao["rotulo_curto"]}',
        }

    if para_revisar > 0:
        return {
            'tipo': 'revisao',
            'titulo': f'{para_revisar} questão(ões) aguardando revisão',
            'detalhe': 'Refaça as questões marcadas como erro para consolidar o domínio.',
            'filtro_banca': '',
            'filtro_secao': '',
            'filtro_situacao': 'erro',
            'acao_rotulo': 'Revisar erros agora',
        }

    return {
        'tipo': 'destaque',
        'titulo': f'Ritmo sólido ({taxa_acerto}% de acerto)',
        'detalhe': 'Nenhum erro pendente no momento. Avance nas questões inéditas do banco.',
        'filtro_banca': '',
        'filtro_secao': '',
        'filtro_situacao': 'inedita',
        'acao_rotulo': 'Praticar inéditas',
    }


def resumir_desempenho_banco(
    questoes_anotadas: list[dict[str, Any]],
    tentativas: list[TentativaQuestao],
    secoes: list[dict[str, Any]],
) -> dict[str, Any]:
    """Calcula KPIs, barras por banca, domínio por Título e causas de erro."""
    total_banco = len(questoes_anotadas)
    resolvidas = sum(1 for q in questoes_anotadas if q['situacao'] != 'inedita')
    ineditas = total_banco - resolvidas
    dominadas = sum(1 for q in questoes_anotadas if q['situacao'] == 'acerto')
    para_revisar = sum(1 for q in questoes_anotadas if q['situacao'] == 'erro')
    cobertura_pct = round((resolvidas / total_banco) * 100) if total_banco > 0 else 0

    acertos = sum(t.total_acertos for t in tentativas)
    erros = sum(t.total_erros for t in tentativas)
    brancos = sum(t.total_brancos for t in tentativas)
    total_respostas = acertos + erros + brancos
    avaliadas = acertos + erros
    taxa_acerto = round((acertos / avaliadas) * 100) if avaliadas > 0 else None

    tentativas_ceb = [t for t in tentativas if t.banca == 'cebraspe']
    tem_cebraspe = bool(tentativas_ceb)
    saldo_cebraspe = sum(t.total_acertos - t.total_erros for t in tentativas_ceb)

    # Desempenho por banca
    por_banca: list[dict[str, Any]] = []
    for banca in ORDEM_BANCAS:
        qs_b = [q for q in questoes_anotadas if q['banca'] == banca]
        ts_b = [t for t in tentativas if t.banca == banca]
        b_ac = sum(t.total_acertos for t in ts_b)
        b_er = sum(t.total_erros for t in ts_b)
        b_br = sum(t.total_brancos for t in ts_b)
        b_av = b_ac + b_er
        b_taxa = round((b_ac / b_av) * 100) if b_av > 0 else None
        por_banca.append(
            {
                'banca': banca,
                'rotulo': ROTULO_BANCA.get(banca, banca.upper()),
                'disponiveis': len(qs_b),
                'resolvidas': sum(1 for q in qs_b if q['situacao'] != 'inedita'),
                'acertos': b_ac,
                'erros': b_er,
                'brancos': b_br,
                'taxa_acerto': b_taxa,
                'nivel': _rotulo_nivel(b_taxa),
            }
        )

    # Desempenho por Título da CF/88
    secoes_ativas = {q['secao_id'] for q in questoes_anotadas} | {t.secao_id for t in tentativas}
    por_secao: list[dict[str, Any]] = []
    for s in secoes:
        sid = str(s['id'])
        if sid not in secoes_ativas:
            continue
        qs_s = [q for q in questoes_anotadas if q['secao_id'] == sid]
        ts_s = [t for t in tentativas if t.secao_id == sid]
        s_ac = sum(t.total_acertos for t in ts_s)
        s_er = sum(t.total_erros for t in ts_s)
        s_av = s_ac + s_er
        s_taxa = round((s_ac / s_av) * 100) if s_av > 0 else None
        por_secao.append(
            {
                'secao_id': sid,
                'rotulo': str(s['rotulo']),
                'rotulo_curto': str(s['rotulo_curto']),
                'disponiveis': len(qs_s),
                'resolvidas': sum(1 for q in qs_s if q['situacao'] != 'inedita'),
                'dominadas': sum(1 for q in qs_s if q['situacao'] == 'acerto'),
                'para_revisar': sum(1 for q in qs_s if q['situacao'] == 'erro'),
                'acertos': s_ac,
                'erros': s_er,
                'taxa_acerto': s_taxa,
                'nivel': _rotulo_nivel(s_taxa),
            }
        )

    # Causas de erro mais frequentes
    contagem_causas: Counter[str] = Counter()
    for t in tentativas:
        if t.total_erros > 0 and t.erro_causal:
            contagem_causas[t.erro_causal] += t.total_erros
    por_causa = [
        {
            'causa': causa,
            'rotulo': ROTULOS_ERRO_CAUSAL.get(causa, 'Causa não classificada'),
            'total': total,
        }
        for causa, total in contagem_causas.most_common(5)
    ]

    ponto_atencao = _escolher_ponto_atencao(
        por_banca, por_secao, total_respostas, taxa_acerto, para_revisar
    )

    return {
        'total_banco': total_banco,
        'resolvidas': resolvidas,
        'ineditas': ineditas,
        'dominadas': dominadas,
        'para_revisar': para_revisar,
        'cobertura_pct': cobertura_pct,
        'acertos': acertos,
        'erros': erros,
        'brancos': brancos,
        'total_respostas': total_respostas,
        'taxa_acerto': taxa_acerto,
        'tem_cebraspe': tem_cebraspe,
        'saldo_cebraspe': saldo_cebraspe,
        'por_banca': por_banca,
        'por_secao': por_secao,
        'por_causa': por_causa,
        'ponto_atencao': ponto_atencao,
    }


def filtrar_questoes(
    questoes: list[dict[str, Any]],
    *,
    banca: str = '',
    secao_id: str = '',
    situacao: str = '',
    consulta: str = '',
) -> list[dict[str, Any]]:
    """Filtra questões do banco por banca, Título, situação e busca textual."""
    b = banca.strip().lower()
    s = secao_id.strip()
    sit = situacao.strip().lower()
    termo = consulta.strip().lower()

    saida = []
    for q in questoes:
        if b and b in BANCAS_VALIDAS and q['banca'] != b:
            continue
        if s and q['secao_id'] != s:
            continue
        if sit and sit in SITUACOES_FILTRO_VALIDAS and q['situacao'] != sit:
            continue
        if termo:
            alvo = ' '.join(
                (
                    q['enunciado'],
                    q['dispositivo_rotulo'],
                    q['secao_rotulo'],
                    q['fundamento_oficial'],
                    q['banca_rotulo'],
                )
            ).lower()
            if termo not in alvo:
                continue
        saida.append(q)
    return saida


def registrar_rotas_banco_questoes(
    app: Flask,
    *,
    indice_banco: IndiceBancoQuestoes,
    carregar_contexto: Callable[[], tuple[Any, Usuario, DireitosPlano, RepositorioContas] | None],
    db_path: Callable[[], Path],
) -> None:
    """Registra `GET /api/conta/questoes`."""

    @app.get('/api/conta/questoes')
    def api_conta_banco_questoes() -> tuple[Response, int]:
        ctx = carregar_contexto()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, _, repo = ctx
        questoes_base = indice_banco.obter(repo)
        tentativas = repo.listar_tentativas_questoes(usuario.uid)
        secoes = listar_secoes(caminho_banco=db_path())
        anotadas = anotar_questoes_usuario(questoes_base, tentativas)
        resumo = resumir_desempenho_banco(anotadas, tentativas, secoes)
        filtradas = filtrar_questoes(
            anotadas,
            banca=request.args.get('banca') or '',
            secao_id=request.args.get('secao_id') or '',
            situacao=request.args.get('situacao') or '',
            consulta=request.args.get('q') or '',
        )
        resposta = jsonify(
            {
                'resumo': resumo,
                'questoes': filtradas,
                'total_filtrado': len(filtradas),
            }
        )
        resposta.headers['Cache-Control'] = 'private, no-store'
        return resposta, 200
