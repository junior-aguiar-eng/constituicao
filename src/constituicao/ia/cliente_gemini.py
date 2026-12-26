"""Cliente Vertex AI (`google-genai`, `gemini-4-hydrogen`) e mock determinístico para CI (S5/S9)."""

from __future__ import annotations

import dataclasses
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

from .schema_estudo_ia import (
    SYSTEM_INSTRUCTION_DISCURSIVA_CORRIGIR,
    SYSTEM_INSTRUCTION_DISCURSIVA_GERAR,
    SYSTEM_INSTRUCTION_FLASHCARDS,
    SYSTEM_INSTRUCTION_PANORAMA,
    SYSTEM_INSTRUCTION_TUTOR,
    CitacaoTutorItem,
    ContextoDiscursivaIA,
    ContextoFlashcardsIA,
    ContextoPanoramaIA,
    ContextoTutorIA,
    FlashcardModelo,
    ItemCorrecaoEspelho,
    ItemEspelhoDiscursiva,
    PrecedentePanoramaItem,
    SaidaCorrecaoDiscursiva,
    SaidaEnunciadoDiscursiva,
    SaidaFlashcardsIA,
    SaidaPanoramaDispositivo,
    SaidaTutorIA,
    montar_prompt_corrigir_discursiva,
    montar_prompt_flashcards,
    montar_prompt_gerar_discursiva,
    montar_prompt_panorama,
    montar_prompt_tutor,
)
from .schema_explicacao import (
    LOCATION_VERTEX_PADRAO,
    MODELO_GEMINI_PADRAO,
    SYSTEM_INSTRUCTION,
    ContextoJulgadoIA,
    SaidaDidaticaModelo,
    montar_prompt_usuario,
)
from .schema_treino import (
    AlternativaQuestao,
    ContextoTreinoIA,
    QuestaoCertoErrado,
    QuestaoMultiplaEscolha,
    SaidaBateriaCertoErrado,
    SaidaBateriaMultiplaEscolha,
    SaidaBateriaTreino,
    montar_prompt_treino,
    montar_system_instruction_treino,
)

TModel = TypeVar('TModel', bound=BaseModel)


class ClienteGeminiError(RuntimeError):
    """Erro de comunicação, validação ou resposta da Vertex AI / Gemini API."""

    def __init__(self, mensagem: str, *, tokens_entrada: int = 0, tokens_saida: int = 0):
        super().__init__(mensagem)
        self.tokens_entrada = tokens_entrada
        self.tokens_saida = tokens_saida


@dataclasses.dataclass(slots=True, frozen=True)
class ResultadoGeracaoIA:
    saida: Any
    modelo: str
    tokens_entrada: int
    tokens_saida: int


class ClienteGeminiProtocol(Protocol):
    """Contrato desacoplado entre a camada de serviço e o provedor Gemini."""

    @property
    def modelo(self) -> str: ...

    def gerar_explicacao(self, ctx: ContextoJulgadoIA) -> ResultadoGeracaoIA: ...
    def gerar_treino(self, ctx: ContextoTreinoIA, banca: str) -> ResultadoGeracaoIA: ...
    def gerar_panorama(self, ctx: ContextoPanoramaIA) -> ResultadoGeracaoIA: ...
    def gerar_flashcards(self, ctx: ContextoFlashcardsIA) -> ResultadoGeracaoIA: ...
    def gerar_resposta_tutor(self, ctx: ContextoTutorIA) -> ResultadoGeracaoIA: ...
    def gerar_discursiva(self, ctx: ContextoDiscursivaIA) -> ResultadoGeracaoIA: ...
    def corrigir_discursiva(
        self,
        *,
        dispositivo_rotulo: str,
        banca: str,
        enunciado: str,
        comandos: list[str],
        espelho: list[dict[str, Any]],
        resposta_usuario: str,
    ) -> ResultadoGeracaoIA: ...


