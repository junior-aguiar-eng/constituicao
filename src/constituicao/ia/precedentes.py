"""Qualificação para a camada de estudo. A captura editorial permanece intacta."""

from __future__ import annotations

import re
import sqlite3
from typing import Any

VERSAO_VALIDACAO = 3
CONTROLE = 'Controle concentrado'
RG = 'Repercussão geral'
PENDENTE = 'Repercussão geral sem mérito confirmado'
SEM_RG = 'Ausência de repercussão geral'
CAUTELAR = 'Controle concentrado em cautelar'
INCIDENTE = 'Decisão incidental'
INSTRUCAO_FONTE = (
    'Separe a tese de mérito do ato que apenas a aplica. Preserve sujeito, exceções, '
    'requisitos cumulativos e marcos temporais. Identifique cautelares e pendências. '
    'Não conclua pela superação, modulação ou ausência delas se faltarem dados. '
    'Não afirme frequência de cobrança em provas sem evidência. Quando faltar informação, '
    'declare a limitação. Não invente referências ou números de votos.'
)

# Delimitações documentadas em docs/s13/REAVALIACAO.md. São complementos ao extrato,
# sem edição do registro de julgamento ou inclusão de decisões na linha do tempo.
_COMPLEMENTOS = {
    're-566471': (
        'Tema 6. Distinguir a regra de não fornecimento da exceção condicionada. '
        'Preservar as alternativas relativas à Conitec e todos os requisitos cumulativos, '
        'inclusive a incapacidade financeira para custear o medicamento.'
    ),
    're-738481': (
        'Tema 849. O fundamento é o interesse local do art. 30, I. Não confundir a tese '
        'sobre hidrômetros com a competência do inciso IV para organizar distritos.'
    ),
    'adi-5322': (
        'Houve modulação nos embargos da ADI 5.322. Quanto ao tempo de espera, '
        'conferir o marco da publicação da ata de mérito, em 30/08/2023.'
    ),
    're-570177': (
        'Tema 15 e SV 6. A tese trata especificamente das praças prestadoras de serviço '
        'militar inicial. Não estender a conclusão a todos os militares.'
    ),
    're-1347526-rg': (
        'Tema 1.196. O registro de 2022 corresponde ao reconhecimento de RG. '
        'O STF julgou o mérito em 15/09/2025. Distinguir a validade da fixação da '
        'data estimada de cessação do auxílio-doença da possibilidade de pedir prorrogação.'
    ),
    're-1037396': (
        'O extrato associa os Temas 987 e 533. Distinguir o que foi decidido em cada '
        'recurso. O Tema 987 teve embargos em 17/06/2026. Não apresentar o extrato de '
        '2025 como versão atual consolidada sem conferir esses embargos.'
    ),
    're-574706': (
        'Tema 69. Nos embargos, o STF considerou o ICMS destacado. Efeitos após 15/03/2017, '
        'ressalvadas as ações judiciais e administrativas protocoladas até essa data.'
    ),
    're-1039644-rg': (
        'Tema 965. O objeto do julgamento é o art. 40, § 5º. Não atribuir ao STF '
        'a aplicação automática da tese a outro regime previdenciário.'
    ),
}


def complemento(julgado_id: str | None, tema: str | None) -> str:
    if tema and re.search(r'\bTema 503\b', tema, re.I):
        return (
            'Tema 503. Distinguir preservação da coisa julgada e irrepetibilidade '
            'de valores alimentares recebidos de boa-fé por decisão judicial até o julgamento.'
        )
    return _COMPLEMENTOS.get(julgado_id or '', '')


_TEMA_CITADO = re.compile(
    r'\bTema\s+(\d+(?:\.\d{3})*)\b'
    r'(?:\s*,?\s*(com (?:mérito (?:em )?(?:julgado|pendente)|repercussão geral negada)))?',
    re.I,
)


def tema_do_ato(tema: str | None, citacao: str | None) -> str | None:
    """Preserva o tema do vínculo quando o mesmo ID reúne mais de um ato."""
    m = _TEMA_CITADO.search(citacao or '')
    if m and m[2]:
        return f'Tema {m[1]} ({m[2].lower()})'
    if m:
        padrao = _TEMA_CITADO.search(tema or '')
        if not padrao or m[1].replace('.', '') != padrao[1].replace('.', ''):
            return f'Tema {m[1]}'
    return tema.rstrip('.') if tema else None


def _chave_ato(citacao: str) -> tuple[str, int, int, int] | None:
    tema = _TEMA_CITADO.search(citacao)
    data = re.search(r'\bj\.\s*(\d{1,2})[-./](\d{1,2})[-./](\d{4})\b', citacao, re.I)
    if not tema or not data:
        return None
    return tema[1].replace('.', ''), int(data[1]), int(data[2]), int(data[3])


