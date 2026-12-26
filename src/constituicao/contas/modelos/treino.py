"""Modelos de treino, Banco de Questões, flashcards SM-2, lacunas, Tutor e discursivas."""

from __future__ import annotations

import dataclasses
import datetime as dt
import sys
from typing import Any

from .constantes import LIMITE_CHARS_RESPOSTA_DISCURSIVA, agora_utc_iso, data_hoje_iso


def _data_hoje_iso() -> str:
    pacote = sys.modules.get(__package__ or '')
    fn = getattr(pacote, 'data_hoje_iso', None)
    return fn() if callable(fn) else data_hoje_iso()


@dataclasses.dataclass(slots=True)
class ExplicacaoIACache:
    chave_cache: str
    dispositivo_id: str
    julgado_id: str
    versao_template: str
    modelo: str
    hash_fonte: str
    conteudo: dict[str, Any]
    tokens_entrada: int = 0
    tokens_saida: int = 0
    gerado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> ExplicacaoIACache:
        return cls(
            chave_cache=str(dados['chave_cache']),
            dispositivo_id=str(dados['dispositivo_id']),
            julgado_id=str(dados['julgado_id']),
            versao_template=str(dados.get('versao_template') or 'v1'),
            modelo=str(dados['modelo']),
            hash_fonte=str(dados['hash_fonte']),
            conteudo=dict(dados.get('conteudo') or {}),
            tokens_entrada=int(dados.get('tokens_entrada') or 0),
            tokens_saida=int(dados.get('tokens_saida') or 0),
            gerado_em=str(dados.get('gerado_em') or agora_utc_iso()),
        )


ROTULOS_ERRO_CAUSAL: dict[str, str] = {
    'regra_desconhecida': 'Não conhecia a regra',
    'excecao_ignorada': 'Ignorei uma exceção',
    'competencia_legitimidade': 'Confundi competência ou legitimidade',
    'prazo_quorum': 'Errei prazo ou quórum',
    'marco_temporal_ec': 'Errei marco temporal ou emenda',
    'lei_vs_jurisprudencia': 'Confundi texto legal e jurisprudência',
    'leitura_comando': 'Li mal o comando da questão',
}
DIAS_REAGENDAMENTO_ERRO = frozenset({1, 3, 7, 15})
RESPOSTA_EM_BRANCO = 'BRANCO'
LETRAS_ALTERNATIVAS_ERRO = ('A', 'B', 'C', 'D', 'E')


def _normalizar_alternativas_erro(brutas: Any) -> list[dict[str, str]]:
    """Mantém até 5 alternativas A-E com texto, descartando entradas malformadas."""
    if not isinstance(brutas, list):
        return []
    saida: list[dict[str, str]] = []
    vistas: set[str] = set()
    for alt in brutas[:5]:
        if not isinstance(alt, dict):
            continue
        letra = str(alt.get('letra') or '').strip().upper()
        texto = str(alt.get('texto') or '').strip()[:360]
        if letra not in LETRAS_ALTERNATIVAS_ERRO or letra in vistas or not texto:
            continue
        vistas.add(letra)
        saida.append(
            {
                'letra': letra,
                'texto': texto,
                'justificativa_curta': str(alt.get('justificativa_curta') or '').strip()[:240],
            }
        )
    return saida


