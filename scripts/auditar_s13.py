"""Reavalia evidências da S13 localmente. Não chama IA, Firestore ou produção."""

from __future__ import annotations

import argparse
import csv
import dataclasses
import hashlib
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pydantic import ValidationError

from constituicao.db import caminho_banco_padrao, conectar
from constituicao.ia.schema_estudo_ia import (
    ContextoFlashcardsIA,
    SaidaCorrecaoDiscursiva,
    SaidaEnunciadoDiscursiva,
    SaidaFlashcardsIA,
    SaidaPanoramaDispositivo,
    SaidaTutorIA,
    consolidar_correcao_discursiva,
    disponibilidade_tutor,
    montar_prompt_gerar_discursiva,
    montar_prompt_tutor,
    validar_e_montar_panorama,
    validar_espelho,
    validar_flashcards_ia,
)
from constituicao.ia.schema_explicacao import (
    ContextoJulgadoIA,
    SaidaDidaticaModelo,
    atribui_vinculacao,
    validar_e_montar_explicacao,
)
from constituicao.ia.schema_treino import (
    SaidaBateriaCertoErrado,
    SaidaBateriaMultiplaEscolha,
    validar_bateria_treino,
)
from constituicao.ia.servico_explicacao import carregar_contexto_julgado
from constituicao.ia.servico_pro_plus import carregar_contexto_discursiva, carregar_contexto_tutor
from constituicao.ia.servico_treino import carregar_contexto_panorama, carregar_contexto_treino

AMOSTRA = Path(__file__).resolve().parents[1] / 'docs/s13/casos.jsonl'
TIPOS = {
    'explicacao': SaidaDidaticaModelo,
    'treino': SaidaBateriaMultiplaEscolha,
    'panorama': SaidaPanoramaDispositivo,
    'tutor': SaidaTutorIA,
    'flashcards': SaidaFlashcardsIA,
    'discursiva': SaidaEnunciadoDiscursiva,
    'correcao': SaidaCorrecaoDiscursiva,
}
REF = re.compile(
    r'\b(ADI|ADPF|ADC|ADO|ARE|RE|HC|RHC|Rcl|MS|RMS|Tema|SV|Súmula vinculante|Súmula)'
    r'(?:\s+RG)?\s+(?:n[º°.]?\s*)?(\d+(?:\.\d{3})*)\b',
    re.I,
)
Caso = dict[str, Any]


def ler_amostra(path: Path = AMOSTRA) -> list[Caso]:
    casos = []
    processos = set()
    ids = set()
    codigos = set()
    for linha in path.read_text(encoding='utf8').splitlines():
        c = json.loads(linha)
        url = urlsplit(c['fonte'])
        if url.scheme != 'https' or not (url.hostname or '').endswith('.stf.jus.br'):
            raise ValueError('A amostra exige fonte HTTPS do STF.')
        if c['op'] not in TIPOS and c['op'] != 'controle':
            raise ValueError('Operação desconhecida.')
        processo = (c['classe'].upper(), int(c['numero']))
        jid = c['julgado_id']
        if (
            not re.fullmatch(r'[\w-]+', jid)
            or jid in ids
            or c['caso'] in codigos
            or processo in processos
        ):
            raise ValueError(f'Identidade inválida ou repetida em {c["caso"]}')
        processos.add(processo)
        ids.add(jid)
        codigos.add(c['caso'])
        casos.append(c)
    return casos


def conferir_fonte(c: Caso, banco: Path) -> ContextoJulgadoIA:
    # O manifesto anterior às correções usa a captura e o formato de hash da rodada 1.
    ctx = carregar_contexto_julgado(
        c['slug'], c['julgado_id'], caminho_banco=banco, registro_original=True
    )
    if ctx is None:
        raise ValueError('Registro ausente')
    origem = {'validacao': 2, 'versao_template': 'v2', **dataclasses.asdict(ctx)}
    serializado = json.dumps(origem, ensure_ascii=False, sort_keys=True)
    if hashlib.sha256(serializado.encode('utf-8')).hexdigest() != c['hash_fonte']:
        raise ValueError(f'Fonte ausente ou alterada em {c["caso"]}')
    return ctx


def referencias(texto: str) -> set[str]:
    """Apenas candidatos a conferência. Não decide a validade da citação."""
    return {
        f'{classe.upper().replace("SÚMULA VINCULANTE", "SV")} {num.replace(".", "")}'
        for classe, num in REF.findall(texto)
    }


