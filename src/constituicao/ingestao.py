"""Normalizador e pipeline de ingestão da CF/88 + jurisprudência oficial do STF."""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import hashlib
import json
import re
import sqlite3
import sys
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any

from .db import (
    caminho_banco_padrao,
    conectar,
    extrair_marcos_emenda,
    extrair_remissoes_internas,
    inicializar_banco,
)
from .forca_precedente import requalificar_vinculos
from .numeracao import corrigir_numeracao, verificar_sequencia
from .sumulas_vinculantes import completar_sumulas

CATEGORIAS_MAPA: dict[str, tuple[str, int, str]] = {
    'Súmula vinculante': ('Súmula vinculante', 1, 'sumula_vinculante'),
    'Controle concentrado de constitucionalidade': (
        'Controle concentrado',
        1,
        'controle_concentrado',
    ),
    'Repercussão geral': ('Repercussão geral', 1, 'repercussao_geral'),
    'Súmula': ('Súmula', 0, 'sumula'),
    'Julgados correlatos': ('Correlato', 0, 'acordao'),
    'Outros': ('Outros', 0, 'nota'),
}

ROTULO_TIPO_DESTINO: dict[str, str] = {
    'espelho_do_acordao': 'Espelho no STF',
    'inteiro_teor_pdf': 'Inteiro teor (PDF)',
    'inteiro_teor_listado': 'Inteiro teor (PDF)',
    'inteiro_teor_rtj': 'Inteiro teor (RTJ)',
    'registro_de_sumula': 'Registro da súmula',
    'pagina_do_tema': 'Página do Tema',
    'registro_de_decisao_monocratica': 'Decisão monocrática',
    'inteiro_teor_decisao_monocratica': 'Decisão monocrática',
    'andamento_processual': 'Andamento processual',
    'ato_de_julgamento': 'Ato de julgamento',
    'registro_do_acordao': 'Registro do acórdão',
    'pesquisa_de_repercussao_geral': 'Pesquisa de repercussão geral',
    'dispositivo_constitucional': 'Dispositivo constitucional',
}

ROMANOS_TITULO: dict[str, int] = {
    'I': 1,
    'II': 2,
    'III': 3,
    'IV': 4,
    'V': 5,
    'VI': 6,
    'VII': 7,
    'VIII': 8,
    'IX': 9,
}

RE_FAIXA = re.compile(r'\(art\(s\)\.\s*([^)]+)\)', re.IGNORECASE)
RE_TITULO_NUM = re.compile(r'^Título\s+([IVX]+)\b', re.IGNORECASE)
RE_SUMULA_BLOCO = re.compile(r'\[(Súmula(?:\s+Vinculante)?\s+\d+[^\]]*)\]', re.IGNORECASE)
RE_COLCHETES = re.compile(r'\[([^\[\]]+)\]')
RE_CLASSE_NUM = re.compile(
    r'^(Súmula\s+Vinculante|Súmula|[A-Z][A-Za-z]{1,6})\s+([0-9][0-9.]*[A-Za-z]*)',
    re.IGNORECASE,
)
RE_DATA_J = re.compile(
    r'\bj\.\s*(?:em\s+|de\s+)?(\d{1,2})\s*[º°]?\s*[-/.]\s*(\d{1,2})\s*[-/.]\s*(\d{2,4})\b'
)
RE_DATA_J_BRUTO = re.compile(r'\bj\.\s*[^,;\]\)]+')
RE_DATA_DESPACHO = re.compile(r'\bem\s+(\d{1,2})\s*[º°]?\s*[-/.]\s*(\d{1,2})\s*[-/.]\s*(\d{4})\b')
RE_TEMA = re.compile(
    r'\b(Tema\s+[\d.]+)(?:\s*,\s*(com\s+mérito\s+[^,.;\]]+|sem\s+mérito\s+[^,.;\]]+))?',
    re.IGNORECASE,
)
RE_PUB = re.compile(
    r'\b((?:DJE|DJ|RTJ|Informativo\s+STF|Informativo)\s*(?:de\s*)?[^,;\]\)]+)',
    re.IGNORECASE,
)
RE_RELATOR = re.compile(
    r'\b(?:rel\.\s*(?:p/\s*o\s*ac\.\s*)?|'
    r'red(?:ator|\.?)\s*(?:p/\s*o\s*|d[oa]\s*)?(?:acórdão|ac\.?)\s*|'
    r'voto\s+d[oa]\s+(?:rel\.\s*)?)min\.?\s*([^,;\]\)]+)',
    re.IGNORECASE,
)
RE_ORGAO_P = re.compile(r'(?:^|,\s*)P(?:\s*,|\s*\.|\s*$)')
RE_ORGAO_1T = re.compile(r'(?:^|,\s*)1[ªa]\.?\s*T(?:\s*,|\s*\.|\s*$)', re.IGNORECASE)
RE_ORGAO_2T = re.compile(r'(?:^|,\s*)2[ªa]\.?\s*T(?:\s*,|\s*\.|\s*$)', re.IGNORECASE)
RE_CITACAO_SEM_COLCHETE = re.compile(
    r'(?:^|\.\s+|\)\s+)('
    r'(?:ADI|ADC|ADPF|ADO|RE|ARE|AI|HC|RHC|MS|RMS|MI|Rcl|Pet|Inq|AP|ACO|Ext|SL|SS|STA|STP|IF|QO)'
    r'\s+\d[\d.]*[^\]]*(?:\bj\.|DJE|DJ\s|RTJ)[^\]]*)\]?'
)
RE_CITACAO_PARENTESES = re.compile(
    r'\(((?:ADI|ADC|ADPF|ADO|RE|ARE|AI|HC|RHC|MS|RMS|MI|Rcl|Pet|Inq|AP|ACO|Ext)'
    r'\s+\d[\d.]*[^)]+\bj\.[^)]+)\)\s*$'
)
RE_CITACAO_ABERTA = re.compile(r'\[([^\[\]]+(?:j\.|DJE|DJ|RTJ)[^\[\]]*)$')
RE_MESMO_SENTIDO_INICIO = re.compile(r'^(?:=\s*|Vide:?\s*)', re.IGNORECASE)
RE_MESMO_SENTIDO_INTERNO = re.compile(r'\s+(?:=\s+|Vide:?\s+)', re.IGNORECASE)

