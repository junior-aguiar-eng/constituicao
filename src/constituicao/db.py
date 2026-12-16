"""Schema SQLite + FTS5, versionamento, migração e conexões do projeto Constituição e o Supremo."""

from __future__ import annotations

import os
import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

from . import SCHEMA_VERSION

RAIZ_PADRAO = Path(__file__).resolve().parents[2]

RE_BLOCO_EC = re.compile(
    r'\(([^)]*(?:ECR|EC|Emenda\s+Constitucional)[^)]*)\)',
    re.IGNORECASE,
)
RE_NUM_EC = re.compile(
    r'(ECR|EC|Emenda\s+Constitucional(?:\s+de\s+Revisão)?)\s*(?:n[º°.]?\s*)?(\d+)\s*/\s*(\d{4})',
    re.IGNORECASE,
)


class SchemaIncompativelError(RuntimeError):
    """Lançada quando o banco SQLite pertence a outra versão de schema."""


SCHEMA_V2_EXTRA_SQL = """
CREATE TABLE IF NOT EXISTS marcos_emenda (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dispositivo_id TEXT NOT NULL REFERENCES dispositivos(id),
    numero INTEGER NOT NULL,
    ano INTEGER NOT NULL,
    rotulo TEXT NOT NULL,
    acao TEXT NOT NULL,
    texto_original TEXT NOT NULL,
    UNIQUE(dispositivo_id, rotulo)
);

CREATE TABLE IF NOT EXISTS verificacao_links (
    fonte_id INTEGER PRIMARY KEY REFERENCES fontes_julgado(id) ON DELETE CASCADE,
    estado TEXT NOT NULL,
    status_http INTEGER,
    verificado_em TEXT NOT NULL,
    erro TEXT
);

CREATE INDEX IF NOT EXISTS idx_marcos_emenda_disp ON marcos_emenda(dispositivo_id, ano, numero);
CREATE INDEX IF NOT EXISTS idx_verificacao_links_estado ON verificacao_links(estado, verificado_em);
"""

SCHEMA_V3_EXTRA_SQL = """
CREATE TABLE IF NOT EXISTS remissoes_internas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    origem_id TEXT NOT NULL REFERENCES dispositivos(id) ON DELETE CASCADE,
    destino_id TEXT NOT NULL REFERENCES dispositivos(id) ON DELETE CASCADE,
    trecho_citado TEXT NOT NULL,
    UNIQUE(origem_id, destino_id)
);

CREATE INDEX IF NOT EXISTS idx_remissoes_origem ON remissoes_internas(origem_id);
CREATE INDEX IF NOT EXISTS idx_remissoes_destino ON remissoes_internas(destino_id);
"""

RE_ART_CABECALHO = re.compile(r'^\s*Art\.?\s*\d+[º°]?(?:-[A-Z])?\b', re.IGNORECASE)
RE_ART_NUM_ROTULO = re.compile(r'Art\.?\s*(\d+)[º°]?(?:-([A-Z]))?', re.IGNORECASE)
RE_REMISSAO_ART = re.compile(
    r'\b(arts?\.?\s*\d+[º°]?(?:-[A-Z])?(?:\s*(?:,|e)\s*\d+[º°]?(?:-[A-Z])?)*)',
    re.IGNORECASE,
)
RE_NUM_NA_REMISSAO = re.compile(r'(\d+)[º°]?(?:-([A-Z]))?', re.IGNORECASE)
RE_LEI_EXTERNA_POS = re.compile(
    r'^\s*(?:,\s*[^.;]{0,35})?\s*(?:da|do|de)\s+'
    r'(?:Lei|Decreto|C[óo]digo|Emenda|Medida\s+Provis[óo]ria|Resolu[çc][ãa]o|Ato\s+Institucional)',
    re.IGNORECASE,
)