@dataclasses.dataclass(slots=True)
class ErroTreino:
    """Registro privado de questão errada no Caderno de Erros (`usuarios/{uid}/erros_treino`)."""

    id: str
    dispositivo_slug: str
    dispositivo_rotulo: str
    secao_id: str
    banca: str
    questao_hash: str
    enunciado: str
    resposta_usuario: str
    gabarito: str
    comentario: str
    pegadinha: str = ''
    erro_causal: str = 'regra_desconhecida'
    julgado_id: str | None = None
    status: str = 'pendente'
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)
    revisado_em: str | None = None
    alternativas: list[dict[str, str]] = dataclasses.field(default_factory=list)
    causa_aluno: str | None = None
    proxima_revisao_em: str | None = None

    def __post_init__(self) -> None:
        self.id = self.id.strip()
        self.dispositivo_slug = self.dispositivo_slug.strip()
        self.dispositivo_rotulo = self.dispositivo_rotulo.strip()[:160]
        self.secao_id = self.secao_id.strip()
        self.alternativas = _normalizar_alternativas_erro(self.alternativas)
        if self.causa_aluno is not None and self.causa_aluno not in ROTULOS_ERRO_CAUSAL:
            raise ValueError(f"Causa de erro inválida: '{self.causa_aluno}'.")
        if self.proxima_revisao_em is not None:
            self.proxima_revisao_em = dt.date.fromisoformat(self.proxima_revisao_em).isoformat()
        self.banca = self.banca.strip().lower()
        self.questao_hash = self.questao_hash.strip()
        self.enunciado = self.enunciado.strip()[:1200]
        self.resposta_usuario = self.resposta_usuario.strip().upper()[:16]
        self.gabarito = self.gabarito.strip().upper()[:16]
        self.comentario = self.comentario.strip()[:900]
        self.pegadinha = self.pegadinha.strip()[:300]
        self.erro_causal = (self.erro_causal or 'regra_desconhecida').strip()[:60]
        if self.status not in {'pendente', 'revisado'}:
            raise ValueError(f"Status de erro inválido: '{self.status}'.")

    @property
    def causa_efetiva(self) -> str:
        """Diagnóstico do aluno, quando informado; senão, a sugestão da IA."""
        return self.causa_aluno or self.erro_causal

    @property
    def rotulo_causa(self) -> str:
        return ROTULOS_ERRO_CAUSAL.get(self.causa_efetiva, 'Causa não classificada')

    @property
    def rotulo_causa_sugerida(self) -> str:
        return ROTULOS_ERRO_CAUSAL.get(self.erro_causal, 'Causa não classificada')

    def devido_em(self, hoje_iso: str) -> bool:
        """Indica se o erro pendente deve aparecer na fila de revisão do dia."""
        if self.status != 'pendente':
            return False
        return self.proxima_revisao_em is None or self.proxima_revisao_em <= hoje_iso

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> ErroTreino:
        return cls(
            id=str(dados['id']),
            dispositivo_slug=str(dados['dispositivo_slug']),
            dispositivo_rotulo=str(dados.get('dispositivo_rotulo') or dados['dispositivo_slug']),
            secao_id=str(dados.get('secao_id') or ''),
            banca=str(dados.get('banca') or 'cebraspe'),
            questao_hash=str(dados.get('questao_hash') or ''),
            enunciado=str(dados.get('enunciado') or ''),
            resposta_usuario=str(dados.get('resposta_usuario') or ''),
            gabarito=str(dados.get('gabarito') or ''),
            comentario=str(dados.get('comentario') or ''),
            pegadinha=str(dados.get('pegadinha') or ''),
            erro_causal=str(dados.get('erro_causal') or 'regra_desconhecida'),
            julgado_id=dados.get('julgado_id'),
            status=str(dados.get('status') or 'pendente'),
            criado_em=str(dados.get('criado_em') or agora_utc_iso()),
            revisado_em=dados.get('revisado_em'),
            alternativas=dados.get('alternativas') or [],
            causa_aluno=dados.get('causa_aluno') or None,
            proxima_revisao_em=dados.get('proxima_revisao_em') or None,
        )


def aplicar_alteracoes_erro(
    erro: ErroTreino,
    alteracoes: dict[str, Any],
    *,
    hoje: dt.date | None = None,
) -> ErroTreino:
    """Aplica status, diagnóstico do aluno e reagendamento validados a um erro."""
    permitidas = {'status', 'causa_aluno', 'adiar_dias'}
    desconhecidas = set(alteracoes) - permitidas
    if desconhecidas:
        raise ValueError(f'Campos não editáveis: {", ".join(sorted(desconhecidas))}.')
    if not alteracoes:
        raise ValueError('Nenhuma alteração informada.')
    novo = dataclasses.replace(erro, alternativas=list(erro.alternativas))
    if 'causa_aluno' in alteracoes:
        causa = str(alteracoes['causa_aluno'] or '').strip()
        if causa not in ROTULOS_ERRO_CAUSAL:
            raise ValueError(f"Causa de erro inválida: '{causa}'.")
        novo.causa_aluno = causa
    if 'status' in alteracoes:
        status = str(alteracoes['status'] or '').strip().lower()
        if status not in {'pendente', 'revisado'}:
            raise ValueError(f"Status inválido: '{status}'.")
        novo.status = status
        novo.revisado_em = agora_utc_iso() if status == 'revisado' else None
        if status == 'revisado':
            novo.proxima_revisao_em = None
    if 'adiar_dias' in alteracoes:
        try:
            dias = int(alteracoes['adiar_dias'])
        except (TypeError, ValueError):
            dias = 0
        if dias not in DIAS_REAGENDAMENTO_ERRO:
            raise ValueError('Reagendamento aceita apenas 1, 3, 7 ou 15 dias.')
        ref = hoje or dt.date.fromisoformat(_data_hoje_iso())
        novo.proxima_revisao_em = (ref + dt.timedelta(days=dias)).isoformat()
        novo.status = 'pendente'
        novo.revisado_em = None
    return novo