def _fase_documentada(db: sqlite3.Connection, jid: str, citacao: str) -> str | None:
    """Só completa a fase se coincidirem julgado, tema e data, sem conflito."""
    chave = _chave_ato(citacao)
    if not chave:
        return None
    outras = db.execute('SELECT citacao FROM vinculos WHERE julgado_id=?', (jid,))
    fases = {
        m[2].casefold()
        for (texto,) in outras
        if texto and _chave_ato(texto) == chave and (m := _TEMA_CITADO.search(texto)) and m[2]
    }
    return fases.pop() if len(fases) == 1 else None


def qualificar(
    classe: str | None,
    titulo: str,
    categoria: str,
    vinculante: bool,
    tema: str | None,
    sintese: str,
    julgado_id: str | None = None,
    citacao: str | None = None,
    db: sqlite3.Connection | None = None,
) -> tuple[str, bool, str | None]:
    """A classe identifica a via. A existência de um tema não prova julgamento de mérito."""
    classe = (classe or '').upper()
    tema = tema_do_ato(tema, citacao)
    if tema:
        # A citação pode continuar com o número de um segundo recurso.
        tema = re.sub(r'\s+e\s+(?:ARE|RE)\s+[\d.]+\)$', ')', tema, flags=re.I)
    if tema and '(' not in tema and db is not None and julgado_id and citacao:
        fase = _fase_documentada(db, julgado_id, citacao)
        if fase:
            tema = f'{tema} ({fase})'
    if (julgado_id, tema) == ('re-855178-ed', 'Tema 793'):
        return RG, True, f'{tema} (mérito julgado)'
    if julgado_id == 're-1347526-rg' and tema and '1.196' in tema:
        return RG, True, 'Tema 1.196 (mérito julgado em 15/09/2025, após o registro de RG)'
    if classe in {'ADI', 'ADC', 'ADO', 'ADPF'}:
        if re.search(
            r'\b(?:ação direta(?: de inconstitucionalidade)?|arguição|pedido|ADI|ADPF)'
            r' (?:não conhecid[oa]|prejudicad[oa])\b',
            sintese,
            re.I,
        ):
            return INCIDENTE, False, tema
        if re.search(r'\bMC\b', titulo):
            return CAUTELAR, True, tema
        if re.search(r'\bAgR\b', titulo):
            return INCIDENTE, False, tema
        return CONTROLE, True, tema
    if classe in {'RE', 'ARE', 'AI'}:
        if re.search(r'\bAgR\b', titulo):
            return 'Correlato', False, tema
        if tema and 'repercussão geral negada' in tema.casefold():
            return SEM_RG, False, tema
        if tema and re.search(r'\bmérito (?:em )?julgado\b', tema, re.I):
            return RG, True, tema
        if re.search(
            r'efeitos da ausência de repercussão geral|não (?:há|possui) repercussão geral',
            sintese,
            re.I,
        ):
            return SEM_RG, False, tema
        if not tema and not re.search(r'\bRG\b', titulo):
            return 'Correlato', False, None
        return PENDENTE, False, tema
    if categoria in (CONTROLE, RG) and classe:
        return 'Correlato', False, tema
    return categoria, vinculante, tema


def forca(categoria: str, vinculante: bool) -> str:
    if categoria == PENDENTE:
        return 'Repercussão geral sem tese de mérito confirmada neste registro'
    if categoria == SEM_RG:
        return 'Ausência de repercussão geral. Distinguir efeito processual e julgamento de mérito'
    if categoria == CAUTELAR:
        return 'Controle concentrado · cautelar, sem inferir julgamento definitivo'
    if categoria == INCIDENTE:
        return 'Decisão incidental. Conferir o alcance do julgamento principal'
    if categoria == 'Súmula vinculante':
        return 'Vinculante (Súmula Vinculante · STF)'
    if vinculante and categoria == CONTROLE:
        return 'Controle concentrado · vinculante nos limites da decisão'
    if vinculante and categoria == RG:
        return 'Vinculante nos limites da tese de repercussão geral'
    if vinculante:
        return 'Precedente qualificado vinculante (STF)'
    if categoria == 'Súmula':
        return 'Súmula do STF (orientação consolidada persuasiva)'
    return 'Precedente persuasivo / Caso concreto (STF)'


def referencia(jid: str | None, cat: str, vinc: bool, tema: str | None) -> str:
    partes = [forca(cat, vinc), tema, complemento(jid, tema)]
    return ' · '.join(p for p in partes if p)


_REFUTACAO_REBAIXAMENTO = re.compile(
    r'(?:\b(?:incorreta|errada|equivocada|falsa|improcedente)\b[^;.!?]{0,60}'
    r'\b(?:ao|por)\s+|'
    r'\b(?:erra|equivoca-se|incorre\s+em\s+erro)\s+(?:ao|por)\s+)'
    r'(?:afirmar|dizer|tratar|classificar|considerar|qualificar|sustentar|supor|presumir|'
    r'sugerir|indicar|reduzir)\b',
    re.I,
)
_QUEBRA_ORACAO_ALCANCE = re.compile(
    r'[;!?]|\.(?:\s|$)|\b(?:mas|por[ée]m|na verdade|contudo)\b', re.I
)