ANO_MINIMO_VALIDO = 1900


@dataclasses.dataclass(slots=True)
class RelatorioIngestao:
    """Resumo objetivo retornado após a ingestão completa no SQLite."""

    secoes: int
    dispositivos: int
    dispositivos_com_julgados: int
    registros_brutos: int
    sumulas_desdobradas: int
    julgados_unicos: int
    vinculos: int
    vinculos_deduplicados_mesmo_dispositivo: int
    julgados_cruzados: int
    fontes: int
    anomalias: int
    anomalias_por_tipo: dict[str, int]
    hashes_gravados: int

    def como_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


def _remover_acentos(texto: str) -> str:
    return unicodedata.normalize('NFKD', texto).encode('ascii', 'ignore').decode('ascii')


def _slugificar(texto: str) -> str:
    limpo = _remover_acentos(texto.replace('º', '').replace('°', '')).lower()
    limpo = re.sub(r'(?<=\d)\.(?=\d)', '', limpo)
    limpo = re.sub(r'[^a-z0-9]+', '-', limpo).strip('-')
    return limpo or 'item'


def _normalizar_espacos(texto: str) -> str:
    return re.sub(r'\s+', ' ', texto).strip()


def normalizar_secao(item_raiz: dict[str, Any], ordem: int) -> dict[str, Any]:
    """Constrói os metadados canônicos de uma das 11 seções raiz da CF/88."""
    texto = _normalizar_espacos(item_raiz['texto'])
    faixa_m = RE_FAIXA.search(texto)
    faixa = f'Arts. {faixa_m.group(1).strip()}' if faixa_m else ''

    if texto.upper().startswith('PREÂMBULO'):
        return {
            'id': 'preambulo',
            'item_id': item_raiz['id'],
            'ordem': ordem,
            'rotulo': 'Preâmbulo',
            'rotulo_curto': 'Preâmbulo',
            'faixa': '',
        }
    if texto.upper().startswith('ATO DAS DISPOSIÇÕES'):
        return {
            'id': 'adct',
            'item_id': item_raiz['id'],
            'ordem': ordem,
            'rotulo': 'Ato das Disposições Constitucionais Transitórias',
            'rotulo_curto': 'ADCT',
            'faixa': faixa or 'Arts. 1º a 138',
        }
    m_tit = RE_TITULO_NUM.match(texto)
    romano = m_tit.group(1).upper() if m_tit else str(ordem)
    numero = ROMANOS_TITULO.get(romano, ordem)
    rotulo_limpo = RE_FAIXA.sub('', texto).strip()
    rotulo_limpo = re.sub(r'\s*\(Redação[^)]*\)\s*$', '', rotulo_limpo).strip()
    return {
        'id': f'titulo-{numero}',
        'item_id': item_raiz['id'],
        'ordem': ordem,
        'rotulo': rotulo_limpo,
        'rotulo_curto': f'Título {romano}',
        'faixa': faixa,
    }


def classificar_tipo_no(texto: str, eh_raiz: bool) -> str:
    """Classifica o tipo estrutural do nó constitucional sem deixar casos órfãos."""
    t = texto.strip()
    if eh_raiz:
        if t.upper().startswith('PREÂMBULO'):
            return 'preambulo'
        if t.upper().startswith('ATO DAS DISPOSIÇÕES'):
            return 'adct'
        if RE_TITULO_NUM.match(t):
            return 'titulo'
    if re.match(r'^Capítulo\s+', t, re.IGNORECASE):
        return 'capitulo'
    if re.match(r'^Seção\s+', t, re.IGNORECASE):
        return 'secao'
    if re.match(r'^Subseção\s+', t, re.IGNORECASE):
        return 'subsecao'
    if re.match(r'^Art\.\s*[0-9A-Z]+', t):
        return 'artigo'
    if re.match(r'^(?:§|Parágrafo\s+único|\d+\)\s*§)', t, re.IGNORECASE):
        return 'paragrafo'
    if re.match(r'^[IVXLCDM]+\s*(?:—|-|\))', t):
        return 'inciso'
    if re.match(r'^(?:ii|iii|iv|vi|vii|viii|ix|xi|xii)\s*—', t):
        return 'inciso'
    if re.match(r'^[a-z]\s*(?:\)|—|-)', t):
        return 'alinea'
    if re.match(r'^\d+\s*(?:\.|—|-|\))', t):
        return 'item_num'
    return 'outro'


def extrair_rotulo_no(tipo_no: str, texto: str) -> str:
    """Extrai o rótulo curto legível do dispositivo constitucional."""
    t = _normalizar_espacos(texto)
    if tipo_no == 'preambulo':
        return 'Preâmbulo'
    if tipo_no == 'adct':
        return 'ADCT'
    if tipo_no == 'titulo':
        m = RE_TITULO_NUM.match(t)
        return f'Título {m.group(1).upper()}' if m else t.split('—', 1)[0].strip()
    if tipo_no in {'capitulo', 'secao', 'subsecao'}:
        return t.split('—', 1)[0].split('(', 1)[0].strip()
    if tipo_no == 'artigo':
        m = re.match(r'^Art\.\s*([0-9]+[º°]?(?:-[A-Z]+)?|[A-Z])\b', t)
        if m:
            num = m.group(1).replace('°', 'º')
            return f'Art. {num}'
        return t.split('—', 1)[0].strip()
    if tipo_no == 'paragrafo':
        if re.match(r'^Parágrafo\s+único', t, re.IGNORECASE):
            return 'Parágrafo único'
        m = re.match(r'^(?:\d+\)\s*)?§\s*([0-9]+[º°]?(?:-[A-Z]+)?|[IVX]+)', t)
        if m:
            num = m.group(1).replace('°', 'º')
            return f'§ {num}'
        return t.split('—', 1)[0].strip()
    if tipo_no == 'inciso':
        m = re.match(r'^([IVXLCDM]+|ii|iii|iv|vi|vii|viii|ix|xi|xii)\b', t)
        return f'Inciso {m.group(1).upper()}' if m else t.split('—', 1)[0].strip()
    if tipo_no == 'alinea':
        m = re.match(r'^([a-z])\b', t)
        return f'Alínea {m.group(1)}' if m else t[:12].strip()
    if tipo_no == 'item_num':
        m = re.match(r'^(\d+)\b', t)
        return f'Item {m.group(1)}' if m else t[:12].strip()
    return t[:40].strip()