def custo_usd(entrada: int, saida: int) -> float:
    # Tabela global padrão consultada em 18/12/2026. Saída já inclui raciocínio.
    return (1.50 * entrada + 7.50 * saida) / 1_000_000


def _validar(c: Caso, ctx: ContextoJulgadoIA, banco: Path, saida: Any, modelo: str) -> None:
    op = c['op']
    if op == 'flashcards':
        fc = ContextoFlashcardsIA(
            ctx.dispositivo_id,
            ctx.dispositivo_slug,
            ctx.dispositivo_rotulo,
            ctx.dispositivo_texto,
            ctx.julgado_id,
            ctx.titulo,
            ctx.sintese,
            ctx.vinculante,
            [],
            cat_curto=ctx.cat_curto,
            tema=ctx.tema,
        )
        validar_flashcards_ia(fc, saida)
    elif op == 'treino':
        tr = carregar_contexto_treino(c['slug'], c['julgado_id'], caminho_banco=banco)
        if not tr:
            raise ValueError('Treino sem contexto')
        validar_bateria_treino(tr, saida, banca=c['banca'], modelo=modelo)
    elif op == 'panorama':
        pan = carregar_contexto_panorama(c['slug'], caminho_banco=banco)
        if not pan:
            raise ValueError('Panorama sem contexto')
        validar_e_montar_panorama(pan, saida, modelo=modelo)
    elif op == 'discursiva':
        validar_espelho(
            [
                dict(v.model_dump(), codigo=v.codigo.strip(), peso=round(v.peso, 2))
                for v in saida.espelho
            ]
        )
    elif op == 'correcao':
        consolidar_correcao_discursiva(saida, c['exercicio']['espelho'])


def campos_sinalizados(dados: Caso) -> list[str]:
    """Diagnóstico lexical anterior à interpretação do papel de cada campo."""
    return sorted(
        k
        for k, valor in dados.items()
        if any(atribui_vinculacao(v) for v in (valor if isinstance(valor, list) else [valor]))
    )


def campos_cortados(antes: Caso, depois: Caso) -> list[str]:
    return [
        k
        for k, vs in antes.items()
        if isinstance(vs, list) and any(v.strip() not in depois[k] for v in vs if v.strip())
    ]


def avaliar(
    c: Caso, ev: Caso | None, ctx: ContextoJulgadoIA | None = None, banco: Path | None = None
) -> Caso:
    row = {
        'estado': 'ausente',
        'falhas': '',
        'gatilhos': '',
        'cortes': '',
        'sha256_prompt': '',
        'modelo': '',
        'raciocinio': 0,
        'refs_fora': '',
        'urls_fora': '',
        'nota': '',
        'detalhe_ausente': '',
        'entrada': 0,
        'saida': 0,
        'usd': 0.0,
        'sha256_resposta': '',
    }
    if c['op'] == 'controle':
        row['estado'] = 'controle'
        return row
    if ev is None:
        return row
    if (ev['id'], ev['slug'], ev['op']) != (c['julgado_id'], c['slug'], c['op']):
        raise ValueError(f'Resposta de outro caso em {c["caso"]}')
    if not ev.get('texto'):
        row.update(estado='sem resposta', usd=ev['usd'])
        return row
    texto = ev['texto']
    row.update(
        modelo=ev['modelo'],
        sha256_prompt=hashlib.sha256(ev['prompt'].encode()).hexdigest(),
        raciocinio=ev.get('raciocinio', 0),
        entrada=ev['entrada'],
        saida=ev['saida'],
        usd=custo_usd(ev['entrada'], ev['saida']),
        sha256_resposta=hashlib.sha256(texto.encode()).hexdigest(),
    )
    tipo = TIPOS[c['op']]
    if c.get('banca') == 'cebraspe' and c['op'] == 'treino':
        tipo = SaidaBateriaCertoErrado
    try:
        saida = tipo.model_validate_json(texto)
    except ValidationError as exc:
        row.update(
            estado='schema',
            falhas=' | '.join('.'.join(map(str, e['loc'])) + ':' + e['type'] for e in exc.errors()),
        )
        return row
    if ctx is None or banco is None:
        raise ValueError('Contexto obrigatório para validação.')
    try:
        if c['op'] == 'explicacao':
            produto = validar_e_montar_explicacao(ctx, saida, modelo=ev['modelo'])
            row['cortes'] = ' | '.join(campos_cortados(saida.model_dump(), produto))
        else:
            _validar(c, ctx, banco, saida, ev['modelo'])
    except ValueError as exc:
        if c['op'] == 'explicacao':
            row['gatilhos'] = ' | '.join(campos_sinalizados(saida.model_dump()))
        row.update(estado='rejeitada', falhas=str(exc))
        return row
    row['estado'] = 'aceita_tecnicamente'
    row['refs_fora'] = ' | '.join(sorted(referencias(texto) - referencias(ev['prompt'])))
    if c['op'] == 'tutor':
        tutor = carregar_contexto_tutor(
            c['slug'], historico=[], pergunta=c['pergunta'], caminho_banco=banco
        )
        if tutor is None:
            raise ValueError('Tutor sem contexto.')
        _, row['detalhe_ausente'] = disponibilidade_tutor(tutor, saida)
        permitidas = set(re.findall(r'/cf/[\w-]+', ev['prompt']))
        row['urls_fora'] = ' | '.join(
            s.url for s in saida.citacoes_oficiais if s.url not in permitidas
        )
    if c['op'] == 'correcao':
        row['nota'] = consolidar_correcao_discursiva(saida, c['exercicio']['espelho'])[
            'nota_obtida'
        ]
    return row


