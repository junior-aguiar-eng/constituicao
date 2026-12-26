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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='python -m constituicao.editorial.conferir')
    parser.add_argument('--db', default=None)
    parser.add_argument('--documento', default=None, help='Grava o documento de revisão.')
    args = parser.parse_args(argv)
    caminho = Path(args.db) if args.db else caminho_banco_padrao()
    if not caminho.is_file():
        print(f'Banco SQLite não encontrado: {caminho}', file=sys.stderr)
        return 1
    with conectar(caminho, somente_leitura=True) as db:
        problemas = listar_problemas(db) + listar_problemas_redacoes(db)
        for problema in problemas:
            print(problema, file=sys.stderr)
        if problemas:
            return 1
        if args.documento:
            Path(args.documento).write_text(gerar_documento(db), encoding='utf-8')
    print('Essenciais, situações e redações anteriores conferem com a base.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
