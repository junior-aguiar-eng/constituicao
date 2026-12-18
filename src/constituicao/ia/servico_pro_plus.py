"""Serviços Pro+ Aprovação: Tutor Tira-Dúvidas multi-turno e Corretor de Discursivas (S11)."""

from __future__ import annotations

import secrets
from pathlib import Path
from typing import Any

from ..consultas import (
    obter_dispositivo_por_slug,
    obter_remissoes_dispositivo,
    obter_timeline_dispositivo,
)
from ..contas.modelos import (
    LIMITE_CHARS_MENSAGEM_TUTOR,
    LIMITE_CHARS_RESPOSTA_DISCURSIVA,
    LIMITE_TURNOS_TUTOR,
    DireitosPlano,
    DiscursivaEstudo,
    SessaoTutorIA,
    Usuario,
    agora_utc_iso,
    competencia_utc,
)
from ..contas.repositorio import ConflitoCorrecaoError, RepositorioContas
from .cliente_gemini import ClienteGeminiError, ClienteGeminiProtocol
from .schema_estudo_ia import (
    ContextoDiscursivaIA,
    ContextoTutorIA,
    SaidaEnunciadoDiscursiva,
    SaidaTutorIA,
    consolidar_correcao_discursiva,
    validar_espelho,
)

BANCAS_DISCURSIVA_VALIDAS: frozenset[str] = frozenset({'fgv', 'cebraspe', 'fcc', 'vunesp'})
NIVEIS_DISCURSIVA_VALIDOS: frozenset[str] = frozenset({'graduacao', 'intermediario', 'avancado'})
LIMITE_GLOBAL_DEDICADA_PADRAO = 2500


class AcessoProPlusObrigatorioError(PermissionError):
    """Recurso exclusivo do plano Pro+ Aprovação."""


class LimiteTurnosTutorError(ValueError):
    """Sessão do tutor atingiu o limite máximo de turnos por conversa."""


class DiscursivaNaoEncontradaError(LookupError):
    """Questão discursiva não encontrada para o usuário."""


def carregar_contexto_tutor(
    dispositivo_id_ou_slug: str,
    *,
    historico: list[dict[str, Any]],
    pergunta: str,
    caminho_banco: Path,
) -> ContextoTutorIA | None:
    """Monta contexto oficial fechado a partir do SQLite v4 para o Tutor multi-turno."""
    disp = obter_dispositivo_por_slug(dispositivo_id_ou_slug.strip(), caminho_banco=caminho_banco)
    if not disp:
        return None
    tl = (
        obter_timeline_dispositivo(
            str(disp['id']), caminho_banco=caminho_banco, priorizar_vinculantes=True, limit=10
        )
        or {}
    )
    rems = obter_remissoes_dispositivo(str(disp['id']), caminho_banco=caminho_banco) or {}

    marcos = tuple(
        f'{m.get("rotulo") or ""} ({m.get("acao") or "referencia"})'.strip()
        for m in (tl.get('marcos_emenda') or [])[:8]
    )

    julgados = list(tl.get('julgados') or [])
    precedentes = tuple(
        f'{j.get("titulo") or j.get("julgado_id")} '
        f'({"Vinculante" if j.get("vinculante") else "Persuasivo"}, {j.get("ano") or "s/d"}): '
        f'{str(j.get("sintese") or "")[:240]}'
        for j in julgados[:10]
    )

    remissoes_internas = tuple(
        f'{direcao} {r["rotulo_completo"]} (/cf/{r["slug"]})'
        for campo, direcao in [('citados', 'Cita'), ('citado_por', 'Citado por')]
        for r in rems.get(campo, [])[: (4 if rems.get('citados') and rems.get('citado_por') else 8)]
    )
    conexoes_stf = tuple(
        f'{c.get("rotulo_completo") or c.get("slug")} (/cf/{c.get("slug")}) - '
        f'{c["compartilhados"]} julgado(s) em comum'
        for c in (rems.get('conexoes_stf') or [])[:6]
    )

    hist_limpo = tuple(
        {'papel': str(m.get('papel') or 'usuario'), 'texto': str(m.get('texto') or '')[:800]}
        for m in historico[-12:]
    )

    return ContextoTutorIA(
        dispositivo_id=str(disp['id']),
        dispositivo_slug=str(disp['slug']),
        dispositivo_rotulo=str(disp.get('rotulo_completo') or disp['slug']),
        dispositivo_texto=str(disp.get('texto') or ''),
        marcos_emenda=marcos,
        precedentes=precedentes,
        remissoes_internas=remissoes_internas,
        conexoes_stf=conexoes_stf,
        historico=hist_limpo,
        pergunta_atual=pergunta.strip()[:LIMITE_CHARS_MENSAGEM_TUTOR],
    )


