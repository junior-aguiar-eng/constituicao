"""Trilhas criadas do conteúdo programático de um edital (S23, ADR-0013)."""

from __future__ import annotations

import datetime as dt
import re
import secrets
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from flask import Flask, Response, jsonify, request

from ..db import conectar
from ..editais.associacao import associar_conteudo
from ..editais.texto import (
    LIMITE_ASSUNTOS,
    LIMITE_CARACTERES,
    LIMITE_CARACTERES_BLOCO,
    LIMITE_ITENS,
    ler_conteudo,
    palavras,
    recortar_bloco,
)
from ..leis import obter_lei
from .modelos import DireitosPlano, Estudado, TrilhaEdital, Usuario, data_hoje_iso, parse_iso_utc
from .repositorio import LimitePlanoExcedidoError, RepositorioContas
from .rotas_conta import _validar_csrf_sessao

LIMITE_ARTIGOS_ASSUNTO = 120
_SUBDIVISAO = re.compile(r'-(?:inc|par|al)-')


class ConteudoInvalidoError(ValueError):
    """Conteúdo programático que não pode virar trilha."""


def carregar_dispositivos(caminho_banco: Path | None) -> dict[str, dict[str, Any]]:
    """Dispositivos da base, em ordem, com rótulo e posição entre os artigos da CF."""
    with conectar(caminho_banco, somente_leitura=True) as db:
        linhas = db.execute(
            'SELECT slug, ordem, rotulo_completo, tipo_no FROM dispositivos ORDER BY ordem'
        ).fetchall()
    dispositivos: dict[str, dict[str, Any]] = {}
    artigos = 0
    for linha in linhas:
        eh_artigo = linha['tipo_no'] == 'artigo' and linha['slug'].startswith('art-')
        dispositivos[linha['slug']] = {
            'ordem': linha['ordem'],
            'rotulo': linha['rotulo_completo'],
            'indice': artigos if eh_artigo else None,
        }
        artigos += eh_artigo
    return dispositivos