def _parte_slug_no(tipo_no: str, rotulo: str) -> str:
    if tipo_no == 'artigo':
        return f'art-{_slugificar(rotulo.removeprefix("Art.").strip())}'
    if tipo_no == 'paragrafo':
        if 'único' in rotulo.lower():
            return 'par-unico'
        return f'par-{_slugificar(rotulo.removeprefix("§").strip())}'
    if tipo_no == 'inciso':
        return f'inc-{_slugificar(rotulo.removeprefix("Inciso").strip())}'
    if tipo_no == 'alinea':
        return f'al-{_slugificar(rotulo.removeprefix("Alínea").strip())}'
    if tipo_no == 'item_num':
        return f'item-{_slugificar(rotulo.removeprefix("Item").strip())}'
    return _slugificar(rotulo)


def _construir_rotulo_e_slug(
    item_id: str,
    secao_id: str,
    cadeia: list[tuple[str, str]],
    slugs_usados: set[str],
) -> tuple[str, str]:
    """Monta `rotulo_completo` e `slug` único e determinístico a partir da cadeia ancestral."""
    tipo_atual, rotulo_atual = cadeia[-1]

    if tipo_atual in {'preambulo', 'titulo', 'adct'}:
        rotulo_completo = rotulo_atual
        base_slug = secao_id
    elif tipo_atual in {'capitulo', 'secao', 'subsecao'}:
        partes_hier = [rot for tp, rot in cadeia if tp in {'capitulo', 'secao', 'subsecao'}]
        prefixo_sec = 'ADCT · ' if secao_id == 'adct' else ''
        rotulo_completo = f'{prefixo_sec}{" · ".join(partes_hier)}'
        base_slug = '-'.join([secao_id, *[_slugificar(p) for p in partes_hier]])
    else:
        partes_normativas = [
            (tp, rot)
            for tp, rot in cadeia
            if tp in {'artigo', 'paragrafo', 'inciso', 'alinea', 'item_num'}
        ]
        if not partes_normativas:
            partes_normativas = [(tipo_atual, rotulo_atual)]
        prefixo_rot = 'ADCT · ' if secao_id == 'adct' else ''
        rotulo_completo = f'{prefixo_rot}{" · ".join(rot for _, rot in partes_normativas)}'
        partes_slug = [_parte_slug_no(tp, rot) for tp, rot in partes_normativas]
        if secao_id == 'adct':
            partes_slug.insert(0, 'adct')
        base_slug = '-'.join(partes_slug)

    slug = base_slug
    if slug in slugs_usados:
        sufixo = item_id.removeprefix('item-')
        slug = f'{base_slug}-{sufixo}'
    slugs_usados.add(slug)
    return rotulo_completo, slug


def desdobrar_registro(
    categoria_stf: str,
    registro: dict[str, Any],
) -> list[tuple[str, list[dict[str, Any]]]]:
    """Desdobra registros com múltiplas súmulas concatenadas em entradas individuais."""
    texto = _normalizar_espacos(registro.get('texto', ''))
    links = list(registro.get('links') or [])

    if 'Súmula' not in categoria_stf:
        return [(texto, links)]

    matches = list(RE_SUMULA_BLOCO.finditer(texto))
    if len(matches) <= 1:
        return [(texto, links)]

    saida: list[tuple[str, list[dict[str, Any]]]] = []
    inicio = 0
    for m in matches:
        trecho = texto[inicio : m.end()].strip()
        inicio = m.end()
        chave_sumula = _slugificar(m.group(1).rstrip('.'))
        links_correspondentes = [
            lk for lk in links if _slugificar(lk.get('texto', '')) == chave_sumula
        ]
        saida.append((trecho, links_correspondentes))
    return saida


def separar_sintese_citacao_mesmo_sentido(
    texto: str,
    categoria_stf: str,
) -> tuple[str, str, str | None]:
    """Separa síntese oficial, citação principal e precedentes `=`/`Vide`."""
    t = _normalizar_espacos(texto)
    colchetes = list(RE_COLCHETES.finditer(t))

    if colchetes:
        alvo = None
        for m in reversed(colchetes):
            conteudo = m.group(1)
            if (
                RE_DATA_J.search(conteudo)
                or RE_DATA_J_BRUTO.search(conteudo)
                or RE_CLASSE_NUM.match(conteudo.strip())
                or 'Súmula' in conteudo
                or 'DJE' in conteudo
                or 'DJ ' in conteudo
            ):
                alvo = m
                break
        if alvo is not None:
            sintese = t[: alvo.start()].strip()
            citacao = alvo.group(1).strip()
            resto = t[alvo.end() :].strip()
            mesmo_sentido = _extrair_mesmo_sentido(resto)
            return sintese or t, citacao, mesmo_sentido

    m_aberta = RE_CITACAO_ABERTA.search(t)
    if m_aberta:
        sintese = t[: m_aberta.start()].strip()
        bloco = m_aberta.group(1).strip().rstrip(')')
        citacao, mesmo_sentido = _partir_citacao_e_mesmo_sentido(bloco)
        return sintese or t, citacao, mesmo_sentido

    m_par = RE_CITACAO_PARENTESES.search(t)
    if m_par:
        sintese = t[: m_par.start()].strip()
        citacao, mesmo_sentido = _partir_citacao_e_mesmo_sentido(m_par.group(1).strip())
        return sintese or t, citacao, mesmo_sentido

    m_sem = RE_CITACAO_SEM_COLCHETE.search(t)
    if m_sem:
        sintese = t[: m_sem.start()].strip()
        bloco = m_sem.group(1).strip()
        resto = t[m_sem.end() :].strip()
        citacao, ms_interno = _partir_citacao_e_mesmo_sentido(bloco)
        ms_resto = _extrair_mesmo_sentido(resto)
        mesmo_sentido = ms_resto or ms_interno
        return sintese or t, citacao, mesmo_sentido

    if categoria_stf == 'Outros':
        return t, '', None
    return t, '', None


