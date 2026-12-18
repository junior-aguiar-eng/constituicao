"""CLI de pré-aquecimento via Vertex AI Batch Prediction para SVs e RGs (Etapa S9)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from ..contas.modelos import CacheGenericoIA, ExplicacaoIACache
from ..contas.repositorio import RepositorioContas
from ..db import caminho_banco_padrao, conectar
from .schema_explicacao import (
    MODELO_GEMINI_PADRAO,
    SYSTEM_INSTRUCTION,
    VERSAO_TEMPLATE_EXPLICACAO,
    SaidaDidaticaModelo,
    gerar_hash_fonte,
    montar_prompt_usuario,
    validar_e_montar_explicacao,
)
from .schema_treino import (
    BANCAS_VALIDAS,
    VERSAO_TEMPLATE_TREINO,
    SaidaBateriaCertoErrado,
    SaidaBateriaMultiplaEscolha,
    chave_cache_treino,
    gerar_hash_treino,
    montar_prompt_treino,
    montar_system_instruction_treino,
    validar_bateria_treino,
)
from .servico_explicacao import carregar_contexto_julgado
from .servico_treino import carregar_contexto_treino

MAX_RAZAO_EXTENSAO_BATCH = 1.25


def listar_pares_vinculantes(
    *,
    caminho_banco: Path | None = None,
    limite: int = 200,
) -> list[tuple[str, str]]:
    """Lista pares `(dispositivo_id, julgado_id)` com Súmula Vinculante ou Repercussão Geral."""
    with conectar(caminho_banco, somente_leitura=True) as db:
        rows = db.execute(
            """
            SELECT v.dispositivo_id, v.julgado_id
            FROM vinculos v
            WHERE v.cat_curto IN ('Súmula vinculante', 'Repercussão geral')
            ORDER BY (v.cat_curto = 'Súmula vinculante') DESC, v.ordem ASC
            LIMIT ?
            """,
            (max(1, int(limite)),),
        ).fetchall()
    return [(str(r['dispositivo_id']), str(r['julgado_id'])) for r in rows]


def gerar_jsonl_batch(
    *,
    caminho_saida: Path,
    bancas: tuple[str, ...] = ('cebraspe', 'fgv'),
    incluir_explicacoes: bool = True,
    limite: int = 100,
    caminho_banco: Path | None = None,
) -> dict[str, int]:
    """Gera arquivo JSONL compatível com Vertex AI Batch Prediction para SVs e RGs."""
    bancas_norm = tuple(b.strip().lower() for b in bancas if b.strip().lower() in BANCAS_VALIDAS)
    pares = listar_pares_vinculantes(caminho_banco=caminho_banco, limite=limite)
    caminho_saida.parent.mkdir(parents=True, exist_ok=True)

    total_exp = 0
    total_treino = 0
    with caminho_saida.open('w', encoding='utf-8', newline='\n') as fh:
        for disp_id, julg_id in pares:
            if incluir_explicacoes:
                ctx_exp = carregar_contexto_julgado(disp_id, julg_id, caminho_banco=caminho_banco)
                if ctx_exp is not None:
                    req_exp = {
                        'custom_id': f'exp|{disp_id}|{julg_id}',
                        'request': {
                            'systemInstruction': {'parts': [{'text': SYSTEM_INSTRUCTION}]},
                            'contents': [
                                {
                                    'role': 'user',
                                    'parts': [{'text': montar_prompt_usuario(ctx_exp)}],
                                }
                            ],
                            'generationConfig': {
                                'responseMimeType': 'application/json',
                                'responseSchema': SaidaDidaticaModelo.model_json_schema(),
                            },
                        },
                    }
                    fh.write(json.dumps(req_exp, ensure_ascii=False) + '\n')
                    total_exp += 1

            ctx_tr = carregar_contexto_treino(disp_id, julg_id, caminho_banco=caminho_banco)
            if ctx_tr is None:
                continue
            for banca in bancas_norm:
                schema_cls = (
                    SaidaBateriaCertoErrado if banca == 'cebraspe' else SaidaBateriaMultiplaEscolha
                )
                req_tr = {
                    'custom_id': f'treino|{disp_id}|{julg_id}|{banca}',
                    'request': {
                        'systemInstruction': {
                            'parts': [{'text': montar_system_instruction_treino(banca)}]
                        },
                        'contents': [
                            {
                                'role': 'user',
                                'parts': [{'text': montar_prompt_treino(ctx_tr, banca)}],
                            }
                        ],
                        'generationConfig': {
                            'responseMimeType': 'application/json',
                            'responseSchema': schema_cls.model_json_schema(),
                        },
                    },
                }
                fh.write(json.dumps(req_tr, ensure_ascii=False) + '\n')
                total_treino += 1

    return {'pares': len(pares), 'explicacoes': total_exp, 'treinos': total_treino}


def importar_resultados_batch(
    *,
    caminho_jsonl_saida: Path,
    repo: RepositorioContas,
    modelo: str = MODELO_GEMINI_PADRAO,
    caminho_banco: Path | None = None,
) -> dict[str, int]:
    """Valida saídas do Batch (com razão FGV estrita 1.25) e popula o cache compartilhado."""
    importados_exp = 0
    importados_treino = 0
    rejeitados = 0

    with caminho_jsonl_saida.open('r', encoding='utf-8') as fh:
        for linha in fh:
            bruto = linha.strip()
            if not bruto:
                continue
            try:
                item: dict[str, Any] = json.loads(bruto)
                custom_id = str(item.get('custom_id') or '')
                partes = custom_id.split('|')
                texto_json = str(item.get('response_text') or '')
                if not texto_json:
                    cand = (item.get('response') or {}).get('candidates') or []
                    if cand:
                        parts = ((cand[0].get('content') or {}).get('parts')) or []
                        texto_json = str(parts[0].get('text') or '') if parts else ''

                if partes[0] == 'exp' and len(partes) == 3:
                    _, disp_id, julg_id = partes
                    ctx_exp = carregar_contexto_julgado(
                        disp_id, julg_id, caminho_banco=caminho_banco
                    )
                    if ctx_exp is None:
                        rejeitados += 1
                        continue
                    saida_exp = SaidaDidaticaModelo.model_validate_json(texto_json)
                    conteudo = validar_e_montar_explicacao(ctx_exp, saida_exp, modelo=modelo)
                    chave = f'{disp_id}__{julg_id}__{VERSAO_TEMPLATE_EXPLICACAO}'
                    repo.salvar_explicacao_ia_cache(
                        ExplicacaoIACache(
                            chave_cache=chave,
                            dispositivo_id=disp_id,
                            julgado_id=julg_id,
                            versao_template=VERSAO_TEMPLATE_EXPLICACAO,
                            modelo=modelo,
                            hash_fonte=gerar_hash_fonte(ctx_exp),
                            conteudo=conteudo,
                        )
                    )
                    importados_exp += 1
                elif partes[0] == 'treino' and len(partes) == 4:
                    _, disp_id, julg_id, banca = partes
                    ctx_tr = carregar_contexto_treino(disp_id, julg_id, caminho_banco=caminho_banco)
                    if ctx_tr is None:
                        rejeitados += 1
                        continue
                    schema_cls = (
                        SaidaBateriaCertoErrado
                        if banca == 'cebraspe'
                        else SaidaBateriaMultiplaEscolha
                    )
                    saida_tr = schema_cls.model_validate_json(texto_json)
                    conteudo_tr = validar_bateria_treino(
                        ctx_tr,
                        saida_tr,
                        modelo=modelo,
                        banca=banca,
                        max_razao_extensao=MAX_RAZAO_EXTENSAO_BATCH,
                    )
                    chave_tr = chave_cache_treino(disp_id, julg_id, banca)
                    repo.salvar_cache_ia_generico(
                        'questoes_ia',
                        CacheGenericoIA(
                            chave_cache=chave_tr,
                            hash_fonte=gerar_hash_treino(ctx_tr, banca),
                            versao_template=VERSAO_TEMPLATE_TREINO,
                            modelo=modelo,
                            conteudo=conteudo_tr,
                        ),
                    )
                    importados_treino += 1
                else:
                    rejeitados += 1
            except Exception:
                rejeitados += 1

    return {
        'explicacoes_importadas': importados_exp,
        'treinos_importados': importados_treino,
        'rejeitados': rejeitados,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description='Gera lote JSONL para pré-aquecimento via Vertex AI Batch Prediction.'
    )
    parser.add_argument('--escopo', choices=['vinculantes'], default='vinculantes')
    parser.add_argument('--bancas', default='cebraspe,fgv')
    parser.add_argument('--limite', type=int, default=100)
    parser.add_argument('--db', type=Path, default=caminho_banco_padrao())
    parser.add_argument('--saida-jsonl', type=Path, required=True)
    args = parser.parse_args(argv)

    bancas = tuple(b.strip().lower() for b in args.bancas.split(',') if b.strip())
    resumo = gerar_jsonl_batch(
        caminho_saida=args.saida_jsonl,
        bancas=bancas,
        limite=args.limite,
        caminho_banco=args.db,
    )
    print(json.dumps(resumo, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