RESULTADOS_TENTATIVA_VALIDOS: frozenset[str] = frozenset({'acerto', 'erro', 'branco'})


@dataclasses.dataclass(slots=True)
class TentativaQuestao:
    """Histórico consolidado por questão (`usuarios/{uid}/tentativas_questoes/{questao_hash}`)."""

    questao_hash: str
    dispositivo_slug: str
    dispositivo_rotulo: str
    secao_id: str
    banca: str
    ultimo_resultado: str
    ultima_resposta: str
    gabarito: str
    chave_cache: str = ''
    julgado_id: str | None = None
    erro_causal: str = ''
    ultima_tentativa_id: str = ''
    total_tentativas: int = 1
    total_acertos: int = 0
    total_erros: int = 0
    total_brancos: int = 0
    primeira_em: str = dataclasses.field(default_factory=agora_utc_iso)
    ultima_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        self.questao_hash = self.questao_hash.strip()[:64]
        if not self.questao_hash:
            raise ValueError('Identificador da questão é obrigatório.')
        self.dispositivo_slug = self.dispositivo_slug.strip()[:120]
        self.dispositivo_rotulo = self.dispositivo_rotulo.strip()[:160]
        self.secao_id = self.secao_id.strip()[:80]
        self.banca = self.banca.strip().lower()[:32]
        self.ultimo_resultado = self.ultimo_resultado.strip().lower()
        if self.ultimo_resultado not in RESULTADOS_TENTATIVA_VALIDOS:
            raise ValueError(f"Resultado de tentativa inválido: '{self.ultimo_resultado}'.")
        self.ultima_resposta = self.ultima_resposta.strip().upper()[:16]
        self.gabarito = self.gabarito.strip().upper()[:16]
        self.chave_cache = self.chave_cache.strip()[:180]
        self.erro_causal = self.erro_causal.strip()[:60]
        self.ultima_tentativa_id = self.ultima_tentativa_id.strip()[:64]
        self.total_tentativas = max(1, int(self.total_tentativas or 1))
        self.total_acertos = max(0, int(self.total_acertos or 0))
        self.total_erros = max(0, int(self.total_erros or 0))
        self.total_brancos = max(0, int(self.total_brancos or 0))

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> TentativaQuestao:
        return cls(
            questao_hash=str(dados['questao_hash']),
            dispositivo_slug=str(dados.get('dispositivo_slug') or ''),
            dispositivo_rotulo=str(
                dados.get('dispositivo_rotulo') or dados.get('dispositivo_slug') or ''
            ),
            secao_id=str(dados.get('secao_id') or ''),
            banca=str(dados.get('banca') or 'cebraspe'),
            ultimo_resultado=str(dados.get('ultimo_resultado') or 'erro'),
            ultima_resposta=str(dados.get('ultima_resposta') or ''),
            gabarito=str(dados.get('gabarito') or ''),
            chave_cache=str(dados.get('chave_cache') or ''),
            julgado_id=dados.get('julgado_id') or None,
            erro_causal=str(dados.get('erro_causal') or ''),
            ultima_tentativa_id=str(dados.get('ultima_tentativa_id') or ''),
            total_tentativas=int(dados.get('total_tentativas') or 1),
            total_acertos=int(dados.get('total_acertos') or 0),
            total_erros=int(dados.get('total_erros') or 0),
            total_brancos=int(dados.get('total_brancos') or 0),
            primeira_em=str(dados.get('primeira_em') or agora_utc_iso()),
            ultima_em=str(dados.get('ultima_em') or agora_utc_iso()),
        )


