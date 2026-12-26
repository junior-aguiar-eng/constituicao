"""Schemas Pydantic, engenharia de banca (FGV/Cebraspe/FCC/Vunesp) e validador de treino (S9)."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import re
import statistics
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from .precedentes import INSTRUCAO_FONTE, VERSAO_VALIDACAO, complemento, referencia, validar_alcance
from .schema_explicacao import atribui_vinculacao

BANCAS_VALIDAS: tuple[str, ...] = ('cebraspe', 'fgv', 'fcc', 'vunesp')
VERSAO_TEMPLATE_TREINO = 'v1'

ROTULO_BANCA: dict[str, str] = {
    'cebraspe': 'Cebraspe (Certo/Errado)',
    'fgv': 'FGV (Caso Concreto)',
    'fcc': 'FCC (Lei Seca + STF)',
    'vunesp': 'Vunesp (Objetiva Direta)',
}

ERROS_CAUSAIS_VALIDOS: tuple[str, ...] = (
    'regra_desconhecida',
    'excecao_ignorada',
    'competencia_legitimidade',
    'prazo_quorum',
    'marco_temporal_ec',
    'lei_vs_jurisprudencia',
    'leitura_comando',
)

EMPHASIS_RE = re.compile(r'(?<!\\)(?:\*\*|__|\*(?=\S)|(?<=\S)\*|(?<!\w)_(?=\S)|(?<=\S)_(?!\w))')

RODAPE_TRANSPARENCIA_TREINO = (
    'Questões inéditas geradas por IA para treino exclusivamente a partir do registro oficial '
    'da CF/88 e do STF, sem vínculo institucional com o Tribunal ou com as bancas examinadoras.'
)

SYSTEM_INSTRUCTION_BASE = (
    'Você é um examinador jurídico sênior especializado em Direito Constitucional brasileiro.\n'
    'Sua tarefa é elaborar uma bateria de 3 questões INÉDITAS estritamente ancoradas no '
    'dispositivo da CF/88 e nos dados oficiais do STF fornecidos na entrada.\n\n'
    'Regras inegociáveis:\n'
    '1. Grounding fechado: utilize apenas o dispositivo da CF/88, os marcos de Emenda '
    'Constitucional e os julgados fornecidos na entrada. Nunca invente súmulas, temas, '
    'datas, votos ou precedentes externos.\n'
    '2. Respeite estritamente a força do precedente informada: jamais atribua efeito '
    'vinculante ou eficácia erga omnes a precedente indicado como não vinculante.\n'
    '3. Texto limpo sem pistas visuais: proibido usar negrito (**), itálico (*), sublinhado '
    'ou marcadores Markdown no enunciado ou nas alternativas.\n'
    '4. Qualidade de banca real: nenhuma questão pode ser resolvida por mera definição '
    'escolar ou palavra absoluta caricata; cada item deve exigir subsunção real.\n'
    '5. Gabarito juridicamente inequívoco: antes de finalizar, revise se a justificativa '
    'comprova 100% o gabarito escolhido sem ambiguidade.\n'
)

INSTRUCOES_POR_BANCA: dict[str, str] = {
    'cebraspe': (
        'Padrão CEBRASPE (Certo/Errado — 3 itens independentes):\n'
        '- Proposição declarativa única, seca, formal e impessoal (1 a 3 linhas direta; '
        '2 a 5 linhas se mini-caso enxuto — proibido textão narrativo).\n'
        '- Lente obrigatória no próprio enunciado: deixe claro se o julgamento é à luz '
        'da CF/88 ou da jurisprudência do STF.\n'
        '- Use 3 técnicas distintas entre os 3 itens (ex.: inversão regravs.exceção, troca de '
        'competência/autoridade, prazo/quórum, concessiva "Ainda que...", requisito '
        'cumulativovs.alternativo, paráfrase fiel de alta distância ou mini-caso enxuto).\n'
        '- Convenções da banca: item incompleto porém verdadeiro é CERTO; restrição '
        'indevida é ERRADO; nunca use "sempre/nunca/exclusivamente" como muleta automática '
        'de erro.\n'
        '- Equilíbrio obrigatório: a bateria de 3 itens deve conter pelo menos 1 CERTO (C) '
        'e 1 ERRADO (E).'
    ),
    'fgv': (
        'Padrão FGV (Caso Concreto — 3 questões de 5 alternativas A-E):\n'
        '- Cada enunciado apresenta situação hipotética concisa com personagens comuns '
        '(ex.: "João, servidor público...") fornecendo FATOS operativos — nunca entregue '
        'no enunciado a conclusão valorativa pronta.\n'
        '- Exija ao menos 2 passos jurídicos encadeados (classificação + consequência ou '
        'regra + exceção).\n'
        '- Distratores de alta qualidade: cada alternativa errada deve conter parcela '
        'plausível + um único vício fatal distinto (pressuposto, competência, momento ou '
        'efeito). Proibido justificativas vazias como "errada" ou "não se aplica".\n'
        '- Equivalência de extensão obrigatória: mantenha as 5 alternativas A-E com '
        'comprimento equilibrado (a correta não pode ser a única alternativa longa ou '
        'cheia de qualificadores).'
    ),
    'fcc': (
        'Padrão FCC (Lei Seca + Jurisprudência STF — 3 questões de 5 alternativas A-E):\n'
        '- Combine literalidade exata do dispositivo constitucional com a tese firmada '
        'pelo STF, explorando ressalvas, competências e exceções expressas.\n'
        '- Mantenha as 5 alternativas A-E com extensão equilibrada, sem pistas visuais '
        'ou absurdos caricatos, e com justificativa objetiva para cada alternativa.'
    ),
    'vunesp': (
        'Padrão VUNESP (Objetiva Direta — 3 questões de 5 alternativas A-E):\n'
        '- Enunciado limpo e objetivo focado em regra geral + exceção expressa do '
        'dispositivo e do precedente do STF.\n'
        '- Mantenha as 5 alternativas A-E com extensão equilibrada e justificativa '
        'concisa indicando o erro exato de cada distrator.'
    ),
}


@dataclasses.dataclass(slots=True)
class ContextoTreinoIA:
    """Contexto fechado do SQLite para gerar bateria de treino (julgado ou dispositivo)."""

    dispositivo_id: str
    dispositivo_slug: str
    dispositivo_rotulo: str
    dispositivo_texto: str
    secao_id: str
    marcos_emenda: list[dict[str, Any]]
    julgado_id: str | None
    titulo_julgado: str | None
    categoria_stf: str
    cat_curto: str
    vinculante: bool
    orgao: str | None
    relator: str | None
    julgamento: str | None
    ano: int | None
    tema: str | None
    sintese: str
    precedentes_vinculantes: list[dict[str, Any]] = dataclasses.field(default_factory=list)


def _normalizar_tecnica_banca(valor: Any) -> Any:
    if isinstance(valor, str):
        limpo = ' '.join(valor.split()).strip()
        if len(limpo) > 80:
            limpo = limpo[:80].rstrip(' ,;:-')
        return limpo or 'regra_e_excecao'
    return valor


class AlternativaQuestao(BaseModel):
    letra: Literal['A', 'B', 'C', 'D', 'E']
    texto: str = Field(min_length=8, max_length=500)
    justificativa_curta: str = Field(min_length=12, max_length=380)


class QuestaoCertoErrado(BaseModel):
    tipo: Literal['certo_errado']
    enunciado: str = Field(min_length=30, max_length=900)
    gabarito: Literal['C', 'E']
    comentario_gabarito: str = Field(min_length=30, max_length=850)
    pegadinha_explorada: str = Field(min_length=10, max_length=360)
    fundamento_oficial: str = Field(min_length=8, max_length=300)
    tecnica_banca: str = Field(default='regra_e_excecao', max_length=80)
    erro_causal_tipico: Literal[
        'regra_desconhecida',
        'excecao_ignorada',
        'competencia_legitimidade',
        'prazo_quorum',
        'marco_temporal_ec',
        'lei_vs_jurisprudencia',
        'leitura_comando',
    ] = 'regra_desconhecida'

    @field_validator('tecnica_banca', mode='before')
    @classmethod
    def _ajustar_tecnica_ce(cls, valor: Any) -> Any:
        return _normalizar_tecnica_banca(valor)


class QuestaoMultiplaEscolha(BaseModel):
    tipo: Literal['multipla_escolha']
    enunciado: str = Field(min_length=30, max_length=1400)
    alternativas: list[AlternativaQuestao] = Field(min_length=5, max_length=5)
    gabarito: Literal['A', 'B', 'C', 'D', 'E']
    comentario_gabarito: str = Field(min_length=30, max_length=1000)
    pegadinha_explorada: str = Field(min_length=10, max_length=360)
    fundamento_oficial: str = Field(min_length=8, max_length=300)
    tecnica_banca: str = Field(default='subsunção_caso_concreto', max_length=80)
    erro_causal_tipico: Literal[
        'regra_desconhecida',
        'excecao_ignorada',
        'competencia_legitimidade',
        'prazo_quorum',
        'marco_temporal_ec',
        'lei_vs_jurisprudencia',
        'leitura_comando',
    ] = 'regra_desconhecida'

    @field_validator('tecnica_banca', mode='before')
    @classmethod
    def _ajustar_tecnica_mc(cls, valor: Any) -> Any:
        return _normalizar_tecnica_banca(valor)


class SaidaBateriaCertoErrado(BaseModel):
    banca: Literal['cebraspe']
    foco_resumido: str = Field(min_length=10, max_length=320)
    questoes: list[QuestaoCertoErrado] = Field(min_length=3, max_length=5)


class SaidaBateriaMultiplaEscolha(BaseModel):
    banca: Literal['fgv', 'fcc', 'vunesp']
    foco_resumido: str = Field(min_length=10, max_length=320)
    questoes: list[QuestaoMultiplaEscolha] = Field(min_length=3, max_length=5)


SaidaBateriaTreino = SaidaBateriaCertoErrado | SaidaBateriaMultiplaEscolha


def chave_cache_treino(
    dispositivo_id: str,
    julgado_id: str | None,
    banca: str,
    *,
    versao_template: str = VERSAO_TEMPLATE_TREINO,
) -> str:
    alvo = julgado_id.strip() if julgado_id else 'dispositivo'
    return f'{dispositivo_id}__{alvo}__{banca.strip().lower()}__{versao_template}'


def gerar_hash_treino(
    ctx: ContextoTreinoIA,
    banca: str,
    *,
    versao_template: str = VERSAO_TEMPLATE_TREINO,
) -> str:
    payload = {
        'validacao': VERSAO_VALIDACAO,
        'complemento': complemento(ctx.julgado_id, ctx.tema),
        'versao_template': versao_template,
        'banca': banca.strip().lower(),
        **dataclasses.asdict(ctx),
    }
    serializado = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(serializado.encode('utf-8')).hexdigest()


def montar_system_instruction_treino(banca: str) -> str:
    b = banca.strip().lower()
    if b not in INSTRUCOES_POR_BANCA:
        raise ValueError(f"Banca inválida: '{banca}'.")
    return (
        f'{SYSTEM_INSTRUCTION_BASE}\n{INSTRUCOES_POR_BANCA[b]}\n'
        'Limite tecnica_banca a uma expressão de até 60 caracteres. '
        'Se a banca apresentar uma premissa falsa, refute-a expressamente no comentário. '
        'Nos comentários e justificativas, refira-se ao conteúdo das alternativas, nunca à '
        'letra, pois a ordem das alternativas é redistribuída após a geração. ' + INSTRUCAO_FONTE
    )


def montar_prompt_treino(ctx: ContextoTreinoIA, banca: str) -> str:
    marcos_txt = (
        ', '.join(f'{m.get("rotulo")} ({m.get("acao", "alterado")})' for m in ctx.marcos_emenda)
        if ctx.marcos_emenda
        else 'Nenhum marco de EC registrado neste dispositivo'
    )
    linhas = [
        f'Banca alvo: {ROTULO_BANCA.get(banca, banca)}',
        f'Dispositivo constitucional: {ctx.dispositivo_rotulo}',
        f'Texto oficial do dispositivo:\n{ctx.dispositivo_texto.strip()}',
        f'Marcos de Emenda Constitucional: {marcos_txt}',
    ]
    if ctx.julgado_id and ctx.titulo_julgado:
        forca = referencia(ctx.julgado_id, ctx.cat_curto, ctx.vinculante, ctx.tema)
        linhas.extend(
            [
                '',
                f'Julgado oficial do STF: {ctx.titulo_julgado}',
                f'Categoria e alcance: {ctx.cat_curto} — {forca}',
            ]
        )
        if not ctx.vinculante:
            linhas.append(
                'Atenção obrigatória: este precedente NÃO é vinculante. '
                'Não atribua efeito vinculante ou eficácia erga omnes nas respostas ou comentários.'
            )
        linhas.extend(
            [
                f'Órgão julgador: {ctx.orgao or "STF"}',
                f'Relatoria: {ctx.relator or "Não informada"}',
                f'Data de julgamento: {ctx.julgamento or "Não informada"}',
                f'Tema RG: {ctx.tema or "Não aplicável"}',
                f'Síntese oficial do STF:\n{ctx.sintese.strip()}',
            ]
        )
    elif ctx.precedentes_vinculantes:
        linhas.append('\nPrecedentes vinculantes oficiais do STF neste dispositivo:')
        for p in ctx.precedentes_vinculantes[:5]:
            alcance = p.get('alcance') or p['cat_curto']
            linhas.append(
                f'- {p["titulo"]} ({alcance}, {p.get("ano") or "s/ data"}): {p["sintese"]}'
            )
    else:
        linhas.append('\nFoco exclusivo na letra seca do dispositivo (sem precedentes vinculados).')
    return '\n'.join(linhas)


LETRAS_ALTERNATIVAS: tuple[str, ...] = ('A', 'B', 'C', 'D', 'E')
REFERENCIA_LETRA_RE = re.compile(
    r'\b(?:alternativas?|letras?|op[çc](?:ão|ões)|assertivas?|itens?)\s+["“(]?[A-E]\b'
    r'|\([A-E]\)|(?<![\w-])[A-E]\)'
)


def redistribuir_gabarito(
    alternativas: list[dict[str, str]],
    gabarito: str,
    textos_referencia: list[str],
    semente: str,
) -> tuple[list[dict[str, str]], str]:
    """Move a correta para uma posição derivada da semente, sem tocar no conteúdo.

    Modelos concentram o gabarito nas letras centrais. A posição passa a depender do hash
    da questão, mantendo a ordem relativa dos distratores. Se algum texto citar uma letra,
    a ordem original é preservada para não desalinhar a referência.
    """
    if any(REFERENCIA_LETRA_RE.search(t) for t in textos_referencia):
        return alternativas, gabarito
    correta = next(a for a in alternativas if a['letra'] == gabarito)
    distratores = [a for a in alternativas if a['letra'] != gabarito]
    alvo = int(hashlib.sha256(semente.encode('utf-8')).hexdigest(), 16) % len(alternativas)
    ordem = [*distratores[:alvo], correta, *distratores[alvo:]]
    return (
        [{**alt, 'letra': letra} for letra, alt in zip(LETRAS_ALTERNATIVAS, ordem, strict=True)],
        LETRAS_ALTERNATIVAS[alvo],
    )


def _hash_questao(dispositivo_slug: str, banca: str, enunciado: str) -> str:
    bruto = f'{dispositivo_slug}|{banca}|{enunciado.strip().lower()}'
    return hashlib.sha256(bruto.encode('utf-8')).hexdigest()[:16]


_PREMISSA_HIPOTETICA_RE = re.compile(
    r'\b(?:sustent(?:ou|ando)|aleg(?:ou|ando)|afirm(?:ou|ando)|defend(?:eu|endo)|'
    r'argument(?:ou|ando)|aduz(?:iu|indo)|entend(?:eu|endo)|invoc(?:ou|ando)|requer(?:eu|endo)|'
    r'sob\s+(?:o\s+argumento|o\s+fundamento|a\s+alega[çc][ãa]o|a\s+premissa)\s+de)\s+que\b',
    re.I,
)
_REFUTACAO_COMENTARIO_RE = re.compile(
    r'\b(?:improcede|n[ãa]o\s+procede|incorreta|equivocada|sem\s+raz[ãa]o|'
    r'n[ãa]o\s+(?:tem|assiste)\s+raz[ãa]o|n[ãa]o\s+prospera|n[ãa]o\s+prevalece|'
    r'n[ãa]o\s+se\s+sustenta|descabid[oa]|'
    r'n[ãa]o\s+(?:possui|tem|ostenta|gera|produz|confere|se\s+reveste\s+de)\s+'
    r'(?:efeito|for[çc]a|efic[áa]cia)\s+(?:vinculante|erga\s+omnes)|'
    r'sem\s+(?:efeito|for[çc]a|efic[áa]cia)\s+(?:vinculante|erga\s+omnes)|'
    r'precedente\s+(?:meramente\s+)?persuasiv[oa])\b',
    re.I,
)


def validar_bateria_treino(
    ctx: ContextoTreinoIA,
    saida: SaidaBateriaTreino,
    *,
    modelo: str,
    banca: str,
    max_razao_extensao: float = 1.85,
) -> dict[str, Any]:
    """Aplica validadores determinísticos (FGV/Cebraspe + anti-alucinação + aviso EC)."""
    b = banca.strip().lower()
    if b not in BANCAS_VALIDAS:
        raise ValueError(f"Banca inválida: '{banca}'.")
    if saida.banca != b:
        raise ValueError(f'Banca divergente na saída da IA: esperado {b}, obtido {saida.banca}.')

    textos_checagem: list[str] = [saida.foco_resumido]
    justificativas_distratores: list[str] = []
    questoes_saida: list[dict[str, Any]] = []

    if b == 'cebraspe':
        if not isinstance(saida, SaidaBateriaCertoErrado):
            raise ValueError('Banca Cebraspe exige SaidaBateriaCertoErrado.')
        gabaritos = {q.gabarito for q in saida.questoes}
        if len(gabaritos) < 2:
            raise ValueError(
                'Bateria Cebraspe rejeitada: deve alternar pelo menos um item CERTO e um ERRADO.'
            )
        for q in saida.questoes:
            if EMPHASIS_RE.search(q.enunciado):
                raise ValueError('Enunciado Cebraspe contém marcação Markdown/negrito proibida.')
            if q.gabarito == 'C':
                textos_checagem.append(q.enunciado)
            textos_checagem.extend([q.comentario_gabarito, q.fundamento_oficial])
            questoes_saida.append(
                {
                    'tipo': 'certo_errado',
                    'questao_hash': _hash_questao(ctx.dispositivo_slug, b, q.enunciado),
                    'enunciado': q.enunciado.strip(),
                    'alternativas': [],
                    'gabarito': q.gabarito,
                    'comentario_gabarito': q.comentario_gabarito.strip(),
                    'pegadinha_explorada': q.pegadinha_explorada.strip(),
                    'fundamento_oficial': q.fundamento_oficial.strip(),
                    'tecnica_banca': q.tecnica_banca.strip(),
                    'erro_causal_tipico': q.erro_causal_tipico,
                }
            )
    else:
        if not isinstance(saida, SaidaBateriaMultiplaEscolha):
            raise ValueError(f'Banca {b} exige SaidaBateriaMultiplaEscolha.')
        for q in saida.questoes:
            if EMPHASIS_RE.search(q.enunciado):
                raise ValueError('Enunciado contém marcação Markdown/negrito proibida.')
            letras = [alt.letra for alt in q.alternativas]
            if letras != ['A', 'B', 'C', 'D', 'E']:
                raise ValueError(
                    'Questão de múltipla escolha deve ter exatamente 5 alternativas únicas A-E.'
                )
            comprimentos: list[int] = []
            len_correta = 0
            lens_distratores: list[int] = []
            alts_out: list[dict[str, str]] = []
            for alt in q.alternativas:
                if EMPHASIS_RE.search(alt.texto):
                    raise ValueError(f'Alternativa {alt.letra} contém Markdown/negrito proibido.')
                tam = len(alt.texto.strip())
                comprimentos.append(tam)
                if alt.letra == q.gabarito:
                    len_correta = tam
                    textos_checagem.append(alt.texto)
                    textos_checagem.append(alt.justificativa_curta)
                else:
                    lens_distratores.append(tam)
                    justificativas_distratores.append(alt.justificativa_curta)
                alts_out.append(
                    {
                        'letra': alt.letra,
                        'texto': alt.texto.strip(),
                        'justificativa_curta': alt.justificativa_curta.strip(),
                    }
                )
            min_len = min(comprimentos)
            max_len = max(comprimentos)
            if min_len >= 20 and (max_len / min_len) > max_razao_extensao:
                raise ValueError(
                    f'Desequilíbrio de extensão nas alternativas ({max_len}/{min_len} > '
                    f'{max_razao_extensao:.2f}): risco de pista visual na alternativa correta.'
                )
            mediana_dist = statistics.median(lens_distratores)
            if (
                mediana_dist >= 20
                and len_correta == max_len
                and (len_correta / mediana_dist) > 1.55
            ):
                raise ValueError(
                    f'Alternativa correta discrepante em extensão '
                    f'({len_correta}/{mediana_dist:.0f} > 1.55): risco de pista visual.'
                )
            # Discurso indireto hipotético só se exclui quando a tese é refutada.
            premissa = _PREMISSA_HIPOTETICA_RE.search(q.enunciado)
            refutada = _REFUTACAO_COMENTARIO_RE.search(q.comentario_gabarito)
            enunciado = q.enunciado
            if premissa and refutada:
                # Manter as afirmações do narrador fora da oração da personagem.
                resto = re.split(r'(?<=[;.!?])\s+', enunciado[premissa.end() :], maxsplit=1)
                enunciado = enunciado[: premissa.start()] + ' ' + ' '.join(resto[1:])
            textos_checagem.append(enunciado)
            textos_checagem.extend([q.comentario_gabarito, q.fundamento_oficial])
            questao_hash = _hash_questao(ctx.dispositivo_slug, b, q.enunciado)
            alts_out, gabarito = redistribuir_gabarito(
                alts_out,
                q.gabarito,
                [
                    q.comentario_gabarito,
                    q.pegadinha_explorada,
                    q.fundamento_oficial,
                    *(alt['justificativa_curta'] for alt in alts_out),
                ],
                questao_hash,
            )
            questoes_saida.append(
                {
                    'tipo': 'multipla_escolha',
                    'questao_hash': questao_hash,
                    'enunciado': q.enunciado.strip(),
                    'alternativas': alts_out,
                    'gabarito': gabarito,
                    'comentario_gabarito': q.comentario_gabarito.strip(),
                    'pegadinha_explorada': q.pegadinha_explorada.strip(),
                    'fundamento_oficial': q.fundamento_oficial.strip(),
                    'tecnica_banca': q.tecnica_banca.strip(),
                    'erro_causal_tipico': q.erro_causal_tipico,
                }
            )

    validar_alcance(ctx.julgado_id, ctx.cat_curto, ctx.vinculante, '\n'.join(textos_checagem))
    for just in justificativas_distratores:
        validar_alcance(ctx.julgado_id, ctx.cat_curto, ctx.vinculante, just, refutacao_erro=True)
    if not ctx.vinculante and (
        any(atribui_vinculacao(t) for t in textos_checagem)
        or any(atribui_vinculacao(t, refutacao_erro=True) for t in justificativas_distratores)
    ):
        raise ValueError(
            'Bateria de treino rejeitada: atribuiu efeito vinculante a precedente não vinculante.'
        )

    avisos_ec: list[str] = []
    if ctx.ano is not None and ctx.marcos_emenda:
        ecs_post = [
            str(m['rotulo'])
            for m in ctx.marcos_emenda
            if isinstance(m.get('ano'), int) and int(m['ano']) > ctx.ano
        ]
        if ecs_post:
            avisos_ec.append(
                f'Atenção à Emenda Constitucional posterior ({", ".join(ecs_post[:3])}): '
                'confira a compatibilidade com a redação vigente do dispositivo.'
            )

    return {
        'banca': b,
        'banca_rotulo': ROTULO_BANCA[b],
        'dispositivo_id': ctx.dispositivo_id,
        'dispositivo_slug': ctx.dispositivo_slug,
        'dispositivo_rotulo': ctx.dispositivo_rotulo,
        'julgado_id': ctx.julgado_id,
        'titulo_julgado': ctx.titulo_julgado,
        'foco_resumido': saida.foco_resumido.strip(),
        'questoes': questoes_saida,
        'avisos': avisos_ec,
        'limites_da_fonte': RODAPE_TRANSPARENCIA_TREINO,
        'modelo': modelo,
        'versao_template': VERSAO_TEMPLATE_TREINO,
    }