def carregar_contexto_discursiva(
    dispositivo_id_ou_slug: str,
    *,
    banca: str,
    nivel: str,
    caminho_banco: Path,
) -> ContextoDiscursivaIA | None:
    """Carrega dispositivo, emendas e precedentes para geração de questão discursiva."""
    disp = obter_dispositivo_por_slug(dispositivo_id_ou_slug.strip(), caminho_banco=caminho_banco)
    if not disp:
        return None
    tl = (
        obter_timeline_dispositivo(
            str(disp['id']), caminho_banco=caminho_banco, priorizar_vinculantes=True, limit=8
        )
        or {}
    )
    marcos = tuple(
        f'{m.get("rotulo") or ""} ({m.get("acao") or "referencia"})'.strip()
        for m in (tl.get('marcos_emenda') or [])[:6]
    )
    julgados = list(tl.get('julgados') or [])
    precedentes = tuple(
        f'{j.get("titulo") or j.get("julgado_id")} ({j.get("ano") or "s/d"}): '
        f'{str(j.get("sintese") or "")[:220]}'
        for j in julgados[:8]
    )
    b = banca.strip().lower()
    if b not in BANCAS_DISCURSIVA_VALIDAS:
        b = 'fgv'
    n = nivel.strip().lower()
    if n not in NIVEIS_DISCURSIVA_VALIDOS:
        n = 'intermediario'
    return ContextoDiscursivaIA(
        dispositivo_id=str(disp['id']),
        dispositivo_slug=str(disp['slug']),
        dispositivo_rotulo=str(disp.get('rotulo_completo') or disp['slug']),
        dispositivo_texto=str(disp.get('texto') or ''),
        banca=b,
        nivel=n,
        precedentes=precedentes,
        marcos_emenda=marcos,
    )