def _extrair_mesmo_sentido(resto: str) -> str | None:
    limpo = resto.lstrip('.) ').strip()
    if not limpo:
        return None
    if RE_MESMO_SENTIDO_INICIO.match(limpo):
        conteudo = RE_MESMO_SENTIDO_INICIO.sub('', limpo).strip()
        return conteudo or None
    return None


def _partir_citacao_e_mesmo_sentido(bloco: str) -> tuple[str, str | None]:
    m = RE_MESMO_SENTIDO_INTERNO.search(bloco)
    if not m:
        return bloco.strip(), None
    cit = bloco[: m.start()].strip().rstrip(')')
    ms = RE_MESMO_SENTIDO_INICIO.sub('', bloco[m.start() :].strip()).strip()
    return cit, ms or None


def extrair_data_julgamento(
    citacao: str,
    categoria_stf: str,
    *,
    ano_maximo: int,
) -> tuple[str | None, int | None, tuple[str, str] | None]:
    """Extrai e valida data de julgamento (`YYYY-MM-DD`).

    Retorna `(data_iso, ano, anomalia)` onde `anomalia = (tipo, valor_bruto)` quando houver
    data futura/inválida ou ausência inesperada de `j.`.
    """
    m = RE_DATA_J.search(citacao)
    if m:
        dia_s, mes_s, ano_s = m.group(1), m.group(2), m.group(3)
        ano = int(ano_s)
        if len(ano_s) == 2:
            ano += 2000 if ano <= (ano_maximo % 100) else 1900
        try:
            data = dt.date(ano, int(mes_s), int(dia_s))
        except ValueError:
            return None, None, ('data_invalida', m.group(0))
        if data.year > ano_maximo:
            return None, None, ('data_futura', m.group(0))
        if data.year < ANO_MINIMO_VALIDO:
            return None, None, ('data_invalida', m.group(0))
        return data.isoformat(), data.year, None

    m_bruto = RE_DATA_J_BRUTO.search(citacao)
    if m_bruto:
        return None, None, ('data_invalida', m_bruto.group(0).strip())

    m_desp = RE_DATA_DESPACHO.search(citacao)
    if m_desp:
        dia_s, mes_s, ano_s = m_desp.group(1), m_desp.group(2), m_desp.group(3)
        try:
            data = dt.date(int(ano_s), int(mes_s), int(dia_s))
        except ValueError:
            return None, None, ('data_invalida', m_desp.group(0))
        if ANO_MINIMO_VALIDO <= data.year <= ano_maximo:
            return data.isoformat(), data.year, None
        return None, None, ('data_futura', m_desp.group(0))

    if categoria_stf not in {'Súmula vinculante', 'Súmula', 'Outros'}:
        return None, None, ('sem_data_julgamento', citacao[:120] or 'sem_citacao')
    return None, None, None


