"""Enriquecimento determinístico offline de julgados com espelhos oficiais do STF (S7.2).

Cruza exclusivamente arquivos públicos oficiais do STF:
- `busca-espelhos-ac-stf.json`: redator para o acórdão (`relator_acordao_nome`),
  link de acompanhamento processual (`acompanhamento_processual_url`),
  inteiro teor (`inteiro_teor_url`) e datas normalizadas (`julgamento_data`, `publicacao_data`).
- `alternativas-pdfs-confirmadas-stf.json`: mapeamento de URLs antigas para registros `sjur*`.
- `acordaos-complementares-stf.json`: links e datas complementares de acórdãos oficiais.
"""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .db import caminho_banco_padrao, conectar

RE_SJUR = re.compile(r'sjur\d+', re.IGNORECASE)
RE_DATA_ISO = re.compile(r'^(\d{4})-(\d{2})-(\d{2})$')
PREPOSICOES_NOME = {'de', 'da', 'do', 'dos', 'das', 'e'}


def _normalizar_texto_chave(valor: str) -> str:
    sem_acento = ''.join(
        ch for ch in unicodedata.normalize('NFKD', valor or '') if not unicodedata.combining(ch)
    )
    return re.sub(r'[^A-Z0-9]', '', sem_acento.upper())


def _eh_url_stf_valida(url: str | None) -> bool:
    if not url:
        return False
    parsed = urlparse(url.strip())
    host = (parsed.hostname or '').lower()
    return parsed.scheme == 'https' and (host == 'stf.jus.br' or host.endswith('.stf.jus.br'))


def formatar_nome_ministro(nome_bruto: str | None) -> str | None:
    """Converte nome em caixa alta do espelho STF para o padrão editorial `Min. Nome Sobrenome`."""
    if not nome_bruto:
        return None
    limpo = re.sub(r'\s+', ' ', nome_bruto).strip()
    if not limpo:
        return None
    sem_prefixo = re.sub(r'^(?:Min\.?|Ministr[oa])\s+', '', limpo, flags=re.IGNORECASE).strip()
    if not sem_prefixo:
        return None

    palavras = sem_prefixo.split(' ')
    formatadas: list[str] = []
    for idx, palavra in enumerate(palavras):
        low = palavra.lower()
        if idx > 0 and low in PREPOSICOES_NOME:
            formatadas.append(low)
        else:
            formatadas.append(low.capitalize())
    return f'Min. {" ".join(formatadas)}'


def _formatar_data_publicacao_br(data_iso: str) -> str | None:
    m = RE_DATA_ISO.match((data_iso or '').strip())
    if not m:
        return None
    return f'{m.group(3)}/{m.group(2)}/{m.group(1)}'


def _carregar_json(caminho: Path | None) -> Any:
    if caminho is None or not caminho.is_file():
        return None
    return json.loads(caminho.read_text(encoding='utf-8'))