SCHEMA_SQL = (
    """
CREATE TABLE IF NOT EXISTS secoes (
    id TEXT PRIMARY KEY,
    item_id TEXT UNIQUE NOT NULL,
    ordem INTEGER NOT NULL,
    rotulo TEXT NOT NULL,
    rotulo_curto TEXT NOT NULL,
    faixa TEXT NOT NULL,
    total_dispositivos INTEGER NOT NULL DEFAULT 0,
    com_julgados INTEGER NOT NULL DEFAULT 0,
    total_julgados INTEGER NOT NULL DEFAULT 0,
    total_vinculantes INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS dispositivos (
    id TEXT PRIMARY KEY,
    secao_id TEXT NOT NULL REFERENCES secoes(id),
    pai_id TEXT REFERENCES dispositivos(id),
    ordem INTEGER NOT NULL,
    tipo_no TEXT NOT NULL,
    slug TEXT UNIQUE NOT NULL,
    rotulo TEXT NOT NULL,
    rotulo_completo TEXT NOT NULL,
    texto TEXT NOT NULL,
    total_julgados INTEGER NOT NULL DEFAULT 0,
    total_vinculantes INTEGER NOT NULL DEFAULT 0,
    ano_min INTEGER,
    ano_max INTEGER
);

CREATE TABLE IF NOT EXISTS julgados (
    id_canonico TEXT PRIMARY KEY,
    titulo TEXT NOT NULL,
    classe TEXT,
    numero TEXT,
    tema_rg TEXT,
    orgao TEXT,
    relator TEXT,
    relator_acordao TEXT,
    data_julgamento TEXT,
    data_publicacao TEXT,
    ano INTEGER,
    tipo_ato TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vinculos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dispositivo_id TEXT NOT NULL REFERENCES dispositivos(id),
    julgado_id TEXT NOT NULL REFERENCES julgados(id_canonico),
    ordem INTEGER NOT NULL,
    categoria_stf TEXT NOT NULL,
    cat_curto TEXT NOT NULL,
    vinculante INTEGER NOT NULL,
    sintese TEXT NOT NULL,
    citacao TEXT NOT NULL,
    mesmo_sentido TEXT,
    divergencia_data TEXT,
    origem TEXT NOT NULL DEFAULT 'captura_stf',
    UNIQUE(dispositivo_id, julgado_id, categoria_stf)
);

CREATE TABLE IF NOT EXISTS fontes_julgado (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    julgado_id TEXT NOT NULL REFERENCES julgados(id_canonico),
    texto TEXT NOT NULL,
    rotulo TEXT NOT NULL,
    tipo_destino TEXT NOT NULL,
    url TEXT NOT NULL,
    url_original TEXT,
    conferencia_ata TEXT,
    UNIQUE(julgado_id, url)
);

CREATE TABLE IF NOT EXISTS anomalias_ingestao (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dispositivo_id TEXT NOT NULL REFERENCES dispositivos(id),
    categoria_stf TEXT NOT NULL,
    tipo TEXT NOT NULL,
    valor_bruto TEXT NOT NULL,
    trecho TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS fts_dispositivos USING fts5(
    dispositivo_id UNINDEXED,
    secao_id UNINDEXED,
    rotulo_completo,
    texto,
    tokenize='unicode61 remove_diacritics 2'
);

CREATE VIRTUAL TABLE IF NOT EXISTS fts_julgados USING fts5(
    vinculo_id UNINDEXED,
    dispositivo_id UNINDEXED,
    secao_id UNINDEXED,
    julgado_id UNINDEXED,
    titulo,
    tema_rg,
    relator,
    sintese,
    citacao,
    tokenize='unicode61 remove_diacritics 2'
);

-- Tabelas de vigilância determinística e revisão editorial (E3/E4)
CREATE TABLE IF NOT EXISTS vigilancia_execucoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    fonte TEXT NOT NULL,
    iniciada_em TEXT NOT NULL,
    concluida_em TEXT,
    estado TEXT NOT NULL,
    cursor TEXT,
    coletados INTEGER NOT NULL DEFAULT 0,
    novos INTEGER NOT NULL DEFAULT 0,
    erro TEXT
);

CREATE TABLE IF NOT EXISTS vigilancia_hashes (
    item_id TEXT PRIMARY KEY REFERENCES dispositivos(id),
    hash_conteudo TEXT NOT NULL,
    atualizado_em TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vigilancia_candidatos (
    chave TEXT PRIMARY KEY,
    fonte TEXT NOT NULL,
    processo_chave TEXT,
    dispositivo_id_sugerido TEXT REFERENCES dispositivos(id),
    precisa_granularidade INTEGER NOT NULL DEFAULT 0,
    prioridade TEXT NOT NULL,
    estado TEXT NOT NULL DEFAULT 'pendente',
    dados_json TEXT NOT NULL,
    coletado_em TEXT NOT NULL,
    atualizado_em TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vigilancia_revisoes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    candidato_chave TEXT NOT NULL REFERENCES vigilancia_candidatos(chave),
    decisao TEXT NOT NULL,
    dispositivo_id_final TEXT REFERENCES dispositivos(id),
    revisor TEXT NOT NULL,
    motivo TEXT,
    snapshot_json TEXT NOT NULL,
    realizada_em TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_dispositivos_secao_ordem ON dispositivos(secao_id, ordem);
CREATE INDEX IF NOT EXISTS idx_dispositivos_pai ON dispositivos(pai_id);
CREATE INDEX IF NOT EXISTS idx_vinculos_dispositivo ON vinculos(dispositivo_id, vinculante, ordem);
CREATE INDEX IF NOT EXISTS idx_vinculos_julgado ON vinculos(julgado_id);
CREATE INDEX IF NOT EXISTS idx_fontes_julgado ON fontes_julgado(julgado_id);
CREATE INDEX IF NOT EXISTS idx_vigilancia_candidatos_estado
    ON vigilancia_candidatos(estado, prioridade);
"""
    + SCHEMA_V2_EXTRA_SQL
    + SCHEMA_V3_EXTRA_SQL
)


