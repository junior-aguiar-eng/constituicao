"""Schema e validador da Síntese Panorâmica do Dispositivo (Etapa S9)."""

from __future__ import annotations

import dataclasses
import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, Field

from .schema_explicacao import RE_ALUCINACAO_VINCULANTE

VERSAO_TEMPLATE_PANORAMA = 'v1'

RODAPE_PANORAMA = (
    'Síntese panorâmica auxiliar gerada por IA exclusivamente a partir dos precedentes oficiais '
    'catalogados neste dispositivo da CF/88. Consulte sempre o inteiro teor no STF.'
)

SYSTEM_INSTRUCTION_PANORAMA = (
    'Você é um editor jurídico especializado em Direito Constitucional brasileiro.\n'
    'Sua tarefa é produzir uma síntese panorâmica estruturada da jurisprudência oficial do STF '
    'sobre um dispositivo específico da Constituição Federal de 1988.\n\n'
    'Regras obrigatórias:\n'
    '1. Base fechada: utilize exclusivamente o texto do dispositivo, os marcos de Emenda '
    'Constitucional e a lista de julgados fornecida na entrada.\n'
    '2. Em `precedentes_obrigatorios`, cite EXCLUSIVAMENTE títulos/IDs reais presentes na '
    'lista recebida — nunca invente precedentes ausentes.\n'
    '3. Nunca atribua efeito vinculante se não houver precedentes vinculantes na entrada.\n'
    '4. Seja conciso, direto e orientado a estudo para concursos e consulta prática.'
)


@dataclasses.dataclass(slots=True)
class ContextoPanoramaIA:
    dispositivo_id: str
    dispositivo_slug: str
    dispositivo_rotulo: str
    dispositivo_texto: str
    marcos_emenda: list[dict[str, Any]]
    julgados: list[dict[str, Any]]
    tem_vinculantes: bool


class PrecedentePanoramaItem(BaseModel):
    julgado_id: str = Field(min_length=2, max_length=80)
    titulo: str = Field(min_length=3, max_length=140)
    resumo_curto: str = Field(min_length=15, max_length=240)


class SaidaPanoramaDispositivo(BaseModel):
    entendimento_atual_dominante: str = Field(min_length=25, max_length=550)
    evolucao_e_impacto_ec: str = Field(min_length=20, max_length=450)
    precedentes_obrigatorios: list[PrecedentePanoramaItem] = Field(min_length=1, max_length=5)
    pontos_mais_cobrados: list[str] = Field(min_length=2, max_length=4)


def chave_cache_panorama(
    dispositivo_id: str,
    *,
    versao_template: str = VERSAO_TEMPLATE_PANORAMA,
) -> str:
    return f'{dispositivo_id}__{versao_template}'


def gerar_hash_panorama(
    ctx: ContextoPanoramaIA,
    *,
    versao_template: str = VERSAO_TEMPLATE_PANORAMA,
) -> str:
    payload = {
        'versao_template': versao_template,
        'dispositivo_id': ctx.dispositivo_id,
        'dispositivo_texto': ctx.dispositivo_texto,
        'marcos_emenda': ctx.marcos_emenda,
        'julgados': [
            (j['julgado_id'], j['sintese'], j.get('ano'), bool(j.get('vinculante')))
            for j in ctx.julgados
        ],
    }
    serializado = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(serializado.encode('utf-8')).hexdigest()


def montar_prompt_panorama(ctx: ContextoPanoramaIA) -> str:
    marcos_txt = (
        ', '.join(f'{m.get("rotulo")} ({m.get("acao", "alterado")})' for m in ctx.marcos_emenda)
        if ctx.marcos_emenda
        else 'Nenhum marco de EC registrado'
    )
    linhas = [
        f'Dispositivo constitucional: {ctx.dispositivo_rotulo}',
        f'Texto oficial:\n{ctx.dispositivo_texto.strip()}',
        f'Marcos de EC: {marcos_txt}',
        f'Possui precedentes vinculantes: {"Sim" if ctx.tem_vinculantes else "Não"}',
        '\nJulgados oficiais do STF catalogados neste dispositivo (use apenas estes IDs):',
    ]
    for j in ctx.julgados:
        forca = 'Vinculante' if j.get('vinculante') else j.get('cat_curto', 'Correlato')
        linhas.append(
            f'- [{j["julgado_id"]}] {j["titulo"]} ({forca}, {j.get("ano") or "s/ data"}): '
            f'{j["sintese"]}'
        )
    return '\n'.join(linhas)


