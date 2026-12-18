"""Pipeline de embeddings hierárquicos read-only + busca semântica híbrida RRF (Etapa S10)."""

from __future__ import annotations

import argparse
import array
import collections
import hashlib
import json
import math
import os
import re
import unicodedata
import zipfile
from pathlib import Path
from typing import Any, Protocol

from .db import caminho_banco_padrao, conectar

MODELO_EMBEDDING_PADRAO = 'gemini-embedding-001'
DIMENSAO_EMBEDDING_PADRAO = 768
CACHE_QUERIES_MAX = 1000

_RE_TOKENS = re.compile(r'[a-z0-9]{2,}')


def _normalizar(texto: str) -> str:
    return (
        unicodedata.normalize('NFKD', texto)
        .encode('ascii', 'ignore')
        .decode('ascii')
        .lower()
        .strip()
    )


def _normalizar_l2(vetor: list[float]) -> list[float]:
    norma = math.sqrt(sum(v * v for v in vetor))
    if norma <= 1e-12:
        return [0.0] * len(vetor)
    return [v / norma for v in vetor]


class ProvedorEmbeddingProtocol(Protocol):
    @property
    def modelo(self) -> str: ...

    @property
    def dimensao(self) -> int: ...

    def gerar_embeddings(self, textos: list[str]) -> list[list[float]]: ...


class ProvedorEmbeddingMemoria:
    """Provedor determinístico offline (hashing lexical L2) para testes no CI sem rede."""

    def __init__(self, *, dimensao: int = 128, modelo: str = 'memoria-hash-l2') -> None:
        self._dim = max(16, int(dimensao))
        self._modelo = modelo
        self.total_chamadas = 0

    @property
    def modelo(self) -> str:
        return self._modelo

    @property
    def dimensao(self) -> int:
        return self._dim

    def gerar_embeddings(self, textos: list[str]) -> list[list[float]]:
        self.total_chamadas += 1
        saida: list[list[float]] = []
        for texto in textos:
            vec = [0.0] * self._dim
            norm = _normalizar(texto)
            tokens = _RE_TOKENS.findall(norm)
            # Unigramas + bigramas para aproximar correspondência semântica local em testes
            features = list(tokens) + [
                f'{tokens[i]}_{tokens[i + 1]}' for i in range(len(tokens) - 1)
            ]
            for feat in features:
                h = int(hashlib.md5(feat.encode('utf-8')).hexdigest(), 16)
                idx = h % self._dim
                sinal = 1.0 if ((h >> 8) & 1) == 0 else -1.0
                vec[idx] += sinal
            saida.append(_normalizar_l2(vec))
        return saida


class ProvedorEmbeddingVertex:
    """Cliente oficial de embeddings via Vertex AI (`google-genai`, configurável via env)."""

    def __init__(
        self,
        *,
        project: str,
        location: str = 'global',
        modelo: str | None = None,
        dimensao: int = DIMENSAO_EMBEDDING_PADRAO,
    ) -> None:
        from google import genai

        self._modelo = (
            modelo or os.environ.get('IA_MODELO_EMBEDDING') or MODELO_EMBEDDING_PADRAO
        ).strip()
        self._dim = max(64, int(dimensao))
        self._client = genai.Client(vertexai=True, project=project.strip(), location=location)

    @property
    def modelo(self) -> str:
        return self._modelo

    @property
    def dimensao(self) -> int:
        return self._dim

    def gerar_embeddings(self, textos: list[str]) -> list[list[float]]:
        from google.genai import types

        if not textos:
            return []
        resp = self._client.models.embed_content(
            model=self._modelo,
            contents=textos,
            config=types.EmbedContentConfig(output_dimensionality=self._dim),
        )
        embeddings = getattr(resp, 'embeddings', None) or []
        return [_normalizar_l2(list(e.values)) for e in embeddings]