def extrair_marcos_emenda(texto: str) -> list[dict[str, object]]:
    """Extrai marcos históricos de Emendas Constitucionais (`EC 103/2019`, `ECR 1/1994`)."""
    encontrados: list[dict[str, object]] = []
    vistos: set[str] = set()

    for trecho in RE_BLOCO_EC.findall(texto):
        trecho_limpo = re.sub(r'\s+', ' ', trecho).strip()
        trecho_low = trecho_limpo.lower()
        if 'incluíd' in trecho_low or 'acrescid' in trecho_low:
            acao = 'incluido'
        elif 'revogad' in trecho_low:
            acao = 'revogado'
        elif 'redação' in trecho_low or 'alterad' in trecho_low or 'renumerad' in trecho_low:
            acao = 'alterado'
        else:
            acao = 'referencia'

        for prefixo_raw, num_s, ano_s in RE_NUM_EC.findall(trecho_limpo):
            eh_revisao = 'revisão' in prefixo_raw.lower() or prefixo_raw.upper() == 'ECR'
            sigla = 'ECR' if eh_revisao else 'EC'
            numero = int(num_s)
            ano = int(ano_s)
            rotulo = f'{sigla} {numero}/{ano}'
            if rotulo in vistos:
                continue
            vistos.add(rotulo)
            encontrados.append(
                {
                    'numero': numero,
                    'ano': ano,
                    'rotulo': rotulo,
                    'acao': acao,
                    'texto_original': trecho_limpo,
                }
            )
    encontrados.sort(key=lambda m: (int(m['ano']), int(m['numero'])))
    return encontrados


def _chave_artigo(numero: str, sufixo: str | None = None) -> str:
    base = str(int(numero))
    return f'{base}-{sufixo.lower()}' if sufixo else base


