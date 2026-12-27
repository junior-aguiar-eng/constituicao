"""Confere as listas editoriais contra um banco completo e gera o documento de revisão.

Uso: python -m constituicao.editorial.conferir --db data/cf-stf.sqlite3 [--documento SAIDA.md]
"""

from __future__ import annotations

import argparse
import re
import sqlite3
import sys
from pathlib import Path

from ..db import caminho_banco_padrao, conectar
from . import ROTULOS_SITUACAO, carregar_essenciais, carregar_situacoes
from .constituicoes import CAMINHO as CAMINHO_CONSTITUICOES
from .constituicoes import carregar_constituicoes
from .historicos import carregar_historicos
from .redacoes import carregar_redacoes, texto_sem_rotulo


def _sem_quebras(texto: str) -> str:
    return re.sub(r'\s+', ' ', texto)


def _vinculos(db: sqlite3.Connection) -> dict[str, dict[str, sqlite3.Row]]:
    por_julgado: dict[str, dict[str, sqlite3.Row]] = {}
    for r in db.execute(
        """
        SELECT v.julgado_id, d.slug, d.rotulo_completo, d.ordem, v.sintese, v.citacao, j.titulo
        FROM vinculos v
        JOIN dispositivos d ON d.id = v.dispositivo_id
        JOIN julgados j ON j.id_canonico = v.julgado_id
        ORDER BY d.ordem, v.ordem
        """
    ):
        por_julgado.setdefault(r['julgado_id'], {}).setdefault(r['slug'], r)
    return por_julgado


def listar_problemas(db: sqlite3.Connection) -> list[str]:
    """Julgado fora do dispositivo, ou trecho que não existe no texto oficial da base."""
    vinculos = _vinculos(db)
    problemas = [
        f'{slug}: {item["julgado"]} não está neste dispositivo'
        for slug, itens in carregar_essenciais()['dispositivos'].items()
        for item in itens
        if slug not in vinculos.get(item['julgado'], {})
    ]
    for item in carregar_situacoes()['situacoes']:
        julgado, evidencia = item['julgado'], item['evidencia']
        slugs = vinculos.get(julgado, {})
        if not slugs or set(item.get('dispositivos', [])) - set(slugs):
            problemas.append(f'{julgado}: julgado ou dispositivo ausente da base')
        sinteses = [
            _sem_quebras(r['sintese']) for r in vinculos.get(evidencia['julgado'], {}).values()
        ]
        if not any(evidencia['trecho'] in s for s in sinteses):
            problemas.append(f'{julgado}: trecho não encontrado em {evidencia["julgado"]}')
    return problemas


def listar_problemas_redacoes(db: sqlite3.Connection) -> list[str]:
    """Dispositivo que saiu da base, ou que voltou a ter o texto guardado como anterior."""
    textos = dict(db.execute('SELECT slug, texto FROM dispositivos'))
    problemas = []
    for slug, registros in carregar_redacoes()['dispositivos'].items():
        if slug not in textos:
            problemas.append(f'{slug}: dispositivo com redação anterior ausente da base')
        elif texto_sem_rotulo(textos[slug]) == registros[-1]['texto']:
            problemas.append(f'{slug}: redação anterior igual ao texto atual')
    return problemas


def listar_problemas_historicos(db: sqlite3.Connection) -> list[str]:
    """Caso ligado a julgado que não está no dispositivo, ou com outra data de julgamento."""
    vinculos = _vinculos(db)
    datas = dict(db.execute('SELECT id_canonico, data_julgamento FROM julgados'))
    problemas = []
    for caso in carregar_historicos()['casos']:
        julgado = caso.get('julgado')
        if julgado is None:
            continue
        if caso['dispositivo'] not in vinculos.get(julgado, {}):
            problemas.append(f'{caso["id"]}: {julgado} não está em {caso["dispositivo"]}')
        elif datas[julgado] != caso.get('data_na_base', caso['data']):
            problemas.append(f'{caso["id"]}: data {caso["data"]}, na base {datas[julgado]}')
    return problemas


