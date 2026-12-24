"""Situação da repercussão geral e efeito vinculante exibidos na linha do tempo pública.

A categoria do STF agrupa registros por assunto editorial. Ela não prova que o mérito do tema
foi julgado. O selo de vinculante segue a fase indicada na citação oficial (ADR-0007).
A categoria e a citação da captura não são alteradas.
"""

from __future__ import annotations

import argparse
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

# Fases conferidas na auditoria da S13 (docs/s13/REAVALIACAO.md), posteriores ao extrato.
_MERITO_CONFERIDO = frozenset({'re-855178-ed', 're-1347526-rg'})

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