def extrair_remissoes_internas(
    dispositivos: list[dict[str, object]],
) -> list[tuple[str, str, str]]:
    """Extrai remissões internas explícitas da própria CF/88 (100% determinístico).

    Retorna tuplas únicas `(origem_id, destino_id, trecho_citado)` sem auto-referências
    e ignorando citações a artigos de leis/emendas externas.
    """
    artigos_cf: dict[str, str] = {}
    artigos_adct: dict[str, str] = {}

    for d in dispositivos:
        if str(d.get('tipo_no') or '') != 'artigo':
            continue
        fonte_rotulo = str(d.get('rotulo') or d.get('texto') or '')
        m = RE_ART_NUM_ROTULO.search(fonte_rotulo)
        if not m:
            continue
        chave = _chave_artigo(m.group(1), m.group(2))
        if str(d.get('secao_id') or '') == 'adct':
            artigos_adct.setdefault(chave, str(d['id']))
        else:
            artigos_cf.setdefault(chave, str(d['id']))

    remissoes: list[tuple[str, str, str]] = []
    vistos: set[tuple[str, str]] = set()

    for d in dispositivos:
        origem_id = str(d['id'])
        secao_origem = str(d.get('secao_id') or '')
        texto = str(d.get('texto') or '')
        if not texto:
            continue
        # Remove o próprio cabeçalho "Art. Nº" para não gerar auto-remissão
        corpo = RE_ART_CABECALHO.sub('', texto, count=1)
        # Remove parênteses de Emendas Constitucionais (ex.: "Redação dada pela EC...")
        corpo = RE_BLOCO_EC.sub(' ', corpo)

        for match in RE_REMISSAO_ART.finditer(corpo):
            trecho = re.sub(r'\s+', ' ', match.group(1)).strip()
            cauda = corpo[match.end() : match.end() + 70]
            if RE_LEI_EXTERNA_POS.search(cauda):
                continue
            eh_adct_explicit = bool(
                re.search(r'^\s*(?:do\s+)?(?:ADCT|Ato\s+das\s+Disposi)', cauda, re.IGNORECASE)
            )
            mapa = artigos_adct if (eh_adct_explicit or secao_origem == 'adct') else artigos_cf
            for nm in RE_NUM_NA_REMISSAO.finditer(trecho):
                chave = _chave_artigo(nm.group(1), nm.group(2))
                destino_id = mapa.get(chave) or (
                    artigos_cf.get(chave) if secao_origem == 'adct' else None
                )
                if not destino_id or destino_id == origem_id:
                    continue
                par = (origem_id, destino_id)
                if par in vistos:
                    continue
                vistos.add(par)
                remissoes.append((origem_id, destino_id, trecho[:80]))

    return remissoes


def caminho_banco_padrao() -> Path:
    """Resolve o caminho padrão do banco SQLite respeitando CONSTITUICAO_DB."""
    env = os.environ.get('CONSTITUICAO_DB')
    if env:
        return Path(env)
    return RAIZ_PADRAO / 'instance' / 'cf-stf.sqlite3'


def _uri_somente_leitura(caminho: Path) -> str:
    posix = caminho.resolve().as_posix()
    prefixo = '/' if not posix.startswith('/') else ''
    return f'file:{prefixo}{quote(posix, safe="/:")}?mode=ro'


def validar_versao_schema(db: sqlite3.Connection) -> int:
    """Confere PRAGMA user_version contra SCHEMA_VERSION."""
    versao = int(db.execute('PRAGMA user_version').fetchone()[0])
    if versao != SCHEMA_VERSION:
        raise SchemaIncompativelError(
            f'Versão de schema incompatível: banco em v{versao}, '
            f'aplicação espera v{SCHEMA_VERSION}.'
        )
    return versao


def inicializar_banco(caminho: Path) -> None:
    """Cria ou valida o banco SQLite na versão atual do schema."""
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(caminho, timeout=15, isolation_level=None)
    try:
        db.execute('PRAGMA foreign_keys=ON')
        versao = int(db.execute('PRAGMA user_version').fetchone()[0])
        if versao == 0:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript(SCHEMA_SQL)
            db.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')
        elif versao != SCHEMA_VERSION:
            raise SchemaIncompativelError(
                f'Versão de schema incompatível: banco em v{versao}, '
                f'aplicação espera v{SCHEMA_VERSION}.'
            )
    finally:
        db.close()