def gerar_documento(db: sqlite3.Connection) -> str:
    vinculos = _vinculos(db)
    essenciais = carregar_essenciais()
    dispositivos = essenciais['dispositivos']
    situacoes = carregar_situacoes()['situacoes']
    site = 'https://constituicaoeosupremo.com.br/cf'

    def link(julgado: str, slug: str | None = None) -> str:
        slug = slug or next(iter(vinculos[julgado]))
        return f'[{vinculos[julgado][slug]["titulo"]}]({site}/{slug}?julgado={julgado})'

    aprovado = essenciais['aprovado_em']
    linhas = [
        '# Conferência dos essenciais e da situação dos precedentes',
        '',
        'Gerado por `python -m constituicao.editorial.conferir`. Para mudar a lista, edite os JSON',
        'de `src/constituicao/editorial/` e gere de novo.',
        '',
        f'**Proposta em:** {essenciais["proposto_em"]}. **Responsável:** '
        f'{essenciais["responsavel"]}. **Aprovação:** {aprovado or "pendente"}.',
        '',
        f'São {sum(map(len, dispositivos.values()))} essenciais em {len(dispositivos)} '
        f'dispositivos e {len(situacoes)} registros de situação. '
        'Os links abrem o texto oficial no site.',
        '',
        '## 1. Situações que pedem mais atenção',
        '',
        'Nestes casos o acórdão citado não diz que o anterior foi superado. A conclusão vem do',
        'contraste entre os dois textos, e o site avisa isso ao aluno.',
        '',
    ]

    def tabela_situacoes(itens: list[dict]) -> list[str]:
        corpo = ['| Julgado | Situação | O que o site dirá | Trecho oficial |', '|---|---|---|---|']
        for item in itens:
            evidencia = item['evidencia']
            slug = item.get('dispositivos', [None])[0]
            corpo.append(
                f'| {link(item["julgado"], slug)} | {ROTULOS_SITUACAO[item["tipo"]]} | '
                f'{item["nota"]} | “{evidencia["trecho"]}” ({link(evidencia["julgado"])}) |'
            )
        return corpo

    linhas += tabela_situacoes([i for i in situacoes if i.get('inferida')])
    linhas += ['', '## 2. Situações com trecho expresso', '']
    for tipo, rotulo in ROTULOS_SITUACAO.items():
        itens = [i for i in situacoes if i['tipo'] == tipo and not i.get('inferida')]
        if itens:
            linhas += [f'### {rotulo} ({len(itens)})', '', *tabela_situacoes(itens), '']
    linhas += ['## 3. Essenciais por dispositivo', '']
    for slug, itens in dispositivos.items():
        rotulo = vinculos[itens[0]['julgado']][slug]['rotulo_completo']
        linhas += [f'### {rotulo} ({len(itens)})', '']
        linhas += [f'- {link(i["julgado"], slug)}: {i["motivo"]}' for i in itens]
        linhas.append('')
    return '\n'.join(linhas)


def gerar_documento_historicos() -> str:
    """Textos dos julgados históricos em ordem de leitura, para a revisão antes do merge."""
    lista = carregar_historicos()
    linhas = [
        '# Conferência dos julgados históricos',
        '',
        'Gerado por `python -m constituicao.editorial.conferir --historicos`. Para mudar um texto,',
        'edite `src/constituicao/editorial/historicos.json` e gere de novo.',
        '',
        f'**Proposta em:** {lista["proposto_em"]}. **Responsável:** {lista["responsavel"]}. '
        f'**Aprovação:** {lista["aprovado_em"] or "pendente"}.',
        '',
        '## Salas',
        '',
    ]
    for n, sala in enumerate(lista['salas'], 1):
        destaque = next(c for c in lista['casos'] if c['id'] == sala['destaque'])
        linhas.append(
            f'- **{n}. {sala["titulo"]} ({sala["de"]} a {sala["ate"]}):** {sala["texto"]} '
            f'Destaque: {destaque["caso"]}. Ilustração: {sala["descricao"]}.'
        )
    linhas += ['', '## Fios', '']
    for chave, fio in lista['fios'].items():
        casos = ', '.join(c['caso'] for c in lista['casos'] if chave in c['fios'])
        linhas.append(f'- **{fio["rotulo"]}:** {fio["resumo"]} Casos: {casos}.')
    linhas += ['', f'## Casos ({len(lista["casos"])})', '']
    for n, c in enumerate(lista['casos'], 1):
        data = '/'.join(reversed(c['data'].split('-')))
        linhas += [
            f'### {n}. {c["caso"]}: {c["tema"]}',
            '',
            f'{data} · {c["relatoria"]} · {lista["materias"][c["materia"]]}',
            '',
            f'- **Decisão:** {c["decisao"]}',
            f'- **Por que é histórico:** {c["motivo"]}',
        ]
        if 'depois' in c:
            fonte = c['depois']['fonte']
            fonte = f'https://constituicaoeosupremo.com.br{fonte}' if fonte[0] == '/' else fonte
            linhas.append(f'- **O que mudou depois:** {c["depois"]["nota"]} ([fonte]({fonte}))')
        if 'julgado' in c:
            url = (
                f'https://constituicaoeosupremo.com.br/cf/{c["dispositivo"]}?julgado={c["julgado"]}'
            )
            linhas.append(f'- [Texto oficial no site]({url})')
        else:
            linhas.append(f'- Fora da base do site: [processo no STF]({c["fonte"]})')
        linhas.append('')
    return '\n'.join(linhas)


