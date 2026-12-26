"""Modelos e cálculos de estudo diário, sessões cronometradas e ritmo de estudo."""

from __future__ import annotations

import dataclasses
import datetime as dt
import sys
from typing import Any

from .constantes import RE_ID_SESSAO, agora_utc_iso, data_hoje_iso


def _data_hoje_iso() -> str:
    pacote = sys.modules.get(__package__ or '')
    fn = getattr(pacote, 'data_hoje_iso', None)
    return fn() if callable(fn) else data_hoje_iso()


@dataclasses.dataclass(slots=True)
class RegistroEstudoDiario:
    """Resumo diário de estudo em `usuarios/{uid}/estudo_diario/{YYYY-MM-DD}` (S7.4)."""

    data: str
    segundos_estudados: int = 0
    dispositivos_estudados: int = 0
    pomodoros_concluidos: int = 0
    sessoes_registradas: int = 0
    atualizado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        self.data = self.data.strip()
        try:
            dt.date.fromisoformat(self.data)
        except ValueError as exc:
            raise ValueError(f"Data diária inválida (esperado YYYY-MM-DD): '{self.data}'.") from exc
        self.segundos_estudados = max(0, min(86_400, int(self.segundos_estudados or 0)))
        self.dispositivos_estudados = max(0, min(5000, int(self.dispositivos_estudados or 0)))
        self.pomodoros_concluidos = max(0, min(200, int(self.pomodoros_concluidos or 0)))
        self.sessoes_registradas = max(0, min(500, int(self.sessoes_registradas or 0)))

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> RegistroEstudoDiario:
        return cls(
            data=str(dados['data']),
            segundos_estudados=int(dados.get('segundos_estudados') or 0),
            dispositivos_estudados=int(dados.get('dispositivos_estudados') or 0),
            pomodoros_concluidos=int(dados.get('pomodoros_concluidos') or 0),
            sessoes_registradas=int(dados.get('sessoes_registradas') or 0),
            atualizado_em=str(dados.get('atualizado_em') or agora_utc_iso()),
        )


ATIVIDADES_ESTUDO: dict[str, str] = {
    'leitura': 'Leitura da CF e julgados',
    'questoes': 'Questões',
    'revisao': 'Revisão',
    'teoria': 'Doutrina e teoria',
    'outro': 'Outro estudo',
}


@dataclasses.dataclass(slots=True)
class SessaoEstudo:
    """Sessão de estudo em `usuarios/{uid}/sessoes_estudo/{id}` (ADR-0016).

    `meta` é o slug do dispositivo ou `t:item.assunto`, para assunto da trilha sem artigo.
    """

    id: str
    data: str
    segundos: int
    atividade: str = 'leitura'
    meta: str = ''
    rotulo: str = ''
    trilha_id: str = ''
    pomodoros: int = 0
    origem: str = 'cronometro'
    criado_em: str = dataclasses.field(default_factory=agora_utc_iso)

    def __post_init__(self) -> None:
        if not RE_ID_SESSAO.fullmatch(self.id):
            raise ValueError('Identificador de sessão inválido.')
        try:
            self.data = dt.date.fromisoformat(self.data).isoformat()
        except ValueError as exc:
            raise ValueError('Data da sessão inválida.') from exc
        self.segundos = max(0, min(86_400, int(self.segundos)))
        self.pomodoros = max(0, int(self.pomodoros or 0))
        if self.atividade not in ATIVIDADES_ESTUDO:
            raise ValueError('Atividade de estudo inválida.')
        if self.origem not in ('cronometro', 'manual'):
            raise ValueError('Origem da sessão inválida.')
        self.rotulo = ' '.join(self.rotulo.split())[:160]

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, dados: dict[str, Any]) -> SessaoEstudo:
        return cls(
            id=str(dados['id']),
            data=str(dados['data']),
            segundos=int(dados.get('segundos') or 0),
            atividade=str(dados.get('atividade') or 'leitura'),
            meta=str(dados.get('meta') or ''),
            rotulo=str(dados.get('rotulo') or ''),
            trilha_id=str(dados.get('trilha_id') or ''),
            pomodoros=int(dados.get('pomodoros') or 0),
            origem=str(dados.get('origem') or 'cronometro'),
            criado_em=str(dados.get('criado_em') or agora_utc_iso()),
        )