def migrar_banco(caminho: Path) -> tuple[int, int]:
    """Migra explicitamente um banco SQLite de versão anterior suportada (`v1/v2/v3 -> v4`).

    Retorna `(versao_anterior, versao_atual)`. Falha com `SchemaIncompativelError` para
    versões desconhecidas ou futuras.
    """
    alvo = Path(caminho)
    if not alvo.is_file():
        raise FileNotFoundError(f'Banco SQLite não encontrado para migração: {alvo}')
    db = sqlite3.connect(alvo, timeout=15, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute('PRAGMA foreign_keys=ON')
        versao_origem = int(db.execute('PRAGMA user_version').fetchone()[0])
        if versao_origem == SCHEMA_VERSION:
            return versao_origem, SCHEMA_VERSION
        if versao_origem in {1, 2, 3}:
            db.execute('BEGIN IMMEDIATE')
            try:
                if versao_origem == 1:
                    db.executescript(SCHEMA_V2_EXTRA_SQL)
                    rows = db.execute('SELECT id, texto FROM dispositivos').fetchall()
                    marcos: list[tuple[str, int, int, str, str, str]] = []
                    for r in rows:
                        for m in extrair_marcos_emenda(str(r['texto'])):
                            marcos.append(
                                (
                                    str(r['id']),
                                    int(m['numero']),
                                    int(m['ano']),
                                    str(m['rotulo']),
                                    str(m['acao']),
                                    str(m['texto_original']),
                                )
                            )
                    db.executemany(
                        """
                        INSERT OR IGNORE INTO marcos_emenda (
                            dispositivo_id, numero, ano, rotulo, acao, texto_original
                        )
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        marcos,
                    )

                if versao_origem <= 2:
                    db.executescript(SCHEMA_V3_EXTRA_SQL)
                    rows_disp = [
                        dict(r)
                        for r in db.execute(
                            'SELECT id, secao_id, tipo_no, rotulo, texto FROM dispositivos'
                        ).fetchall()
                    ]
                    remissoes = extrair_remissoes_internas(rows_disp)
                    db.executemany(
                        """
                        INSERT OR IGNORE INTO remissoes_internas (
                            origem_id, destino_id, trecho_citado
                        )
                        VALUES (?, ?, ?)
                        """,
                        remissoes,
                    )

                if versao_origem <= 3:
                    colunas_julgados = {
                        str(r['name']) for r in db.execute('PRAGMA table_info(julgados)').fetchall()
                    }
                    if 'relator_acordao' not in colunas_julgados:
                        db.execute('ALTER TABLE julgados ADD COLUMN relator_acordao TEXT')

                db.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')
                db.commit()
            except BaseException:
                if db.in_transaction:
                    db.rollback()
                raise
            return versao_origem, SCHEMA_VERSION
        raise SchemaIncompativelError(
            f'Não há migração automática disponível de v{versao_origem} para v{SCHEMA_VERSION}.'
        )
    finally:
        db.close()


@contextmanager
def conectar(
    caminho: Path | None = None,
    *,
    somente_leitura: bool = False,
    escrita: bool = False,
) -> Iterator[sqlite3.Connection]:
    """Abre conexão SQLite validando PRAGMA user_version.

    Rotas GET devem usar `somente_leitura=True` para evitar locks de escrita.
    """
    if somente_leitura and escrita:
        raise ValueError('Não é possível abrir conexão simultaneamente somente leitura e escrita.')
    alvo = Path(caminho or caminho_banco_padrao())
    if somente_leitura:
        if not alvo.exists():
            raise FileNotFoundError(f'Banco SQLite não encontrado: {alvo}')
        db = sqlite3.connect(_uri_somente_leitura(alvo), uri=True, timeout=10, isolation_level=None)
    else:
        db = sqlite3.connect(alvo, timeout=15, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    try:
        validar_versao_schema(db)
        if escrita:
            db.execute('BEGIN IMMEDIATE')
        yield db
        if escrita:
            db.commit()
    except BaseException:
        if escrita and db.in_transaction:
            db.rollback()
        raise
    finally:
        db.close()
