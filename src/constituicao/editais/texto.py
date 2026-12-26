"""Leitura do conteúdo programático colado pelo estudante (etapa S23).

Separa o bloco de Direito Constitucional em itens numerados e cada item em assuntos.
Tudo aqui é determinístico e não consulta a base nem a rede.
"""

from __future__ import annotations

import dataclasses
import re
import unicodedata

# Cabe um edital inteiro colado; só o bloco de Constitucional é lido.
LIMITE_CARACTERES = 500_000
LIMITE_CARACTERES_BLOCO = 24_000
LIMITE_LINHA = 2_000
LIMITE_ITENS = 80
LIMITE_ASSUNTOS = 600

# Rodapés e cabeçalhos que os PDFs de edital repetem no meio do texto copiado.
_RUIDO = re.compile(
    r'(?:/\s*pg\.\s*\d+\s*$)|(?:\|\s*concurso\s+p[úu]blico\b.*\d+\s*$)'
    r'|(?:^\s*n[ºo°]\s*processo\s+proad\b)|(?:^\s*assinado digitalmente\b)'
    r'|(?:^\s*para validar este documento\b)|(?:^\s*p[áa]gina\s+\d+(?:\s+de\s+\d+)?\s*$)'
    r'|(?:^\s*(?-i:EDITAL\s+N[º°o.]|CONCURSO P[ÚU]BLICO PARA|PROVIMENTO DE CARGO))'
    r'|(?:^\s*(?-i:JUIZ SUBSTITUTO)\s*$)'
    r'|(?:^\s*\d{1,3}\s*$)|(?:^\s*\d{1,3}\s*tribunal de justi[çc]a do estado\b)',
    re.IGNORECASE,
)
_TITULO_CONSTITUCIONAL = re.compile(
    r'^\s*(?:[IVXLC]+\s*[.)\u2013-]\s*|\d{1,2}\s*[.)\u2013-]\s*)?'
    r'(?:NO[ÇC][ÕO]ES\s+DE\s+)?DIREITO\s+CONSTITUCIONAL\s*(?:[.]?\s*$|:\s*)'
)
_TITULO_DISCIPLINA = re.compile(
    r'^\s*(?:[IVXLC]+\s*[.)\u2013-]\s*|\d{1,2}\s*[.)\u2013-]\s*)?'
    r'(?:(?:NO[ÇC][ÕO]ES\s+D[EO]S?\s+)?(?:DIREITOS?|LEGISLA[ÇC][ÃA]O|L[ÍI]NGUA|INFORM[ÁA]TICA|'
    r'FORMA[ÇC][ÃA]O|HUMAN[ÍI]STICA|BLOCO|ANEXO|CONHECIMENTOS|ADMINISTRA[ÇC][ÃA]O|SOCIOLOGIA|'
    r'FILOSOFIA|[ÉE]TICA|TEORIA|PSICOLOGIA|RACIOC[ÍI]NIO)\b[^a-zà-ú:]*(?:$|:))'
)
# "3. Poder" e também "3 Poder", este só depois de ponto, como nos editais do Cebraspe.
_NUMERO_ITEM = re.compile(
    r'(?:(?:(?<=^)|(?<=[\s;.]))(\d{1,2})\s?\.\s*|(?:(?<=^)|(?<=[.;]\s))(\d{1,2})\s+)'
    r'(?=[A-ZÁÉÍÓÚÂÊÔÃÕÇ“"])'
)
_SUBNUMERO = re.compile(r'(?:(?<=^)|(?<=\s))\d{1,2}(?:\.\d{1,2})+\.?\s+(?=[A-ZÁÉÍÓÚÂÊÔÃÕÇ“"])')

