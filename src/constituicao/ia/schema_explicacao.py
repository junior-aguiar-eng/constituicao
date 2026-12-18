"""Schema determinístico, ficha técnica do SQLite e validador anti-alucinação (Etapa S5)."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import re
from typing import Any

from pydantic import BaseModel, Field

VERSAO_TEMPLATE_EXPLICACAO = 'v2'
MODELO_GEMINI_PADRAO = 'gemini-4-hydrogen'
LOCATION_VERTEX_PADRAO = 'global'

LIMITES_DA_FONTE_PADRAO = (
    'Explicação auxiliar gerada por IA exclusivamente a partir dos dados públicos oficiais '
    'deste registro no STF, sem vínculo institucional com o Tribunal. Consulte sempre o '
    'inteiro teor oficial no STF para aplicação em caso concreto.'
)

# A classificação é da base. Aqui só se detectam atribuições textuais explícitas.
_ATRIBUICAO = re.compile(
    r'\b(?:(?:efeitos?|for[cç]a|efic[aá]cia|car[aá]ter)\s+(?:vinculantes?|erga\s+omnes)|'
    r'(?:é|são|precedente|decisão|tese|acórdão)\s+vinculantes?|'
    r'vinculante\s+erga\s+omnes|vincula(?:m)?\s+(?:todos?|todas?|os|as|a|o|demais)\b|'
    r'(?:é|são)\s+de\s+(?:observância|aplica[cç][aã]o)\s+obrigat[oó]rias?|'
    r'obriga\s+toda\s+a\s+administra[cç][aã]o)\b',
    re.I,
)
_NEGACAO = re.compile(
    r'\b(?:sem|não|nunca|jamais|desprovid[oa]\s+de|não\s+(?:possui|tem|produz|gera|confere|'
    r'apresenta|detém|lhe\s+atribui|há|se\s+atribui|se\s+trata\s+de))\s+(?:qualquer\s+)?$',
    re.I,
)


def atribui_vinculacao(texto: str) -> bool:
    return any(not _NEGACAO.search(texto[: m.start()]) for m in _ATRIBUICAO.finditer(texto))


SYSTEM_INSTRUCTION = (
    'Você é um editor jurídico especializado em Direito Constitucional brasileiro.\n'
    'Sua tarefa é explicar um julgado oficial do Supremo Tribunal Federal (STF) de forma '
    'didática, curta, direta e estritamente fiel aos dados fornecidos.\n\n'
    'Regras obrigatórias:\n'
    '1. Base exclusiva na entrada: utilize apenas o dispositivo da CF/88, os marcos de '
    'Emenda Constitucional e os dados oficiais do julgado fornecidos. Nunca invente fatos, '
    'votos divergentes, datas, ministros, súmulas ou precedentes ausentes da entrada.\n'
    '2. Zero introdução genérica: nunca comece com "Neste julgado...", "O STF analisou..." '
    'ou "Trata-se de...". Vá direto ao ponto (ex.: "É inconstitucional...", '
    '"O STF fixou que...").\n'
    '3. Não copie a ementa literalmente: traduza a controvérsia, a tese firmada e o '
    'impacto prático em português claro para estudo e consulta jurídica.\n'
    '4. Respeite estritamente a força do precedente informada na entrada: jamais atribua '
    'efeito vinculante ou eficácia erga omnes a precedente indicado como persuasivo.\n'
    '5. Sem presunções: se a síntese oficial for sucinta ou não detalhar modulação de '
    'efeitos, registre essa limitação objetivamente em `pontos_de_atencao`.\n'
    '6. Concisão rigorosa: respeite os limites de itens e de tamanho de cada campo do JSON.'
)


@dataclasses.dataclass(slots=True)
class ContextoJulgadoIA:
    """Contexto fechado montado exclusivamente a partir do SQLite oficial (grounding estrito)."""

    dispositivo_id: str
    dispositivo_slug: str
    dispositivo_rotulo: str
    dispositivo_texto: str
    marcos_emenda: list[dict[str, Any]]
    julgado_id: str
    titulo: str
    classe: str | None
    categoria_stf: str
    cat_curto: str
    vinculante: bool
    orgao: str | None
    relator: str | None
    julgamento: str | None
    publicacao: str | None
    ano: int | None
    tema: str | None
    sintese: str
    citacao: str | None
    divergencia_data: dict[str, Any] | None = None


class SaidaDidaticaModelo(BaseModel):
    """Schema Pydantic imposto ao `gemini-4-hydrogen` via Structured Outputs."""

    o_que_decidiu: str = Field(
        min_length=10,
        max_length=460,
        description=(
            'Máximo 2 a 3 frases diretas em português claro: o que o STF decidiu e o '
            'resultado prático, sem introduções genéricas.'
        ),
    )
    controversia_constitucional: str = Field(
        min_length=10,
        max_length=360,
        description=(
            '1 a 2 frases: qual foi o conflito ou dúvida constitucional enfrentada pelo STF '
            'em torno do dispositivo.'
        ),
    )
    tese_e_fundamentos: list[str] = Field(
        min_length=2,
        max_length=4,
        description=(
            'De 2 a 4 itens objetivos (máx. 240 chars cada) com a tese firmada e a '
            'ratio decidendi ancoradas exclusivamente na entrada.'
        ),
    )
    impacto_na_constituicao: str = Field(
        min_length=10,
        max_length=400,
        description=(
            '1 parágrafo curto explicando como o julgado interpreta, restringe, amplia ou '
            'aplica exatamente o dispositivo da CF/88 vinculado.'
        ),
    )
    na_pratica_e_provas: list[str] = Field(
        min_length=2,
        max_length=3,
        description=(
            'De 2 a 3 itens práticos curtos: o que passa a valer, exceções relevantes e '
            'como o tema costuma ser cobrado em provas/OAB, respeitando a força do precedente.'
        ),
    )
    pontos_de_atencao: list[str] = Field(
        default_factory=list,
        max_length=3,
        description=(
            'Ressalvas objetivas (ex.: modulação, lacunas na síntese oficial ou cautela na '
            'aplicação). Pode retornar lista vazia se não houver ressalva adicional.'
        ),
    )
    regra_e_excecao: str = Field(
        default='',
        max_length=340,
        description=(
            'Estrutura direta para revisão de prova no formato "Regra: ... | Exceção: ..." '
            '(ou indicando quando não há exceção expressa na síntese oficial).'
        ),
    )
    pegadinhas_de_banca: list[str] = Field(
        default_factory=list,
        max_length=3,
        description=(
            'De 1 a 3 erros clássicos construídos por bancas (Cebraspe, FGV, FCC, Vunesp) '
            'sobre este julgado (máx. 220 chars cada).'
        ),
    )
    resumo_vespera: str = Field(
        default='',
        max_length=180,
        description='Frase única de memorização rápida para revisão de véspera.',
    )


def classificar_forca_precedente(categoria_stf: str, cat_curto: str, vinculante: bool) -> str:
    """Classifica a força do precedente 100% deterministicamente a partir do SQLite oficial."""
    cat_low = f'{categoria_stf} {cat_curto}'.lower()
    if 'súmula vinculante' in cat_low or 'sumula vinculante' in cat_low:
        return 'Vinculante (Súmula Vinculante · STF)'
    if 'controle concentrado' in cat_low:
        return 'Vinculante (Controle Concentrado · STF)'
    if 'repercussão geral' in cat_low or 'repercussao geral' in cat_low:
        return 'Vinculante (Repercussão Geral · Tema STF)'
    if vinculante:
        return 'Precedente qualificado vinculante (STF)'
    if 'súmula' in cat_low or 'sumula' in cat_low:
        return 'Súmula do STF (orientação consolidada persuasiva)'
    return 'Precedente persuasivo / Caso concreto (STF)'


def construir_ficha_tecnica(ctx: ContextoJulgadoIA) -> dict[str, Any]:
    """Monta cabeçalho técnico 100% determinístico vindo do SQLite (0 tokens de IA)."""
    return {
        'tribunal': 'Supremo Tribunal Federal (STF)',
        'titulo': ctx.titulo,
        'classe': ctx.classe or ctx.cat_curto,
        'categoria': ctx.cat_curto,
        'orgao': ctx.orgao or 'STF',
        'relator': ctx.relator or 'Não informado na captura',
        'julgamento': ctx.julgamento or 'Não informada na captura',
        'publicacao': ctx.publicacao or '—',
        'tema': ctx.tema,
        'forca_do_precedente': classificar_forca_precedente(
            ctx.categoria_stf, ctx.cat_curto, ctx.vinculante
        ),
        'vinculante': ctx.vinculante,
        'dispositivo': ctx.dispositivo_rotulo,
        'dispositivo_slug': ctx.dispositivo_slug,
    }


def gerar_hash_fonte(
    ctx: ContextoJulgadoIA,
    *,
    versao_template: str = VERSAO_TEMPLATE_EXPLICACAO,
) -> str:
    """Gera hash SHA-256 determinístico para invalidação automática do cache compartilhado."""
    payload = {'validacao': 2, 'versao_template': versao_template, **dataclasses.asdict(ctx)}
    serializado = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(serializado.encode('utf-8')).hexdigest()


def montar_prompt_usuario(ctx: ContextoJulgadoIA) -> str:
    """Constrói o prompt de contexto fechado enviado à Vertex AI."""
    forca = classificar_forca_precedente(ctx.categoria_stf, ctx.cat_curto, ctx.vinculante)
    marcos_txt = (
        ', '.join(f'{m.get("rotulo")} ({m.get("acao", "alterado")})' for m in ctx.marcos_emenda)
        if ctx.marcos_emenda
        else 'Nenhum marco de EC registrado neste dispositivo'
    )
    return (
        f'Dispositivo constitucional: {ctx.dispositivo_rotulo}\n'
        f'Texto oficial do dispositivo:\n{ctx.dispositivo_texto.strip()}\n'
        f'Marcos de Emenda Constitucional no dispositivo: {marcos_txt}\n\n'
        f'Tribunal: Supremo Tribunal Federal (STF)\n'
        f'Julgado: {ctx.titulo}\n'
        f'Categoria / Força oficial: {ctx.cat_curto} — {forca}\n'
        f'Órgão julgador: {ctx.orgao or "STF"}\n'
        f'Relatoria: {ctx.relator or "Não informada"}\n'
        f'Data de julgamento: {ctx.julgamento or "Não informada"}\n'
        f'Publicação: {ctx.publicacao or "Não informada"}\n'
        f'Tema RG: {ctx.tema or "Não aplicável"}\n'
        f'Síntese oficial do STF:\n{ctx.sintese.strip()}\n'
        f'Citação oficial:\n{(ctx.citacao or "").strip()}'
    )


def validar_e_montar_explicacao(
    ctx: ContextoJulgadoIA,
    saida: SaidaDidaticaModelo,
    *,
    modelo: str,
) -> dict[str, Any]:
    """Aplica travas anti-alucinação e injeta ficha técnica + avisos determinísticos."""
    texto_gerado = '. '.join(
        [
            saida.o_que_decidiu,
            saida.controversia_constitucional,
            *saida.tese_e_fundamentos,
            saida.impacto_na_constituicao,
            *saida.na_pratica_e_provas,
            *saida.pontos_de_atencao,
            saida.regra_e_excecao,
            *saida.pegadinhas_de_banca,
            saida.resumo_vespera,
        ]
    )
    if not ctx.vinculante and atribui_vinculacao(texto_gerado):
        raise ValueError(
            'Saída da IA rejeitada pelo validador: atribuiu efeito vinculante a precedente '
            'marcado como não vinculante na base oficial.'
        )

    avisos_det: list[str] = []
    if ctx.ano is not None and ctx.marcos_emenda:
        ecs_posteriores = [
            str(m['rotulo'])
            for m in ctx.marcos_emenda
            if isinstance(m.get('ano'), int) and int(m['ano']) > ctx.ano
        ]
        if ecs_posteriores:
            ecs_str = ', '.join(ecs_posteriores[:3])
            avisos_det.append(
                f'Julgado anterior a alteração constitucional posterior ({ecs_str}): '
                'verifique a compatibilidade com a redação vigente do dispositivo.'
            )

    if not ctx.vinculante:
        orgao_txt = f' ({ctx.orgao})' if ctx.orgao else ''
        avisos_det.append(
            f'Precedente não vinculante{orgao_txt}: possui força persuasiva e não vincula '
            'automaticamente demais órgãos do Judiciário ou da Administração.'
        )

    if ctx.divergencia_data:
        avisos_det.append(
            'Há divergência de data registrada entre a captura e o índice oficial do STF; '
            'confira a data no inteiro teor oficial.'
        )

    pontos_finais: list[str] = []
    for p in [*avisos_det, *saida.pontos_de_atencao]:
        limpo = p.strip()
        if limpo and limpo not in pontos_finais:
            pontos_finais.append(limpo[:320])
    if not pontos_finais:
        pontos_finais.append(
            'Confira eventuais modulações de efeitos ou ressalvas específicas no inteiro teor '
            'oficial disponível nos links do STF.'
        )

    return {
        'ficha_tecnica': construir_ficha_tecnica(ctx),
        'o_que_decidiu': saida.o_que_decidiu.strip(),
        'controversia_constitucional': saida.controversia_constitucional.strip(),
        'tese_e_fundamentos': [t.strip()[:260] for t in saida.tese_e_fundamentos if t.strip()],
        'impacto_na_constituicao': saida.impacto_na_constituicao.strip(),
        'na_pratica_e_provas': [p.strip()[:260] for p in saida.na_pratica_e_provas if p.strip()],
        'pontos_de_atencao': pontos_finais[:5],
        'regra_e_excecao': saida.regra_e_excecao.strip()[:340],
        'pegadinhas_de_banca': [p.strip()[:220] for p in saida.pegadinhas_de_banca if p.strip()][
            :3
        ],
        'resumo_vespera': saida.resumo_vespera.strip()[:180],
        'limites_da_fonte': LIMITES_DA_FONTE_PADRAO,
        'modelo': modelo,
        'versao_template': VERSAO_TEMPLATE_EXPLICACAO,
    }