def acumular_tentativa_questao(
    anterior: TentativaQuestao | None, nova: TentativaQuestao
) -> TentativaQuestao:
    """Consolida nova resposta de forma idempotente pelo `ultima_tentativa_id`."""
    delta_acerto = 1 if nova.ultimo_resultado == 'acerto' else 0
    delta_erro = 1 if nova.ultimo_resultado == 'erro' else 0
    delta_branco = 1 if nova.ultimo_resultado == 'branco' else 0
    if anterior is None:
        return dataclasses.replace(
            nova,
            total_tentativas=1,
            total_acertos=delta_acerto,
            total_erros=delta_erro,
            total_brancos=delta_branco,
            erro_causal=nova.erro_causal if nova.ultimo_resultado == 'erro' else '',
        )
    if nova.ultima_tentativa_id and anterior.ultima_tentativa_id == nova.ultima_tentativa_id:
        return dataclasses.replace(anterior)
    return TentativaQuestao(
        questao_hash=anterior.questao_hash,
        dispositivo_slug=nova.dispositivo_slug or anterior.dispositivo_slug,
        dispositivo_rotulo=nova.dispositivo_rotulo or anterior.dispositivo_rotulo,
        secao_id=nova.secao_id or anterior.secao_id,
        banca=nova.banca or anterior.banca,
        ultimo_resultado=nova.ultimo_resultado,
        ultima_resposta=nova.ultima_resposta,
        gabarito=nova.gabarito or anterior.gabarito,
        chave_cache=nova.chave_cache or anterior.chave_cache,
        julgado_id=nova.julgado_id if nova.julgado_id is not None else anterior.julgado_id,
        erro_causal=nova.erro_causal if nova.ultimo_resultado == 'erro' else anterior.erro_causal,
        ultima_tentativa_id=nova.ultima_tentativa_id,
        total_tentativas=anterior.total_tentativas + 1,
        total_acertos=anterior.total_acertos + delta_acerto,
        total_erros=anterior.total_erros + delta_erro,
        total_brancos=anterior.total_brancos + delta_branco,
        primeira_em=anterior.primeira_em,
        ultima_em=nova.ultima_em,
    )


@dataclasses.dataclass(slots=True)
class CacheGenericoIA:
    """Documento de cache compartilhado para `questoes_ia` e `panoramas_ia`."""

    chave_cache: str
    hash_fonte: str
    versao_template: str
    modelo: str
    conteudo: dict[str, Any]
    tokens_entrada: int = 0
    tokens_saida: int = 0
    gerado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> CacheGenericoIA:
        return cls(
            chave_cache=str(dados['chave_cache']),
            hash_fonte=str(dados.get('hash_fonte') or ''),
            versao_template=str(dados.get('versao_template') or 'v1'),
            modelo=str(dados.get('modelo') or ''),
            conteudo=dict(dados.get('conteudo') or {}),
            tokens_entrada=int(dados.get('tokens_entrada') or 0),
            tokens_saida=int(dados.get('tokens_saida') or 0),
            gerado_em=str(dados.get('gerado_em') or agora_utc_iso()),
        )


@dataclasses.dataclass(slots=True)
class ReporteQuestaoIA:
    """Reporte de possível erro em questão gerada por IA (`questoes_ia_reportes`)."""

    id: str
    chave_cache: str
    dispositivo_slug: str
    banca: str
    questao_indice: int
    motivo: str
    uid_autor: str
    julgado_id: str | None = None
    status: str = 'aberto'
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        self.id = self.id.strip()
        self.chave_cache = self.chave_cache.strip()
        self.dispositivo_slug = self.dispositivo_slug.strip()
        self.banca = self.banca.strip().lower()
        self.questao_indice = max(0, int(self.questao_indice))
        self.motivo = self.motivo.strip()[:400]
        if not self.motivo:
            raise ValueError('Descreva brevemente o erro encontrado na questão.')
        if self.status not in {'aberto', 'resolvido'}:
            raise ValueError(f"Status de reporte inválido: '{self.status}'.")

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> ReporteQuestaoIA:
        return cls(
            id=str(dados['id']),
            chave_cache=str(dados['chave_cache']),
            dispositivo_slug=str(dados.get('dispositivo_slug') or ''),
            banca=str(dados.get('banca') or ''),
            questao_indice=int(dados.get('questao_indice') or 0),
            motivo=str(dados.get('motivo') or ''),
            uid_autor=str(dados.get('uid_autor') or ''),
            julgado_id=dados.get('julgado_id'),
            status=str(dados.get('status') or 'aberto'),
            criado_em=str(dados.get('criado_em') or agora_utc_iso()),
        )