def montar_textos_hierarquicos(
    caminho_banco: Path | None = None,
    *,
    limite: int | None = None,
) -> list[dict[str, str]]:
    """Monta textos com contexto hierárquico (Título + Caput + Dispositivo) para embeddings."""
    with conectar(caminho_banco, somente_leitura=True) as db:
        secoes = {
            str(r['id']): str(r['rotulo'])
            for r in db.execute('SELECT id, rotulo FROM secoes').fetchall()
        }
        rows = db.execute(
            """
            SELECT id, secao_id, pai_id, tipo_no, slug, rotulo_completo, texto
            FROM dispositivos
            ORDER BY ordem ASC
            """
        ).fetchall()

    por_id = {str(r['id']): dict(r) for r in rows}
    itens: list[dict[str, str]] = []
    for r in rows:
        tipo = str(r['tipo_no'])
        if tipo in {'titulo', 'adct', 'capitulo', 'secao', 'subsecao'}:
            continue
        secao_rot = secoes.get(str(r['secao_id']), '')
        ancestrais: list[str] = []
        pai_id = r['pai_id']
        visitados: set[str] = set()
        while pai_id and str(pai_id) not in visitados:
            visitados.add(str(pai_id))
            pai = por_id.get(str(pai_id))
            if pai is None:
                break
            if pai['tipo_no'] in {'artigo', 'capitulo', 'secao'}:
                ancestrais.append(str(pai['texto'])[:260])
            pai_id = pai['pai_id']
        ancestrais.reverse()
        partes = [
            p for p in [secao_rot, *ancestrais, str(r['rotulo_completo']), str(r['texto'])] if p
        ]
        itens.append(
            {
                'id': str(r['id']),
                'slug': str(r['slug']),
                'secao_id': str(r['secao_id']),
                'rotulo_completo': str(r['rotulo_completo']),
                'texto': str(r['texto']),
                'texto_embedding': ' | '.join(partes)[:1500],
            }
        )
        if limite is not None and len(itens) >= limite:
            break
    return itens


