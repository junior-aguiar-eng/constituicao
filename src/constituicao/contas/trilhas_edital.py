"""Trilhas criadas do conteúdo programático de um edital (S23, ADR-0013)."""

from __future__ import annotations

import dataclasses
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
from .cronograma import escolher_trilha_do_dia, resumir_trilha
from .modelos import DireitosPlano, TrilhaEdital, Usuario, agora_utc_iso
from .repositorio import LimitePlanoExcedidoError, RepositorioContas
from .rotas_conta import _validar_csrf_sessao

LIMITE_ARTIGOS_ASSUNTO = 120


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


def _ler_cronograma(corpo: Mapping[str, Any], atual: TrilhaEdital | None = None) -> dict[str, Any]:
    """Dias de estudo e reserva de revisão do corpo; o que não vier fica como está."""
    dias = corpo.get('dias_semana', atual.dias_semana if atual else list(range(7)))
    semanas = corpo.get('semanas_revisao', atual.semanas_revisao if atual else 0)
    if not isinstance(dias, list) or not all(type(d) is int for d in dias):
        raise ConteudoInvalidoError('Dias de estudo em formato inválido.')
    if type(semanas) is not int:
        raise ConteudoInvalidoError('Reserva para revisão inválida.')
    return {'dias_semana': dias, 'semanas_revisao': semanas}


def rotulo_da_meta(meta: str, trilha: TrilhaEdital | None) -> str:
    """Texto do assunto sem artigo `t:item.assunto`; vazio quando ele não existe na trilha."""
    achado = re.fullmatch(r't:(\d{1,3})\.(\d{1,3})', meta)
    if trilha is None or achado is None:
        return ''
    try:
        assunto = trilha.itens[int(achado[1])]['assuntos'][int(achado[2])]
    except IndexError:
        return ''
    return '' if assunto['dispositivos'] else str(assunto['texto'])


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
                **_ler_cronograma(corpo),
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
            trilha = dataclasses.replace(
                atual,
                titulo=str(corpo.get('titulo') or ''),
                data_prova=str(corpo.get('data_prova') or ''),
                **_ler_cronograma(corpo, atual),
            )
        except ValueError as exc:
            return _erro(str(exc), 400)
        return _salvar(repo, usuario, direitos, trilha)

    @app.put('/api/conta/trilhas-edital/<trilha_id>/cronograma')
    def api_conta_ajustar_cronograma(trilha_id: str) -> tuple[Response, int]:
        aberto = _abrir()
        if len(aberto) == 2:
            return aberto
        usuario, direitos, repo, corpo = aberto
        atual = repo.obter_trilha_edital(usuario.uid, trilha_id)
        if atual is None:
            return _erro('Trilha não encontrada.', 404)
        try:
            trilha = dataclasses.replace(
                atual,
                data_prova=str(corpo.get('data_prova') or ''),
                **_ler_cronograma(corpo, atual),
            )
        except ValueError as exc:
            return _erro(str(exc), 400)
        return _salvar(repo, usuario, direitos, trilha)

    @app.put('/api/conta/trilhas-edital/<trilha_id>/teoria/<posicao>')
    def api_conta_marcar_teoria(trilha_id: str, posicao: str) -> tuple[Response, int]:
        """Marca ou desmarca o assunto sem artigo, estudado na doutrina ou na lei."""
        aberto = _abrir()
        if len(aberto) == 2:
            return aberto
        usuario, direitos, repo, corpo = aberto
        trilha = repo.obter_trilha_edital(usuario.uid, trilha_id)
        if trilha is None or not rotulo_da_meta(f't:{posicao}', trilha):
            return _erro('Assunto não encontrado na trilha.', 404)
        feito = corpo.get('estudado') is True
        if feito:
            trilha.teoria_concluida.setdefault(posicao, agora_utc_iso())
        else:
            trilha.teoria_concluida.pop(posicao, None)
        repo.salvar_trilha_edital(usuario.uid, trilha, limite=direitos.limite_trilhas_edital)
        return jsonify({'ok': True, 'estudado': feito}), 200

    @app.delete('/api/conta/trilhas-edital/<trilha_id>')
    def api_conta_remover_trilha_edital(trilha_id: str) -> tuple[Response, int]:
        aberto = _abrir(corpo=False)
        if len(aberto) == 2:
            return aberto
        usuario, _, repo, _ = aberto
        repo.remover_trilha_edital(usuario.uid, trilha_id)
        return jsonify({'ok': True}), 200