TIPOS_FLASHCARD_VALIDOS: frozenset[str] = frozenset({'pergunta_resposta', 'omissao_cloze'})
QUALIDADES_SM2: dict[str, int] = {'errei': 1, 'dificil': 3, 'bom': 4, 'facil': 5}
LIMITE_LACUNAS_DISPOSITIVO = 200
FRACAO_LACUNAS_DIFICIL = 0.8


@dataclasses.dataclass(slots=True)
class FlashcardEstudo:
    """Flashcard privado com parâmetros SM-2 (`usuarios/{uid}/flashcards/{card_id}`)."""

    id: str
    frente: str
    verso: str
    dispositivo_slug: str
    dispositivo_rotulo: str
    tipo: str = 'pergunta_resposta'
    julgado_id: str | None = None
    caderno_id: str | None = None
    facilidade: float = 2.5
    intervalo_dias: int = 0
    repeticoes: int = 0
    proxima_revisao_em: str = dataclasses.field(default_factory=data_hoje_iso)
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)
    atualizado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        self.id = self.id.strip()
        self.frente = self.frente.strip()[:600]
        self.verso = self.verso.strip()[:900]
        self.dispositivo_slug = self.dispositivo_slug.strip()
        self.dispositivo_rotulo = self.dispositivo_rotulo.strip()[:160]
        self.tipo = self.tipo.strip().lower()
        if self.tipo not in TIPOS_FLASHCARD_VALIDOS:
            raise ValueError(f"Tipo de flashcard inválido: '{self.tipo}'.")
        if not self.frente or not self.verso:
            raise ValueError('Frente e verso do flashcard são obrigatórios.')
        self.facilidade = max(1.3, round(float(self.facilidade or 2.5), 2))
        self.intervalo_dias = max(0, int(self.intervalo_dias or 0))
        self.repeticoes = max(0, int(self.repeticoes or 0))

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> FlashcardEstudo:
        return cls(
            id=str(dados['id']),
            frente=str(dados['frente']),
            verso=str(dados['verso']),
            dispositivo_slug=str(dados.get('dispositivo_slug') or ''),
            dispositivo_rotulo=str(
                dados.get('dispositivo_rotulo') or dados.get('dispositivo_slug') or ''
            ),
            tipo=str(dados.get('tipo') or 'pergunta_resposta'),
            julgado_id=dados.get('julgado_id'),
            caderno_id=dados.get('caderno_id'),
            facilidade=float(dados.get('facilidade') or 2.5),
            intervalo_dias=int(dados.get('intervalo_dias') or 0),
            repeticoes=int(dados.get('repeticoes') or 0),
            proxima_revisao_em=str(dados.get('proxima_revisao_em') or _data_hoje_iso()),
            criado_em=str(dados.get('criado_em') or agora_utc_iso()),
            atualizado_em=str(dados.get('atualizado_em') or agora_utc_iso()),
        )