def gerar_indice_embeddings(
    *,
    caminho_banco: Path,
    caminho_saida: Path,
    provedor: ProvedorEmbeddingProtocol,
    tamanho_lote: int = 64,
    limite: int | None = None,
) -> dict[str, Any]:
    """Gera arquivo binário read-only `.npz` (ZIP com meta.json + vetores float32 L2)."""
    itens = montar_textos_hierarquicos(caminho_banco, limite=limite)
    vetores_flat = array.array('f')
    metadados: list[dict[str, str]] = []

    for ini in range(0, len(itens), max(1, tamanho_lote)):
        lote = itens[ini : ini + tamanho_lote]
        vecs = provedor.gerar_embeddings([it['texto_embedding'] for it in lote])
        for it, v in zip(lote, vecs, strict=True):
            vetores_flat.extend(v)
            metadados.append(
                {
                    'id': it['id'],
                    'slug': it['slug'],
                    'secao_id': it['secao_id'],
                    'rotulo_completo': it['rotulo_completo'],
                    'texto': it['texto'][:300],
                }
            )

    caminho_saida.parent.mkdir(parents=True, exist_ok=True)
    cabecalho = {
        'versao': 1,
        'modelo': provedor.modelo,
        'dimensao': provedor.dimensao,
        'total': len(metadados),
        'itens': metadados,
    }
    with zipfile.ZipFile(caminho_saida, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('meta.json', json.dumps(cabecalho, ensure_ascii=False))
        zf.writestr('vetores.f32', vetores_flat.tobytes())

    return {
        'total': len(metadados),
        'dimensao': provedor.dimensao,
        'modelo': provedor.modelo,
        'arquivo': str(caminho_saida),
    }


class IndiceVetorialReadOnly:
    """Índice vetorial em memória somente leitura com cache LRU de queries."""

    def __init__(self, caminho_arquivo: Path) -> None:
        with zipfile.ZipFile(caminho_arquivo, 'r') as zf:
            meta = json.loads(zf.read('meta.json').decode('utf-8'))
            bruto = zf.read('vetores.f32')

        self.modelo = str(meta.get('modelo') or '')
        self.dimensao = int(meta.get('dimensao') or 0)
        self.itens: list[dict[str, str]] = list(meta.get('itens') or [])
        arr = array.array('f')
        arr.frombytes(bruto)
        self._vetores: list[array.array[float]] = []
        d = self.dimensao
        for i in range(len(self.itens)):
            self._vetores.append(arr[i * d : (i + 1) * d])
        self._cache_lru: collections.OrderedDict[str, list[float]] = collections.OrderedDict()

    def _obter_vetor_query(self, query: str, provedor: ProvedorEmbeddingProtocol) -> list[float]:
        chave = _normalizar(query)
        if chave in self._cache_lru:
            self._cache_lru.move_to_end(chave)
            return self._cache_lru[chave]
        vec = provedor.gerar_embeddings([query])[0]
        if len(vec) != self.dimensao:
            raise ValueError('Dimensão incompatível com o índice de busca.')
        self._cache_lru[chave] = vec
        if len(self._cache_lru) > CACHE_QUERIES_MAX:
            self._cache_lru.popitem(last=False)
        return vec

    def buscar(
        self,
        query: str,
        *,
        provedor: ProvedorEmbeddingProtocol,
        top_k: int = 30,
    ) -> list[dict[str, Any]]:
        if not self.itens or self.dimensao <= 0:
            return []
        q_vec = self._obter_vetor_query(query, provedor)
        if len(q_vec) != self.dimensao:
            return []
        pontuados: list[tuple[float, int]] = []
        for idx, vec in enumerate(self._vetores):
            score = sum(a * b for a, b in zip(q_vec, vec, strict=False))
            if score > 0.0:
                pontuados.append((score, idx))
        pontuados.sort(key=lambda par: par[0], reverse=True)
        saida: list[dict[str, Any]] = []
        for score, idx in pontuados[: max(1, top_k)]:
            item = dict(self.itens[idx])
            item['score_vetorial'] = round(score, 4)
            saida.append(item)
        return saida


def fundir_rrf(
    resultados_fts: list[dict[str, Any]],
    resultados_vec: list[dict[str, Any]],
    *,
    k: int = 60,
    limite: int = 12,
) -> list[dict[str, Any]]:
    """Combina rankings FTS5 e vetorial via Reciprocal Rank Fusion (RRF)."""
    scores: dict[str, float] = {}
    itens_por_id: dict[str, dict[str, Any]] = {}

    for rank, item in enumerate(resultados_fts, start=1):
        chave = str(item.get('slug') or item.get('id') or '')
        if not chave:
            continue
        scores[chave] = scores.get(chave, 0.0) + 1.0 / (k + rank)
        itens_por_id.setdefault(chave, dict(item))

    for rank, item in enumerate(resultados_vec, start=1):
        chave = str(item.get('slug') or item.get('id') or '')
        if not chave:
            continue
        scores[chave] = scores.get(chave, 0.0) + 1.0 / (k + rank)
        itens_por_id.setdefault(chave, dict(item))

    ordenados = sorted(scores.items(), key=lambda par: par[1], reverse=True)
    saida: list[dict[str, Any]] = []
    for chave, sc in ordenados[: max(1, limite)]:
        it = dict(itens_por_id[chave])
        it['score_rrf'] = round(sc, 6)
        saida.append(it)
    return saida


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='Gera índice vetorial read-only (.npz) para busca semântica híbrida (S10).'
    )
    parser.add_argument('--db', type=Path, default=caminho_banco_padrao())
    parser.add_argument('--saida', type=Path, default=Path('instance/cf-stf-embeddings.npz'))
    parser.add_argument('--project', default=os.environ.get('IA_VERTEX_PROJECT', ''))
    parser.add_argument('--location', default=os.environ.get('IA_VERTEX_LOCATION', 'global'))
    parser.add_argument(
        '--modelo', default=os.environ.get('IA_MODELO_EMBEDDING', MODELO_EMBEDDING_PADRAO)
    )
    parser.add_argument('--limite', type=int, default=None)
    parser.add_argument('--offline-mock', action='store_true')
    args = parser.parse_args(argv)

    provedor: ProvedorEmbeddingProtocol
    if args.offline_mock:
        provedor = ProvedorEmbeddingMemoria()
    else:
        if not args.project:
            raise SystemExit('Informe --project ou IA_VERTEX_PROJECT (ou use --offline-mock).')
        provedor = ProvedorEmbeddingVertex(
            project=args.project, location=args.location, modelo=args.modelo
        )
    resumo = gerar_indice_embeddings(
        caminho_banco=args.db,
        caminho_saida=args.saida,
        provedor=provedor,
        limite=args.limite,
    )
    print(json.dumps(resumo, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