def analisar_texto(texto: str, dispositivos: Mapping[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Lê e associa o conteúdo colado; recusa o que não parece um conteúdo programático."""
    if not texto.strip():
        raise ConteudoInvalidoError('Cole o conteúdo programático de Direito Constitucional.')
    if len(texto) > LIMITE_CARACTERES:
        raise ConteudoInvalidoError(
            'O texto é grande demais. Cole só a parte de Direito Constitucional do edital.'
        )
    if len(recortar_bloco(texto)) > LIMITE_CARACTERES_BLOCO:
        raise ConteudoInvalidoError(
            'Não encontrei onde termina o Direito Constitucional. Cole só essa parte do edital.'
        )
    itens = ler_conteudo(texto)
    if len(itens) > LIMITE_ITENS or sum(len(i.assuntos) for i in itens) > LIMITE_ASSUNTOS:
        raise ConteudoInvalidoError('Há assuntos demais. Cole só a parte de Constitucional.')
    ordem = {slug: dado['ordem'] for slug, dado in dispositivos.items()}
    resultado = associar_conteudo(itens, ordem)
    if not any(a['dispositivos'] for item in resultado for a in item['assuntos']):
        raise ConteudoInvalidoError(
            'Nenhum assunto do texto corresponde a um artigo da Constituição. '
            'Confira se colou a parte de Direito Constitucional.'
        )
    return resultado


def _chave(texto: str) -> str:
    return ''.join(palavras(texto))


def reaproveitar_revisoes(
    itens: list[dict[str, Any]],
    trilhas: Sequence[TrilhaEdital],
    dispositivos: Mapping[str, dict[str, Any]],
) -> int:
    """Aplica ao edital novo o que a pessoa já corrigiu nos anteriores. A trilha recente vence."""
    revisoes: dict[str, list[str]] = {}
    for trilha in sorted(trilhas, key=lambda t: t.atualizado_em):
        for item in trilha.itens:
            for assunto in item['assuntos']:
                if assunto.get('revisado'):
                    revisoes[_chave(assunto['texto'])] = [
                        s for s in assunto['dispositivos'] if s in dispositivos
                    ]
    total = 0
    for item in itens:
        for assunto in item['assuntos']:
            chave = _chave(assunto['texto'])
            if chave in revisoes and revisoes[chave] != assunto['dispositivos']:
                assunto['dispositivos'] = list(revisoes[chave])
                assunto['revisado'] = True
                total += 1
    return total


def aplicar_revisoes(
    itens: list[dict[str, Any]],
    revisoes: Any,
    dispositivos: Mapping[str, dict[str, Any]],
) -> None:
    """Grava os ajustes da tela, no formato `{"item.assunto": [slugs]}`, por posição."""
    if not isinstance(revisoes, dict):
        raise ConteudoInvalidoError('Ajustes em formato inválido.')
    for posicao, slugs in revisoes.items():
        achado = re.fullmatch(r'(\d{1,3})\.(\d{1,3})', str(posicao))
        if (
            achado is None
            or not isinstance(slugs, list)
            or len(slugs) > LIMITE_ARTIGOS_ASSUNTO
            or not all(isinstance(s, str) and s in dispositivos for s in slugs)
        ):
            raise ConteudoInvalidoError('Um dos ajustes não corresponde a um artigo da base.')
        try:
            assunto = itens[int(achado[1])]['assuntos'][int(achado[2])]
        except IndexError as exc:
            raise ConteudoInvalidoError('Um dos ajustes não corresponde ao conteúdo.') from exc
        ordenados = sorted(set(slugs), key=lambda s: dispositivos[s]['ordem'])
        if ordenados != assunto['dispositivos']:
            assunto['dispositivos'] = ordenados
            assunto['revisado'] = True


def resumir_trilha(
    trilha: TrilhaEdital,
    estudados: Sequence[Estudado],
    hoje_iso: str,
    *,
    meta_diaria: int,
) -> dict[str, Any]:
    """Progresso e parte de hoje. Marcar o artigo conclui também os incisos e parágrafos dele."""
    datas = {e.dispositivo_slug: _dia_local(e.estudado_em) for e in estudados}
    slugs = trilha.slugs()
    concluidos: dict[str, str] = {}
    for slug in slugs:
        dia = datas.get(slug) or datas.get(_SUBDIVISAO.split(slug, maxsplit=1)[0])
        if dia:
            concluidos[slug] = dia
    faltam = [s for s in slugs if s not in concluidos]
    feitos_hoje = sum(1 for dia in concluidos.values() if dia == hoje_iso)
    dias = None
    if trilha.data_prova:
        dias = (dt.date.fromisoformat(trilha.data_prova) - dt.date.fromisoformat(hoje_iso)).days
    if dias is None:
        cota = meta_diaria
    elif dias > 0:
        cota = -(-(len(faltam) + feitos_hoje) // dias)
    else:
        cota = 0
    pendentes = min(max(0, cota - feitos_hoje), len(faltam))
    return {
        'id': trilha.id,
        'titulo': trilha.titulo,
        'total': len(slugs),
        'concluidos': set(concluidos),
        'faltam': len(faltam),
        'percentual': int(len(concluidos) * 100 / len(slugs)) if slugs else 0,
        'dias_para_prova': dias,
        'data_prova_br': _data_br(trilha.data_prova),
        'cota_hoje': cota,
        'feitos_hoje': feitos_hoje,
        'pendentes_hoje': pendentes,
        'proximo': faltam[0] if faltam else None,
    }


def escolher_trilha_do_dia(resumos: Sequence[dict[str, Any]]) -> dict[str, Any] | None:
    """Trilha que entra no plano de hoje: a da prova mais próxima; sem data, a mais recente."""
    ativas = [
        r
        for r in resumos
        if r['total'] and (r['dias_para_prova'] is None or r['dias_para_prova'] > 0)
    ]
    com_data = [r for r in ativas if r['dias_para_prova'] is not None]
    if com_data:
        return min(com_data, key=lambda r: r['dias_para_prova'])
    return ativas[0] if ativas else None


def trilha_do_dia(
    repo: RepositorioContas, usuario: Usuario, hoje_iso: str
) -> dict[str, Any] | None:
    trilhas = repo.listar_trilhas_edital(usuario.uid)
    if not trilhas:
        return None
    estudados = repo.listar_estudados(usuario.uid)
    return escolher_trilha_do_dia(
        [
            resumir_trilha(t, estudados, hoje_iso, meta_diaria=usuario.meta_diaria_dispositivos)
            for t in trilhas
        ]
    )


def _dia_local(instante_iso: str) -> str:
    instante = parse_iso_utc(instante_iso)
    return data_hoje_iso(instante) if instante else 'sem data'


def _data_br(data_iso: str) -> str:
    return '/'.join(reversed(data_iso.split('-'))) if data_iso else ''


def _para_tela(
    itens: list[dict[str, Any]], dispositivos: Mapping[str, dict[str, Any]]
) -> dict[str, Any]:
    usados = {s for item in itens for a in item['assuntos'] for s in a['dispositivos']}
    leis = {lei for item in itens for a in item['assuntos'] for lei in a['leis']}
    return {
        'itens': itens,
        'dispositivos': {
            slug: {'rotulo': dado['rotulo'], 'indice': dado['indice']}
            for slug, dado in dispositivos.items()
            if dado['indice'] is not None or slug in usados
        },
        'ordem': list(dispositivos),
        'leis': {lei_id: obter_lei(lei_id)['titulo'] for lei_id in sorted(leis)},
    }


def registrar_rotas_trilhas_edital(
    app: Flask,
    *,
    carregar_contexto: Callable[[], tuple[Any, Usuario, DireitosPlano, RepositorioContas] | None],
    db_path: Callable[[], Path],
) -> None:
    """Registra `/api/conta/trilhas-edital*`."""

    def _erro(mensagem: str, codigo: int, **extra: Any) -> tuple[Response, int]:
        return jsonify({'erro': mensagem, 'codigo': codigo, **extra}), codigo

    def _abrir(
        *, corpo: bool = True
    ) -> tuple[Usuario, DireitosPlano, RepositorioContas, dict[str, Any]] | tuple[Response, int]:
        ctx = carregar_contexto()
        if ctx is None:
            return _erro('Autenticação obrigatória.', 401)
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return _erro('Token CSRF ausente ou inválido.', 403)
        dados = request.get_json(silent=True) if corpo else {}
        if not isinstance(dados, dict):
            return _erro('Corpo JSON obrigatório.', 400)
        return ctx[1], ctx[2], ctx[3], dados

    def _salvar(
        repo: RepositorioContas, usuario: Usuario, direitos: DireitosPlano, trilha: TrilhaEdital
    ) -> tuple[Response, int]:
        if not trilha.slugs():
            return _erro('A trilha precisa de pelo menos um artigo.', 400)
        try:
            salva = repo.salvar_trilha_edital(
                usuario.uid, trilha, limite=direitos.limite_trilhas_edital
            )
        except LimitePlanoExcedidoError as exc:
            return _erro(str(exc), 403, limite_atingido=True, url_planos='/planos')
        return jsonify({'ok': True, 'id': salva.id, 'total': len(salva.slugs())}), 200

    @app.post('/api/conta/trilhas-edital/analisar')
    def api_conta_analisar_edital() -> tuple[Response, int]:
        aberto = _abrir()
        if len(aberto) == 2:
            return aberto
        usuario, _, repo, corpo = aberto
        dispositivos = carregar_dispositivos(db_path())
        try:
            itens = analisar_texto(str(corpo.get('texto') or ''), dispositivos)
        except ConteudoInvalidoError as exc:
            return _erro(str(exc), 400)
        reaproveitados = reaproveitar_revisoes(
            itens, repo.listar_trilhas_edital(usuario.uid), dispositivos
        )
        return jsonify({**_para_tela(itens, dispositivos), 'reaproveitados': reaproveitados}), 200

    @app.post('/api/conta/trilhas-edital')
    def api_conta_criar_trilha_edital() -> tuple[Response, int]:
        aberto = _abrir()
        if len(aberto) == 2:
            return aberto
        usuario, direitos, repo, corpo = aberto
        dispositivos = carregar_dispositivos(db_path())
        try:
            itens = analisar_texto(str(corpo.get('texto') or ''), dispositivos)
            reaproveitar_revisoes(itens, repo.listar_trilhas_edital(usuario.uid), dispositivos)
            aplicar_revisoes(itens, corpo.get('revisoes') or {}, dispositivos)
            trilha = TrilhaEdital(
                id=f'edital-{secrets.token_hex(6)}',
                titulo=str(corpo.get('titulo') or ''),
                data_prova=str(corpo.get('data_prova') or ''),
                itens=itens,
            )
        except ValueError as exc:
            return _erro(str(exc), 400)
        return _salvar(repo, usuario, direitos, trilha)

    @app.get('/api/conta/trilhas-edital/<trilha_id>')
    def api_conta_obter_trilha_edital(trilha_id: str) -> tuple[Response, int]:
        ctx = carregar_contexto()
        if ctx is None:
            return _erro('Autenticação obrigatória.', 401)
        trilha = ctx[3].obter_trilha_edital(ctx[1].uid, trilha_id)
        if trilha is None:
            return _erro('Trilha não encontrada.', 404)
        tela = _para_tela(trilha.itens, carregar_dispositivos(db_path()))
        resposta = jsonify({**tela, 'titulo': trilha.titulo, 'data_prova': trilha.data_prova})
        resposta.headers['Cache-Control'] = 'private, no-store'
        return resposta, 200

    @app.put('/api/conta/trilhas-edital/<trilha_id>')
    def api_conta_atualizar_trilha_edital(trilha_id: str) -> tuple[Response, int]:
        aberto = _abrir()
        if len(aberto) == 2:
            return aberto
        usuario, direitos, repo, corpo = aberto
        atual = repo.obter_trilha_edital(usuario.uid, trilha_id)
        if atual is None:
            return _erro('Trilha não encontrada.', 404)
        try:
            aplicar_revisoes(
                atual.itens, corpo.get('revisoes') or {}, carregar_dispositivos(db_path())
            )
            trilha = TrilhaEdital(
                id=atual.id,
                titulo=str(corpo.get('titulo') or ''),
                data_prova=str(corpo.get('data_prova') or ''),
                itens=atual.itens,
                criado_em=atual.criado_em,
            )
        except ValueError as exc:
            return _erro(str(exc), 400)
        return _salvar(repo, usuario, direitos, trilha)

    @app.delete('/api/conta/trilhas-edital/<trilha_id>')
    def api_conta_remover_trilha_edital(trilha_id: str) -> tuple[Response, int]:
        aberto = _abrir(corpo=False)
        if len(aberto) == 2:
            return aberto
        usuario, _, repo, _ = aberto
        repo.remover_trilha_edital(usuario.uid, trilha_id)
        return jsonify({'ok': True}), 200