def _extrair_titulo_e_classe(
    citacao: str,
    categoria_stf: str,
    dispositivo_id: str,
    rotulo_completo: str,
    indice_reg: int,
) -> tuple[str, str, str | None, str | None]:
    """Extrai `(id_canonico, titulo, classe, numero)` de forma determinística."""
    if not citacao:
        titulo = f'Nota STF · {rotulo_completo}'
        return f'nota-{dispositivo_id}-{indice_reg}', titulo, None, None

    bruto = re.split(
        r',(?=\s*(?:rel\.|red(?:ator|\.?\s)|voto|j\.|ementa|P\b|1[ªa]|2[ªa]|DJE|DJ\b|RTJ|Tema))'
        r'|\bvoto\s+d[oa]\b|\brel\.\s*min|\bred(?:ator|\.?\s)\s*(?:do|p/)\s*(?:acórdão|ac)'
        r'|\bj\.\s*(?:em|de|\d)',
        citacao,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    titulo = _normalizar_espacos(bruto).strip(' .,:;-')
    if not titulo:
        titulo = f'Registro STF · {rotulo_completo}'
        return f'reg-{dispositivo_id}-{indice_reg}', titulo, None, None

    classe: str | None = None
    numero: str | None = None
    m_cn = RE_CLASSE_NUM.match(titulo)
    if m_cn:
        classe_raw = _normalizar_espacos(m_cn.group(1))
        numero = m_cn.group(2).replace('.', '')
        if classe_raw.lower() == 'súmula vinculante':
            classe = 'SV'
            return f'sv-{numero}', f'Súmula Vinculante {numero}', classe, numero
        if classe_raw.lower() == 'súmula':
            classe = 'Súmula'
            return f'sumula-{numero}', f'Súmula {numero}', classe, numero
        classe = classe_raw

    chave = _slugificar(titulo)
    if categoria_stf == 'Outros' and not m_cn:
        return f'nota-{dispositivo_id}-{indice_reg}', titulo, classe, numero
    return chave, titulo, classe, numero


def _extrair_relator(citacao: str) -> str | None:
    m = RE_RELATOR.search(citacao)
    if not m:
        return None
    nome = _normalizar_espacos(m.group(1)).strip(' .,-;')
    if not nome:
        return None
    return f'Min. {nome}'


def _extrair_orgao(citacao: str) -> str | None:
    if RE_ORGAO_P.search(citacao) or 'Plenário' in citacao:
        return 'Plenário'
    if RE_ORGAO_1T.search(citacao):
        return '1ª Turma'
    if RE_ORGAO_2T.search(citacao):
        return '2ª Turma'
    if 'Presidência' in citacao:
        return 'Presidência'
    if 'decisão monocrática' in citacao.lower() or 'despacho' in citacao.lower():
        return 'Decisão monocrática'
    return None


def _extrair_tema(citacao: str) -> str | None:
    m = RE_TEMA.search(citacao)
    if not m:
        return None
    tema = _normalizar_espacos(m.group(1))
    status = _normalizar_espacos(m.group(2)).rstrip('.') if m.group(2) else ''
    return f'{tema} ({status})' if status else tema


def _extrair_publicacao(citacao: str) -> str | None:
    m = RE_PUB.search(citacao)
    if not m:
        return None
    pub = _normalizar_espacos(m.group(1)).rstrip('.')
    pub = re.sub(r'\b(DJE|DJ)\s+de\s*', r'\1 ', pub, flags=re.IGNORECASE)
    return pub


def _inferir_tipo_destino(link: dict[str, Any]) -> tuple[str, str]:
    tipo = link.get('tipo_destino')
    if tipo and tipo in ROTULO_TIPO_DESTINO:
        return tipo, ROTULO_TIPO_DESTINO[tipo]
    url = (link.get('url') or '').lower()
    if 'downloadpeca' in url or '.pdf' in url:
        return 'inteiro_teor_pdf', 'Inteiro teor (PDF)'
    if 'tema.asp' in url or 'repercussao' in url:
        return 'pagina_do_tema', 'Página do Tema'
    if 'seq-sumula' in url:
        return 'registro_de_sumula', 'Registro da súmula'
    if 'jurisprudencia.stf.jus.br/pages/search/' in url:
        return 'espelho_do_acordao', 'Espelho no STF'
    return tipo or 'fonte_oficial', ROTULO_TIPO_DESTINO.get(tipo or '', 'Fonte oficial STF')


def _extrair_divergencia_links(links: list[dict[str, Any]]) -> str | None:
    div: dict[str, Any] = {}
    for lk in links:
        if lk.get('divergencia_data_julgamento'):
            div['julgamento'] = lk['divergencia_data_julgamento']
        if lk.get('divergencia_data_publicacao'):
            div['publicacao'] = lk['divergencia_data_publicacao']
    return json.dumps(div, ensure_ascii=False, sort_keys=True) if div else None


def _hash_item(item: dict[str, Any]) -> str:
    payload = json.dumps(item, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def _mesclar_julgado(atual: dict[str, Any], novo: dict[str, Any]) -> dict[str, Any]:
    """Combina metadados do mesmo julgado canônico preservando os campos mais completos."""
    mesclado = dict(atual)
    for campo in (
        'classe',
        'numero',
        'tema_rg',
        'orgao',
        'relator',
        'data_julgamento',
        'ano',
    ):
        if not mesclado.get(campo) and novo.get(campo):
            mesclado[campo] = novo[campo]

    pub_atual = mesclado.get('data_publicacao') or ''
    pub_novo = novo.get('data_publicacao') or ''
    if (not pub_atual and pub_novo) or (
        'Informativo' in pub_atual and ('DJE' in pub_novo or 'DJ ' in pub_novo)
    ):
        mesclado['data_publicacao'] = pub_novo
    return mesclado


def recalcular_contadores_e_fts(db: sqlite3.Connection) -> None:
    """Recalcula contadores agregados e reconstrói os índices FTS5."""
    db.execute(
        """
        UPDATE dispositivos
        SET total_julgados = COALESCE((
                SELECT COUNT(*) FROM vinculos v WHERE v.dispositivo_id = dispositivos.id
            ), 0),
            total_vinculantes = COALESCE((
                SELECT SUM(v.vinculante) FROM vinculos v WHERE v.dispositivo_id = dispositivos.id
            ), 0),
            ano_min = (
                SELECT MIN(j.ano)
                FROM vinculos v
                JOIN julgados j ON j.id_canonico = v.julgado_id
                WHERE v.dispositivo_id = dispositivos.id AND j.ano IS NOT NULL
            ),
            ano_max = (
                SELECT MAX(j.ano)
                FROM vinculos v
                JOIN julgados j ON j.id_canonico = v.julgado_id
                WHERE v.dispositivo_id = dispositivos.id AND j.ano IS NOT NULL
            )
        """
    )

    db.execute(
        """
        UPDATE secoes
        SET total_dispositivos = COALESCE((
                SELECT COUNT(*)
                FROM dispositivos d
                WHERE d.secao_id = secoes.id AND d.tipo_no NOT IN ('titulo', 'adct')
            ), 0),
            com_julgados = COALESCE((
                SELECT COUNT(*)
                FROM dispositivos d
                WHERE d.secao_id = secoes.id AND d.total_julgados > 0
            ), 0),
            total_julgados = COALESCE((
                SELECT SUM(d.total_julgados)
                FROM dispositivos d
                WHERE d.secao_id = secoes.id
            ), 0),
            total_vinculantes = COALESCE((
                SELECT SUM(d.total_vinculantes)
                FROM dispositivos d
                WHERE d.secao_id = secoes.id
            ), 0)
        """
    )

    db.execute('DELETE FROM fts_dispositivos')
    db.execute(
        """
        INSERT INTO fts_dispositivos (dispositivo_id, secao_id, rotulo_completo, texto)
        SELECT id, secao_id, rotulo_completo, texto
        FROM dispositivos
        ORDER BY ordem
        """
    )

    db.execute('DELETE FROM fts_julgados')
    db.execute(
        """
        INSERT INTO fts_julgados (
            vinculo_id, dispositivo_id, secao_id, julgado_id,
            titulo, tema_rg, relator, sintese, citacao
        )
        SELECT
            v.id,
            v.dispositivo_id,
            d.secao_id,
            v.julgado_id,
            j.titulo,
            COALESCE(j.tema_rg, ''),
            COALESCE(j.relator, ''),
            v.sintese,
            v.citacao
        FROM vinculos v
        JOIN dispositivos d ON d.id = v.dispositivo_id
        JOIN julgados j ON j.id_canonico = v.julgado_id
        ORDER BY v.id
        """
    )


def ingerir_dados(
    dados: dict[str, Any],
    caminho_banco: Path,
    *,
    ano_maximo: int | None = None,
) -> RelatorioIngestao:
    """Ingere a estrutura JSON da CF/88 + STF em um banco SQLite de forma idempotente."""
    itens: list[dict[str, Any]] = dados.get('itens', [])
    if not itens:
        raise ValueError('JSON sem lista de "itens" da CF/88.')

    ano_limite = ano_maximo if ano_maximo is not None else dt.date.today().year
    inicializar_banco(caminho_banco)

    por_id = {it['id']: it for it in itens}
    secoes: list[dict[str, Any]] = []
    secao_por_raiz: dict[str, str] = {}
    for it in itens:
        if not it.get('pai'):
            sec = normalizar_secao(it, len(secoes))
            secoes.append(sec)
            secao_por_raiz[it['id']] = sec['id']

    dispositivos: list[dict[str, Any]] = []
    tipo_por_id: dict[str, str] = {}
    rotulo_por_id: dict[str, str] = {}

    for it in itens:
        eh_raiz = not it.get('pai')
        tipo_no = classificar_tipo_no(it['texto'], eh_raiz)
        tipo_por_id[it['id']] = tipo_no
        rotulo_por_id[it['id']] = extrair_rotulo_no(tipo_no, it['texto'])

    slugs_usados: set[str] = set()
    for ordem, it in enumerate(itens):
        cadeia_ids: list[str] = []
        cursor: str | None = it['id']
        visitados: set[str] = set()
        while cursor and cursor not in visitados:
            visitados.add(cursor)
            cadeia_ids.append(cursor)
            pai = por_id[cursor].get('pai')
            cursor = pai if pai in por_id else None
        cadeia_ids.reverse()
        raiz_id = cadeia_ids[0]
        secao_id = secao_por_raiz[raiz_id]
        cadeia = [(tipo_por_id[cid], rotulo_por_id[cid]) for cid in cadeia_ids]
        rotulo_completo, slug = _construir_rotulo_e_slug(it['id'], secao_id, cadeia, slugs_usados)
        dispositivos.append(
            {
                'id': it['id'],
                'secao_id': secao_id,
                'pai_id': it.get('pai') or None,
                'ordem': ordem,
                'tipo_no': tipo_por_id[it['id']],
                'slug': slug,
                'rotulo': rotulo_por_id[it['id']],
                'rotulo_completo': rotulo_completo,
                'texto': _normalizar_espacos(it['texto']),
            }
        )

    julgados_mapa: dict[str, dict[str, Any]] = {}
    vinculos_mapa: dict[tuple[str, str, str], dict[str, Any]] = {}
    fontes_mapa: dict[tuple[str, str], dict[str, Any]] = {}
    anomalias: list[tuple[str, str, str, str, str]] = []
    anomalias_por_tipo: Counter[str] = Counter()

    registros_brutos = 0
    sumulas_desdobradas = 0
    vinculos_dedup = 0
    rotulo_completo_por_id = {d['id']: d['rotulo_completo'] for d in dispositivos}

    for it in itens:
        disp_id = it['id']
        rot_completo = rotulo_completo_por_id[disp_id]
        ordem_vinculo = 0

        for grupo in it.get('grupos') or []:
            categoria_stf = grupo.get('categoria', 'Outros')
            cat_curto, vinculante, tipo_ato = CATEGORIAS_MAPA.get(
                categoria_stf, ('Outros', 0, 'nota')
            )
            for idx_reg, reg in enumerate(grupo.get('registros') or []):
                registros_brutos += 1
                sub_registros = desdobrar_registro(categoria_stf, reg)
                if len(sub_registros) > 1:
                    sumulas_desdobradas += len(sub_registros) - 1

                for sub_idx, (texto_sub, links_sub) in enumerate(sub_registros):
                    sintese, citacao, mesmo_sentido = separar_sintese_citacao_mesmo_sentido(
                        texto_sub, categoria_stf
                    )
                    data_iso, ano, anomalia = extrair_data_julgamento(
                        citacao, categoria_stf, ano_maximo=ano_limite
                    )
                    if anomalia is not None:
                        tipo_anom, valor_bruto = anomalia
                        anomalias.append(
                            (disp_id, categoria_stf, tipo_anom, valor_bruto, texto_sub[-220:])
                        )
                        anomalias_por_tipo[tipo_anom] += 1

                    id_canonico, titulo, classe, numero = _extrair_titulo_e_classe(
                        citacao,
                        categoria_stf,
                        disp_id,
                        rot_completo,
                        idx_reg * 100 + sub_idx,
                    )
                    julgado_novo = {
                        'id_canonico': id_canonico,
                        'titulo': titulo,
                        'classe': classe,
                        'numero': numero,
                        'tema_rg': _extrair_tema(citacao),
                        'orgao': _extrair_orgao(citacao),
                        'relator': _extrair_relator(citacao),
                        'data_julgamento': data_iso,
                        'data_publicacao': _extrair_publicacao(citacao),
                        'ano': ano,
                        'tipo_ato': tipo_ato,
                    }
                    if id_canonico in julgados_mapa:
                        julgados_mapa[id_canonico] = _mesclar_julgado(
                            julgados_mapa[id_canonico], julgado_novo
                        )
                    else:
                        julgados_mapa[id_canonico] = julgado_novo

                    divergencia = _extrair_divergencia_links(links_sub)
                    chave_vinculo = (disp_id, id_canonico, categoria_stf)
                    if chave_vinculo in vinculos_mapa:
                        vinculos_dedup += 1
                        existente = vinculos_mapa[chave_vinculo]
                        if len(sintese) > len(existente['sintese']):
                            existente['sintese'] = sintese
                        if not existente['mesmo_sentido'] and mesmo_sentido:
                            existente['mesmo_sentido'] = mesmo_sentido
                        if not existente['divergencia_data'] and divergencia:
                            existente['divergencia_data'] = divergencia
                        if 'Informativo' in existente['citacao'] and 'DJE' in citacao:
                            existente['citacao'] = citacao
                    else:
                        vinculos_mapa[chave_vinculo] = {
                            'dispositivo_id': disp_id,
                            'julgado_id': id_canonico,
                            'ordem': ordem_vinculo,
                            'categoria_stf': categoria_stf,
                            'cat_curto': cat_curto,
                            'vinculante': vinculante,
                            'sintese': sintese,
                            'citacao': citacao,
                            'mesmo_sentido': mesmo_sentido,
                            'divergencia_data': divergencia,
                            'origem': 'captura_stf',
                        }
                        ordem_vinculo += 1

                    for lk in links_sub:
                        url = (lk.get('url') or '').strip()
                        if not url:
                            continue
                        tipo_dest, rot_fonte = _inferir_tipo_destino(lk)
                        conf_ata = lk.get('conferencia_ata')
                        conf_ata_json = (
                            json.dumps(conf_ata, ensure_ascii=False, sort_keys=True)
                            if conf_ata
                            else None
                        )
                        chave_fonte = (id_canonico, url)
                        url_orig = (lk.get('url_original') or '').strip() or None
                        if chave_fonte not in fontes_mapa:
                            fontes_mapa[chave_fonte] = {
                                'julgado_id': id_canonico,
                                'texto': _normalizar_espacos(lk.get('texto') or titulo),
                                'rotulo': rot_fonte,
                                'tipo_destino': tipo_dest,
                                'url': url,
                                'url_original': url_orig,
                                'conferencia_ata': conf_ata_json,
                            }
                        else:
                            atual_f = fontes_mapa[chave_fonte]
                            if not atual_f['url_original'] and url_orig:
                                atual_f['url_original'] = url_orig
                            if not atual_f['conferencia_ata'] and conf_ata_json:
                                atual_f['conferencia_ata'] = conf_ata_json

    agora_iso = dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat()
    hashes = [(it['id'], _hash_item(it), agora_iso) for it in itens]

    with conectar(caminho_banco, escrita=True) as db:
        db.executemany(
            """
            INSERT INTO secoes (id, item_id, ordem, rotulo, rotulo_curto, faixa)
            VALUES (:id, :item_id, :ordem, :rotulo, :rotulo_curto, :faixa)
            ON CONFLICT(id) DO UPDATE SET
                item_id = excluded.item_id,
                ordem = excluded.ordem,
                rotulo = excluded.rotulo,
                rotulo_curto = excluded.rotulo_curto,
                faixa = excluded.faixa
            """,
            secoes,
        )

        db.executemany(
            """
            INSERT INTO dispositivos (
                id, secao_id, pai_id, ordem, tipo_no, slug, rotulo, rotulo_completo, texto
            )
            VALUES (
                :id, :secao_id, :pai_id, :ordem, :tipo_no,
                :slug, :rotulo, :rotulo_completo, :texto
            )
            ON CONFLICT(id) DO UPDATE SET
                secao_id = excluded.secao_id,
                pai_id = excluded.pai_id,
                ordem = excluded.ordem,
                tipo_no = excluded.tipo_no,
                slug = excluded.slug,
                rotulo = excluded.rotulo,
                rotulo_completo = excluded.rotulo_completo,
                texto = excluded.texto
            """,
            dispositivos,
        )

        db.execute("DELETE FROM vinculos WHERE origem = 'captura_stf'")
        db.execute('DELETE FROM anomalias_ingestao')

        db.executemany(
            """
            INSERT INTO julgados (
                id_canonico, titulo, classe, numero, tema_rg, orgao, relator,
                data_julgamento, data_publicacao, ano, tipo_ato
            )
            VALUES (
                :id_canonico, :titulo, :classe, :numero, :tema_rg, :orgao, :relator,
                :data_julgamento, :data_publicacao, :ano, :tipo_ato
            )
            ON CONFLICT(id_canonico) DO UPDATE SET
                titulo = excluded.titulo,
                classe = COALESCE(excluded.classe, julgados.classe),
                numero = COALESCE(excluded.numero, julgados.numero),
                tema_rg = COALESCE(excluded.tema_rg, julgados.tema_rg),
                orgao = COALESCE(excluded.orgao, julgados.orgao),
                relator = COALESCE(excluded.relator, julgados.relator),
                data_julgamento = COALESCE(excluded.data_julgamento, julgados.data_julgamento),
                data_publicacao = COALESCE(excluded.data_publicacao, julgados.data_publicacao),
                ano = COALESCE(excluded.ano, julgados.ano),
                tipo_ato = excluded.tipo_ato
            """,
            list(julgados_mapa.values()),
        )

        db.executemany(
            """
            INSERT INTO vinculos (
                dispositivo_id, julgado_id, ordem, categoria_stf, cat_curto,
                vinculante, sintese, citacao, mesmo_sentido, divergencia_data, origem
            )
            VALUES (
                :dispositivo_id, :julgado_id, :ordem, :categoria_stf, :cat_curto,
                :vinculante, :sintese, :citacao, :mesmo_sentido, :divergencia_data, :origem
            )
            ON CONFLICT(dispositivo_id, julgado_id, categoria_stf) DO UPDATE SET
                ordem = excluded.ordem,
                cat_curto = excluded.cat_curto,
                vinculante = excluded.vinculante,
                sintese = excluded.sintese,
                citacao = excluded.citacao,
                mesmo_sentido = excluded.mesmo_sentido,
                divergencia_data = excluded.divergencia_data
            """,
            list(vinculos_mapa.values()),
        )

        db.executemany(
            """
            INSERT INTO fontes_julgado (
                julgado_id, texto, rotulo, tipo_destino, url, url_original, conferencia_ata
            )
            VALUES (
                :julgado_id, :texto, :rotulo, :tipo_destino, :url, :url_original, :conferencia_ata
            )
            ON CONFLICT(julgado_id, url) DO UPDATE SET
                texto = excluded.texto,
                rotulo = excluded.rotulo,
                tipo_destino = excluded.tipo_destino,
                url_original = COALESCE(excluded.url_original, fontes_julgado.url_original),
                conferencia_ata = COALESCE(excluded.conferencia_ata, fontes_julgado.conferencia_ata)
            """,
            list(fontes_mapa.values()),
        )

        db.execute(
            """
            DELETE FROM fontes_julgado
            WHERE julgado_id NOT IN (SELECT DISTINCT julgado_id FROM vinculos)
            """
        )
        db.execute(
            """
            DELETE FROM julgados
            WHERE id_canonico NOT IN (SELECT DISTINCT julgado_id FROM vinculos)
            """
        )

        db.executemany(
            """
            INSERT INTO anomalias_ingestao (
                dispositivo_id, categoria_stf, tipo, valor_bruto, trecho
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            anomalias,
        )

        db.executemany(
            """
            INSERT INTO vigilancia_hashes (item_id, hash_conteudo, atualizado_em)
            VALUES (?, ?, ?)
            ON CONFLICT(item_id) DO UPDATE SET
                hash_conteudo = excluded.hash_conteudo,
                atualizado_em = excluded.atualizado_em
            """,
            hashes,
        )

        marcos_ec: list[tuple[str, int, int, str, str, str]] = []
        for d in dispositivos:
            for m in extrair_marcos_emenda(str(d['texto'])):
                marcos_ec.append(
                    (
                        str(d['id']),
                        int(m['numero']),
                        int(m['ano']),
                        str(m['rotulo']),
                        str(m['acao']),
                        str(m['texto_original']),
                    )
                )
        db.execute('DELETE FROM marcos_emenda')
        db.executemany(
            """
            INSERT OR IGNORE INTO marcos_emenda (
                dispositivo_id, numero, ano, rotulo, acao, texto_original
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            marcos_ec,
        )
        remissoes_int = extrair_remissoes_internas(dispositivos)
        db.execute('DELETE FROM remissoes_internas')
        db.executemany(
            """
            INSERT OR IGNORE INTO remissoes_internas (
                origem_id, destino_id, trecho_citado
            )
            VALUES (?, ?, ?)
            """,
            remissoes_int,
        )

        completar_sumulas(db)
        requalificar_vinculos(db)
        corrigir_numeracao(db)
        for item_id, endereco in verificar_sequencia(db):
            db.execute(
                """
                INSERT INTO anomalias_ingestao (
                    dispositivo_id, categoria_stf, tipo, valor_bruto, trecho
                )
                VALUES (?, 'Texto constitucional', 'sequencia_numeracao', ?, ?)
                """,
                (item_id, endereco, por_id[item_id]['texto'][:220]),
            )
            anomalias_por_tipo['sequencia_numeracao'] += 1
        recalcular_contadores_e_fts(db)

        dispositivos_com_julgados = int(
            db.execute('SELECT COUNT(*) FROM dispositivos WHERE total_julgados > 0').fetchone()[0]
        )
        julgados_unicos = int(db.execute('SELECT COUNT(*) FROM julgados').fetchone()[0])
        total_vinculos = int(db.execute('SELECT COUNT(*) FROM vinculos').fetchone()[0])
        julgados_cruzados = int(
            db.execute(
                """
                SELECT COUNT(*) FROM (
                    SELECT julgado_id
                    FROM vinculos
                    GROUP BY julgado_id
                    HAVING COUNT(DISTINCT dispositivo_id) >= 2
                )
                """
            ).fetchone()[0]
        )
        total_fontes = int(db.execute('SELECT COUNT(*) FROM fontes_julgado').fetchone()[0])

    return RelatorioIngestao(
        secoes=len(secoes),
        dispositivos=len(dispositivos),
        dispositivos_com_julgados=dispositivos_com_julgados,
        registros_brutos=registros_brutos,
        sumulas_desdobradas=sumulas_desdobradas,
        julgados_unicos=julgados_unicos,
        vinculos=total_vinculos,
        vinculos_deduplicados_mesmo_dispositivo=vinculos_dedup,
        julgados_cruzados=julgados_cruzados,
        fontes=total_fontes,
        anomalias=anomalias_por_tipo.total(),
        anomalias_por_tipo=dict(anomalias_por_tipo),
        hashes_gravados=len(hashes),
    )


def ingerir_arquivo(
    caminho_json: Path,
    caminho_banco: Path | None = None,
    *,
    ano_maximo: int | None = None,
) -> RelatorioIngestao:
    """Lê o arquivo JSON oficial da captura STF e executa a ingestão no banco SQLite."""
    origem = Path(caminho_json)
    if not origem.is_file():
        raise FileNotFoundError(f'Arquivo de captura não encontrado: {origem}')
    dados = json.loads(origem.read_text(encoding='utf-8'))
    destino = Path(caminho_banco) if caminho_banco is not None else caminho_banco_padrao()
    return ingerir_dados(dados, destino, ano_maximo=ano_maximo)


def _construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog='python -m constituicao.ingestao',
        description='Ingere a captura oficial da CF/88 + STF no banco SQLite + FTS5.',
    )
    parser.add_argument(
        'caminho_json',
        nargs='?',
        default='data/bruto/constituicao-stf.json',
        help='Caminho do arquivo JSON da captura oficial do STF.',
    )
    parser.add_argument(
        '--db',
        dest='caminho_db',
        default=None,
        help='Caminho do banco SQLite de saída (padrão: instance/cf-stf.sqlite3).',
    )
    parser.add_argument(
        '--json',
        action='store_true',
        help='Emite o relatório de ingestão em formato JSON.',
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _construir_parser()
    args = parser.parse_args(argv)
    try:
        relatorio = ingerir_arquivo(
            Path(args.caminho_json),
            Path(args.caminho_db) if args.caminho_db else None,
        )
    except (FileNotFoundError, ValueError, sqlite3.Error) as exc:
        print(f'Erro na ingestão: {exc}', file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(relatorio.como_dict(), ensure_ascii=False, indent=2))
    else:
        print('Ingestão concluída com sucesso:')
        print(f'  Seções: {relatorio.secoes}')
        print(
            f'  Dispositivos: {relatorio.dispositivos} '
            f'({relatorio.dispositivos_com_julgados} com julgados)'
        )
        print(
            f'  Registros brutos: {relatorio.registros_brutos} '
            f'(+{relatorio.sumulas_desdobradas} súmulas desdobradas, '
            f'-{relatorio.vinculos_deduplicados_mesmo_dispositivo} duplicatas no mesmo dispositivo)'
        )
        print(
            f'  Julgados canônicos: {relatorio.julgados_unicos} '
            f'({relatorio.julgados_cruzados} com conexões cruzadas entre dispositivos)'
        )
        print(f'  Vínculos ativos: {relatorio.vinculos} · Fontes oficiais: {relatorio.fontes}')
        print(f'  Anomalias em quarentena: {relatorio.anomalias} {relatorio.anomalias_por_tipo}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