class ServicoTutorIA:
    """Orquestra o Tutor Tira-Dúvidas multi-turno (Pro+ Aprovação)."""

    def __init__(
        self,
        *,
        repo: RepositorioContas,
        cliente_gemini: ClienteGeminiProtocol | None,
        limite_global_dedicada_mes: int = LIMITE_GLOBAL_DEDICADA_PADRAO,
    ) -> None:
        self._repo = repo
        self._cliente = cliente_gemini
        self._limite_dedicada = max(0, int(limite_global_dedicada_mes))

    def perguntar(
        self,
        *,
        usuario: Usuario,
        direitos: DireitosPlano,
        dispositivo_id_ou_slug: str,
        mensagem: str,
        sessao_id: str | None,
        caminho_banco: Path,
    ) -> dict[str, Any]:
        if not direitos.eh_pro_plus:
            raise AcessoProPlusObrigatorioError(
                'O Tutor Tira-Dúvidas contextual é exclusivo do plano Pro+ Aprovação.'
            )

        texto_msg = (mensagem or '').strip()
        if len(texto_msg) < 4:
            raise ValueError('Escreva uma dúvida com pelo menos 4 caracteres.')
        if len(texto_msg) > LIMITE_CHARS_MENSAGEM_TUTOR:
            raise ValueError(
                f'A mensagem excede o limite de {LIMITE_CHARS_MENSAGEM_TUTOR} caracteres.'
            )

        if self._cliente is None:
            raise ClienteGeminiError('Serviço de IA não configurado neste ambiente.')

        comp = competencia_utc()
        sessao_existente = (
            self._repo.obter_sessao_tutor(usuario.uid, sessao_id.strip())
            if sessao_id and sessao_id.strip()
            else None
        )
        nova_sessao = sessao_existente is None
        historico = list(sessao_existente.mensagens) if sessao_existente else []

        if sessao_existente and sessao_existente.turnos_usuario >= LIMITE_TURNOS_TUTOR:
            raise LimiteTurnosTutorError(
                f'Esta sessão atingiu o limite de {LIMITE_TURNOS_TUTOR} turnos. '
                'Inicie uma nova sessão para continuar.'
            )

        ctx = carregar_contexto_tutor(
            dispositivo_id_ou_slug,
            historico=historico,
            pergunta=texto_msg,
            caminho_banco=caminho_banco,
        )
        if ctx is None:
            raise LookupError('Dispositivo constitucional não encontrado.')
        if sessao_existente and sessao_existente.dispositivo_slug != ctx.dispositivo_slug:
            raise ValueError('Inicie outra sessão para mudar de dispositivo.')

        sid = sessao_existente.id if sessao_existente else f'tut_{secrets.token_hex(8)}'
        chave_cota = f'tutor:{sid}'

        debitou_cota = False
        if nova_sessao:
            uso, ja_desbloqueada = self._repo.reservar_cota_ia_tipo(
                usuario.uid,
                comp,
                chave_cota,
                'tutor',
                limite=direitos.cota_tutor_mensal,
            )
            debitou_cota = not ja_desbloqueada
        else:
            uso = self._repo.obter_uso_ia_tipo(
                usuario.uid, comp, 'tutor', limite=direitos.cota_tutor_mensal
            )

        try:
            self._repo.registrar_geracao_ia_categoria(
                comp,
                categoria='dedicada',
                limite_global=self._limite_dedicada,
                operacao='tutor',
            )
        except Exception:
            if debitou_cota:
                self._repo.estornar_cota_ia_tipo(
                    usuario.uid, comp, chave_cota, 'tutor', limite=direitos.cota_tutor_mensal
                )
            raise

        try:
            res = self._cliente.gerar_resposta_tutor(ctx)
        except ClienteGeminiError as exc:
            self._repo.concluir_geracao_ia_categoria(
                comp,
                categoria='dedicada',
                tokens_entrada=exc.tokens_entrada,
                tokens_saida=exc.tokens_saida,
                falhou=True,
            )
            if debitou_cota:
                self._repo.estornar_cota_ia_tipo(
                    usuario.uid, comp, chave_cota, 'tutor', limite=direitos.cota_tutor_mensal
                )
            raise

        self._repo.concluir_geracao_ia_categoria(
            comp,
            categoria='dedicada',
            tokens_entrada=res.tokens_entrada,
            tokens_saida=res.tokens_saida,
            falhou=False,
        )

        saida: SaidaTutorIA = res.saida
        citacoes = [
            {'rotulo': c.rotulo.strip(), 'url': c.url.strip()}
            for c in saida.citacoes_oficiais
            if c.url.strip().startswith('/')
        ]
        if not citacoes:
            citacoes = [{'rotulo': ctx.dispositivo_rotulo, 'url': f'/cf/{ctx.dispositivo_slug}'}]

        agora = agora_utc_iso()
        historico.append({'papel': 'usuario', 'texto': texto_msg, 'em': agora})
        historico.append(
            {
                'papel': 'tutor',
                'texto': saida.resposta.strip(),
                'citacoes_oficiais': citacoes,
                'sem_precedente_na_base': bool(saida.sem_precedente_na_base),
                'proxima_pergunta_sugerida': saida.proxima_pergunta_sugerida.strip(),
                'em': agora,
            }
        )

        turnos = (sessao_existente.turnos_usuario if sessao_existente else 0) + 1
        sessao_salva = self._repo.salvar_sessao_tutor(
            usuario.uid,
            SessaoTutorIA(
                id=sid,
                dispositivo_slug=ctx.dispositivo_slug,
                dispositivo_rotulo=ctx.dispositivo_rotulo,
                mensagens=historico,
                turnos_usuario=turnos,
                criado_em=sessao_existente.criado_em if sessao_existente else agora,
                atualizado_em=agora,
            ),
        )

        return {
            'sessao_id': sessao_salva.id,
            'dispositivo_slug': sessao_salva.dispositivo_slug,
            'dispositivo_rotulo': sessao_salva.dispositivo_rotulo,
            'turnos_usuario': sessao_salva.turnos_usuario,
            'limite_turnos': LIMITE_TURNOS_TUTOR,
            'resposta': saida.resposta.strip(),
            'citacoes_oficiais': citacoes,
            'sem_precedente_na_base': bool(saida.sem_precedente_na_base),
            'proxima_pergunta_sugerida': saida.proxima_pergunta_sugerida.strip(),
            'mensagens': sessao_salva.mensagens,
            'uso_ia': uso.to_dict(),
        }


