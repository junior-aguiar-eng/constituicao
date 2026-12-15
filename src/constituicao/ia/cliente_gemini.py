"""Cliente Vertex AI (`google-genai`, `gemini-4-hydrogen`) e mock determinístico para CI (S5)."""

from __future__ import annotations

import dataclasses
from typing import Protocol

from .schema_explicacao import (
    LOCATION_VERTEX_PADRAO,
    MODELO_GEMINI_PADRAO,
    SYSTEM_INSTRUCTION,
    ContextoJulgadoIA,
    SaidaDidaticaModelo,
    montar_prompt_usuario,
)


class ClienteGeminiError(RuntimeError):
    """Erro de comunicação, validação ou resposta da Vertex AI / Gemini API."""

    def __init__(self, mensagem: str, *, tokens_entrada: int = 0, tokens_saida: int = 0):
        super().__init__(mensagem)
        self.tokens_entrada = tokens_entrada
        self.tokens_saida = tokens_saida


@dataclasses.dataclass(slots=True, frozen=True)
class ResultadoGeracaoIA:
    saida: SaidaDidaticaModelo
    modelo: str
    tokens_entrada: int
    tokens_saida: int


class ClienteGeminiProtocol(Protocol):
    """Contrato desacoplado entre a camada de serviço e o provedor Gemini."""

    @property
    def modelo(self) -> str: ...

    def gerar_explicacao(self, ctx: ContextoJulgadoIA) -> ResultadoGeracaoIA: ...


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

    def gerar_explicacao(self, ctx: ContextoJulgadoIA) -> ResultadoGeracaoIA:
        from google.genai import types

        prompt = montar_prompt_usuario(ctx)
        kwargs_cfg: dict[str, object] = {
            'system_instruction': SYSTEM_INSTRUCTION,
            'max_output_tokens': self._max_output_tokens,
            'response_mime_type': 'application/json',
            'response_schema': SaidaDidaticaModelo,
        }
        nome_modelo = self._modelo.rsplit('/', 1)[-1].lower()
        if nome_modelo.startswith(('gemini-3', 'gemini-4')):
            kwargs_cfg['thinking_config'] = types.ThinkingConfig(
                thinking_level=self._thinking_level
            )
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
            saida = SaidaDidaticaModelo.model_validate_json(response.text or '')
        except ValueError as exc:
            detalhe = (
                f' (finish_reason={finish_reason}, tokens_saida={tok_out})' if finish_reason else ''
            )
            raise ClienteGeminiError(
                f'Resposta vazia ou fora do schema SaidaDidaticaModelo{detalhe}.',
                tokens_entrada=tok_in,
                tokens_saida=tok_out,
            ) from exc

        return ResultadoGeracaoIA(
            saida=saida,
            modelo=self._modelo,
            tokens_entrada=tok_in,
            tokens_saida=tok_out,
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
        )
        return ResultadoGeracaoIA(
            saida=saida,
            modelo=self._modelo,
            tokens_entrada=780,
            tokens_saida=420,
        )
