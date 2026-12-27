"""Curadoria determinística do próprio Informativo STF, sem consultas externas."""

import hashlib
import re
from datetime import date, timedelta

# Semanas editoriais das três edições já presentes na estreia, conforme o calendário do STF.
# As novas entram na semana em que o coletor as vê pela primeira vez.
INICIAIS = {1239: '2026-12-01', 1240: '2026-12-10', 1241: '2026-12-17'}
CONTROLE = {'ADI', 'ADPF', 'ADC', 'ADO'}
ARTES = ('palacio', 'congresso', 'rio', 'pantanal', 'telas')


def artigos_cf(legislacao):
    """Somente artigos expressos no campo da CF. Não propagar a sigla para a linha seguinte."""
    numeros = []
    if not isinstance(legislacao, str):
        return numeros
    for linha in legislacao.splitlines():
        cabecalho = re.match(r'^\s*CF\s*/\s*(?:19)?88\s*[:,]\s*', linha, re.I)
        if not cabecalho:
            continue
        texto = linha[cabecalho.end() :]
        # Uma referência a outra norma encerra o bloco, mesmo sem quebra de linha.
        texto = re.split(
            r'\b(?:ADCT|Lei|Decreto|EC|LC|CPC|CPP|CP|CLT|CTN|Resolução)\b', texto, flags=re.I
        )[0]
        for item in texto.split(';'):
            # Uma lista de parágrafos pode conter vírgulas e a conjunção "e".
            item = re.sub(r'§§.*?(?=\barts?\.|$)', '', item, flags=re.I)
            item = re.sub(r'§\s*\d+[º°]?', '', item)
            for m in re.finditer(
                r'(?:^\s*(?:e\s+)?|,\s*(?:e\s+)?|\barts?\.\s*)(\d{1,3}(?:-[a-z])?)(?=[º°\s,.:]|$)',
                item,
                re.I,
            ):
                numero = m[1].lower()
                if numero not in numeros:
                    numeros.append(numero)
    return numeros


def _normalizar(texto):
    return ' '.join(texto.casefold().split())


def _identidade(nota):
    # Não unir, por exemplo, o mérito e os embargos julgados no mesmo dia.
    processo = nota['processo'].split(' · ')[0]
    incidente = re.sub(r'^[A-Za-z]+\s+[\d.]+', '', processo)
    return (
        _normalizar(nota['titulo']),
        _normalizar(nota['resumo']),
        nota['julgamento'],
        _normalizar(incidente),
    )


def agrupar(notas):
    """Uma ficha por texto e julgamento, preservando a lista dos processos representados."""
    grupos = {}
    for i, n in enumerate(notas):
        chave = _identidade(n)
        ficha = grupos.setdefault(
            chave, {**n, 'processos': [], 'artigos': [], 'areas': [], 'originais': []}
        )

        ficha['originais'].append(i)
        if n['processo'] not in ficha['processos']:
            ficha['processos'].append(n['processo'])
        for campo in ('areas', 'artigos'):
            for valor in n.get(campo, []):
                if valor not in ficha[campo]:
                    ficha[campo].append(valor)
        ficha['tem_tese'] = ficha.get('tem_tese', False) or n.get('tem_tese', False)
        ficha['rg'] = ficha.get('rg', False) or n.get('rg', False)
    for ficha in grupos.values():
        ficha['processo'] = ' · '.join(ficha['processos'])
        assinatura = '|'.join(_identidade(ficha)).encode()
        ficha['chave'] = hashlib.sha256(assinatura).hexdigest()[:16]
    return list(grupos.values())


def arquivar(anterior, itens, dia):
    """O arquivo contém apenas volumes que saíram da estante. Compatível com a edição v1."""
    anteriores = {v['numero']: v for v in anterior.get('arquivo', []) + anterior['itens']}
    volumes = []
    for v in itens:
        numero = v['numero']
        antigo = anteriores.pop(numero, {})
        referencia = antigo.get('referencia') or INICIAIS.get(numero) or dia.isoformat()
        volumes.append({**v, 'referencia': referencia})
    arquivo = []
    for numero, v in sorted(anteriores.items(), reverse=True)[:52]:
        referencia = v.get('referencia') or INICIAIS.get(numero) or anterior['data']
        arquivo.append({**v, 'referencia': referencia})
    return {'itens': volumes, 'arquivo': arquivo, 'data': dia.isoformat()}


