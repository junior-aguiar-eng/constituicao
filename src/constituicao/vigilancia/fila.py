"""Fila idempotente de vigilância, parser CF-1988 e resolução de dispositivos."""

from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from ..db import conectar
from ..ingestao import _slugificar

ROMANOS_TABELA: tuple[tuple[int, str], ...] = (
    (100, 'C'),
    (90, 'XC'),
    (50, 'L'),
    (40, 'XL'),
    (10, 'X'),
    (9, 'IX'),
    (5, 'V'),
    (4, 'IV'),
    (1, 'I'),
)

RE_BLOCO_CF = re.compile(
    r'\b(?:CF[-/\s]*1988|ADCT[-/\s]*1988)\b([^\n;.]*)',
    re.IGNORECASE,
)
RE_BLOCO_STF_CF = re.compile(
    r'\b(?:LEG-FED\s+(?:CF|ADCT)\s+ANO-1988|CF[-/\s]*1988|ADCT[-/\s]*1988)\b',
    re.IGNORECASE,
)
RE_ADCT = re.compile(r'\bADCT\b', re.IGNORECASE)
RE_ART = re.compile(r'\bART[-\s]*0*([0-9]+(?:-[A-Z]+)?|[A-Z])\b', re.IGNORECASE)
RE_PAR = re.compile(r'\bPAR[-\s]*(UNICO|0*[0-9]+(?:-[A-Z]+)?|[IVX]+)\b', re.IGNORECASE)
RE_INC = re.compile(r'\bINC[-\s]*(0*[0-9]+|[IVXLCDM]+)\b', re.IGNORECASE)
RE_LET = re.compile(r'\bLET[-\s]*([A-Z])\b', re.IGNORECASE)
RE_TOKEN_DISP = re.compile(
    r'\b(?P<tipo>ART|PAR|INC|LET)[-\s]*(?P<valor>UNICO|0*[0-9]+(?:-[A-Z]+)?|[IVXLCDM]+|[A-Z])\b',
    re.IGNORECASE,
)


@dataclasses.dataclass(frozen=True, slots=True)
class ReferenciaCF:
    """Referência estruturada extraída de `legislacao_citada_texto` do STF."""

    adct: bool
    artigo: str
    paragrafo: str | None = None
    inciso: str | None = None
    alinea: str | None = None
    texto_bruto: str = ''


@dataclasses.dataclass(slots=True)
class CandidatoVigilancia:
    """Candidato determinístico destinado exclusivamente à fila `vigilancia_candidatos`."""

    chave: str
    fonte: str
    processo_chave: str | None
    dispositivo_id_sugerido: str | None
    precisa_granularidade: bool
    prioridade: str
    dados: dict[str, Any]
    julgado_id_esperado: str | None = None


@dataclasses.dataclass(slots=True)
class ResultadoFonte:
    """Resultado auditável da execução de uma fonte da Camada 1."""

    fonte: str
    estado: str  # 'ok' | 'parcial' | 'erro'
    coletados: int
    novos: int
    ignorados_existentes: int
    cursor_anterior: str | None
    cursor_novo: str | None
    erro: str | None = None

    def como_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


def inteiro_para_romano(numero: int) -> str:
    """Converte inteiro positivo (1..399) para algarismo romano em maiúsculas."""
    if numero <= 0 or numero > 399:
        raise ValueError(f'Número fora do intervalo romano suportado: {numero}')
    restante = numero
    partes: list[str] = []
    for valor, simbolo in ROMANOS_TABELA:
        while restante >= valor:
            partes.append(simbolo)
            restante -= valor
    return ''.join(partes)


def normalizar_processo_chave(classe: str | None, numero: str | None, titulo: str = '') -> str:
    """Normaliza chave estável do processo (ex.: `ADI 7.231 MC` -> `adi-7231`)."""
    if classe and numero:
        num_limpo = re.sub(r'\D+', '', str(numero))
        if num_limpo:
            return f'{_slugificar(classe)}-{num_limpo}'
    m = re.match(
        r'^\s*(Súmula\s+Vinculante|Súmula|[A-Z][A-Za-z]{1,6})\s+([0-9][0-9.]*)',
        titulo,
        re.IGNORECASE,
    )
    if m:
        cl = m.group(1).strip().lower()
        num = re.sub(r'\D+', '', m.group(2))
        if cl == 'súmula vinculante':
            return f'sv-{num}'
        if cl == 'súmula':
            return f'sumula-{num}'
        return f'{_slugificar(cl)}-{num}'
    return _slugificar(titulo or 'desconhecido')