class ServicoDiscursivaIA:
    """Orquestra a geração e correção de questões discursivas com espelho verificável (Pro+)."""

    def __init__(
        self,
        *,
        repo: RepositorioContas,
        cliente_gemini: ClienteGeminiProtocol | None,
        limite_global_dedicada_mes: int = LIMITE_GLOBAL_DEDICADA_PADRAO,
    ) -> None:
        self._repo = repo
        self._cliente = cliente_gemini
        self._limite_dedicada = max(0, int(limite_global_dedicada_mes))

    def gerar(
        self,
        *,
        usuario: Usuario,
        direitos: DireitosPlano,
        dispositivo_id_ou_slug: str,
        banca: str,
        nivel: str,
        caminho_banco: Path,
    ) -> dict[str, Any]:
        if not direitos.eh_pro_plus:
            raise AcessoProPlusObrigatorioError(
                'O Corretor de Discursivas com espelho é exclusivo do plano Pro+ Aprovação.'
            )
        if self._cliente is None:
            raise ClienteGeminiError('Serviço de IA não configurado neste ambiente.')

        ctx = carregar_contexto_discursiva(
            dispositivo_id_ou_slug, banca=banca, nivel=nivel, caminho_banco=caminho_banco
        )
        if ctx is None:
            raise LookupError('Dispositivo constitucional não encontrado.')

        comp = competencia_utc()
        self._repo.registrar_geracao_ia_categoria(
            comp,
            categoria='dedicada',
            limite_global=self._limite_dedicada,
            operacao='discursiva_gerar',
        )
        try:
            res = self._cliente.gerar_discursiva(ctx)
        except ClienteGeminiError as exc:
            self._repo.concluir_geracao_ia_categoria(
                comp,
                categoria='dedicada',
                tokens_entrada=exc.tokens_entrada,
                tokens_saida=exc.tokens_saida,
                falhou=True,
            )
            raise

        self._repo.concluir_geracao_ia_categoria(
            comp,
            categoria='dedicada',
            tokens_entrada=res.tokens_entrada,
            tokens_saida=res.tokens_saida,
            falhou=False,
        )

        saida: SaidaEnunciadoDiscursiva = res.saida
        espelho_dicts = [
            {
                'codigo': e.codigo.strip(),
                'criterio': e.criterio.strip(),
                'fundamento_oficial': e.fundamento_oficial.strip(),
                'peso': round(float(e.peso), 2),
            }
            for e in saida.espelho
        ]
        validar_espelho(espelho_dicts)
        disc = DiscursivaEstudo(
            id=f'disc_{secrets.token_hex(8)}',
            dispositivo_slug=ctx.dispositivo_slug,
            dispositivo_rotulo=ctx.dispositivo_rotulo,
            banca=ctx.banca.upper(),
            nivel=ctx.nivel,
            enunciado=saida.enunciado.strip(),
            comandos=[c.strip() for c in saida.comandos if c.strip()],
            espelho=espelho_dicts,
            status='aberta',
            nota_maxima=10.0,
        )
        salva = self._repo.salvar_discursiva(usuario.uid, disc)
        uso = self._repo.obter_uso_ia_tipo(
            usuario.uid, comp, 'discursiva', limite=direitos.cota_discursiva_mensal
        )
        return {
            'discursiva': salva.to_public_dict(),
            'uso_ia': uso.to_dict(),
        }

    def corrigir(
        self,
        *,
        usuario: Usuario,
        direitos: DireitosPlano,
        discursiva_id: str,
        resposta_usuario: str,
    ) -> dict[str, Any]:
        if not direitos.eh_pro_plus:
            raise AcessoProPlusObrigatorioError(
                'O Corretor de Discursivas com espelho é exclusivo do plano Pro+ Aprovação.'
            )
        if self._cliente is None:
            raise ClienteGeminiError('Serviço de IA não configurado neste ambiente.')

        disc = self._repo.obter_discursiva(usuario.uid, (discursiva_id or '').strip())
        if disc is None:
            raise DiscursivaNaoEncontradaError('Questão discursiva não encontrada.')

        texto_resp = (resposta_usuario or '').strip()
        if len(texto_resp) < 30:
            raise ValueError('Escreva uma resposta com pelo menos 30 caracteres para correção.')
        if len(texto_resp) > LIMITE_CHARS_RESPOSTA_DISCURSIVA:
            raise ValueError(
                f'A resposta excede o limite de {LIMITE_CHARS_RESPOSTA_DISCURSIVA} caracteres.'
            )

        comp = competencia_utc()
        limite = direitos.cota_discursiva_mensal
        if disc.status == 'corrigida':
            if disc.resposta_usuario != texto_resp:
                raise ConflitoCorrecaoError(
                    'Esta questão já foi corrigida. Gere outra para responder novamente.'
                )
            uso = self._repo.obter_uso_ia_tipo(usuario.uid, comp, 'discursiva', limite=limite)
            return {'discursiva': disc.to_public_dict(), 'uso_ia': uso.to_dict()}

        token = secrets.token_hex(16)
        self._repo.reservar_correcao(usuario.uid, disc.id, token)
        chave_cota = f'discursiva:{disc.id}'
        debitou = False
        try:
            uso, anterior = self._repo.reservar_cota_ia_tipo(
                usuario.uid, comp, chave_cota, 'discursiva', limite=limite
            )
            debitou = not anterior
            correcao = self._avaliar(disc, texto_resp, comp)
            disc.status = 'corrigida'
            disc.resposta_usuario = texto_resp
            disc.correcao = correcao
            disc.nota_obtida = correcao['nota_obtida']
            disc.nota_maxima = correcao['nota_maxima']
            disc.corrigido_em = agora_utc_iso()
            self._repo.finalizar_correcao(usuario.uid, disc.id, token, disc)
        except Exception as exc:
            # A confirmação pode se perder depois de o Firestore persistir a nota.
            if disc.status == 'corrigida':
                persistida = self._repo.obter_discursiva(usuario.uid, disc.id)
                if persistida and persistida.status == 'corrigida':
                    if persistida.resposta_usuario == texto_resp:
                        return {'discursiva': persistida.to_public_dict(), 'uso_ia': uso.to_dict()}
                    raise ConflitoCorrecaoError('A questão já foi corrigida.') from exc
                if isinstance(exc, ConflitoCorrecaoError):
                    raise
            try:
                if debitou:
                    self._repo.estornar_cota_ia_tipo(
                        usuario.uid, comp, chave_cota, 'discursiva', limite=limite
                    )
            finally:
                self._repo.finalizar_correcao(usuario.uid, disc.id, token, None)
            raise
        return {'discursiva': disc.to_public_dict(), 'uso_ia': uso.to_dict()}

    def _avaliar(self, disc: DiscursivaEstudo, texto_resp: str, comp: str) -> dict[str, Any]:
        assert self._cliente is not None
        self._repo.registrar_geracao_ia_categoria(
            comp,
            categoria='dedicada',
            limite_global=self._limite_dedicada,
            operacao='discursiva_corrigir',
        )
        try:
            res = self._cliente.corrigir_discursiva(
                dispositivo_rotulo=disc.dispositivo_rotulo,
                banca=disc.banca,
                enunciado=disc.enunciado,
                comandos=disc.comandos,
                espelho=disc.espelho,
                resposta_usuario=texto_resp,
            )
        except ClienteGeminiError as exc:
            self._repo.concluir_geracao_ia_categoria(
                comp,
                categoria='dedicada',
                tokens_entrada=exc.tokens_entrada,
                tokens_saida=exc.tokens_saida,
                falhou=True,
            )
            raise
        self._repo.concluir_geracao_ia_categoria(
            comp,
            categoria='dedicada',
            tokens_entrada=res.tokens_entrada,
            tokens_saida=res.tokens_saida,
        )
        try:
            return consolidar_correcao_discursiva(res.saida, disc.espelho)
        except ValueError as exc:
            raise ClienteGeminiError('A avaliação não corresponde ao espelho.') from exc
