"""Súmulas vinculantes que o arquivo anotado do STF não associa a nenhum dispositivo.

Enunciados literais da exportação oficial da pesquisa de súmulas do STF, de 25/12/2026. O
dispositivo de cada uma é escolha editorial, revisada no pull request (ADR-0009).
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path
from typing import NamedTuple

from .db import caminho_banco_padrao, conectar


class SumulaVinculante(NamedTuple):
    numero: int
    registro_stf: int
    dispositivos: tuple[str, ...]
    enunciado: str


SUMULAS_COMPLEMENTARES: tuple[SumulaVinculante, ...] = (
    # Observação do STF no registro da súmula: art. 100, § 5º, na redação da EC 62/2009.
    SumulaVinculante(
        17,
        765,
        ('art-100-par-5',),
        'Durante o período previsto no parágrafo 1º do artigo 100 da Constituição, não '
        'incidem juros de mora sobre os precatórios que nele sejam pagos.',
    ),
    # Paridade dos inativos, como na SV 34.
    SumulaVinculante(
        20,
        768,
        ('art-40-par-8',),
        'A Gratificação de Desempenho de Atividade Técnico-Administrativa - GDATA, '
        'instituída pela Lei nº 10.404/2002, deve ser deferida aos inativos nos valores '
        'correspondentes a 37,5 (trinta e sete vírgula cinco) pontos no período de '
        'fevereiro a maio de 2002 e, nos termos do artigo 5º, parágrafo único, da Lei nº '
        '10.404/2002, no período de junho de 2002 até a conclusão dos efeitos do último '
        'ciclo de avaliação a que se refere o artigo 1º da Medida Provisória nº 198/2004,'
        ' a partir da qual passa a ser de 60 (sessenta) pontos.',
    ),
    # Competência penal da Justiça Federal.
    SumulaVinculante(
        36,
        788,
        ('art-109-inc-iv',),
        'Compete à Justiça Federal comum processar e julgar civil denunciado pelos crimes'
        ' de falsificação e de uso de documento falso quando se tratar de falsificação da'
        ' Caderneta de Inscrição e Registro (CIR) ou de Carteira de Habilitação de Amador'
        ' (CHA), ainda que expedidas pela Marinha do Brasil.',
    ),
    # Natureza alimentar e fracionamento, onde o RE 564.132 cita a súmula.
    SumulaVinculante(
        47,
        806,
        ('art-100-par-1', 'art-100-par-8'),
        'Os honorários advocatícios incluídos na condenação ou destacados do montante '
        'principal devido ao credor consubstanciam verba de natureza alimentar cuja '
        'satisfação ocorrerá com a expedição de precatório ou requisição de pequeno '
        'valor, observada ordem especial restrita aos créditos dessa natureza.',
    ),
    # ICMS na importação, como na Súmula 661.
    SumulaVinculante(
        48,
        807,
        ('art-155-al-a-1502',),
        'Na entrada de mercadoria importada do exterior, é legítima a cobrança do ICMS '
        'por ocasião do desembaraço aduaneiro.',
    ),
    # Reedição de medida provisória antes da EC 32/2001.
    SumulaVinculante(
        54,
        813,
        ('art-62',),
        'A medida provisória não apreciada pelo congresso nacional podia, até a Emenda '
        'Constitucional 32/2001, ser reeditada dentro do seu prazo de eficácia de trinta '
        'dias, mantidos os efeitos de lei desde a primeira edição.',
    ),
    # Extensão de vantagens aos inativos.
    SumulaVinculante(
        55,
        814,
        ('art-40-par-8',),
        'O direito ao auxílio-alimentação não se estende aos servidores inativos.',
    ),
    # Dispositivo citado no próprio enunciado.
    SumulaVinculante(
        57,
        816,
        ('art-150-al-d',),
        'A imunidade tributária constante do art. 150, VI, d, da CF/88 aplica-se à '
        'importação e comercialização, no mercado interno, do livro eletrônico (e-book) e'
        ' dos suportes exclusivamente utilizados para fixá-los, como leitores de livros '
        'eletrônicos (e-readers), ainda que possuam funcionalidades acessórias.',
    ),
    # Não cumulatividade do IPI, onde o RE 398.365 cita a súmula.
    SumulaVinculante(
        58,
        817,
        ('art-153-inc-ii-1461',),
        'Inexiste direito a crédito presumido de IPI relativamente à entrada de insumos '
        'isentos, sujeitos à alíquota zero ou não tributáveis, o que não contraria o '
        'princípio da não cumulatividade.',
    ),
    # Individualização da pena.
    SumulaVinculante(
        59,
        819,
        ('art-5-inc-xlvi',),
        'É impositiva a fixação do regime aberto e a substituição da pena privativa de '
        'liberdade por restritiva de direitos quando reconhecida a figura do tráfico '
        'privilegiado (art. 33, § 4º, da Lei 11.343/06) e ausentes vetores negativos na '
        'primeira fase da dosimetria (art. 59 do CP), observados os requisitos do art. '
        '33, § 2º, alínea c, e do art. 44, ambos do Código Penal.',
    ),
    # Crimes hediondos e individualização da pena, como na SV 26.
    SumulaVinculante(
        63,
        823,
        ('art-5-inc-xliii', 'art-5-inc-xlvi'),
        'O tráfico privilegiado (art. 33, § 4º, da Lei 11.343/2006) não configura crime '
        'hediondo, afastando-se a aplicação dos parâmetros mais rigorosos de progressão '
        'de regime e de livramento condicional.',
    ),
)

# Sem efeito vinculante: ficam fora do índice, e a busca pelo número explica o motivo.
SUMULAS_SEM_EFEITO: dict[int, tuple[str, str]] = {
    9: (
        'foi cancelada pelo STF no julgamento conjunto da PSV 60 e da PSV 64 (DJe de 04/11/2025)',
        'https://jurisprudencia.stf.jus.br/pages/search/seq-sumula745/false',
    ),
    30: (
        'não chegou a ser publicada: o STF suspendeu a publicação em 04/02/2010, na PSV 41',
        'https://jurisprudencia.stf.jus.br/pages/search/seq-sumula818/false',
    ),
}


def completar_sumulas(db: sqlite3.Connection) -> int:
    """Inclui as súmulas que faltam. Retorna os vínculos criados.

    Se a fonte passar a trazer a súmula, prevalecem os dispositivos indicados por ela.
    """
    criados = 0
    for sumula in SUMULAS_COMPLEMENTARES:
        julgado_id = f'sv-{sumula.numero}'
        titulo = f'Súmula Vinculante {sumula.numero}'
        if db.execute('SELECT 1 FROM vinculos WHERE julgado_id = ?', (julgado_id,)).fetchone():
            continue
        for slug in sumula.dispositivos:
            dispositivo = db.execute(
                'SELECT id FROM dispositivos WHERE slug = ?', (slug,)
            ).fetchone()
            if dispositivo is None:
                continue
            db.execute(
                """
                INSERT OR IGNORE INTO julgados (id_canonico, titulo, classe, numero, tipo_ato)
                VALUES (?, ?, 'SV', ?, 'sumula_vinculante')
                """,
                (julgado_id, titulo, str(sumula.numero)),
            )
            ordem = db.execute(
                'SELECT COALESCE(MAX(ordem), -1) + 1 FROM vinculos WHERE dispositivo_id = ?',
                (dispositivo['id'],),
            ).fetchone()[0]
            db.execute(
                """
                INSERT INTO vinculos (
                    dispositivo_id, julgado_id, ordem, categoria_stf, cat_curto,
                    vinculante, sintese, citacao
                )
                VALUES (?, ?, ?, 'Súmula vinculante', 'Súmula vinculante', 1, ?, ?)
                """,
                (dispositivo['id'], julgado_id, ordem, sumula.enunciado, f'{titulo}.'),
            )
            db.execute(
                """
                INSERT OR IGNORE INTO fontes_julgado (
                    julgado_id, texto, rotulo, tipo_destino, url
                )
                VALUES (?, ?, 'Registro da súmula', 'registro_de_sumula', ?)
                """,
                (
                    julgado_id,
                    titulo,
                    'https://jurisprudencia.stf.jus.br/pages/search/'
                    f'seq-sumula{sumula.registro_stf}/false',
                ),
            )
            criados += 1
    return criados


def main(argv: list[str] | None = None) -> int:
    from .ingestao import recalcular_contadores_e_fts

    parser = argparse.ArgumentParser(
        prog='python -m constituicao.sumulas_vinculantes',
        description='Inclui em um banco já gravado as súmulas vinculantes ausentes da captura.',
    )
    parser.add_argument('--db', default=None)
    args = parser.parse_args(argv)
    caminho = Path(args.db) if args.db else caminho_banco_padrao()
    if not caminho.is_file():
        print(f'Banco SQLite não encontrado: {caminho}', file=sys.stderr)
        return 1
    with conectar(caminho, escrita=True) as db:
        criados = completar_sumulas(db)
        if criados:
            recalcular_contadores_e_fts(db)
    print(f'Vínculos de súmula vinculante incluídos: {criados}.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