def enriquecer_banco_com_espelhos(
    caminho_banco: Path,
    *,
    caminho_espelhos: Path,
    caminho_alt_pdfs: Path | None = None,
    caminho_complementares: Path | None = None,
) -> dict[str, int]:
    """Enriquece o SQLite v4 com metadados e links oficiais dos espelhos do STF.

    Operação idempotente: nunca sobrescreve dados já existentes nem cria links duplicados.
    """
    espelhos_bruto = _carregar_json(caminho_espelhos)
    if not isinstance(espelhos_bruto, dict):
        raise ValueError(f'Arquivo de espelhos inválido ou ausente: {caminho_espelhos}')
    espelhos_raw = espelhos_bruto.get('documentos', espelhos_bruto)
    espelhos: dict[str, dict[str, Any]] = {
        str(k).lower(): v for k, v in espelhos_raw.items() if isinstance(v, dict)
    }

    alt_pdfs_raw = _carregar_json(caminho_alt_pdfs)
    alt_por_url: dict[str, dict[str, Any]] = {}
    if isinstance(alt_pdfs_raw, dict):
        for v in alt_pdfs_raw.values():
            if isinstance(v, dict) and v.get('url_anterior'):
                alt_por_url[str(v['url_anterior']).strip()] = v

    comp_raw = _carregar_json(caminho_complementares)
    comp_por_sjur: dict[str, dict[str, Any]] = {}
    comp_por_proc_data: dict[tuple[str, str], list[dict[str, Any]]] = {}
    if isinstance(comp_raw, dict):
        for v in comp_raw.values():
            if not isinstance(v, dict):
                continue
            sid = str(v.get('id') or '').lower().strip()
            if sid:
                comp_por_sjur[sid] = v
            proc = _normalizar_texto_chave(str(v.get('referencia') or ''))
            dt = str(v.get('data_julgamento') or '').strip()
            if proc and dt:
                comp_por_proc_data.setdefault((proc, dt), []).append(v)

    espelhos_por_proc_data: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for d in espelhos.values():
        proc = _normalizar_texto_chave(
            str(d.get('processo_codigo_completo') or d.get('titulo') or '')
        )
        dt = str(d.get('julgamento_data') or '').strip()
        if proc and dt:
            espelhos_por_proc_data.setdefault((proc, dt), []).append(d)

    stats = {
        'julgados_analisados': 0,
        'julgados_casados': 0,
        'redatores_atualizados': 0,
        'datas_julgamento_recuperadas': 0,
        'datas_publicacao_recuperadas': 0,
        'links_acompanhamento_inseridos': 0,
        'links_inteiro_teor_inseridos': 0,
    }

    with conectar(caminho_banco, escrita=True) as db:
        julgados = db.execute(
            """
            SELECT id_canonico, titulo, classe, numero, relator, relator_acordao,
                   data_julgamento, data_publicacao, ano
            FROM julgados
            """
        ).fetchall()
        fontes = db.execute(
            """
            SELECT julgado_id, tipo_destino, url, url_original
            FROM fontes_julgado
            """
        ).fetchall()

        urls_por_julgado: dict[str, list[str]] = {}
        tipos_por_julgado: dict[str, set[str]] = {}
        for f in fontes:
            jid = str(f['julgado_id'])
            tipos_por_julgado.setdefault(jid, set()).add(str(f['tipo_destino'] or ''))
            if f['url']:
                urls_por_julgado.setdefault(jid, []).append(str(f['url']))
            if f['url_original']:
                urls_por_julgado.setdefault(jid, []).append(str(f['url_original']))

        for j in julgados:
            stats['julgados_analisados'] += 1
            jid = str(j['id_canonico'])
            urls = urls_por_julgado.get(jid, [])
            urls_set = set(urls)
            tipos_existentes = tipos_por_julgado.get(jid, set())

            espelho: dict[str, Any] | None = None
            sjur_id: str | None = None

            # 1. Casamento direto por sjur em qualquer URL oficial do julgado
            for u in urls:
                for match in RE_SJUR.findall(u):
                    cand_sjur = match.lower()
                    if cand_sjur in espelhos:
                        espelho = espelhos[cand_sjur]
                        sjur_id = cand_sjur
                        break
                if espelho is not None:
                    break

            # 2. Casamento via tabela de URLs antigas confirmadas -> registro sjur
            if espelho is None:
                for u in urls:
                    alt = alt_por_url.get(u)
                    if not alt:
                        continue
                    cand_sjur = str(alt.get('registro') or '').lower().strip()
                    if cand_sjur in espelhos:
                        espelho = espelhos[cand_sjur]
                        sjur_id = cand_sjur
                        break

            # 3. Casamento único por (processo normalizado, data_julgamento)
            proc_norm = _normalizar_texto_chave(
                str(j['titulo'] or f'{j["classe"] or ""}{j["numero"] or ""}')
            )
            dt_atual = str(j['data_julgamento'] or '').strip()
            if espelho is None and proc_norm and dt_atual:
                cands = espelhos_por_proc_data.get((proc_norm, dt_atual), [])
                if len(cands) == 1:
                    espelho = cands[0]
                    sjur_id = str(espelho.get('id') or '').lower().strip() or None

            comp: dict[str, Any] | None = None
            if sjur_id and sjur_id in comp_por_sjur:
                comp = comp_por_sjur[sjur_id]
            elif proc_norm and dt_atual:
                cands_comp = comp_por_proc_data.get((proc_norm, dt_atual), [])
                if len(cands_comp) == 1:
                    comp = cands_comp[0]

            if espelho is None and comp is None:
                continue

            stats['julgados_casados'] += 1

            # Redator para o acórdão (somente quando distinto do relator principal)
            if espelho is not None and not j['relator_acordao']:
                redator_fmt = formatar_nome_ministro(espelho.get('relator_acordao_nome'))
                if redator_fmt:
                    rel_atual_norm = _normalizar_texto_chave(str(j['relator'] or ''))
                    red_norm = _normalizar_texto_chave(redator_fmt)
                    if not rel_atual_norm or red_norm != rel_atual_norm:
                        db.execute(
                            'UPDATE julgados SET relator_acordao = ? WHERE id_canonico = ?',
                            (redator_fmt, jid),
                        )
                        stats['redatores_atualizados'] += 1

            # Recuperação de data_julgamento / ano (apenas se ausente)
            if not j['data_julgamento']:
                dt_iso = str(
                    (espelho or {}).get('julgamento_data')
                    or (comp or {}).get('data_julgamento')
                    or ''
                ).strip()
                m_dt = RE_DATA_ISO.match(dt_iso)
                if m_dt:
                    ano_rec = int(m_dt.group(1))
                    db.execute(
                        """
                        UPDATE julgados
                        SET data_julgamento = ?, ano = COALESCE(ano, ?)
                        WHERE id_canonico = ?
                        """,
                        (dt_iso, ano_rec, jid),
                    )
                    stats['datas_julgamento_recuperadas'] += 1

            # Recuperação de data_publicacao (apenas se ausente)
            if not j['data_publicacao']:
                pub_iso = str(
                    (espelho or {}).get('publicacao_data')
                    or (comp or {}).get('data_publicacao')
                    or ''
                ).strip()
                pub_br = _formatar_data_publicacao_br(pub_iso)
                if pub_br:
                    db.execute(
                        'UPDATE julgados SET data_publicacao = ? WHERE id_canonico = ?',
                        (f'DJe {pub_br}', jid),
                    )
                    stats['datas_publicacao_recuperadas'] += 1

            # Link oficial de acompanhamento processual
            acomp_url = str((espelho or {}).get('acompanhamento_processual_url') or '').strip()
            if (
                _eh_url_stf_valida(acomp_url)
                and 'andamento_processual' not in tipos_existentes
                and acomp_url not in urls_set
            ):
                cur = db.execute(
                    """
                    INSERT OR IGNORE INTO fontes_julgado (
                        julgado_id, texto, rotulo, tipo_destino, url, url_original, conferencia_ata
                    )
                    VALUES (?, ?, ?, ?, ?, NULL, NULL)
                    """,
                    (
                        jid,
                        str(j['titulo']),
                        'Acompanhamento processual',
                        'andamento_processual',
                        acomp_url,
                    ),
                )
                if cur.rowcount > 0:
                    stats['links_acompanhamento_inseridos'] += 1
                    urls_set.add(acomp_url)
                    tipos_existentes.add('andamento_processual')

            # Link oficial de inteiro teor (apenas se o julgado ainda não tiver PDF/RTJ)
            it_url = str(
                (espelho or {}).get('inteiro_teor_url')
                or (comp or {}).get('url_inteiro_teor')
                or ''
            ).strip()
            ja_tem_inteiro_teor = bool(
                tipos_existentes
                & {
                    'inteiro_teor_pdf',
                    'inteiro_teor_rtj',
                    'inteiro_teor_listado',
                    'inteiro_teor_decisao_monocratica',
                }
            )
            if _eh_url_stf_valida(it_url) and not ja_tem_inteiro_teor and it_url not in urls_set:
                cur = db.execute(
                    """
                    INSERT OR IGNORE INTO fontes_julgado (
                        julgado_id, texto, rotulo, tipo_destino, url, url_original, conferencia_ata
                    )
                    VALUES (?, ?, ?, ?, ?, NULL, NULL)
                    """,
                    (
                        jid,
                        str(j['titulo']),
                        'Inteiro teor (PDF)',
                        'inteiro_teor_pdf',
                        it_url,
                    ),
                )
                if cur.rowcount > 0:
                    stats['links_inteiro_teor_inseridos'] += 1
                    urls_set.add(it_url)
                    tipos_existentes.add('inteiro_teor_pdf')

    return stats


def _main() -> int:
    parser = argparse.ArgumentParser(
        description='Enriquece o SQLite com metadados oficiais dos espelhos do STF (S7.2).'
    )
    parser.add_argument(
        '--db',
        type=Path,
        default=caminho_banco_padrao(),
        help='Caminho do banco SQLite (padrão: CONSTITUICAO_DB ou instance/cf-stf.sqlite3).',
    )
    parser.add_argument(
        '--espelhos',
        type=Path,
        required=True,
        help='Caminho de busca-espelhos-ac-stf.json.',
    )
    parser.add_argument(
        '--alt-pdfs',
        type=Path,
        default=None,
        help='Caminho opcional de alternativas-pdfs-confirmadas-stf.json.',
    )
    parser.add_argument(
        '--complementares',
        type=Path,
        default=None,
        help='Caminho opcional de acordaos-complementares-stf.json.',
    )
    args = parser.parse_args()
    resumo = enriquecer_banco_com_espelhos(
        args.db,
        caminho_espelhos=args.espelhos,
        caminho_alt_pdfs=args.alt_pdfs,
        caminho_complementares=args.complementares,
    )
    print(json.dumps(resumo, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(_main())