def consta_na_captura(item: Caso, sintese: str, citacao: str) -> bool:
    def normalizar(t):
        return re.sub('[^a-z0-9]', '', unicodedata.normalize('NFD', t.lower()))

    textos = (normalizar(r['texto']) for g in item['grupos'] for r in g['registros'])
    a, b = normalizar(sintese), normalizar(citacao)
    return bool(a and b) and any(a in texto and b in texto for texto in textos)


def executar(banco: Path, evidencias: Path | None, captura: Path | None = None) -> list[Caso]:
    casos = ler_amostra()
    brutos = (
        {x['id']: x for x in json.loads(captura.read_text(encoding='utf8'))['itens']}
        if captura
        else {}
    )
    links = defaultdict(set)
    with conectar(banco, somente_leitura=True) as con:
        for jid, url in con.execute('SELECT julgado_id,url FROM fontes_julgado'):
            links[jid].add(url)
        conflitos = {
            r[0]
            for r in con.execute(
                'SELECT julgado_id FROM vinculos GROUP BY julgado_id '
                'HAVING min(vinculante)!=max(vinculante)'
            )
        }
    resultados = []
    for c in casos:
        ctx = conferir_fonte(c, banco)
        if c['fonte'] not in links[ctx.julgado_id]:
            raise ValueError(f'Fonte não associada em {c["caso"]}')
        if captura and not consta_na_captura(
            brutos[ctx.dispositivo_id], ctx.sintese, ctx.citacao or ''
        ):
            raise ValueError(f'Sem correspondência na captura em {c["caso"]}')
        alertas = []
        if ctx.tema and 'mérito pendente' in ctx.tema:
            alertas.append('mérito pendente')
        if 'ausência de repercussão geral' in ctx.sintese.casefold() and ctx.vinculante:
            alertas.append('ausência de RG')
        if ctx.tema and ' e RE ' in ctx.tema:
            alertas.append('tema composto')
        if ctx.julgado_id in conflitos:
            alertas.append('força divergente')
        if ctx.divergencia_data:
            alertas.append('data divergente')
        if ctx.ano and any(m['ano'] > ctx.ano for m in ctx.marcos_emenda):
            alertas.append('EC posterior')
        if ctx.cat_curto == 'Controle concentrado' and ctx.classe not in (
            'ADI',
            'ADC',
            'ADO',
            'ADPF',
        ):
            alertas.append('classe atípica')
        if ctx.tema and not ctx.vinculante:
            alertas.append('tema sem vinculação')
        arq = evidencias / (ctx.julgado_id + '.json') if evidencias else None
        ev = json.loads(arq.read_text(encoding='utf8')) if arq and arq.exists() else None
        atual = carregar_contexto_julgado(c['slug'], c['julgado_id'], caminho_banco=banco)
        if atual is None:
            raise ValueError('Contexto atualizado indisponível.')
        row = avaliar(c, ev, atual, banco)
        sintese_antes = sintese_agora = ''
        if ev and c['op'] in ('tutor', 'discursiva'):
            if c['op'] == 'tutor':
                tutor = carregar_contexto_tutor(
                    c['slug'], historico=[], pergunta=c['pergunta'], caminho_banco=banco
                )
                if tutor is None:
                    raise ValueError('Tutor sem referência')
                prompt = montar_prompt_tutor(tutor)
            else:
                discursiva = carregar_contexto_discursiva(
                    c['slug'], banca=c['banca'], nivel='avancado', caminho_banco=banco
                )
                if discursiva is None:
                    raise ValueError('Discursiva sem referência')
                prompt = montar_prompt_gerar_discursiva(discursiva)
            sintese_antes = ctx.sintese in ev['prompt']
            sintese_agora = ctx.sintese in prompt
        resultados.append(
            dict(
                caso=c['caso'],
                titulo=c['titulo'],
                categoria=c['cat_curto'],
                categoria_ia=atual.cat_curto,
                tema_ia=atual.tema or '',
                sintese_inteira_antes=sintese_antes,
                sintese_inteira_agora=sintese_agora,
                banca=c.get('banca', ''),
                fonte=c['fonte'],
                slug=c['slug'],
                operacao=c['op'],
                contexto=' | '.join(alertas),
                **row,
            )
        )
    return resultados