def gerar_documento_constituicoes() -> str:
    """Textos da seção de constituições em ordem de leitura, para revisão."""
    lista = carregar_constituicoes()
    linhas = [
        '# Conferência das constituições do Brasil',
        '',
        'Gerado por `python -m constituicao.editorial.conferir --constituicoes`. Para mudar um',
        'texto, edite `src/constituicao/editorial/constituicoes.json` e gere de novo.',
        '',
        f'**Proposta em:** {lista["proposto_em"]}. **Responsável:** {lista["responsavel"]}. '
        f'**Aprovação:** {lista["aprovado_em"] or "pendente"}. '
        f'**Página:** `{CAMINHO_CONSTITUICOES}`.',
        '',
        '## Cartas',
        '',
    ]

    def fontes(item: dict) -> str:
        links = [f'[Planalto]({item["planalto"]})']
        if 'camara' in item:
            links.append(f'[Câmara]({item["camara"]})')
        return ' · '.join(links)

    for carta in lista['cartas']:
        linhas += [f'### {carta["ano"]}: {carta["titulo"]}', '', f'{carta["origem"]}.', '']
        linhas += [carta['texto'], '']
        linhas += [f'- **{m["titulo"]}:** {m["texto"]}' for m in carta['marcas']]
        linhas += [f'- **Atenção na prova:** {carta["prova"]}', f'- Fontes: {fontes(carta)}', '']
    emenda = lista['emenda_1969']
    linhas += ['### 1969: emenda ou nova Constituição?', '', emenda['texto'], '']
    linhas += [
        f'- **{x["conta"]}. {x["titulo"]}:** {x["texto"]} ([{x["fonte_rotulo"]}]({x["fonte"]}))'
        for x in emenda['leituras']
    ]
    linhas += [f'- {emenda["prova"]}', f'- Fontes: {fontes(emenda)}', '', '## Comparação', '']
    for tema in lista['temas']:
        linhas += [f'### {tema["titulo"]}', '', '| Carta | Texto | Artigos |', '|---|---|---|']
        linhas += [f'| {c["ano"]} | {c["texto"]} | {c["artigos"]} |' for c in tema['cartas']]
        linhas.append('')
    linhas += ['## Treino', '']
    linhas += [f'- “{t["trecho"]}” **{t["resposta"]}.** {t["comentario"]}' for t in lista['treino']]
    linhas += ['', '## Filme de 1988', '']
    for n, cena in enumerate(lista['filme'], 1):
        if 'fala' in cena:
            fala = lista['falas'][cena['fala']]
            texto = f'“{" ".join(x["texto"] for x in fala["legendas"])}” {fala["credito"]}.'
        else:
            texto = ' '.join(cena[c] for c in ('numero', 'titulo', 'texto') if c in cena)
        linhas.append(f'{n}. {texto}')
    return '\n'.join([*linhas, ''])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='python -m constituicao.editorial.conferir')
    parser.add_argument('--db', default=None)
    parser.add_argument('--documento', default=None, help='Grava o documento de revisão.')
    parser.add_argument('--historicos', default=None, help='Grava só a revisão dos históricos.')
    parser.add_argument('--constituicoes', default=None, help='Grava só a revisão das cartas.')
    args = parser.parse_args(argv)
    if args.constituicoes:
        Path(args.constituicoes).write_text(gerar_documento_constituicoes(), encoding='utf-8')
        return 0
    if args.historicos:
        Path(args.historicos).write_text(gerar_documento_historicos(), encoding='utf-8')
        return 0
    caminho = Path(args.db) if args.db else caminho_banco_padrao()
    if not caminho.is_file():
        print(f'Banco SQLite não encontrado: {caminho}', file=sys.stderr)
        return 1
    with conectar(caminho, somente_leitura=True) as db:
        problemas = listar_problemas(db) + listar_problemas_redacoes(db)
        problemas += listar_problemas_historicos(db)
        for problema in problemas:
            print(problema, file=sys.stderr)
        if problemas:
            return 1
        if args.documento:
            Path(args.documento).write_text(gerar_documento(db), encoding='utf-8')
    print('Essenciais, situações, redações anteriores e históricos conferem com a base.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