def gerar_chave_candidato(fonte: str, *partes: str) -> str:
    """Gera chave determinística e idempotente para `vigilancia_candidatos.chave`."""
    base = '|'.join([fonte, *[_slugificar(p) for p in partes if p]])
    if len(base) <= 120:
        return base
    digito = hashlib.sha256(base.encode('utf-8')).hexdigest()[:12]
    return f'{base[:100]}-{digito}'


def _normalizar_par_token(par_raw: str) -> str:
    up = par_raw.upper()
    if up in {'UNICO', '0', '00000'}:
        return 'unico'
    return up.lstrip('0') or 'unico'


def _normalizar_inc_token(inc_raw: str) -> str | None:
    up = inc_raw.upper()
    if up.isdigit():
        num_inc = int(up)
        if 1 <= num_inc <= 399:
            return inteiro_para_romano(num_inc)
        return None
    return up


def _extrair_refs_de_trecho(
    trecho: str,
    *,
    eh_adct: bool,
    vistas: set[tuple[bool, str, str | None, str | None, str | None]],
    refs: list[ReferenciaCF],
) -> None:
    artigo: str | None = None
    paragrafo: str | None = None
    inciso: str | None = None
    alinea: str | None = None
    pendente = False
    bruto_compacto = re.sub(r'\s+', ' ', trecho).strip()

    def _emitir() -> None:
        nonlocal pendente
        if not pendente or not artigo:
            return
        assinatura = (eh_adct, artigo, paragrafo, inciso, alinea)
        if assinatura not in vistas:
            vistas.add(assinatura)
            refs.append(
                ReferenciaCF(
                    adct=eh_adct,
                    artigo=artigo,
                    paragrafo=paragrafo,
                    inciso=inciso,
                    alinea=alinea,
                    texto_bruto=bruto_compacto,
                )
            )
        pendente = False

    for m in RE_TOKEN_DISP.finditer(trecho):
        tipo = m.group('tipo').upper()
        valor = m.group('valor')
        if tipo == 'ART':
            _emitir()
            artigo = valor.upper().lstrip('0') or '0'
            paragrafo = None
            inciso = None
            alinea = None
            pendente = True
        elif tipo == 'PAR' and artigo:
            if paragrafo is not None or inciso is not None or alinea is not None:
                _emitir()
            paragrafo = _normalizar_par_token(valor)
            inciso = None
            alinea = None
            pendente = True
        elif tipo == 'INC' and artigo:
            if inciso is not None or alinea is not None:
                _emitir()
            inciso = _normalizar_inc_token(valor)
            alinea = None
            pendente = True
        elif tipo == 'LET' and artigo:
            if alinea is not None:
                _emitir()
            alinea = valor.lower()
            pendente = True

    _emitir()


def extrair_referencias_cf(legislacao_citada: str | list[str] | None) -> list[ReferenciaCF]:
    """Extrai referências determinísticas `CF-1988 ART/PAR/INC/LET` da legislação citada."""
    if not legislacao_citada:
        return []

    if isinstance(legislacao_citada, list):
        blocos = [str(item) for item in legislacao_citada if item]
    else:
        bruto = str(legislacao_citada)
        if re.search(r'\bLEG-[A-Z]+\b', bruto, re.IGNORECASE):
            blocos = [
                b for b in re.split(r'(?=\bLEG-[A-Z]+\b)', bruto, flags=re.IGNORECASE) if b.strip()
            ]
        else:
            blocos = re.split(r'[\r\n;]+', bruto)

    refs: list[ReferenciaCF] = []
    vistas: set[tuple[bool, str, str | None, str | None, str | None]] = set()

    for bloco in blocos:
        # 1. Formato real multilinha da API do STF (`LEG-FED CF ANO-1988 ... CF-1988`)
        if re.search(r'\bLEG-FED\s+(?:CF|ADCT)\s+ANO-1988\b', bloco, re.IGNORECASE):
            eh_adct = bool(RE_ADCT.search(bloco))
            _extrair_refs_de_trecho(bloco, eh_adct=eh_adct, vistas=vistas, refs=refs)
            continue

        # 2. Formato compacto em linha (`CF-1988 ART-00005 INC-00055`)
        for linha in re.split(r'[\r\n;]+', bloco):
            for m_bloco in RE_BLOCO_CF.finditer(linha):
                trecho = m_bloco.group(0).strip()
                eh_adct = bool(RE_ADCT.search(trecho))
                _extrair_refs_de_trecho(trecho, eh_adct=eh_adct, vistas=vistas, refs=refs)

    return refs