# Palavras que, sozinhas, só completam o assunto anterior ("Natureza. Espécies.").
_GENERICAS = frozenset(
    [
        'natureza',
        'especie',
        'conceito',
        'classificacao',
        'caracteristica',
        'antecedente',
        'elemento',
        'funcao',
        'objeto',
        'historico',
        'historia',
        'evolucao',
        'estrutura',
        'organizacao',
        'competencia',
        'atribuicao',
        'funcionamento',
        'sistema',
        'instrumento',
        'garantia',
        'vedacao',
        'fundamento',
        'limite',
        'requisito',
        'finalidade',
        'forma',
        'tipo',
        'modalidade',
        'principio',
        'procedimento',
        'efeito',
        'exercicio',
        'controle',
        'legitimidade',
        'destinatario',
        'nocao',
        'geral',
        'aspecto',
        'disposicao',
        'preliminar',
        'responsabilidade',
        'juridica',
        'regime',
        'titular',
        'titularidade',
        'iniciativa',
        'prerrogativa',
        'impedimento',
        'orgao',
        'fonte',
        'alcance',
        'hipotese',
        'consequencia',
        'conteudo',
        'intervencao',
        'dever',
        'direito',
        'nocoes',
    ]
)
_VAZIAS = frozenset(
    [
        'de',
        'da',
        'do',
        'das',
        'dos',
        'e',
        'em',
        'no',
        'na',
        'nos',
        'nas',
        'ao',
        'aos',
        'as',
        'os',
        'um',
        'uma',
        'por',
        'para',
        'com',
        'sobre',
        'seu',
        'sua',
        'seus',
        'suas',
        'respectivo',
        'respectiva',
        'entre',
        'ou',
    ]
)


@dataclasses.dataclass(frozen=True, slots=True)
class ItemEdital:
    """Item numerado do edital com os assuntos que o compõem."""

    numero: str
    texto: str
    assuntos: tuple[str, ...]


def _sem_acentos(texto: str) -> str:
    return ''.join(c for c in unicodedata.normalize('NFKD', texto) if not unicodedata.combining(c))


def _singular(palavra: str) -> str:
    if len(palavra) <= 3 or not palavra.endswith('s'):
        return palavra
    for fim, troca in (('oes', 'ao'), ('aes', 'ao'), ('ais', 'al'), ('eis', 'el'), ('ns', 'm')):
        if palavra.endswith(fim):
            return palavra[: -len(fim)] + troca
    if palavra.endswith(('res', 'zes')) and len(palavra) > 5:
        return palavra[:-2]
    return palavra[:-1]


def palavras_com_ligacao(texto: str) -> list[tuple[str, str]]:
    """Palavras comparáveis, cada uma com o trecho que a separa da anterior."""
    # O PDF também solta a vogal depois do til: "açã o", "constituiçõ es".
    limpo = _sem_acentos(re.sub(r'(ç[ãõ])\s(?=(?:o|os|es)\b)', r'\1', texto)).lower()
    pares: list[tuple[str, str]] = []
    fim_anterior = 0
    for m in re.finditer(r'[a-z0-9]+', limpo):
        palavra = m.group()
        if palavra in _VAZIAS or (len(palavra) == 1 and not palavra.isdigit()):
            continue
        pares.append((_singular(palavra), limpo[fim_anterior : m.start()]))
        fim_anterior = m.end()
    return pares


def palavras(texto: str) -> list[str]:
    """Palavras comparáveis: minúsculas, sem acento, no singular e sem termos de ligação."""
    return [palavra for palavra, _ in palavras_com_ligacao(texto)]


def so_generico(texto: str) -> bool:
    termos = palavras(texto)
    return bool(termos) and all(p in _GENERICAS for p in termos)


def _eh_ruido(linha: str) -> bool:
    # Linha muito longa é texto corrido, e testá-la custaria caro à expressão regular.
    return not linha.strip() or (len(linha) <= LIMITE_LINHA and bool(_RUIDO.search(linha)))