class ClienteGeminiVertex:
    """Cliente oficial via Vertex AI (`vertexai=True`, `location='global'`) com reuso de sessão."""

    def __init__(
        self,
        *,
        project: str | None = None,
        location: str = LOCATION_VERTEX_PADRAO,
        modelo: str = MODELO_GEMINI_PADRAO,
        api_key: str | None = None,
        thinking_budget: int = 256,
        thinking_level: str = 'LOW',
        max_output_tokens: int = 6144,
    ) -> None:
        from google import genai

        self._modelo = (modelo or MODELO_GEMINI_PADRAO).strip()
        self._thinking_budget = max(0, int(thinking_budget))
        self._thinking_level = (thinking_level or 'LOW').strip().upper() or 'LOW'
        self._max_output_tokens = max(600, int(max_output_tokens))

        if project:
            self._client = genai.Client(
                vertexai=True,
                project=project.strip(),
                location=(location or LOCATION_VERTEX_PADRAO).strip(),
            )
        elif api_key:
            self._client = genai.Client(api_key=api_key.strip())
        else:
            raise ClienteGeminiError(
                'Configure IA_VERTEX_PROJECT (recomendado para créditos Google Cloud) '
                'ou GEMINI_API_KEY.'
            )

    @property
    def modelo(self) -> str:
        return self._modelo

    def _gerar_estruturado(
        self,
        *,
        prompt: str,
        system_instruction: str,
        schema_cls: type[TModel],
        thinking_level_override: str | None = None,
        max_output_tokens_override: int | None = None,
    ) -> ResultadoGeracaoIA:
        from google.genai import types

        teto_tokens = (
            max(self._max_output_tokens, int(max_output_tokens_override))
            if max_output_tokens_override is not None
            else self._max_output_tokens
        )
        kwargs_cfg: dict[str, object] = {
            'system_instruction': system_instruction,
            'max_output_tokens': teto_tokens,
            'response_mime_type': 'application/json',
            'response_schema': schema_cls,
        }
        nome_modelo = self._modelo.rsplit('/', 1)[-1].lower()
        if nome_modelo.startswith(('gemini-3', 'gemini-4')):
            nivel = (thinking_level_override or self._thinking_level).strip().upper()
            kwargs_cfg['thinking_config'] = types.ThinkingConfig(thinking_level=nivel)
        elif nome_modelo.startswith('gemini-2.5'):
            kwargs_cfg['thinking_config'] = types.ThinkingConfig(
                thinking_budget=self._thinking_budget
            )

        try:
            response = self._client.models.generate_content(
                model=self._modelo,
                contents=prompt,
                config=types.GenerateContentConfig(**kwargs_cfg),
            )
        except Exception as exc:
            raise ClienteGeminiError(
                f'Falha na chamada à Vertex AI ({self._modelo}): {exc}'
            ) from exc

        usage = getattr(response, 'usage_metadata', None)
        tok_in = int(getattr(usage, 'prompt_token_count', 0) or 0)
        tok_out = int(getattr(usage, 'candidates_token_count', 0) or 0)
        tok_out += int(getattr(usage, 'thoughts_token_count', 0) or 0)

        candidatos = getattr(response, 'candidates', None) or []
        finish_reason = getattr(candidatos[0], 'finish_reason', None) if candidatos else None
        try:
            saida = schema_cls.model_validate_json(response.text or '')
        except ValueError as exc:
            detalhe = (
                f' (finish_reason={finish_reason}, tokens_saida={tok_out})' if finish_reason else ''
            )
            raise ClienteGeminiError(
                f'Resposta vazia ou fora do schema {schema_cls.__name__}{detalhe}.',
                tokens_entrada=tok_in,
                tokens_saida=tok_out,
            ) from exc

        return ResultadoGeracaoIA(
            saida=saida,
            modelo=self._modelo,
            tokens_entrada=tok_in,
            tokens_saida=tok_out,
        )

    def gerar_explicacao(self, ctx: ContextoJulgadoIA) -> ResultadoGeracaoIA:
        return self._gerar_estruturado(
            prompt=montar_prompt_usuario(ctx),
            system_instruction=SYSTEM_INSTRUCTION,
            schema_cls=SaidaDidaticaModelo,
        )

    def gerar_treino(self, ctx: ContextoTreinoIA, banca: str) -> ResultadoGeracaoIA:
        b = banca.strip().lower()
        schema_cls: type[BaseModel] = (
            SaidaBateriaCertoErrado if b == 'cebraspe' else SaidaBateriaMultiplaEscolha
        )
        return self._gerar_estruturado(
            prompt=montar_prompt_treino(ctx, b),
            system_instruction=montar_system_instruction_treino(b),
            schema_cls=schema_cls,
            max_output_tokens_override=8192 if b != 'cebraspe' else None,
        )

    def gerar_panorama(self, ctx: ContextoPanoramaIA) -> ResultadoGeracaoIA:
        return self._gerar_estruturado(
            prompt=montar_prompt_panorama(ctx),
            system_instruction=SYSTEM_INSTRUCTION_PANORAMA,
            schema_cls=SaidaPanoramaDispositivo,
        )

    def gerar_flashcards(self, ctx: ContextoFlashcardsIA) -> ResultadoGeracaoIA:
        return self._gerar_estruturado(
            prompt=montar_prompt_flashcards(ctx),
            system_instruction=SYSTEM_INSTRUCTION_FLASHCARDS,
            schema_cls=SaidaFlashcardsIA,
        )

    def gerar_resposta_tutor(self, ctx: ContextoTutorIA) -> ResultadoGeracaoIA:
        return self._gerar_estruturado(
            prompt=montar_prompt_tutor(ctx),
            system_instruction=SYSTEM_INSTRUCTION_TUTOR,
            schema_cls=SaidaTutorIA,
        )

    def gerar_discursiva(self, ctx: ContextoDiscursivaIA) -> ResultadoGeracaoIA:
        return self._gerar_estruturado(
            prompt=montar_prompt_gerar_discursiva(ctx),
            system_instruction=SYSTEM_INSTRUCTION_DISCURSIVA_GERAR,
            schema_cls=SaidaEnunciadoDiscursiva,
        )

    def corrigir_discursiva(
        self,
        *,
        dispositivo_rotulo: str,
        banca: str,
        enunciado: str,
        comandos: list[str],
        espelho: list[dict[str, Any]],
        resposta_usuario: str,
    ) -> ResultadoGeracaoIA:
        return self._gerar_estruturado(
            prompt=montar_prompt_corrigir_discursiva(
                dispositivo_rotulo=dispositivo_rotulo,
                banca=banca,
                enunciado=enunciado,
                comandos=comandos,
                espelho=espelho,
                resposta_usuario=resposta_usuario,
            ),
            system_instruction=SYSTEM_INSTRUCTION_DISCURSIVA_CORRIGIR,
            schema_cls=SaidaCorrecaoDiscursiva,
            thinking_level_override='MEDIUM',
        )