def aplicar_revisao_sm2[T: (FlashcardEstudo, RevisaoLacunas)](
    card: T,
    qualidade: str,
    *,
    hoje: dt.date | None = None,
) -> T:
    """Aplica o algoritmo determinístico SuperMemo-2 (SM-2) retornando o card atualizado."""
    chave = qualidade.strip().lower()
    if chave not in QUALIDADES_SM2:
        raise ValueError(
            f"Qualidade SM-2 inválida: '{qualidade}'. Use errei, dificil, bom ou facil."
        )
    q = QUALIDADES_SM2[chave]
    # A lista de pendentes usa a data de Brasília; o agendamento precisa da mesma referência.
    ref = hoje or dt.date.fromisoformat(_data_hoje_iso())

    ef = float(card.facilidade)
    reps = int(card.repeticoes)
    intervalo = int(card.intervalo_dias)

    if q < 3:
        reps = 0
        intervalo = 1
        ef = max(1.3, round(ef - 0.2, 2))
    else:
        ef = max(1.3, round(ef + (0.1 - (5 - q) * (0.08 + (5 - q) * 0.02)), 2))
        if reps == 0:
            intervalo = 3 if chave == 'facil' else 1
        elif reps == 1:
            intervalo = 6
        else:
            fator = 0.85 if chave == 'dificil' else (1.15 if chave == 'facil' else 1.0)
            intervalo = max(1, round(intervalo * ef * fator))
        reps += 1

    prox_data = (ref + dt.timedelta(days=intervalo)).isoformat()
    card.facilidade = ef
    card.repeticoes = reps
    card.intervalo_dias = intervalo
    card.proxima_revisao_em = prox_data
    card.atualizado_em = agora_utc_iso()
    return card


@dataclasses.dataclass(slots=True)
class RevisaoLacunas:
    """Acertos e agenda das lacunas de um dispositivo (`usuarios/{uid}/lacunas/{slug}`)."""

    dispositivo_slug: str
    dispositivo_rotulo: str
    secao_id: str
    total: int = 0
    acertos: int = 0
    rodadas: int = 0
    facilidade: float = 2.5
    intervalo_dias: int = 0
    repeticoes: int = 0
    proxima_revisao_em: str = dataclasses.field(default_factory=data_hoje_iso)
    ultima_revisao_em: str = ''
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)
    atualizado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def registrar_rodada(self, *, total: int, acertos: int, hoje: dt.date | None = None) -> None:
        """Guarda a rodada e reagenda.

        Repetir no mesmo dia não mexe na agenda. Acerto antes da data também não: o intervalo
        só cresce quando a memória foi testada no prazo. Erro antes da data traz a revisão de volta.
        """
        if not 1 <= total <= LIMITE_LACUNAS_DISPOSITIVO or not 0 <= acertos <= total:
            raise ValueError('Resultado de lacunas inválido.')
        ref = hoje or dt.date.fromisoformat(_data_hoje_iso())
        self.total, self.acertos = total, acertos
        self.rodadas += 1
        self.atualizado_em = agora_utc_iso()
        if self.ultima_revisao_em == ref.isoformat():
            return
        if acertos == total:
            qualidade = 'bom'
        else:
            qualidade = 'dificil' if acertos / total >= FRACAO_LACUNAS_DIFICIL else 'errei'
        if qualidade != 'errei' and self.proxima_revisao_em > ref.isoformat():
            return
        self.ultima_revisao_em = ref.isoformat()
        aplicar_revisao_sm2(self, qualidade, hoje=ref)

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> RevisaoLacunas:
        campos = {c.name for c in dataclasses.fields(cls)}
        return cls(**{k: v for k, v in dados.items() if k in campos})


@dataclasses.dataclass(slots=True)
class SessaoTutorIA:
    """Sessão multi-turno do Tutor Tira-Dúvidas (Pro+ Aprovação)."""

    id: str
    dispositivo_slug: str
    dispositivo_rotulo: str
    mensagens: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    turnos_usuario: int = 0
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)
    atualizado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        self.id = self.id.strip()[:80]
        self.dispositivo_slug = self.dispositivo_slug.strip()[:140]
        self.dispositivo_rotulo = self.dispositivo_rotulo.strip()[:160]
        self.turnos_usuario = max(0, int(self.turnos_usuario or 0))
        if not self.id or not self.dispositivo_slug:
            raise ValueError('Sessão do tutor exige id e dispositivo_slug.')

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> SessaoTutorIA:
        return cls(
            id=str(dados['id']),
            dispositivo_slug=str(dados.get('dispositivo_slug') or ''),
            dispositivo_rotulo=str(
                dados.get('dispositivo_rotulo') or dados.get('dispositivo_slug') or ''
            ),
            mensagens=list(dados.get('mensagens') or []),
            turnos_usuario=int(dados.get('turnos_usuario') or 0),
            criado_em=str(dados.get('criado_em') or agora_utc_iso()),
            atualizado_em=str(dados.get('atualizado_em') or agora_utc_iso()),
        )