def somar_estudo_diario(
    atual: RegistroEstudoDiario | None,
    data_iso: str,
    *,
    segundos: int = 0,
    dispositivos: int = 0,
    pomodoros: int = 0,
    sessoes: int = 0,
) -> RegistroEstudoDiario:
    """Resumo do dia com o acréscimo; valores negativos desfazem um registro."""
    base = atual or RegistroEstudoDiario(data=data_iso)
    return RegistroEstudoDiario(
        data=data_iso,
        segundos_estudados=base.segundos_estudados + int(segundos),
        dispositivos_estudados=base.dispositivos_estudados + int(dispositivos),
        pomodoros_concluidos=base.pomodoros_concluidos + int(pomodoros),
        sessoes_registradas=base.sessoes_registradas + int(sessoes),
    )


def calcular_ritmo_estudo(
    registros: list[RegistroEstudoDiario],
    *,
    meta_diaria_minutos: int = 30,
    meta_diaria_dispositivos: int = 3,
    hoje_iso: str | None = None,
) -> dict[str, Any]:
    """Calcula resumo diário, sequência de dias consecutivos e histórico de 7/30 dias."""
    hoje_str = hoje_iso or _data_hoje_iso()
    hoje_dt = dt.date.fromisoformat(hoje_str)
    por_data = {r.data: r for r in registros}

    def _atingiu(reg: RegistroEstudoDiario | None) -> bool:
        if reg is None:
            return False
        minutos = reg.segundos_estudados // 60
        return (
            minutos >= meta_diaria_minutos or reg.dispositivos_estudados >= meta_diaria_dispositivos
        )

    reg_hoje = por_data.get(hoje_str)
    seg_hoje = reg_hoje.segundos_estudados if reg_hoje else 0
    min_hoje = seg_hoje // 60
    disp_hoje = reg_hoje.dispositivos_estudados if reg_hoje else 0
    pomo_hoje = reg_hoje.pomodoros_concluidos if reg_hoje else 0
    pct_min = min(100, round((min_hoje / meta_diaria_minutos) * 100)) if meta_diaria_minutos else 0
    pct_disp = (
        min(100, round((disp_hoje / meta_diaria_dispositivos) * 100))
        if meta_diaria_dispositivos
        else 0
    )

    # Sequência consecutiva: conta hoje se atingiu; senão começa de ontem
    sequencia = 0
    cursor = hoje_dt if _atingiu(reg_hoje) else (hoje_dt - dt.timedelta(days=1))
    while True:
        chave = cursor.isoformat()
        if _atingiu(por_data.get(chave)):
            sequencia += 1
            cursor -= dt.timedelta(days=1)
        else:
            break

    dias_recentes: list[dict[str, Any]] = []
    total_seg_7d = 0
    for delta in range(6, -1, -1):
        d = hoje_dt - dt.timedelta(days=delta)
        chave = d.isoformat()
        reg = por_data.get(chave)
        seg = reg.segundos_estudados if reg else 0
        mins = seg // 60
        disps = reg.dispositivos_estudados if reg else 0
        total_seg_7d += seg
        dias_recentes.append(
            {
                'data': chave,
                'rotulo': d.strftime('%d/%m'),
                'minutos': mins,
                'dispositivos': disps,
                'meta_atingida': _atingiu(reg),
                'percentual_minutos': (
                    min(100, round((mins / meta_diaria_minutos) * 100))
                    if meta_diaria_minutos
                    else 0
                ),
            }
        )

    limite_30 = hoje_dt - dt.timedelta(days=29)
    total_seg_30d = sum(
        r.segundos_estudados for r in registros if dt.date.fromisoformat(r.data) >= limite_30
    )

    return {
        'meta': {
            'meta_diaria_minutos': meta_diaria_minutos,
            'meta_diaria_dispositivos': meta_diaria_dispositivos,
        },
        'hoje': {
            'data': hoje_str,
            'segundos_estudados': seg_hoje,
            'minutos_estudados': min_hoje,
            'dispositivos_estudados': disp_hoje,
            'pomodoros_concluidos': pomo_hoje,
            'percentual_minutos': pct_min,
            'percentual_dispositivos': pct_disp,
            'meta_atingida': _atingiu(reg_hoje),
        },
        'sequencia_atual': sequencia,
        'total_minutos_7d': total_seg_7d // 60,
        'total_minutos_30d': total_seg_30d // 60,
        'dias_recentes': dias_recentes,
    }
