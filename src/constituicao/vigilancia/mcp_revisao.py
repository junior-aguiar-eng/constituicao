"""Camada 2 (opcional) — Conector MCP enxuto para Claude Duet / ChatGPT Dots (E4.2).

Protocolo MCP (JSON-RPC 2.0 sobre stdio, sem dependências externas).
Ferramentas de leitura:
  - listar_fila_semanal
  - detalhar_candidato
  - resumo_execucoes_vigilancia
Ferramenta de escrita (human-in-the-loop obrigatória):
  - registrar_decisao_editorial (exige `confirmacao_humana: true` e `revisor`)

Execução:
    uv run --locked python -X utf8 -m constituicao.vigilancia.mcp_revisao
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, TextIO

from .. import __version__
from ..db import caminho_banco_padrao
from .editorial import (
    CandidatoNaoEncontradoError,
    ConflitoEditorialError,
    EditorialError,
    decidir_candidato,
    detalhar_candidato,
    listar_candidatos,
    resumo_execucoes_vigilancia,
)

MCP_PROTOCOL_VERSION = '2024-11-05'

FERRAMENTAS_MCP: list[dict[str, Any]] = [
    {
        'name': 'listar_fila_semanal',
        'description': (
            'Lista candidatos pendentes na fila determinística da vigilância do STF para '
            'compor o briefing editorial semanal (somente leitura).'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'estado': {
                    'type': 'string',
                    'enum': ['pendente', 'aprovado', 'rejeitado', 'todos'],
                    'default': 'pendente',
                },
                'prioridade': {
                    'type': 'string',
                    'enum': ['alta', 'media', 'baixa', 'todas'],
                    'default': 'todas',
                },
                'fonte': {
                    'type': 'string',
                    'enum': ['sentinela_stf', 'diff_oficial', 'radar_processos', 'todas'],
                    'default': 'todas',
                },
                'limite': {
                    'type': 'integer',
                    'minimum': 1,
                    'maximum': 100,
                    'default': 30,
                },
            },
            'additionalProperties': False,
        },
    },
    {
        'name': 'detalhar_candidato',
        'description': (
            'Retorna detalhes completos de um candidato da fila, subdispositivos sugeridos '
            'para ajuste fino (inciso/parágrafo/alínea) e histórico de revisões.'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'chave': {
                    'type': 'string',
                    'description': 'Chave única do candidato em vigilancia_candidatos.',
                },
            },
            'required': ['chave'],
            'additionalProperties': False,
        },
    },
    {
        'name': 'resumo_execucoes_vigilancia',
        'description': (
            'Retorna a saúde e o histórico recente das execuções da Camada 1 '
            '(sentinela STF, diff oficial e radar de processos) e os totais da fila.'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'limite': {
                    'type': 'integer',
                    'minimum': 1,
                    'maximum': 50,
                    'default': 15,
                },
            },
            'additionalProperties': False,
        },
    },
    {
        'name': 'registrar_decisao_editorial',
        'description': (
            'Registra aprovação, ajuste+aprovação ou rejeição de um candidato na trilha '
            'imutável vigilancia_revisoes. EXIGE confirmação explícita do usuário humano '
            '(confirmacao_humana=true) antes de ser chamada.'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'chave': {'type': 'string'},
                'decisao': {
                    'type': 'string',
                    'enum': ['aprovar', 'ajustar_e_aprovar', 'rejeitar'],
                },
                'revisor': {
                    'type': 'string',
                    'description': 'Nome ou identificador do revisor humano.',
                },
                'confirmacao_humana': {
                    'type': 'boolean',
                    'description': (
                        'Deve ser true somente após confirmação explícita do usuário '
                        '(human-in-the-loop).'
                    ),
                },
                'dispositivo_id_final': {
                    'type': 'string',
                    'description': 'ID (ex.: item-104) ou slug (ex.: art-5-inc-lv) final.',
                },
                'motivo': {
                    'type': 'string',
                    'description': 'Motivo editorial (obrigatório quando decisao=rejeitar).',
                },
                'categoria_stf': {
                    'type': 'string',
                    'description': 'Sobrescrita opcional da categoria oficial do STF.',
                },
            },
            'required': ['chave', 'decisao', 'revisor', 'confirmacao_humana'],
            'additionalProperties': False,
        },
    },
]


def _resposta_tool_ok(dados: Any) -> dict[str, Any]:
    return {
        'content': [
            {
                'type': 'text',
                'text': json.dumps(dados, ensure_ascii=False, indent=2),
            }
        ],
        'structuredContent': dados,
        'isError': False,
    }


def _resposta_tool_erro(mensagem: str) -> dict[str, Any]:
    return {
        'content': [{'type': 'text', 'text': mensagem}],
        'isError': True,
    }


def executar_ferramenta_mcp(
    nome: str,
    argumentos: dict[str, Any] | None,
    *,
    caminho_banco: Path | None = None,
) -> dict[str, Any]:
    """Despacha uma chamada `tools/call` de forma determinística e validada."""
    args = argumentos or {}

    if nome == 'listar_fila_semanal':
        try:
            dados = listar_candidatos(
                estado=str(args.get('estado') or 'pendente'),
                prioridade=args.get('prioridade'),
                fonte=args.get('fonte'),
                limite=int(args.get('limite', 30)),
                caminho_banco=caminho_banco,
            )
            return _resposta_tool_ok(dados)
        except (EditorialError, ValueError, TypeError) as exc:
            return _resposta_tool_erro(str(exc))

    if nome == 'detalhar_candidato':
        chave = str(args.get('chave') or '').strip()
        if not chave:
            return _resposta_tool_erro("Parâmetro obrigatório 'chave' não informado.")
        det = detalhar_candidato(chave, caminho_banco=caminho_banco)
        if det is None:
            return _resposta_tool_erro(f'Candidato não encontrado: {chave}')
        return _resposta_tool_ok(det)

    if nome == 'resumo_execucoes_vigilancia':
        try:
            limite = int(args.get('limite', 15))
            if limite < 1 or limite > 50:
                return _resposta_tool_erro("Parâmetro 'limite' deve estar entre 1 e 50.")
            return _resposta_tool_ok(
                resumo_execucoes_vigilancia(limite=limite, caminho_banco=caminho_banco)
            )
        except (ValueError, TypeError) as exc:
            return _resposta_tool_erro(str(exc))

    if nome == 'registrar_decisao_editorial':
        if args.get('confirmacao_humana') is not True:
            return _resposta_tool_erro(
                'Operação bloqueada: registrar_decisao_editorial exige '
                'confirmacao_humana=true após aprovação explícita do usuário.'
            )
        chave = str(args.get('chave') or '').strip()
        decisao = str(args.get('decisao') or '').strip()
        revisor = str(args.get('revisor') or '').strip()
        if not chave or not decisao or not revisor:
            return _resposta_tool_erro(
                "Parâmetros obrigatórios 'chave', 'decisao' e 'revisor' devem ser preenchidos."
            )
        try:
            res = decidir_candidato(
                chave,
                decisao=decisao,
                revisor=revisor,
                dispositivo_id_final=args.get('dispositivo_id_final'),
                motivo=args.get('motivo'),
                categoria_stf=args.get('categoria_stf'),
                caminho_banco=caminho_banco,
            )
            return _resposta_tool_ok(res.como_dict())
        except (CandidatoNaoEncontradoError, ConflitoEditorialError, EditorialError) as exc:
            return _resposta_tool_erro(str(exc))

    return _resposta_tool_erro(f'Ferramenta MCP desconhecida: {nome}')


def processar_mensagem_jsonrpc(
    mensagem: dict[str, Any],
    *,
    caminho_banco: Path | None = None,
) -> dict[str, Any] | None:
    """Processa uma requisição JSON-RPC 2.0 do protocolo MCP.

    Retorna `None` para notificações (sem campo `id`).
    """
    req_id = mensagem.get('id')
    metodo = str(mensagem.get('method') or '')
    params = mensagem.get('params') or {}

    if req_id is None and metodo.startswith('notifications/'):
        return None

    if metodo == 'initialize':
        return {
            'jsonrpc': '2.0',
            'id': req_id,
            'result': {
                'protocolVersion': MCP_PROTOCOL_VERSION,
                'capabilities': {'tools': {'listChanged': False}},
                'serverInfo': {
                    'name': 'constituicao-e-o-supremo-revisao',
                    'version': __version__,
                },
            },
        }

    if metodo == 'ping':
        return {'jsonrpc': '2.0', 'id': req_id, 'result': {}}

    if metodo == 'tools/list':
        return {
            'jsonrpc': '2.0',
            'id': req_id,
            'result': {'tools': FERRAMENTAS_MCP},
        }

    if metodo == 'tools/call':
        nome = str(params.get('name') or '')
        argumentos = params.get('arguments') if isinstance(params.get('arguments'), dict) else {}
        resultado = executar_ferramenta_mcp(nome, argumentos, caminho_banco=caminho_banco)
        return {
            'jsonrpc': '2.0',
            'id': req_id,
            'result': resultado,
        }

    return {
        'jsonrpc': '2.0',
        'id': req_id,
        'error': {
            'code': -32601,
            'message': f'Método MCP não suportado: {metodo}',
        },
    }


def servir_stdio(
    *,
    entrada: TextIO = sys.stdin,
    saida: TextIO = sys.stdout,
    caminho_banco: Path | None = None,
) -> int:
    """Loop principal JSON-RPC por linha em stdio (compatível com clientes MCP)."""
    for linha in entrada:
        bruto = linha.strip()
        if not bruto:
            continue
        try:
            msg = json.loads(bruto)
        except json.JSONDecodeError as exc:
            resp = {
                'jsonrpc': '2.0',
                'id': None,
                'error': {'code': -32700, 'message': f'JSON inválido: {exc}'},
            }
            saida.write(json.dumps(resp, ensure_ascii=False) + '\n')
            saida.flush()
            continue

        if not isinstance(msg, dict):
            continue
        resp = processar_mensagem_jsonrpc(msg, caminho_banco=caminho_banco)
        if resp is not None:
            saida.write(json.dumps(resp, ensure_ascii=False) + '\n')
            saida.flush()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog='python -m constituicao.vigilancia.mcp_revisao',
        description='Servidor MCP (stdio) para revisão editorial da fila de vigilância do STF.',
    )
    parser.add_argument(
        '--db',
        dest='caminho_db',
        default=None,
        help='Caminho do banco SQLite (padrão: instance/cf-stf.sqlite3).',
    )
    args = parser.parse_args(argv)
    banco = Path(args.caminho_db) if args.caminho_db else caminho_banco_padrao()
    return servir_stdio(caminho_banco=banco)


if __name__ == '__main__':
    raise SystemExit(main())