@dataclasses.dataclass(slots=True)
class DiscursivaEstudo:
    """Questão discursiva e correção com espelho verificável (Pro+ Aprovação)."""

    id: str
    dispositivo_slug: str
    dispositivo_rotulo: str
    banca: str
    nivel: str
    enunciado: str
    comandos: list[str]
    espelho: list[dict[str, Any]]
    status: str = 'aberta'
    resposta_usuario: str = ''
    correcao: dict[str, Any] | None = None
    nota_obtida: float | None = None
    nota_maxima: float = 10.0
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)
    corrigido_em: str | None = None

    def __post_init__(self) -> None:
        self.id = self.id.strip()[:80]
        self.dispositivo_slug = self.dispositivo_slug.strip()[:140]
        self.dispositivo_rotulo = self.dispositivo_rotulo.strip()[:160]
        self.banca = self.banca.strip().upper()[:20] or 'FGV'
        self.nivel = self.nivel.strip().lower()[:20] or 'intermediario'
        self.enunciado = self.enunciado.strip()[:4000]
        self.resposta_usuario = (self.resposta_usuario or '').strip()[
            :LIMITE_CHARS_RESPOSTA_DISCURSIVA
        ]
        self.status = self.status.strip().lower()
        if self.status not in {'aberta', 'corrigida'}:
            raise ValueError(f"Status inválido de discursiva: '{self.status}'.")
        self.nota_maxima = max(1.0, float(self.nota_maxima or 10.0))
        if self.nota_obtida is not None:
            self.nota_obtida = round(max(0.0, min(self.nota_maxima, float(self.nota_obtida))), 2)

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    def to_public_dict(self) -> dict[str, Any]:
        """Oculta o espelho oficial enquanto a questão ainda não foi corrigida."""
        dados = self.to_dict()
        if self.status != 'corrigida':
            dados['espelho'] = []
        return dados

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> DiscursivaEstudo:
        nota = dados.get('nota_obtida')
        return cls(
            id=str(dados['id']),
            dispositivo_slug=str(dados.get('dispositivo_slug') or ''),
            dispositivo_rotulo=str(
                dados.get('dispositivo_rotulo') or dados.get('dispositivo_slug') or ''
            ),
            banca=str(dados.get('banca') or 'FGV'),
            nivel=str(dados.get('nivel') or 'intermediario'),
            enunciado=str(dados.get('enunciado') or ''),
            comandos=[str(c) for c in (dados.get('comandos') or [])],
            espelho=list(dados.get('espelho') or []),
            status=str(dados.get('status') or 'aberta'),
            resposta_usuario=str(dados.get('resposta_usuario') or ''),
            correcao=dict(dados['correcao']) if isinstance(dados.get('correcao'), dict) else None,
            nota_obtida=float(nota) if nota is not None else None,
            nota_maxima=float(dados.get('nota_maxima') or 10.0),
            criado_em=str(dados.get('criado_em') or agora_utc_iso()),
            corrigido_em=dados.get('corrigido_em'),
        )


def flashcard_de_erro(erro: ErroTreino, card_id: str) -> FlashcardEstudo:
    """Converte uma questão errada em flashcard: enunciado na frente, gabarito no verso."""
    if erro.alternativas:
        opcoes = ' '.join(f'{a["letra"]}) {a["texto"]}' for a in erro.alternativas)
        frente = f'{erro.enunciado} {opcoes}'
        correta = next((a for a in erro.alternativas if a['letra'] == erro.gabarito), None)
        gabarito = f'{erro.gabarito}) {correta["texto"]}' if correta else erro.gabarito
    else:
        frente = f'Certo ou errado? {erro.enunciado}'
        gabarito = {'C': 'Certo', 'E': 'Errado'}.get(erro.gabarito, erro.gabarito)
    if len(frente) > 600:
        frente = frente[:597].rstrip() + '...'
    verso = f'Gabarito: {gabarito}. {erro.comentario}'.strip()
    if len(verso) > 900:
        verso = verso[:897].rstrip() + '...'
    return FlashcardEstudo(
        id=card_id,
        frente=frente,
        verso=verso,
        tipo='pergunta_resposta',
        dispositivo_slug=erro.dispositivo_slug,
        dispositivo_rotulo=erro.dispositivo_rotulo,
        julgado_id=erro.julgado_id,
    )