def validar_alcance(
    jid: str | None,
    cat: str,
    vinc: bool,
    texto: str,
    *,
    refutacao_erro: bool = False,
) -> None:
    """Contradições objetivas. Não avalia a veracidade integral do texto."""
    if vinc:
        for m in re.finditer(
            r'\b(?:precedente|julgado|caso|força|natureza|caráter|como|apenas|meramente)\s+'
            r'(?:meramente\s+)?persuasiv[oa]\b|\b(?:precedente|julgado|caso|mérito julgado,?)\s+'
            r'não vinculante\b|\bnão (?:é|tem|possui) (?:força |efeito )?vinculante\b',
            texto,
            re.I,
        ):
            antes = texto[: m.start()]
            if re.search(
                r'\b(?:não (?:é|possui|tem|se trata de)|sem)\s+(?:um[a]? )?$',
                antes,
                re.I,
            ):
                continue
            if refutacao_erro:
                ref = _REFUTACAO_REBAIXAMENTO.search(antes)
                if ref and not _QUEBRA_ORACAO_ALCANCE.search(antes[ref.end() :]):
                    continue
            raise ValueError('A saída rebaixa a força do precedente qualificado.')
    if jid == 're-574706' and re.search(
        r'\bICMS(?: destacado)? (?:compõe|integra) a base de cálculo (?:d[ao]s? |para )?'
        r'(?:incidência d[ao]s? )?(?:PIS|Cofins)\b',
        texto,
        re.I,
    ):
        raise ValueError('A resposta inverte a tese do Tema 69.')
    if jid in {'re-574706', 'adi-5322'} and re.search(
        r'\b(?:não houve modulação|não foram modulados os efeitos|o STF não modulou)\b', texto, re.I
    ):
        raise ValueError('A resposta nega modulação documentada em embargos.')
    if jid == 're-1039644-rg' and re.search(
        r'(?<!não )\b(?:é aplicado|aplica-se|se estende|estende-se|regula)\b'
        r'[^.\n]{0,90}\bart\.?\s*201\b',
        texto,
        re.I,
    ):
        raise ValueError('Tema 965 extrapolado do art. 40 para o art. 201 sem fonte própria.')
    if cat in (PENDENTE, SEM_RG) and re.search(
        r'(?<!não )\b(?:declarou|reconheceu|julgou|fixou|firmou|decidiu)\s+'
        r'(?:a\s+|o\s+|uma\s+)?(?:inconstitucional|constitucional|procedente|improcedente|'
        r'tese de mérito|mérito da questão)',
        texto,
        re.I,
    ):
        raise ValueError('A saída apresenta como resolvido um mérito não demonstrado no registro.')
    if (
        jid == 're-570177'
        and re.search(r'militar|militares|soldos?', texto, re.I)
        and not re.search(
            r'serviço militar (?:inicial|obrigatório)|serviço inicial|conscrit', texto, re.I
        )
    ):
        raise ValueError('Tema 15 sem a delimitação do serviço militar inicial.')


def selecionar_precedentes(
    db: sqlite3.Connection, dispositivo_id: str, limite: int, *, somente_qualificados: bool = False
) -> list[dict[str, Any]]:
    """Filtra e prioriza após qualificação, sem alterar a ordem da timeline pública."""
    rows = db.execute(
        """
        SELECT v.julgado_id,v.cat_curto,v.vinculante,v.sintese,v.citacao,
               j.classe,j.titulo,j.tema_rg,j.ano
        FROM vinculos v JOIN julgados j ON j.id_canonico=v.julgado_id
        WHERE v.dispositivo_id=?
        ORDER BY j.data_julgamento DESC, v.ordem, v.id
    """,
        (dispositivo_id,),
    )
    itens = {}
    for r in rows:
        jid = r['julgado_id']
        if jid in itens:
            continue
        cat, vinc, tema = qualificar(
            r['classe'],
            r['titulo'],
            r['cat_curto'],
            bool(r['vinculante']),
            r['tema_rg'],
            r['sintese'] or '',
            jid,
            r['citacao'],
            db,
        )
        if somente_qualificados and not vinc:
            continue
        itens[jid] = {
            'julgado_id': jid,
            'titulo': r['titulo'],
            'cat_curto': cat,
            'vinculante': vinc,
            'ano': r['ano'],
            'tema': tema,
            'alcance': referencia(jid, cat, vinc, tema),
            'sintese': r['sintese'] or '',
        }
    return sorted(itens.values(), key=lambda item: not item['vinculante'])[:limite]


def ler_marcos(db: sqlite3.Connection, dispositivo_id: str) -> list[dict[str, Any]]:
    return [
        dict(r)
        for r in db.execute(
            'SELECT numero, ano, rotulo, acao, texto_original FROM marcos_emenda '
            'WHERE dispositivo_id=? ORDER BY ano,numero',
            (dispositivo_id,),
        )
    ]