def _buscar_por_slug(db: sqlite3.Connection, slug: str) -> sqlite3.Row | None:
    return db.execute(
        'SELECT id, secao_id, ordem, tipo_no, slug, rotulo FROM dispositivos WHERE slug = ?',
        (slug,),
    ).fetchone()


def _buscar_alinea_subsequente(
    db: sqlite3.Connection,
    no_ancora: sqlite3.Row,
    alinea: str,
) -> sqlite3.Row | None:
    """Resolve alínea quando a captura oficial do STF achatou `pai_id` no artigo."""
    rotulo_esperado = f'Alínea {alinea.lower()}'
    rows = db.execute(
        """
        SELECT id, secao_id, ordem, tipo_no, slug, rotulo
        FROM dispositivos
        WHERE secao_id = ? AND ordem > ?
        ORDER BY ordem
        LIMIT 80
        """,
        (no_ancora['secao_id'], no_ancora['ordem']),
    ).fetchall()
    for r in rows:
        if r['tipo_no'] == 'alinea' and r['rotulo'].lower() == rotulo_esperado.lower():
            return r
        if r['tipo_no'] in {'artigo', 'capitulo', 'secao', 'subsecao', 'titulo', 'adct'}:
            break
        if no_ancora['tipo_no'] == 'inciso' and r['tipo_no'] in {'inciso', 'paragrafo'}:
            break
        if no_ancora['tipo_no'] == 'paragrafo' and r['tipo_no'] == 'paragrafo':
            break
    return None


def _artigo_tem_filhos(db: sqlite3.Connection, artigo_id: str) -> bool:
    row = db.execute(
        'SELECT 1 FROM dispositivos WHERE pai_id = ? LIMIT 1',
        (artigo_id,),
    ).fetchone()
    return row is not None


def resolver_dispositivo_cf(
    db: sqlite3.Connection,
    ref: ReferenciaCF,
) -> tuple[str | None, bool]:
    """Resolve `ReferenciaCF` para `(dispositivo_id, precisa_granularidade)`.

    Retorna `(None, True)` se nem o artigo base existir no banco.
    """
    prefixo = 'adct-' if ref.adct else ''
    art_slug = f'{prefixo}art-{_slugificar(ref.artigo)}'
    no_art = _buscar_por_slug(db, art_slug)
    if no_art is None:
        return None, True

    partes_sub: list[str] = []
    if ref.paragrafo:
        par_slug = 'par-unico' if ref.paragrafo == 'unico' else f'par-{_slugificar(ref.paragrafo)}'
        partes_sub.append(par_slug)
    if ref.inciso:
        partes_sub.append(f'inc-{_slugificar(ref.inciso)}')
    if ref.alinea:
        partes_sub.append(f'al-{_slugificar(ref.alinea)}')

    if not partes_sub:
        return str(no_art['id']), _artigo_tem_filhos(db, str(no_art['id']))

    # 1. Tenta slug completo direto (e ordem alternativa inc + par)
    candidatos_slug = [f'{art_slug}-{"-".join(partes_sub)}']
    if ref.paragrafo and ref.inciso:
        par_slug = 'par-unico' if ref.paragrafo == 'unico' else f'par-{_slugificar(ref.paragrafo)}'
        inc_slug = f'inc-{_slugificar(ref.inciso)}'
        alt = [inc_slug, par_slug]
        if ref.alinea:
            alt.append(f'al-{_slugificar(ref.alinea)}')
        candidatos_slug.append(f'{art_slug}-{"-".join(alt)}')

    for slug_tentativa in candidatos_slug:
        achado = _buscar_por_slug(db, slug_tentativa)
        if achado is not None:
            return str(achado['id']), False

    # 2. Se há alínea, tenta localizar o nó pai (inciso/parágrafo) e buscar a alínea subsequente
    if ref.alinea:
        ancora = no_art
        sem_alinea = [p for p in partes_sub if not p.startswith('al-')]
        if sem_alinea:
            ancora_achada = _buscar_por_slug(db, f'{art_slug}-{"-".join(sem_alinea)}')
            if ancora_achada is not None:
                ancora = ancora_achada
        no_al = _buscar_alinea_subsequente(db, ancora, ref.alinea)
        if no_al is not None:
            return str(no_al['id']), False

    # 3. Fallback determinístico para o nível intermediário mais específico ou artigo raiz
    if ref.paragrafo and ref.inciso:
        par_suf = 'par-unico' if ref.paragrafo == 'unico' else f'par-{_slugificar(ref.paragrafo)}'
        for parcial in (
            f'{art_slug}-inc-{_slugificar(ref.inciso)}',
            f'{art_slug}-{par_suf}',
        ):
            achado = _buscar_por_slug(db, parcial)
            if achado is not None:
                return str(achado['id']), True

    return str(no_art['id']), True