def recortar_bloco(texto: str) -> str:
    """Isola o bloco de Direito Constitucional quando a pessoa cola mais do que ele."""
    brutas = texto.replace('\r\n', '\n').replace('\xa0', ' ').split('\n')
    linhas = [linha.rstrip() for linha in brutas if not _eh_ruido(linha)]
    inicios = [(i, m) for i, x in enumerate(linhas) if (m := _TITULO_CONSTITUCIONAL.match(x))]
    fins = [i for i, x in enumerate(linhas) if _TITULO_DISCIPLINA.match(x)] + [len(linhas)]
    if not inicios:
        fim = next(f for f in fins if f > 0 or f == len(linhas))
        return '\n'.join(linhas[:fim]).strip()
    blocos = []
    for i, titulo in inicios:
        fim = next(f for f in fins if f > i)
        blocos.append('\n'.join([linhas[i][titulo.end() :], *linhas[i + 1 : fim]]).strip())
    # O nome da disciplina também aparece em quadros do edital; o conteúdo é o maior bloco.
    return max((b for b in blocos if len(b) <= LIMITE_CARACTERES_BLOCO), key=len, default=blocos[0])


def _separar(texto: str) -> list[str]:
    """Separa em ponto, ponto e vírgula e dois-pontos fora de parênteses e de abreviações."""
    partes: list[str] = []
    atual: list[str] = []
    nivel = 0
    for i, c in enumerate(texto):
        if c in '([':
            nivel += 1
        elif c in ')]':
            nivel = max(0, nivel - 1)
        quebra = False
        if nivel == 0 and c in ';:':
            quebra = True
        elif nivel == 0 and c == '.':
            antes = ''.join(atual)
            seguinte = texto[i + 1 : i + 2]
            abreviacao = re.search(r'(?:\b(?:n|arts?|inc|al|cf|c/c|dec|res)|\d)$', antes, re.I)
            if seguinte in ('', ' ', '\n') or seguinte.isupper():
                quebra = not (abreviacao and re.match(r'\s*[\dºª°IVX]', texto[i + 1 :]))
        if quebra:
            partes.append(''.join(atual))
            atual = []
        else:
            atual.append(c)
    partes.append(''.join(atual))
    return [p.strip(' \n\t\u2013-,') for p in partes if re.search(r'\w', p)]


def dividir_assuntos(texto: str) -> tuple[str, ...]:
    """Divide um item em assuntos e junta ao anterior o que não tem sentido sozinho."""
    assuntos: list[str] = []
    for parte in _separar(texto):
        if assuntos and so_generico(parte):
            assuntos[-1] = f'{assuntos[-1]}; {parte}'
        else:
            assuntos.append(parte)
    return tuple(assuntos)


def ler_conteudo(texto: str) -> list[ItemEdital]:
    """Transforma o texto colado em itens numerados, na ordem do edital."""
    bloco = recortar_bloco(texto)
    if not bloco:
        return []
    corrido = re.sub(r'(\w)-\n(\w)', r'\1-\2', bloco)
    corrido = re.sub(r'\s+', ' ', corrido).replace(' -', '-')
    corrido = _SUBNUMERO.sub('', corrido)
    marcas: list[tuple[int, int, int]] = []
    esperado = 1
    for m in _NUMERO_ITEM.finditer(corrido):
        numero = int(m.group(1) or m.group(2))
        if numero == esperado:
            marcas.append((numero, m.start(), m.end()))
            esperado += 1
    itens: list[ItemEdital] = []
    if not marcas:
        return [ItemEdital('', corrido, dividir_assuntos(corrido))]
    if corrido[: marcas[0][1]].strip():
        antes = corrido[: marcas[0][1]].strip()
        itens.append(ItemEdital('', antes, dividir_assuntos(antes)))
    for i, (numero, _, comeco) in enumerate(marcas):
        fim = marcas[i + 1][1] if i + 1 < len(marcas) else len(corrido)
        conteudo = corrido[comeco:fim].strip()
        if conteudo:
            itens.append(ItemEdital(str(numero), conteudo, dividir_assuntos(conteudo)))
    return itens
