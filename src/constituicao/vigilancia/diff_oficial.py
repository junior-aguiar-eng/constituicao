"""Camada 1B — Diff estrutural por hash contra capturas de A Constituição e o Supremo."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

from ..db import conectar
from ..ingestao import (
    _extrair_orgao,
    _extrair_publicacao,
    _extrair_relator,
    _extrair_tema,
    _extrair_titulo_e_classe,
    _hash_item,
    desdobrar_registro,
    extrair_data_julgamento,
    separar_sintese_citacao_mesmo_sentido,
)
from .fila import (
    CandidatoVigilancia,
    ResultadoFonte,
    gerar_chave_candidato,
    gravar_candidatos_e_execucao,
    normalizar_processo_chave,
    obter_ultimo_cursor,
)

FONTE_DIFF = 'diff_oficial'


def executar_diff_oficial(
    dados_ou_caminho: dict[str, Any] | Path,
    caminho_banco: Path | None = None,
    *,
    ano_maximo: int | None = None,
) -> ResultadoFonte:
    """Compara hashes por `item-id` contra `vigilancia_hashes` e enfileira apenas novidades.

    Jamais sobrescreve `vinculos`, `julgados` ou revisões editoriais locais.
    """
    iniciada_em = dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat()
    cursor_anterior = obter_ultimo_cursor(FONTE_DIFF, caminho_banco)
    ano_limite = ano_maximo if ano_maximo is not None else dt.date.today().year

    if isinstance(dados_ou_caminho, Path):
        if not dados_ou_caminho.is_file():
            return gravar_candidatos_e_execucao(
                fonte=FONTE_DIFF,
                candidatos=[],
                estado='erro',
                cursor_anterior=cursor_anterior,
                cursor_novo=None,
                coletados=0,
                erro=f'Arquivo de captura oficial não encontrado: {dados_ou_caminho}',
                caminho_banco=caminho_banco,
                iniciada_em=iniciada_em,
            )
        dados = json.loads(dados_ou_caminho.read_text(encoding='utf-8'))
        origem_rotulo = dados_ou_caminho.name
    else:
        dados = dados_ou_caminho
        origem_rotulo = 'captura_em_memoria'

    itens: list[dict[str, Any]] = dados.get('itens') or []
    candidatos: list[CandidatoVigilancia] = []
    itens_alterados = 0

    with conectar(caminho_banco, somente_leitura=True) as db:
        hashes_atuais = {
            str(r['item_id']): str(r['hash_conteudo'])
            for r in db.execute('SELECT item_id, hash_conteudo FROM vigilancia_hashes').fetchall()
        }
        rotulos_disp = {
            str(r['id']): str(r['rotulo_completo'])
            for r in db.execute('SELECT id, rotulo_completo FROM dispositivos').fetchall()
        }

        for it in itens:
            item_id = str(it.get('id') or '')
            if not item_id or item_id not in rotulos_disp:
                continue
            novo_hash = _hash_item(it)
            if hashes_atuais.get(item_id) == novo_hash:
                continue

            itens_alterados += 1
            vinculos_existentes = {
                str(r['julgado_id'])
                for r in db.execute(
                    'SELECT julgado_id FROM vinculos WHERE dispositivo_id = ?',
                    (item_id,),
                ).fetchall()
            }

            gerou_julgado_novo = False
            for grupo in it.get('grupos') or []:
                categoria_stf = str(grupo.get('categoria') or 'Outros')
                for idx_reg, reg in enumerate(grupo.get('registros') or []):
                    for sub_idx, (texto_sub, links_sub) in enumerate(
                        desdobrar_registro(categoria_stf, reg)
                    ):
                        sintese, citacao, mesmo_sentido = separar_sintese_citacao_mesmo_sentido(
                            texto_sub, categoria_stf
                        )
                        id_canonico, titulo, classe, numero = _extrair_titulo_e_classe(
                            citacao,
                            categoria_stf,
                            item_id,
                            rotulos_disp[item_id],
                            idx_reg * 100 + sub_idx,
                        )
                        if id_canonico in vinculos_existentes:
                            continue

                        gerou_julgado_novo = True
                        data_iso, ano, _anom = extrair_data_julgamento(
                            citacao, categoria_stf, ano_maximo=ano_limite
                        )
                        prioridade = (
                            'alta'
                            if categoria_stf
                            in {
                                'Súmula vinculante',
                                'Controle concentrado de constitucionalidade',
                                'Repercussão geral',
                            }
                            else 'media'
                        )
                        proc_chave = normalizar_processo_chave(classe, numero, titulo)
                        chave = gerar_chave_candidato(
                            FONTE_DIFF, item_id, id_canonico, novo_hash[:12]
                        )
                        candidatos.append(
                            CandidatoVigilancia(
                                chave=chave,
                                fonte=FONTE_DIFF,
                                processo_chave=proc_chave,
                                dispositivo_id_sugerido=item_id,
                                precisa_granularidade=False,
                                prioridade=prioridade,
                                julgado_id_esperado=id_canonico,
                                dados={
                                    'tipo_evento': 'diff_novo_julgado_oficial',
                                    'categoria_stf': categoria_stf,
                                    'hash_anterior': hashes_atuais.get(item_id),
                                    'hash_novo': novo_hash,
                                    'titulo': titulo,
                                    'classe': classe,
                                    'numero': numero,
                                    'data_julgamento': data_iso,
                                    'ano': ano,
                                    'data_publicacao': _extrair_publicacao(citacao),
                                    'relator': _extrair_relator(citacao),
                                    'orgao': _extrair_orgao(citacao),
                                    'tema_rg': _extrair_tema(citacao),
                                    'sintese': sintese,
                                    'citacao': citacao,
                                    'mesmo_sentido': mesmo_sentido,
                                    'links': links_sub,
                                },
                            )
                        )

            if not gerou_julgado_novo:
                chave_alt = gerar_chave_candidato(FONTE_DIFF, 'alteracao', item_id, novo_hash[:12])
                candidatos.append(
                    CandidatoVigilancia(
                        chave=chave_alt,
                        fonte=FONTE_DIFF,
                        processo_chave=None,
                        dispositivo_id_sugerido=item_id,
                        precisa_granularidade=False,
                        prioridade='media',
                        dados={
                            'tipo_evento': 'diff_alteracao_item_oficial',
                            'hash_anterior': hashes_atuais.get(item_id),
                            'hash_novo': novo_hash,
                            'texto_atual': it.get('texto', ''),
                        },
                    )
                )

    cursor_novo = f'{origem_rotulo}:{iniciada_em}'
    return gravar_candidatos_e_execucao(
        fonte=FONTE_DIFF,
        candidatos=candidatos,
        estado='ok',
        cursor_anterior=cursor_anterior,
        cursor_novo=cursor_novo,
        coletados=itens_alterados,
        caminho_banco=caminho_banco,
        iniciada_em=iniciada_em,
    )