def comparar(rows: list[Caso]) -> list[Caso]:
    """Usa a linha de base congelada. Nunca preenche lacunas com outras respostas."""
    with AMOSTRA.with_name('resultados.csv').open(encoding='utf-8-sig') as fp:
        original = list(csv.DictReader(fp, delimiter=';'))
    por_id = {r['caso']: r for r in rows}
    if len(por_id) != len(rows) or set(por_id) != {r['caso'] for r in original}:
        raise ValueError('Amostra incompleta ou duplicada.')
    comparacao = []
    for antes in original:
        depois = por_id[antes['caso']]
        if antes['estado'] == 'controle':
            if depois['estado'] != 'controle':
                raise ValueError('Controle convertido em geração.')
            continue
        for campo in (
            'titulo',
            'slug',
            'operacao',
            'banca',
            'modelo',
            'sha256_prompt',
            'sha256_resposta',
            'entrada',
            'saida',
            'raciocinio',
            'fonte',
        ):
            if str(depois[campo]) != antes[campo]:
                raise ValueError(f'Evidência divergente em {antes["caso"]} ({campo})')
        comparacao.append(
            {
                'caso': antes['caso'],
                'titulo': antes['titulo'],
                'dispositivo': antes['slug'],
                'operacao': antes['operacao'],
                'banca': antes['banca'],
                'antes': antes['estado'],
                'depois': depois['estado'],
                'motivo_antes': antes['falhas'],
                'motivo_depois': depois['falhas'],
                'categoria_captura': antes['categoria'],
                'categoria_ia': depois.get('categoria_ia', antes['categoria']),
                'tema_ia': depois.get('tema_ia', ''),
                'sintese_inteira_antes': depois.get('sintese_inteira_antes', ''),
                'sintese_inteira_agora': depois.get('sintese_inteira_agora', ''),
                'cortes_antes': antes['cortes'],
                'cortes_depois': depois['cortes'],
                'nota_antes': antes['nota'],
                'nota_depois': depois['nota'],
                'detalhe_ausente': depois.get('detalhe_ausente', ''),
                'fonte': antes['fonte'],
                'sha256_prompt': antes['sha256_prompt'],
                'sha256_resposta': antes['sha256_resposta'],
            }
        )
    if len(comparacao) != 200:
        raise ValueError('A rodada original tem 200 respostas.')
    return comparacao


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, default=caminho_banco_padrao())
    parser.add_argument('--evidencias', type=Path)
    parser.add_argument('--csv', type=Path)
    parser.add_argument('--captura', type=Path)
    parser.add_argument(
        '--comparar',
        action='store_true',
        help='Exige as 200 evidências originais e compara hashes e decisões por caso.',
    )
    args = parser.parse_args()
    if args.comparar and not args.evidencias:
        parser.error('--comparar exige --evidencias')
    rows = executar(args.db, args.evidencias, args.captura)
    print('Estados', dict(Counter(r['estado'] for r in rows)))
    print('Custo original estimado USD', round(sum(r['usd'] for r in rows), 7))
    if args.comparar:
        rows = comparar(rows)
        print('Antes → depois', dict(Counter((r['antes'], r['depois']) for r in rows)))
        print('Respostas idênticas', len(rows), 'Novas chamadas 0')
    if args.csv:
        with args.csv.open('x', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter=';', lineterminator='\n')
            writer.writeheader()
            writer.writerows(rows)


if __name__ == '__main__':
    main()