class ClienteGeminiMemoria:
    """Cliente determinístico em memória para testes automatizados no CI (sem rede externa)."""

    def __init__(self, *, modelo: str = MODELO_GEMINI_PADRAO) -> None:
        self._modelo = modelo
        self.total_chamadas = 0
        self.falhar_proxima = False

    @property
    def modelo(self) -> str:
        return self._modelo

    def gerar_explicacao(self, ctx: ContextoJulgadoIA) -> ResultadoGeracaoIA:
        self.total_chamadas += 1
        if self.falhar_proxima:
            self.falhar_proxima = False
            raise ClienteGeminiError('Falha simulada na Vertex AI.')

        sintese_curta = ctx.sintese.strip().rstrip('.')
        if len(sintese_curta) > 220:
            sintese_curta = sintese_curta[:217].rstrip(' ,;:') + '…'

        forca_resumo = (
            'Possui força vinculante para Administração e Judiciário.'
            if ctx.vinculante
            else 'Atua como precedente persuasivo no caso concreto examinado pelo STF.'
        )
        saida = SaidaDidaticaModelo(
            o_que_decidiu=f'O STF fixou entendimento em {ctx.titulo}: {sintese_curta}.',
            controversia_constitucional=(
                f'Definir o alcance e os limites constitucionais aplicáveis a '
                f'{ctx.dispositivo_rotulo} na hipótese julgada em {ctx.titulo}.'
            ),
            tese_e_fundamentos=[
                f'Tese central registrada no STF: {sintese_curta}.',
                f'Julgamento realizado no âmbito de {ctx.orgao or "STF"} ({ctx.cat_curto}).',
            ],
            impacto_na_constituicao=(
                f'Delimita a interpretação prática de {ctx.dispositivo_rotulo} da CF/88 '
                'com base na jurisprudência oficial consolidada no registro.'
            ),
            na_pratica_e_provas=[
                forca_resumo,
                f'Atenção em provas e peças práticas à incidência direta sobre '
                f'{ctx.dispositivo_rotulo}.',
            ],
            pontos_de_atencao=[],
            regra_e_excecao=(
                f'Regra: aplica-se a orientação de {ctx.titulo} ao {ctx.dispositivo_rotulo} '
                '| Exceção: observar ressalvas fáticas do inteiro teor oficial.'
            ),
            pegadinhas_de_banca=[
                f'Inverter a regra firmada em {ctx.titulo} ou ignorar a força do precedente.',
                f'Confundir a abrangência do {ctx.dispositivo_rotulo} com hipóteses não previstas.',
            ],
            resumo_vespera=f'{ctx.titulo} ({ctx.dispositivo_rotulo}): {sintese_curta[:110]}.',
        )
        return ResultadoGeracaoIA(
            saida=saida,
            modelo=self._modelo,
            tokens_entrada=780,
            tokens_saida=420,
        )

    def gerar_treino(self, ctx: ContextoTreinoIA, banca: str) -> ResultadoGeracaoIA:
        self.total_chamadas += 1
        if self.falhar_proxima:
            self.falhar_proxima = False
            raise ClienteGeminiError('Falha simulada na Vertex AI.')

        b = banca.strip().lower()
        alvo = ctx.titulo_julgado or ctx.dispositivo_rotulo
        saida: SaidaBateriaTreino
        if b == 'cebraspe':
            saida = SaidaBateriaCertoErrado(
                banca='cebraspe',
                foco_resumido=f'Treino Cebraspe sobre {alvo} ({ctx.dispositivo_rotulo}).',
                questoes=[
                    QuestaoCertoErrado(
                        tipo='certo_errado',
                        enunciado=(
                            f'À luz do STF em {alvo} sobre {ctx.dispositivo_rotulo}, '
                            'a aplicação da norma constitucional exige observância dos parâmetros '
                            'fixados no registro oficial.'
                        ),
                        gabarito='C',
                        comentario_gabarito=(
                            f'Correto. A proposição reproduz fielmente a diretriz registrada em '
                            f'{alvo} para {ctx.dispositivo_rotulo}.'
                        ),
                        pegadinha_explorada='Paráfrase fiel sem restrição indevida.',
                        fundamento_oficial=f'{ctx.dispositivo_rotulo} · {alvo}',
                        tecnica_banca='parafrase_fiel',
                        erro_causal_tipico='regra_desconhecida',
                    ),
                    QuestaoCertoErrado(
                        tipo='certo_errado',
                        enunciado=(
                            f'Segundo a jurisprudência do STF em {alvo}, é dispensável observar '
                            f'os limites constitucionais previstos em {ctx.dispositivo_rotulo} '
                            'quando houver conveniência administrativa.'
                        ),
                        gabarito='E',
                        comentario_gabarito=(
                            f'Errado. A conveniência administrativa não afasta os parâmetros '
                            f'constitucionais de {ctx.dispositivo_rotulo} analisados em {alvo}.'
                        ),
                        pegadinha_explorada='Inversão regra vs. exceção para dispensar requisito.',
                        fundamento_oficial=f'{ctx.dispositivo_rotulo} · {alvo}',
                        tecnica_banca='inversao_regra_excecao',
                        erro_causal_tipico='excecao_ignorada',
                    ),
                    QuestaoCertoErrado(
                        tipo='certo_errado',
                        enunciado=(
                            f'Considere que autoridade pública descumpra os critérios de {alvo} '
                            f'ao interpretar {ctx.dispositivo_rotulo}. Nessa situação, o ato '
                            'sujeita-se ao controle constitucional cabível.'
                        ),
                        gabarito='C',
                        comentario_gabarito=(
                            f'Correto. O descumprimento dos parâmetros constitucionais em '
                            f'{ctx.dispositivo_rotulo} admite controle conforme o ordenamento.'
                        ),
                        pegadinha_explorada='Mini-caso enxuto com consequência jurídica direta.',
                        fundamento_oficial=f'{ctx.dispositivo_rotulo} · {alvo}',
                        tecnica_banca='mini_caso_enxuto',
                        erro_causal_tipico='leitura_comando',
                    ),
                ],
            )
        else:

            def _q_me(idx: int, gab: str) -> QuestaoMultiplaEscolha:
                alts = [
                    AlternativaQuestao(
                        letra='A',
                        texto=(
                            f'Aplica-se integralmente a orientação de {alvo} ao caso, '
                            'respeitados os limites previstos no texto constitucional.'
                        ),
                        justificativa_curta=(
                            'Correta: reflete fielmente o entendimento oficial.'
                            if gab == 'A'
                            else 'Incorreta: desconsidera a distinção exigida pelo enunciado.'
                        ),
                    ),
                    AlternativaQuestao(
                        letra='B',
                        texto=(
                            f'Afasta-se a incidência de {ctx.dispositivo_rotulo} no caso, '
                            'prevalecendo critério administrativo discricionário local.'
                        ),
                        justificativa_curta=(
                            'Correta: enquadra adequadamente a hipótese apresentada.'
                            if gab == 'B'
                            else 'Incorreta: discricionariedade não afasta a norma constitucional.'
                        ),
                    ),
                    AlternativaQuestao(
                        letra='C',
                        texto=(
                            f'Condiciona-se a aplicação de {ctx.dispositivo_rotulo} no caso '
                            'à edição prévia de decreto regulamentar do Poder Executivo.'
                        ),
                        justificativa_curta=(
                            'Correta: observa os requisitos formais exigidos na questão.'
                            if gab == 'C'
                            else 'Incorreta: não há exigência de decreto executivo prévio.'
                        ),
                    ),
                    AlternativaQuestao(
                        letra='D',
                        texto=(
                            'Reconhece-se nulidade automática da lei federal analisada, '
                            'sem necessidade de exame dos requisitos do caso concreto.'
                        ),
                        justificativa_curta=(
                            'Correta: corresponde à consequência jurídica fixada.'
                            if gab == 'D'
                            else 'Incorreta: generaliza consequência sem exame dos requisitos.'
                        ),
                    ),
                    AlternativaQuestao(
                        letra='E',
                        texto=(
                            f'Permite-se a dispensa dos parâmetros fixados em {alvo}, '
                            'desde que haja autorização posterior de órgão administrativo.'
                        ),
                        justificativa_curta=(
                            'Correta: sintetiza a ressalva aplicável ao caso concreto.'
                            if gab == 'E'
                            else 'Incorreta: autorização administrativa não convalida violação.'
                        ),
                    ),
                ]
                return QuestaoMultiplaEscolha(
                    tipo='multipla_escolha',
                    enunciado=(
                        f'Questão prática {idx}: Maria, servidora pública, enfrenta controvérsia '
                        f'envolvendo {ctx.dispositivo_rotulo} à luz de {alvo}. Considerando os '
                        'dados oficiais do STF, assinale a alternativa juridicamente correta.'
                    ),
                    alternativas=alts,
                    gabarito=gab,  # type: ignore[arg-type]
                    comentario_gabarito=(
                        f'A alternativa {gab} traduz corretamente a aplicação de {alvo} ao '
                        f'{ctx.dispositivo_rotulo}, observados os limites do registro oficial.'
                    ),
                    pegadinha_explorada='Troca de pressuposto e convalidação indevida.',
                    fundamento_oficial=f'{ctx.dispositivo_rotulo} · {alvo}',
                    tecnica_banca='subsuncao_caso_concreto',
                    erro_causal_tipico='regra_desconhecida',
                )

            saida = SaidaBateriaMultiplaEscolha(
                banca=b,  # type: ignore[arg-type]
                foco_resumido=f'Treino {b.upper()} sobre {alvo} ({ctx.dispositivo_rotulo}).',
                questoes=[_q_me(1, 'A'), _q_me(2, 'A'), _q_me(3, 'A')],
            )

        return ResultadoGeracaoIA(
            saida=saida,
            modelo=self._modelo,
            tokens_entrada=920,
            tokens_saida=740,
        )

    def gerar_panorama(self, ctx: ContextoPanoramaIA) -> ResultadoGeracaoIA:
        self.total_chamadas += 1
        if self.falhar_proxima:
            self.falhar_proxima = False
            raise ClienteGeminiError('Falha simulada na Vertex AI.')

        principais = [
            PrecedentePanoramaItem(
                julgado_id=str(j['julgado_id']),
                titulo=str(j['titulo']),
                resumo_curto=(str(j['sintese'])[:190].strip() or f'Precedente {j["titulo"]}.'),
            )
            for j in ctx.julgados[:3]
        ]
        ec_txt = (
            f'O dispositivo registra {len(ctx.marcos_emenda)} marco(s) de Emenda Constitucional '
            'que devem ser observados na leitura cronológica dos precedentes.'
            if ctx.marcos_emenda
            else 'Não há marcos de Emenda Constitucional registrados neste dispositivo.'
        )
        saida = SaidaPanoramaDispositivo(
            entendimento_atual_dominante=(
                f'A jurisprudência oficial do STF sobre {ctx.dispositivo_rotulo} consolida '
                f'parâmetros objetivos a partir de {len(ctx.julgados)} precedente(s) analisado(s).'
            ),
            evolucao_e_impacto_ec=ec_txt,
            precedentes_obrigatorios=principais,
            pontos_mais_cobrados=[
                f'Incidência prática do {ctx.dispositivo_rotulo} conforme a jurisprudência do STF.',
                'Distinção entre regra constitucional geral e exceções reconhecidas pelo Tribunal.',
            ],
        )
        return ResultadoGeracaoIA(
            saida=saida,
            modelo=self._modelo,
            tokens_entrada=860,
            tokens_saida=510,
        )

    def gerar_flashcards(self, ctx: ContextoFlashcardsIA) -> ResultadoGeracaoIA:
        self.total_chamadas += 1
        if self.falhar_proxima:
            self.falhar_proxima = False
            raise ClienteGeminiError('Falha simulada na Vertex AI.')

        alvo = ctx.titulo_julgado or ctx.dispositivo_rotulo
        trecho = ctx.grifos_textos[0][:80] if ctx.grifos_textos else ctx.dispositivo_rotulo
        saida = SaidaFlashcardsIA(
            cards=[
                FlashcardModelo(
                    tipo='pergunta_resposta',
                    frente=f'Qual o núcleo constitucional do {ctx.dispositivo_rotulo} ({alvo})?',
                    verso=(
                        f'Fixa diretriz oficial aplicável a {ctx.dispositivo_rotulo}, '
                        'devendo ser observada conforme o registro do STF.'
                    ),
                ),
                FlashcardModelo(
                    tipo='omissao_cloze',
                    frente=f'Em {ctx.dispositivo_rotulo}, destaque-se: {{{{c1::{trecho}}}}}.',
                    verso=f'Ponto central extraído de {ctx.dispositivo_rotulo} ({alvo}).',
                ),
                FlashcardModelo(
                    tipo='pergunta_resposta',
                    frente=f'Em provas de concurso, qual cuidado principal em {alvo}?',
                    verso=(
                        'Distinguir a regra geral das exceções e verificar a força do precedente '
                        'no texto constitucional vigente.'
                    ),
                ),
            ]
        )
        return ResultadoGeracaoIA(
            saida=saida,
            modelo=self._modelo,
            tokens_entrada=540,
            tokens_saida=360,
        )

    def gerar_resposta_tutor(self, ctx: ContextoTutorIA) -> ResultadoGeracaoIA:
        self.total_chamadas += 1
        if self.falhar_proxima:
            self.falhar_proxima = False
            raise ClienteGeminiError('Falha simulada na Vertex AI (tutor).')

        sem_prec = not bool(ctx.precedentes)
        nota_prec = (
            f'A base oficial indexa {len(ctx.precedentes)} precedente(s) relevante(s) para '
            f'{ctx.dispositivo_rotulo}.'
            if ctx.precedentes
            else (
                f'Não há precedente indexado na base oficial para este ponto específico em '
                f'{ctx.dispositivo_rotulo}; a análise restringe-se ao texto literal da CF/88.'
            )
        )
        saida = SaidaTutorIA(
            resposta=(
                f'Com base em {ctx.dispositivo_rotulo} da CF/88, sobre sua dúvida '
                f'("{ctx.pergunta_atual[:90]}"): o dispositivo estabelece regra constitucional '
                f'expressa e deve ser interpretado em conjunto com suas remissões internas. '
                f'{nota_prec}'
            ),
            citacoes_oficiais=[
                CitacaoTutorItem(
                    rotulo=ctx.dispositivo_rotulo,
                    url=f'/cf/{ctx.dispositivo_slug}',
                )
            ],
            sem_precedente_na_base=sem_prec,
            proxima_pergunta_sugerida=(
                f'Quais são as exceções práticas aplicadas pelo STF ao {ctx.dispositivo_rotulo}?'
            ),
        )
        return ResultadoGeracaoIA(
            saida=saida,
            modelo=self._modelo,
            tokens_entrada=620,
            tokens_saida=280,
        )

    def gerar_discursiva(self, ctx: ContextoDiscursivaIA) -> ResultadoGeracaoIA:
        self.total_chamadas += 1
        if self.falhar_proxima:
            self.falhar_proxima = False
            raise ClienteGeminiError('Falha simulada na Vertex AI (discursiva gerar).')

        saida = SaidaEnunciadoDiscursiva(
            enunciado=(
                f'[{ctx.banca.upper()} - {ctx.nivel.title()}] Determinado ente federativo editou '
                'ato normativo restringindo alcance de garantia prevista no '
                f'{ctx.dispositivo_rotulo} da Constituição Federal de 1988. A parte interessada '
                'ingressou com medida judicial alegando violação direta à ordem constitucional '
                'e à jurisprudência consolidada do STF.'
            ),
            comandos=[
                (
                    'a) Indique o regime jurídico aplicável conforme o '
                    f'{ctx.dispositivo_rotulo} da CF/88.'
                ),
                (
                    'b) Analise a compatibilidade do ato com a jurisprudência do STF '
                    'e os limites de atuação estatal.'
                ),
            ],
            espelho=[
                ItemEspelhoDiscursiva(
                    codigo='E1',
                    criterio=(
                        f'Identificar corretamente o conteúdo normativo e o alcance do '
                        f'{ctx.dispositivo_rotulo} da CF/88.'
                    ),
                    fundamento_oficial=f'{ctx.dispositivo_rotulo} da CF/88',
                    peso=5.0,
                ),
                ItemEspelhoDiscursiva(
                    codigo='E2',
                    criterio=(
                        'Demonstrar a incidência do controle constitucional e os limites '
                        'interpretativos firmados pelo STF sobre a matéria.'
                    ),
                    fundamento_oficial=(
                        ctx.precedentes[0][:140]
                        if ctx.precedentes
                        else f'Jurisprudência STF sobre {ctx.dispositivo_rotulo}'
                    ),
                    peso=5.0,
                ),
            ],
        )
        return ResultadoGeracaoIA(
            saida=saida,
            modelo=self._modelo,
            tokens_entrada=710,
            tokens_saida=430,
        )

    def corrigir_discursiva(
        self,
        *,
        dispositivo_rotulo: str,
        banca: str,
        enunciado: str,
        comandos: list[str],
        espelho: list[dict[str, Any]],
        resposta_usuario: str,
    ) -> ResultadoGeracaoIA:
        self.total_chamadas += 1
        if self.falhar_proxima:
            self.falhar_proxima = False
            raise ClienteGeminiError('Falha simulada na Vertex AI (discursiva corrigir).')

        tamanho = len(resposta_usuario.strip())
        fator = 0.85 if tamanho >= 120 else 0.5
        itens: list[ItemCorrecaoEspelho] = []
        for idx, item in enumerate(espelho, start=1):
            peso = float(item.get('peso') or 5.0)
            nota = round(peso * fator, 2)
            atendido = 'integral' if fator >= 0.8 else 'parcial'
            itens.append(
                ItemCorrecaoEspelho(
                    codigo=str(item.get('codigo') or f'E{idx}'),
                    criterio=str(item.get('criterio') or 'Critério constitucional'),
                    peso=peso,
                    nota_item=nota,
                    atendido=atendido,
                    comentario=(
                        'O candidato abordou o núcleo do critério referente a '
                        f'{dispositivo_rotulo}, podendo aprofundar a citação do fundamento oficial.'
                    ),
                )
            )
        saida = SaidaCorrecaoDiscursiva(
            itens=itens,
            sintese_geral=(
                f'Resposta coerente no padrão {banca.upper()} sobre {dispositivo_rotulo}, '
                'com boa estruturação argumentativa e espaço para maior precisão terminológica.'
            ),
            pontos_fortes=[
                f'Enquadramento constitucional adequado ao {dispositivo_rotulo}.',
                'Clareza na resposta aos comandos propostos.',
            ],
            lacunas_identificadas=[
                'Explicitar de forma mais direta os requisitos do espelho oficial.',
            ],
            sugestao_melhoria=(
                'Inicie cada parágrafo respondendo objetivamente à letra do comando, '
                'citando o dispositivo literal da CF/88 e o precedente vinculante aplicável.'
            ),
        )
        return ResultadoGeracaoIA(
            saida=saida,
            modelo=self._modelo,
            tokens_entrada=1120,
            tokens_saida=560,
        )
