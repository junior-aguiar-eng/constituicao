"""Situação da repercussão geral e efeito vinculante exibidos na linha do tempo pública.

A categoria do STF agrupa registros por assunto editorial. Ela não prova que o mérito do tema
foi julgado. O selo de vinculante segue a fase indicada na citação oficial (ADR-0007).
A categoria e a citação da captura não são alteradas.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

from .db import caminho_banco_padrao, conectar

RG = 'Repercussão geral'
CONTROLE = 'Controle concentrado'
SUMULA_VINCULANTE = 'Súmula vinculante'

MERITO_JULGADO = 'merito_julgado'
MERITO_PENDENTE = 'merito_pendente'
RG_NEGADA = 'rg_negada'
NAO_INFORMADA = 'nao_informada'

ROTULOS_SITUACAO: dict[str, str] = {
    MERITO_JULGADO: 'mérito julgado',
    MERITO_PENDENTE: 'mérito pendente',
    RG_NEGADA: 'repercussão geral negada',
    NAO_INFORMADA: 'mérito não confirmado',
}

# Mérito conferido em documento oficial quando a citação não informa a fase.
_MERITO_CONFERIDO: dict[str, str] = {
    're-855178-ed': 'Tema 793, docs/s13/REAVALIACAO.md',
    're-1347526-rg': 'Tema 1.196, docs/s13/REAVALIACAO.md',
    're-766304': 'Tema 683, tese fixada pelo Plenário em 02/05/2024, inteiro teor',
    're-610523-e-re-656558': 'Tema 309, tese fixada no RE 656.558, inteiro teor de 28/10/2024',
    'are-773765-rg': 'Tema 713, reafirmação de jurisprudência em 03/04/2014, espelho do STF',
    're-610221-rg': 'Tema 272, mérito conferido pelo responsável do projeto em 25/12/2026',
    'are-639496-rg': 'Tema 430, reafirmação de jurisprudência em 16/06/2011, inteiro teor',
}

# Data impossível na captura: (julgamento errado, correto, publicação errada, correta, origem).
# A citação original não é alterada. A origem aparece no aviso de divergência do card.
_DATA_CONFERIDA: dict[str, tuple[str | None, str | None, str | None, str | None, str]] = {
    're-610523-e-re-656558': ('2025-10-28', '2024-10-28', None, None, 'inteiro_teor'),
    'adi-7261': ('2024-12-19', '2023-12-19', None, None, 'outra_citacao'),
    're-592891': (None, None, 'DJE 20-4-2019', 'DJE 20-9-2019', 'outra_citacao'),
    'adi-347': ('2006-10-20', '2006-09-20', 'DJ 20-9-2006', 'DJ 20-10-2006', 'indice_stf'),
    'ms-24014': ('2005-04-22', '2002-04-22', None, None, 'indice_stf'),
    'adi-1643': ('2003-12-05', '2002-12-05', None, None, 'indice_stf'),
    # Conferidas pelo responsável do projeto na página do STF em 25/12/2026.
    'are-972009-agr-ed': (None, None, 'DJE 3-2-2020', 'DJE 3-12-2020', 'conferencia'),
    'mi-472': ('2005-09-06', '1995-09-06', None, None, 'conferencia'),
    're-777227-agr': (None, None, 'DJE 9-8-2017', 'DJE 8-9-2017', 'conferencia'),
    'adi-2885': (None, None, 'DJ 23-2-2006', 'DJ 23-2-2007', 'conferencia'),
    'hc-88673': (None, None, 'DJE 14-3-2007', 'DJE 14-3-2008', 'conferencia'),
    're-950570-agr': (None, None, 'DJE 29-7-2017', 'DJE 27-9-2017', 'conferencia'),
    're-676925': ('2012-06-22', '2012-05-22', None, None, 'conferencia'),
    'adpf-635-mc': ('2022-08-18', '2020-08-18', 'DJE 5-7-2022', 'DJE 2-6-2022', 'conferencia'),
    're-630705-agr': (None, None, 'DJE 13-2-2012', 'DJE 13-2-2013', 'conferencia'),
    're-586980-agr': (None, None, 'DJE 8-2-2012', 'DJE 8-2-2013', 'conferencia'),
    're-1346658-rg': (None, None, 'DJE 17-2-2021', 'DJE 17-12-2021', 'conferencia'),
    're-220742': ('2008-03-03', '1998-03-03', None, None, 'conferencia'),
}

# Ações sem processo objetivo. RE e ARE ficam de fora: podem vir de ação direta estadual.
_CLASSES_SEM_CONTROLE_ABSTRATO = frozenset({'MS', 'RMS', 'HC', 'RHC', 'MI', 'AP', 'ACO'})

_RE_NEGADA = re.compile(r'\b(?:repercussão geral|RG)\s+negada\b', re.I)
_RE_MERITO = re.compile(r'\bm[ée]rito\s+(?:em\s+)?(julgado|pendente)\b', re.I)
_RE_TEMA = re.compile(r'\bTema\s+\d', re.I)
_RE_ATO_NAO_FINAL = re.compile(r'\b(?:RG|AgR|QO|MC)\b')


def _fase_expressa(texto: str | None) -> str | None:
    if not texto:
        return None
    if _RE_NEGADA.search(texto):
        return RG_NEGADA
    m = _RE_MERITO.search(texto)
    if m:
        return MERITO_JULGADO if m[1].lower() == 'julgado' else MERITO_PENDENTE
    return None


def situacao_repercussao_geral(
    *,
    categoria: str,
    titulo: str,
    tema: str | None,
    citacao: str | None,
    orgao: str | None,
    julgado_id: str | None = None,
) -> str | None:
    """Classifica a fase do tema. Retorna `None` fora da categoria de repercussão geral.

    Sem fase expressa, o acórdão do próprio recurso paradigma, com tema e julgado pelo Plenário,
    é julgamento de mérito. O sufixo `RG` identifica o ato que apenas reconhece a repercussão.
    """
    if categoria != RG:
        return None
    if julgado_id in _MERITO_CONFERIDO:
        return MERITO_JULGADO
    fase = _fase_expressa(citacao) or _fase_expressa(tema)
    if fase:
        return fase
    tem_tema = bool(_RE_TEMA.search(citacao or '') or _RE_TEMA.search(tema or ''))
    if tem_tema and orgao == 'Plenário' and not _RE_ATO_NAO_FINAL.search(titulo):
        return MERITO_JULGADO
    return NAO_INFORMADA


def eh_vinculante(
    *,
    categoria: str,
    classe: str | None,
    titulo: str,
    tema: str | None,
    citacao: str | None,
    orgao: str | None,
    julgado_id: str | None = None,
) -> bool:
    """Decide o selo de vinculante de um vínculo público."""
    if categoria == SUMULA_VINCULANTE:
        return True
    if categoria == CONTROLE:
        return (classe or '').upper() not in _CLASSES_SEM_CONTROLE_ABSTRATO
    return (
        situacao_repercussao_geral(
            categoria=categoria,
            titulo=titulo,
            tema=tema,
            citacao=citacao,
            orgao=orgao,
            julgado_id=julgado_id,
        )
        == MERITO_JULGADO
    )


def _corrigir_datas_conferidas(db: sqlite3.Connection) -> None:
    for julgado_id, (julg, julg_certo, publ, publ_certa, origem) in _DATA_CONFERIDA.items():
        divergencia: dict[str, dict[str, str]] = {}
        if (
            julg
            and julg_certo
            and db.execute(
                'UPDATE julgados SET data_julgamento = ?, ano = ? '
                'WHERE id_canonico = ? AND data_julgamento = ?',
                (julg_certo, int(julg_certo[:4]), julgado_id, julg),
            ).rowcount
        ):
            divergencia['julgamento'] = {'captura': julg, origem: julg_certo}
        if (
            publ
            and publ_certa
            and db.execute(
                'UPDATE julgados SET data_publicacao = ? '
                'WHERE id_canonico = ? AND data_publicacao = ?',
                (publ_certa, julgado_id, publ),
            ).rowcount
        ):
            divergencia['publicacao'] = {'captura': publ, origem: publ_certa}
        if divergencia:
            db.execute(
                'UPDATE vinculos SET divergencia_data = ? WHERE julgado_id = ?',
                (json.dumps(divergencia, ensure_ascii=False, sort_keys=True), julgado_id),
            )
            db.execute(
                """
                UPDATE dispositivos
                SET (ano_min, ano_max) = (
                    SELECT MIN(j.ano), MAX(j.ano)
                    FROM vinculos v
                    JOIN julgados j ON j.id_canonico = v.julgado_id
                    WHERE v.dispositivo_id = dispositivos.id AND j.ano IS NOT NULL
                )
                WHERE id IN (SELECT dispositivo_id FROM vinculos WHERE julgado_id = ?)
                """,
                (julgado_id,),
            )


def requalificar_vinculos(db: sqlite3.Connection) -> int:
    """Reaplica a regra aos vínculos gravados e atualiza os contadores. Retorna as mudanças."""
    mudancas: list[tuple[int, int]] = []
    for r in db.execute(
        """
        SELECT v.id, v.cat_curto, v.vinculante, v.citacao, v.julgado_id,
               j.classe, j.titulo, j.tema_rg, j.orgao
        FROM vinculos v
        JOIN julgados j ON j.id_canonico = v.julgado_id
        """
    ):
        novo = int(
            eh_vinculante(
                categoria=r['cat_curto'],
                classe=r['classe'],
                titulo=r['titulo'],
                tema=r['tema_rg'],
                citacao=r['citacao'],
                orgao=r['orgao'],
                julgado_id=r['julgado_id'],
            )
        )
        if novo != r['vinculante']:
            mudancas.append((novo, r['id']))
    _corrigir_datas_conferidas(db)
    if not mudancas:
        return 0
    db.executemany('UPDATE vinculos SET vinculante = ? WHERE id = ?', mudancas)
    db.execute(
        """
        UPDATE dispositivos SET total_vinculantes = COALESCE((
            SELECT SUM(v.vinculante) FROM vinculos v WHERE v.dispositivo_id = dispositivos.id
        ), 0)
        """
    )
    db.execute(
        """
        UPDATE secoes SET total_vinculantes = COALESCE((
            SELECT SUM(d.total_vinculantes) FROM dispositivos d WHERE d.secao_id = secoes.id
        ), 0)
        """
    )
    return len(mudancas)


def listar_para_conferencia(db: sqlite3.Connection) -> list[dict[str, str]]:
    """Registros que dependem de conferência humana: fase ausente ou classe atípica."""
    itens: list[dict[str, str]] = []
    for r in db.execute(
        """
        SELECT d.slug, v.cat_curto, v.citacao, v.julgado_id, j.classe, j.titulo, j.tema_rg, j.orgao
        FROM vinculos v
        JOIN julgados j ON j.id_canonico = v.julgado_id
        JOIN dispositivos d ON d.id = v.dispositivo_id
        WHERE v.cat_curto IN (?, ?)
        ORDER BY d.ordem, v.ordem
        """,
        (RG, CONTROLE),
    ):
        situacao = situacao_repercussao_geral(
            categoria=r['cat_curto'],
            titulo=r['titulo'],
            tema=r['tema_rg'],
            citacao=r['citacao'],
            orgao=r['orgao'],
            julgado_id=r['julgado_id'],
        )
        if situacao == NAO_INFORMADA:
            motivo = 'fase da repercussão geral não informada'
        elif r['cat_curto'] == CONTROLE and (r['classe'] or '').upper() not in {
            'ADI',
            'ADC',
            'ADO',
            'ADPF',
        }:
            motivo = 'classe atípica em controle concentrado'
        else:
            continue
        itens.append(
            {
                'dispositivo': r['slug'],
                'titulo': r['titulo'],
                'motivo': motivo,
                'citacao': r['citacao'],
            }
        )
    return itens


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog='python -m constituicao.forca_precedente',
        description='Reaplica a regra de efeito vinculante a um banco SQLite já gravado.',
    )
    parser.add_argument('--db', default=None)
    parser.add_argument(
        '--listar',
        action='store_true',
        help='Apenas lista os registros que pedem conferência humana, sem gravar.',
    )
    args = parser.parse_args(argv)
    caminho = Path(args.db) if args.db else caminho_banco_padrao()
    if not caminho.is_file():
        print(f'Banco SQLite não encontrado: {caminho}', file=sys.stderr)
        return 1
    if args.listar:
        with conectar(caminho, somente_leitura=True) as db:
            itens = listar_para_conferencia(db)
        for item in itens:
            print(' | '.join(item.values()))
        print(dict(Counter(item['motivo'] for item in itens)))
        return 0
    with conectar(caminho, escrita=True) as db:
        total = requalificar_vinculos(db)
    print(f'Vínculos com selo corrigido: {total}.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