def validar_e_montar_panorama(
    ctx: ContextoPanoramaIA,
    saida: SaidaPanoramaDispositivo,
    *,
    modelo: str,
) -> dict[str, Any]:
    ids_validos = {str(j['julgado_id']) for j in ctx.julgados}
    titulos_validos = {str(j['julgado_id']): str(j['titulo']) for j in ctx.julgados}

    precedentes_validados: list[dict[str, str]] = []
    for p in saida.precedentes_obrigatorios:
        jid = p.julgado_id.strip()
        if jid not in ids_validos:
            raise ValueError(
                f'Panorama rejeitado: citou julgado_id ausente da base do dispositivo ({jid}).'
            )
        precedentes_validados.append(
            {
                'julgado_id': jid,
                'titulo': titulos_validos[jid],
                'resumo_curto': p.resumo_curto.strip()[:240],
            }
        )

    texto_total = ' '.join(
        [
            saida.entendimento_atual_dominante,
            saida.evolucao_e_impacto_ec,
            *saida.pontos_mais_cobrados,
            *(p['resumo_curto'] for p in precedentes_validados),
        ]
    )
    if not ctx.tem_vinculantes and RE_ALUCINACAO_VINCULANTE.search(texto_total):
        raise ValueError(
            'Panorama rejeitado: atribuiu efeito vinculante a dispositivo sem vinculantes.'
        )

    return {
        'dispositivo_id': ctx.dispositivo_id,
        'dispositivo_slug': ctx.dispositivo_slug,
        'dispositivo_rotulo': ctx.dispositivo_rotulo,
        'total_julgados_analisados': len(ctx.julgados),
        'entendimento_atual_dominante': saida.entendimento_atual_dominante.strip(),
        'evolucao_e_impacto_ec': saida.evolucao_e_impacto_ec.strip(),
        'precedentes_obrigatorios': precedentes_validados,
        'pontos_mais_cobrados': [p.strip()[:240] for p in saida.pontos_mais_cobrados if p.strip()],
        'limites_da_fonte': RODAPE_PANORAMA,
        'modelo': modelo,
        'versao_template': VERSAO_TEMPLATE_PANORAMA,
    }


SYSTEM_INSTRUCTION_FLASHCARDS = (
    'Você é um especialista em revisão espaçada (Anki / SM-2) para Direito Constitucional.\n'
    'Sua tarefa é gerar de 3 a 5 flashcards atômicos, curtos e de alta retenção a partir do '
    'dispositivo da CF/88, dos grifos do estudante e/ou do julgado oficial do STF fornecidos.\n\n'
    'Regras obrigatórias:\n'
    '1. Grounding fechado: use apenas o conteúdo fornecido na entrada.\n'
    '2. Cada card testa um único conceito (prazo, quórum, exceção, competência ou tese STF).\n'
    '3. Nos cards do tipo `omissao_cloze`, use exatamente a sintaxe Anki `{{c1::termo}}` na '
    'frente e a explicação curta no verso.\n'
    '4. Jamais atribua efeito vinculante a precedente indicado como não vinculante.'
)


@dataclasses.dataclass(slots=True)
class ContextoFlashcardsIA:
    dispositivo_id: str
    dispositivo_slug: str
    dispositivo_rotulo: str
    dispositivo_texto: str
    julgado_id: str | None = None
    titulo_julgado: str | None = None
    sintese_julgado: str = ''
    vinculante: bool = True
    grifos_textos: list[str] = dataclasses.field(default_factory=list)


class FlashcardModelo(BaseModel):
    tipo: Literal['pergunta_resposta', 'omissao_cloze']
    frente: str = Field(min_length=12, max_length=420)
    verso: str = Field(min_length=8, max_length=520)


class SaidaFlashcardsIA(BaseModel):
    cards: list[FlashcardModelo] = Field(min_length=3, max_length=5)


def montar_prompt_flashcards(ctx: ContextoFlashcardsIA) -> str:
    linhas = [
        f'Dispositivo constitucional: {ctx.dispositivo_rotulo}',
        f'Texto oficial:\n{ctx.dispositivo_texto.strip()}',
    ]
    if ctx.grifos_textos:
        linhas.append('\nTrechos grifados pelo estudante (priorize estes pontos):')
        for g in ctx.grifos_textos[:6]:
            linhas.append(f'- "{g.strip()}"')
    if ctx.julgado_id and ctx.titulo_julgado:
        forca = 'Vinculante' if ctx.vinculante else 'Não vinculante (persuasivo)'
        linhas.append(f'\nJulgado STF ({forca}): {ctx.titulo_julgado}')
        if ctx.sintese_julgado:
            linhas.append(f'Síntese oficial: {ctx.sintese_julgado.strip()}')
    return '\n'.join(linhas)


def validar_flashcards_ia(
    ctx: ContextoFlashcardsIA,
    saida: SaidaFlashcardsIA,
) -> list[dict[str, str]]:
    textos: list[str] = []
    cards_out: list[dict[str, str]] = []
    for c in saida.cards:
        frente = c.frente.strip()
        verso = c.verso.strip()
        if c.tipo == 'omissao_cloze' and '{{c1::' not in frente:
            raise ValueError('Flashcard omissao_cloze deve conter marcação {{c1::...}} na frente.')
        textos.extend([frente, verso])
        cards_out.append({'tipo': c.tipo, 'frente': frente, 'verso': verso})
    if not ctx.vinculante and RE_ALUCINACAO_VINCULANTE.search(' '.join(textos)):
        raise ValueError(
            'Flashcards rejeitados: atribuíram efeito vinculante a precedente não vinculante.'
        )
    return cards_out