def _prioridade(n):
    classe = n['processo'].split()[0]
    return (
        n['rg'],
        classe in CONTROLE,
        bool(n['artigos']),
        n.get('tem_tese', False),
        'Constitucional' in n['areas'],
        n['julgamento'],
        n['processo'],
        n['titulo'],
    )


def pergunta(resumo):
    # Recordação ativa. A resposta é sempre o resumo original, sem reescrever a tese.
    inicio = resumo.casefold()
    if inicio.startswith(
        ('é constitucional', 'é inconstitucional', 'são constitucionais', 'são inconstitucionais')
    ):
        return 'O STF reconheceu a constitucionalidade ou a inconstitucionalidade? Por quê?'
    if inicio.startswith(
        ('são compatíveis', 'são incompatíveis', 'é compatível', 'é incompatível')
    ):
        return 'Houve compatibilidade com a Constituição? Que condição orientou a resposta?'
    if inicio.startswith('é dever'):
        return 'A quem cabe o dever discutido e o que se exige para cumpri-lo?'
    return 'Qual foi a conclusão do STF e em que situação ela se aplica?'


def _selecionar(notas):
    # Nas edições curtas, deixar espaço para descobrir as demais notas na estante.
    limite = 3 if len(notas) <= 5 else 5
    destaques = sorted(notas, key=_prioridade, reverse=True)[:limite]
    for i, n in enumerate(destaques):
        n['pergunta'] = pergunta(n['resumo'])
        n['arte'] = ARTES[i]
        if i == 0:
            assunto = n['titulo'].casefold()
            if 'indígena' in assunto or 'ambiental' in assunto:
                n['arte'] = 'pantanal'
            elif 'educação' in assunto or 'magistério' in assunto:
                n['arte'] = 'telas'
        if n['rg']:
            n['motivo'] = 'Repercussão geral'
        elif n['processo'].split()[0] in CONTROLE:
            n['motivo'] = 'Controle concentrado'
        else:
            n['motivo'] = next(iter(n['areas']), 'Jurisprudência')
    return destaques


def semanas(dados):
    """Uma seleção por semana que recebeu conteúdo novo. Republicações não abrem edição."""
    por_semana = {}
    vistos = set()
    eventos = set()
    volumes = dados.get('arquivo', []) + dados['itens']
    for v in sorted(volumes, key=lambda v: v['numero']):
        numero = v['numero']
        ref = date.fromisoformat(v.get('referencia') or INICIAIS.get(numero) or dados['data'])
        inicio = ref - timedelta(days=ref.weekday())
        for ficha in agrupar(v['notas']):
            ficha.pop('originais')
            chave = _identidade(ficha)
            ocorrencias = {
                (re.sub(r'[\s.]', '', processo.casefold()), ficha['julgamento'], chave[1])
                for processo in ficha['processos']
            }
            repetida = chave in vistos or ocorrencias.issubset(eventos)
            vistos.add(chave)
            eventos.update(ocorrencias)
            if repetida:
                continue
            ficha.update(numero=numero, ancora=f'nota-{numero}-{ficha["chave"]}')
            semana = por_semana.setdefault(
                inicio,
                {
                    'inicio': inicio.isoformat(),
                    'fim': (inicio + timedelta(days=6)).isoformat(),
                    'mes': ref.strftime('%Y-%m'),
                    'notas': [],
                },
            )
            semana['notas'].append(ficha)
    for semana in por_semana.values():
        semana['destaques'] = _selecionar(semana.pop('notas'))
    return sorted(por_semana.values(), key=lambda s: s['inicio'], reverse=True)