def obter_ultimo_cursor(fonte: str, caminho_banco: Path | None = None) -> str | None:
    """Retorna o cursor da última execução com cursor válido para `fonte`."""
    with conectar(caminho_banco, somente_leitura=True) as db:
        row = db.execute(
            """
            SELECT cursor
            FROM vigilancia_execucoes
            WHERE fonte = ? AND cursor IS NOT NULL AND estado IN ('ok', 'parcial')
            ORDER BY id DESC
            LIMIT 1
            """,
            (fonte,),
        ).fetchone()
    return str(row['cursor']) if row and row['cursor'] else None


def gravar_candidatos_e_execucao(
    *,
    fonte: str,
    candidatos: list[CandidatoVigilancia],
    estado: str,
    cursor_anterior: str | None,
    cursor_novo: str | None,
    coletados: int,
    erro: str | None = None,
    caminho_banco: Path | None = None,
    iniciada_em: str | None = None,
) -> ResultadoFonte:
    """Grava candidatos inéditos em `vigilancia_candidatos` e log em `vigilancia_execucoes`.

    Garantia inviolável: NUNCA modifica `julgados`, `vinculos` ou `fontes_julgado`.
    """
    agora = dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat()
    inicio = iniciada_em or agora
    novos = 0
    ignorados_existentes = 0

    with conectar(caminho_banco, escrita=True) as db:
        for cand in candidatos:
            # Evita poluir a fila com julgados já publicados no mesmo dispositivo
            if cand.dispositivo_id_sugerido and cand.julgado_id_esperado:
                ja_publicado = db.execute(
                    """
                    SELECT 1
                    FROM vinculos
                    WHERE dispositivo_id = ? AND julgado_id = ?
                    LIMIT 1
                    """,
                    (cand.dispositivo_id_sugerido, cand.julgado_id_esperado),
                ).fetchone()
                if ja_publicado is not None:
                    ignorados_existentes += 1
                    continue

            existente = db.execute(
                'SELECT estado FROM vigilancia_candidatos WHERE chave = ?',
                (cand.chave,),
            ).fetchone()
            if existente is not None:
                ignorados_existentes += 1
                continue

            db.execute(
                """
                INSERT INTO vigilancia_candidatos (
                    chave, fonte, processo_chave, dispositivo_id_sugerido,
                    precisa_granularidade, prioridade, estado, dados_json,
                    coletado_em, atualizado_em
                )
                VALUES (?, ?, ?, ?, ?, ?, 'pendente', ?, ?, ?)
                """,
                (
                    cand.chave,
                    cand.fonte,
                    cand.processo_chave,
                    cand.dispositivo_id_sugerido,
                    1 if cand.precisa_granularidade else 0,
                    cand.prioridade,
                    json.dumps(cand.dados, ensure_ascii=False, sort_keys=True),
                    agora,
                    agora,
                ),
            )
            novos += 1

        cursor_efetivo = cursor_novo if estado in {'ok', 'parcial'} else cursor_anterior
        db.execute(
            """
            INSERT INTO vigilancia_execucoes (
                fonte, iniciada_em, concluida_em, estado, cursor, coletados, novos, erro
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (fonte, inicio, agora, estado, cursor_efetivo, coletados, novos, erro),
        )

    return ResultadoFonte(
        fonte=fonte,
        estado=estado,
        coletados=coletados,
        novos=novos,
        ignorados_existentes=ignorados_existentes,
        cursor_anterior=cursor_anterior,
        cursor_novo=cursor_efetivo,
        erro=erro,
    )
