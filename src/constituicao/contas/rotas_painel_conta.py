"""Rotas do Painel de Conta do Usuário (`/conta*`), recursos Pro e direitos LGPD (Etapa S3)."""

from __future__ import annotations

import csv
import datetime as dt
import hashlib
import io
import re
import secrets
from collections.abc import Callable
from pathlib import Path
from typing import Any

from flask import (
    Flask,
    Response,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from ..billing.rotas_billing import GerenciadorBillingStripe
from ..consultas import (
    listar_novidades_por_dispositivos,
    listar_secoes,
    obter_artigos_slugs_por_secao,
    obter_dispositivo_por_slug,
    obter_timeline_dispositivo,
    resolver_chaves_julgados_ia,
    slugs_do_artigo,
)
from ..ia.schema_treino import ROTULO_BANCA
from ..ia.servico_banco_questoes import (
    IndiceBancoQuestoes,
    anotar_questoes_usuario,
    registrar_rotas_banco_questoes,
    resumir_desempenho_banco,
)
from ..ia.servico_simulado import QUANTIDADES_SIMULADO, IndiceSimulado, registrar_rotas_simulado
from .auth_firebase import IdentidadeFirebase, sincronizar_usuario_login
from .cronograma import (
    duracao,
    escolher_trilha_do_dia,
    resumir_semana_estudo,
    resumir_trilha,
    segunda_da_semana,
)
from .lacunas import registrar_rotas_lacunas
from .modelos import (
    ATIVIDADES_ESTUDO,
    COR_MARCACAO_PADRAO,
    LIMITE_CARACTERES_NOTA,
    RESPOSTA_EM_BRANCO,
    ROTULOS_ERRO_CAUSAL,
    TIPOS_ALERTA_VALIDOS,
    Alerta,
    Caderno,
    DireitosPlano,
    ErroTreino,
    Estudado,
    Favorito,
    FlashcardEstudo,
    ItemCaderno,
    Marcacao,
    Nota,
    SessaoEstudo,
    TentativaQuestao,
    Usuario,
    agora_utc_iso,
    aplicar_revisao_sm2,
    calcular_direitos_plano,
    calcular_ritmo_estudo,
    competencia_utc,
    data_hoje_iso,
    flashcard_de_erro,
)
from .repositorio import (
    LimitePlanoExcedidoError,
    RecursoNaoEncontradoError,
    RepositorioContas,
)
from .rotas_conta import (
    GerenciadorSessaoFirebase,
    _garantir_csrf_sessao,
    _validar_csrf_sessao,
)
from .servicos_conta import dias_ate_reset_utc, gerar_dossie_markdown
from .trilhas_curadas import obter_trilha_curada, resumir_trilhas_com_progresso
from .trilhas_edital import (
    carregar_dispositivos,
    registrar_rotas_trilhas_edital,
    rotulo_da_meta,
    trilha_do_dia,
)

FRASE_CONFIRMACAO_EXCLUSAO = 'EXCLUIR MINHA CONTA'

ROTULO_PLANO: dict[str, str] = {
    'gratuito': 'Plano Gratuito',
    'pro_mensal': 'Pro Mensal',
    'pro_anual': 'Pro Anual (Cartão)',
    'pro_pix_anual': 'Pro Anual (Pix)',
    'pro_plus_mensal': 'Pro+ Aprovação Mensal',
    'pro_plus_anual': 'Pro+ Aprovação Anual',
    'pro_plus_pix_anual': 'Pro+ Aprovação Anual (Pix)',
    'b2b': 'Institucional / B2B',
}

ROTULO_STATUS: dict[str, str] = {
    'inativo': 'Gratuito',
    'ativo': 'Ativo',
    'em_atraso': 'Pagamento pendente (carência)',
    'cancelado': 'Cancelado',
    'cortesia': 'Cortesia ativa',
}

ROTULOS_TIPO_FLASHCARD: dict[str, str] = {
    'omissao_cloze': 'Lacuna',
    'pergunta_resposta': 'Pergunta',
    'caso_curto': 'Caso prático',
    'erro_treino': 'Caderno de Erros',
    'conceito': 'Conceito',
}

_CLOZE_RE = re.compile(r'\{\{c\d+::(.*?)(?:::[^}]*)?\}\}', re.S)


def _fatiar_cloze(texto: str) -> tuple[list[dict[str, Any]], bool]:
    partes: list[dict[str, Any]] = []
    pos = 0
    tem_cloze = False
    for m in _CLOZE_RE.finditer(texto):
        tem_cloze = True
        if m.start() > pos:
            partes.append({'texto': texto[pos : m.start()], 'oculto': False})
        partes.append({'texto': m.group(1), 'oculto': True})
        pos = m.end()
    if pos < len(texto) or not partes:
        partes.append({'texto': texto[pos:], 'oculto': False})
    return partes, tem_cloze


def _rotulo_data_flashcard(proxima_iso: str, hoje_iso: str) -> tuple[str, str]:
    if not proxima_iso or len(proxima_iso) < 10:
        return 'Hoje', 'hoje'
    data = proxima_iso[:10]
    if data < hoje_iso:
        return 'Atrasado', 'atrasado'
    if data == hoje_iso:
        return 'Hoje', 'hoje'
    try:
        amanha = (dt.date.fromisoformat(hoje_iso[:10]) + dt.timedelta(days=1)).isoformat()
    except ValueError:
        amanha = ''
    if data == amanha:
        return 'Amanhã', 'agendado'
    return f'Em {data[8:10]}/{data[5:7]}', 'agendado'


def _preparar_flashcards_ui(
    cards: list[FlashcardEstudo],
    hoje_iso: str,
) -> list[dict[str, Any]]:
    ordenados = sorted(
        cards,
        key=lambda c: (0 if c.proxima_revisao_em <= hoje_iso else 1, c.proxima_revisao_em, c.id),
    )
    saida: list[dict[str, Any]] = []
    for c in ordenados:
        partes, tem_cloze = _fatiar_cloze(c.frente)
        status_rotulo, estado_chave = _rotulo_data_flashcard(c.proxima_revisao_em, hoje_iso)
        frente_plana = ''.join(str(p['texto']) for p in partes)
        saida.append(
            {
                'id': c.id,
                'dispositivo_slug': c.dispositivo_slug,
                'dispositivo_rotulo': c.dispositivo_rotulo or c.dispositivo_slug,
                'julgado_id': c.julgado_id,
                'tipo': c.tipo,
                'tipo_rotulo': ROTULOS_TIPO_FLASHCARD.get(c.tipo, 'Cartão'),
                'pendente': c.proxima_revisao_em <= hoje_iso,
                'status_rotulo': status_rotulo,
                'estado_chave': estado_chave,
                'frente_partes': partes,
                'tem_cloze': tem_cloze,
                'verso': c.verso,
                'busca': f'{c.dispositivo_rotulo} {frente_plana} {c.verso}'.lower(),
            }
        )
    return saida


def _formatar_data_iso_br(valor: str | None) -> str | None:
    if not valor or len(valor) < 10:
        return None
    partes = valor[:10].split('-')
    if len(partes) != 3:
        return None
    return f'{partes[2]}/{partes[1]}/{partes[0]}'


def _parse_int_opcional(nome: str, minimo: int, maximo: int) -> int | None:
    bruto = (request.args.get(nome) or '').strip()
    if not bruto:
        return None
    try:
        val = int(bruto)
    except ValueError as exc:
        raise ValueError(f"Parâmetro '{nome}' deve ser um inteiro válido.") from exc
    if val < minimo or val > maximo:
        raise ValueError(f"Parâmetro '{nome}' deve estar entre {minimo} e {maximo}.")
    return val


def registrar_rotas_painel_conta(
    app: Flask,
    gerenciador_auth: GerenciadorSessaoFirebase,
    gerenciador_billing: GerenciadorBillingStripe,
    *,
    db_path: Callable[[], Path],
    base_url_publica: Callable[[], str],
    seo_pagina_simples: Callable[[str, str, str], dict[str, Any]],
) -> None:
    """Registra `/conta*` e `/api/conta/*` (favoritos, notas, alertas, dossiê e LGPD)."""

    def _carregar_contexto_autenticado() -> (
        tuple[IdentidadeFirebase, Usuario, DireitosPlano, RepositorioContas] | None
    ):
        ident = gerenciador_auth.obter_identidade_atual()
        if ident is None:
            return None
        repo = gerenciador_auth.obter_repositorio()
        if repo is None:
            return None
        usuario = repo.obter_usuario(ident.uid)
        if usuario is None:
            usuario = sincronizar_usuario_login(ident, repo)
        c_free, c_pro, c_b2b = gerenciador_auth.cotas_ia_config()
        direitos = calcular_direitos_plano(
            usuario,
            cota_gratuito=c_free,
            cota_pro=c_pro,
            cota_b2b=c_b2b,
        )
        return ident, usuario, direitos, repo

    indice_simulado = IndiceSimulado(db_path)
    indice_banco = IndiceBancoQuestoes(indice_simulado, db_path)

    def _erro_requer_pro(recurso: str) -> tuple[Response, int]:
        return (
            jsonify(
                {
                    'erro': f'{recurso} disponível no Plano Pro.',
                    'codigo': 403,
                    'requer_pro': True,
                    'url_planos': '/planos',
                }
            ),
            403,
        )

    def _renderizar_aba_conta(aba: str, rota: str, titulo: str) -> Response:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return redirect(url_for('pagina_entrar', proximo=rota), code=302)

        ident, usuario, direitos, repo = ctx
        comp = competencia_utc()
        geral = aba == 'geral'
        uso_ia = (
            repo.obter_uso_ia(usuario.uid, comp, limite=direitos.cota_ia_mensal) if geral else None
        )
        totais = {}

        def lista(colecao, carregar, necessaria):
            itens = carregar(usuario.uid) if necessaria else []
            totais[colecao] = len(itens) if necessaria else repo.contar_itens(usuario.uid, colecao)
            return itens

        favoritos = lista('favoritos', repo.listar_favoritos, geral or aba == 'favoritos')
        notas = lista('notas', repo.listar_notas, aba == 'notas')
        alertas = lista('alertas', repo.listar_alertas, geral or aba == 'alertas')
        trilhas_edital = lista(
            'trilhas_edital', repo.listar_trilhas_edital, geral or aba == 'trilhas'
        )
        estudados = lista(
            'estudados',
            repo.listar_estudados,
            aba in ('estudados', 'cadernos') or (geral and direitos.eh_pro) or bool(trilhas_edital),
        )
        cadernos = lista('cadernos', repo.listar_cadernos, aba == 'cadernos')
        marcacoes = lista(
            'marcacoes', repo.listar_marcacoes, aba == 'grifos' or (geral and direitos.eh_pro)
        )
        erros_treino = lista('erros_treino', repo.listar_erros_treino, aba == 'erros')
        flashcards = lista('flashcards', repo.listar_flashcards, aba == 'flashcards')
        lacunas = lista('lacunas', repo.listar_revisoes_lacunas, aba == 'lacunas')
        tentativas_questoes = lista(
            'tentativas_questoes', repo.listar_tentativas_questoes, aba == 'questoes'
        )
        totais['discursivas'] = repo.contar_itens(usuario.uid, 'discursivas')
        hoje_iso = data_hoje_iso()
        flashcards_pendentes = [c for c in flashcards if c.proxima_revisao_em <= hoje_iso]
        fila_hoje = repo.resumir_fila_revisao(usuario.uid, hoje_iso) if geral else None
        segunda_iso = segunda_da_semana(dt.date.fromisoformat(hoje_iso)).isoformat()
        sessoes_estudo = (
            repo.listar_sessoes_estudo(usuario.uid)
            if trilhas_edital
            else repo.listar_sessoes_estudo(usuario.uid, desde=segunda_iso)
            if geral
            else []
        )
        resumos_trilhas = [
            resumir_trilha(
                t,
                estudados,
                hoje_iso,
                meta_diaria=usuario.meta_diaria_dispositivos,
                sessoes=sessoes_estudo,
            )
            for t in trilhas_edital
        ]
        trilha_hoje = escolher_trilha_do_dia(resumos_trilhas)
        discursivas = (
            [d.to_public_dict() for d in repo.listar_discursivas(usuario.uid, limite=30)]
            if aba == 'discursivas'
            else []
        )
        uso_discursiva = (
            repo.obter_uso_ia_tipo(
                usuario.uid, comp, 'discursiva', limite=direitos.cota_discursiva_mensal
            )
            if aba == 'discursivas' and direitos.eh_pro_plus
            else None
        )
        registros_estudo = repo.listar_estudo_diario(usuario.uid, limite_dias=35) if geral else []
        ritmo_estudo = calcular_ritmo_estudo(
            registros_estudo,
            meta_diaria_minutos=usuario.meta_diaria_minutos,
            meta_diaria_dispositivos=usuario.meta_diaria_dispositivos,
        )
        ativa = next((t for t in trilhas_edital if trilha_hoje and t.id == trilha_hoje['id']), None)
        semana_estudo = (
            resumir_semana_estudo(
                registros_estudo,
                sessoes_estudo,
                hoje_iso,
                meta_diaria_minutos=usuario.meta_diaria_minutos,
                dias_semana=ativa.dias_semana if ativa else range(7),
                trilha=trilha_hoje,
            )
            if geral
            else None
        )
        secoes = (
            listar_secoes(caminho_banco=db_path())
            if aba in ('estudados', 'simulado', 'questoes')
            else []
        )
        banco_questoes_ui: dict[str, Any] | None = None
        if aba == 'questoes':
            qs_anotadas = anotar_questoes_usuario(indice_banco.obter(repo), tentativas_questoes)
            banco_questoes_ui = {
                'resumo': resumir_desempenho_banco(qs_anotadas, tentativas_questoes, secoes),
                'questoes': qs_anotadas,
            }
        artigos_por_secao = (
            obter_artigos_slugs_por_secao(caminho_banco=db_path()) if aba == 'estudados' else {}
        )
        estudados_por_secao: dict[str, set[str]] = {}
        for est in estudados:
            estudados_por_secao.setdefault(est.secao_id, set()).add(est.dispositivo_slug)

        progresso_secoes: list[dict[str, Any]] = []
        total_artigos_global = 0
        artigos_estudados_global = 0
        for s in secoes:
            sid = str(s['id'])
            slugs_artigos = artigos_por_secao.get(sid, set())
            slugs_est = estudados_por_secao.get(sid, set())
            total_art = len(slugs_artigos)
            est_art = len(slugs_artigos & slugs_est)
            pct = round((est_art / total_art) * 100) if total_art > 0 else 0
            total_artigos_global += total_art
            artigos_estudados_global += est_art
            progresso_secoes.append(
                {
                    'secao_id': sid,
                    'rotulo': s['rotulo'],
                    'rotulo_curto': s['rotulo_curto'],
                    'faixa': s['faixa'],
                    'artigos_estudados': est_art,
                    'total_artigos': total_art,
                    'dispositivos_estudados': len(slugs_est),
                    'percentual': pct,
                }
            )
        pct_global = (
            round((artigos_estudados_global / total_artigos_global) * 100)
            if total_artigos_global > 0
            else 0
        )
        progresso_global = {
            'artigos_estudados': artigos_estudados_global,
            'total_artigos': total_artigos_global,
            'dispositivos_estudados': len(estudados),
            'percentual': pct_global,
        }
        seo = seo_pagina_simples(
            rota,
            titulo,
            'Painel da sua conta em Constituição e o Supremo: assinatura, cota de IA, '
            'favoritos, anotações, alertas do STF e direitos LGPD.',
        )
        papel_efetivo = ident.role if ident.role in {'editor', 'owner'} else usuario.papel
        owner_sem_assinatura = papel_efetivo == 'owner' and usuario.plano == 'gratuito'
        rotulo_plano = (
            'Plano Pro (Proprietário)'
            if owner_sem_assinatura
            else ROTULO_PLANO.get(usuario.plano, usuario.plano)
        )
        rotulo_status = (
            'Ativo (Proprietário)'
            if owner_sem_assinatura
            else ROTULO_STATUS.get(usuario.status_assinatura, usuario.status_assinatura)
        )
        desbloqueados_ia_itens = (
            resolver_chaves_julgados_ia(uso_ia.desbloqueados_mes, caminho_banco=db_path())
            if uso_ia
            else []
        )
        slugs_estudados = {e.dispositivo_slug for e in estudados}
        trilhas_curadas = (
            resumir_trilhas_com_progresso(slugs_estudados) if aba == 'cadernos' else []
        )
        novidades_estudados: list[dict[str, Any]] = []
        if geral and direitos.eh_pro:
            slugs_acompanhados = (
                slugs_estudados
                | {m.dispositivo_slug for m in marcacoes}
                | {f.dispositivo_slug for f in favoritos}
            )
            if slugs_acompanhados:
                novidades_estudados = listar_novidades_por_dispositivos(
                    slugs_acompanhados, limite=5, caminho_banco=db_path()
                )
        return make_response(
            render_template(
                'conta.html',
                aba_ativa=aba,
                usuario=usuario,
                papel_efetivo=papel_efetivo,
                direitos=direitos,
                uso_ia=uso_ia,
                desbloqueados_ia_itens=desbloqueados_ia_itens,
                dias_reset_ia=dias_ate_reset_utc(uso_ia.reseta_em) if uso_ia else None,
                favoritos=favoritos,
                notas=notas,
                alertas=alertas,
                estudados=estudados,
                ritmo_estudo=ritmo_estudo,
                progresso_global=progresso_global,
                progresso_secoes=progresso_secoes,
                cadernos=cadernos,
                trilhas_curadas=trilhas_curadas,
                trilhas_edital=list(zip(trilhas_edital, resumos_trilhas, strict=True)),
                trilha_hoje=trilha_hoje if geral else None,
                semana_estudo=semana_estudo,
                tempo_30d=duracao(ritmo_estudo['total_minutos_30d']),
                sessoes_recentes=[
                    {
                        'id': s.id,
                        'rotulo': s.rotulo or ATIVIDADES_ESTUDO[s.atividade],
                        'atividade': ATIVIDADES_ESTUDO[s.atividade] if s.rotulo else '',
                        'dia': 'Hoje' if s.data == hoje_iso else f'{s.data[8:]}/{s.data[5:7]}',
                        'tempo': duracao(max(1, s.segundos // 60)),
                    }
                    for s in sessoes_estudo[:5]
                ],
                atividades_estudo=ATIVIDADES_ESTUDO,
                dispositivos_trilha=carregar_dispositivos(db_path()) if trilhas_edital else {},
                novidades_estudados=novidades_estudados,
                erros_treino=erros_treino,
                flashcards=flashcards,
                flashcards_ui=(
                    _preparar_flashcards_ui(flashcards, hoje_iso) if aba == 'flashcards' else []
                ),
                lacunas=lacunas,
                banco_questoes=banco_questoes_ui,
                simulado_disponivel=indice_simulado.contagem(repo) if aba == 'simulado' else {},
                quantidades_simulado=QUANTIDADES_SIMULADO,
                rotulos_banca=ROTULO_BANCA,
                flashcards_pendentes=flashcards_pendentes,
                fila_hoje=fila_hoje,
                hoje_iso=hoje_iso,
                rotulos_erro_causal=ROTULOS_ERRO_CAUSAL,
                discursivas=discursivas,
                totais=totais,
                uso_discursiva=uso_discursiva,
                marcacoes=marcacoes,
                secoes=secoes,
                rotulo_plano=rotulo_plano,
                rotulo_status=rotulo_status,
                pro_ate_br=_formatar_data_iso_br(usuario.pro_ate),
                carencia_ate_br=_formatar_data_iso_br(usuario.carencia_ate),
                billing_habilitado=gerenciador_billing.billing_habilitado(),
                tem_portal_stripe=bool(
                    usuario.stripe_customer_id and gerenciador_billing.provedor_habilitado()
                ),
                csrf_token=_garantir_csrf_sessao(),
                frase_exclusao=FRASE_CONFIRMACAO_EXCLUSAO,
                **seo,
            )
        )

    registrar_rotas_trilhas_edital(
        app, carregar_contexto=_carregar_contexto_autenticado, db_path=db_path
    )

    registrar_rotas_simulado(
        app, indice=indice_simulado, carregar_contexto=_carregar_contexto_autenticado
    )
    registrar_rotas_banco_questoes(
        app,
        indice_banco=indice_banco,
        carregar_contexto=_carregar_contexto_autenticado,
        db_path=db_path,
    )
    registrar_rotas_lacunas(app, carregar_contexto=_carregar_contexto_autenticado, db_path=db_path)

    # --- Páginas HTML do painel /conta ---

    @app.get('/conta')
    def pagina_conta_visao_geral() -> Response:
        return _renderizar_aba_conta('geral', '/conta', 'Minha conta')

    @app.get('/conta/favoritos')
    def pagina_conta_favoritos() -> Response:
        return _renderizar_aba_conta('favoritos', '/conta/favoritos', 'Favoritos · Minha conta')

    @app.get('/conta/notas')
    def pagina_conta_notas() -> Response:
        return _renderizar_aba_conta('notas', '/conta/notas', 'Anotações privadas · Minha conta')

    @app.get('/conta/alertas')
    def pagina_conta_alertas() -> Response:
        return _renderizar_aba_conta('alertas', '/conta/alertas', 'Alertas do STF · Minha conta')

    @app.get('/conta/cadernos')
    def pagina_conta_cadernos() -> Response:
        return _renderizar_aba_conta('cadernos', '/conta/cadernos', 'Cadernos · Minha conta')

    @app.get('/conta/trilhas')
    def pagina_conta_trilhas() -> Response:
        return _renderizar_aba_conta(
            'trilhas', '/conta/trilhas', 'Cronograma do edital · Minha conta'
        )

    @app.get('/conta/estudados')
    def pagina_conta_estudados() -> Response:
        return _renderizar_aba_conta(
            'estudados', '/conta/estudados', 'Dispositivos estudados · Minha conta'
        )

    @app.get('/conta/grifos')
    def pagina_conta_grifos() -> Response:
        return _renderizar_aba_conta('grifos', '/conta/grifos', 'Grifos e marcações · Minha conta')

    @app.get('/conta/erros')
    def pagina_conta_erros() -> Response:
        return _renderizar_aba_conta('erros', '/conta/erros', 'Caderno de Erros · Minha conta')

    @app.get('/conta/revisao-flashcards')
    def pagina_conta_flashcards() -> Response:
        return _renderizar_aba_conta(
            'flashcards', '/conta/revisao-flashcards', 'Flashcards e Exportação Anki · Minha conta'
        )

    @app.get('/conta/questoes')
    def pagina_conta_questoes() -> Response:
        return _renderizar_aba_conta(
            'questoes', '/conta/questoes', 'Banco de Questões · Minha conta'
        )

    @app.get('/conta/simulado')
    def pagina_conta_simulado() -> Response:
        return _renderizar_aba_conta(
            'simulado', '/conta/simulado', 'Simulado por título e banca · Minha conta'
        )

    @app.get('/conta/lacunas')
    def pagina_conta_lacunas() -> Response:
        return _renderizar_aba_conta(
            'lacunas', '/conta/lacunas', 'Lacunas para revisar · Minha conta'
        )

    @app.get('/conta/discursivas')
    def pagina_conta_discursivas() -> Response:
        return _renderizar_aba_conta(
            'discursivas', '/conta/discursivas', 'Discursivas (Pro+) · Minha conta'
        )

    @app.get('/conta/privacidade')
    def pagina_conta_privacidade() -> Response:
        return _renderizar_aba_conta(
            'privacidade', '/conta/privacidade', 'Privacidade e LGPD · Minha conta'
        )

    # --- Hidratação unificada do leitor (S6.1) ---

    @app.get('/api/conta/leitor-estado')
    def api_conta_leitor_estado() -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, direitos, repo = ctx
        secao_id = (request.args.get('secao_id') or '').strip() or None
        favoritos = [f.dispositivo_slug for f in repo.listar_favoritos(usuario.uid)]
        notas = {n.dispositivo_slug: n.conteudo_md for n in repo.listar_notas(usuario.uid)}
        estudados_todos = repo.listar_estudados(usuario.uid)
        estudados = [
            e.dispositivo_slug
            for e in estudados_todos
            if secao_id is None or e.secao_id == secao_id
        ]
        artigos_por_secao = obter_artigos_slugs_por_secao(caminho_banco=db_path())
        slugs_estudados_todos = {e.dispositivo_slug for e in estudados_todos}
        total_artigos_global = sum(len(v) for v in artigos_por_secao.values())
        artigos_est_global = sum(
            len(slugs & slugs_estudados_todos) for slugs in artigos_por_secao.values()
        )
        progresso_global = {
            'artigos_estudados': artigos_est_global,
            'total_artigos': total_artigos_global,
            'dispositivos_estudados': len(estudados_todos),
            'percentual': (
                round((artigos_est_global / total_artigos_global) * 100)
                if total_artigos_global > 0
                else 0
            ),
        }
        progresso_secao: dict[str, int] | None = None
        if secao_id:
            slugs_art_sec = artigos_por_secao.get(secao_id, set())
            slugs_est_sec = set(estudados)
            total_art_sec = len(slugs_art_sec)
            est_art_sec = len(slugs_art_sec & slugs_est_sec)
            progresso_secao = {
                'artigos_estudados': est_art_sec,
                'total_artigos': total_art_sec,
                'dispositivos_estudados': len(slugs_est_sec),
                'percentual': (round((est_art_sec / total_art_sec) * 100) if total_art_sec else 0),
            }
        marcacoes = [m.to_dict() for m in repo.listar_marcacoes(usuario.uid, secao_id=secao_id)]
        cadernos = repo.listar_cadernos(usuario.uid)
        cadernos_resumo = [
            {
                'id': c.id,
                'titulo': c.titulo,
                'slugs': [i.dispositivo_slug for i in c.itens],
            }
            for c in cadernos
        ]
        return (
            jsonify(
                {
                    'favoritos': favoritos,
                    'notas': notas,
                    'estudados': estudados,
                    'progresso_secao': progresso_secao,
                    'progresso_global': progresso_global,
                    'marcacoes': marcacoes,
                    'cadernos_resumo': cadernos_resumo,
                    'direitos': direitos.to_dict(),
                }
            ),
            200,
        )

    # --- APIs de Grifos / Marcações (S6.2) ---

    @app.get('/api/conta/marcacoes')
    def api_conta_listar_marcacoes() -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, direitos, repo = ctx
        secao_id = (request.args.get('secao_id') or '').strip() or None
        itens = [m.to_dict() for m in repo.listar_marcacoes(usuario.uid, secao_id=secao_id)]
        return (
            jsonify(
                {
                    'marcacoes': itens,
                    'total': len(itens),
                    'limite_marcacoes': direitos.limite_marcacoes,
                    'cores_permitidas': list(direitos.cores_marcacao_permitidas),
                }
            ),
            200,
        )

    @app.post('/api/conta/marcacoes')
    def api_conta_criar_marcacao() -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        slug = str(corpo.get('dispositivo_slug') or '').strip()
        if not slug:
            return jsonify({'erro': 'Campo dispositivo_slug obrigatório.', 'codigo': 400}), 400
        disp = obter_dispositivo_por_slug(slug, caminho_banco=db_path())
        if disp is None:
            return jsonify(
                {'erro': 'Dispositivo constitucional não encontrado.', 'codigo': 404}
            ), 404

        _, usuario, direitos, repo = ctx
        cor = str(corpo.get('cor') or COR_MARCACAO_PADRAO).strip().lower()
        if cor not in direitos.cores_marcacao_permitidas:
            return _erro_requer_pro(f'Grifos na cor "{cor}" são recurso')

        substituir_raw = corpo.get('substituir_ids')
        substituir_ids = (
            [str(x).strip() for x in substituir_raw if str(x).strip()]
            if isinstance(substituir_raw, list)
            else []
        )

        try:
            marcacao = Marcacao(
                id=f'grf-{secrets.token_hex(6)}',
                dispositivo_slug=disp['slug'],
                secao_id=disp['secao_id'],
                rotulo_completo=disp['rotulo_completo'],
                posicao_inicio=int(corpo.get('posicao_inicio', -1)),
                posicao_fim=int(corpo.get('posicao_fim', -1)),
                texto_selecionado=str(corpo.get('texto_selecionado') or ''),
                cor=cor,
            )
        except (TypeError, ValueError) as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400

        try:
            salva = repo.salvar_marcacao(
                usuario.uid,
                marcacao,
                limite=direitos.limite_marcacoes,
                substituir_ids=substituir_ids,
            )
        except LimitePlanoExcedidoError as exc:
            return (
                jsonify(
                    {
                        'erro': str(exc),
                        'codigo': 403,
                        'requer_pro': True,
                        'url_planos': '/planos',
                    }
                ),
                403,
            )
        return jsonify({'marcacao': salva.to_dict()}), 201

    @app.patch('/api/conta/marcacoes/<marcacao_id>')
    def api_conta_atualizar_cor_marcacao(marcacao_id: str) -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        _, usuario, direitos, repo = ctx
        cor = str(corpo.get('cor') or '').strip().lower()
        if not cor:
            return jsonify({'erro': 'Campo cor obrigatório.', 'codigo': 400}), 400
        if cor not in direitos.cores_marcacao_permitidas:
            return _erro_requer_pro(f'Grifos na cor "{cor}" são recurso')

        try:
            atualizada = repo.atualizar_cor_marcacao(usuario.uid, marcacao_id.strip(), cor)
        except RecursoNaoEncontradoError as exc:
            return jsonify({'erro': str(exc), 'codigo': 404}), 404
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        return jsonify({'marcacao': atualizada.to_dict()}), 200

    @app.delete('/api/conta/marcacoes/<marcacao_id>')
    def api_conta_remover_marcacao(marcacao_id: str) -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        repo.remover_marcacao(usuario.uid, marcacao_id.strip())
        return jsonify({'ok': True}), 200

    # --- APIs de Dispositivos Estudados (S6.1) ---

    @app.post('/api/conta/estudados/<slug>')
    def api_conta_alternar_estudado(slug: str) -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        disp = obter_dispositivo_por_slug(slug.strip(), caminho_banco=db_path())
        if disp is None:
            return jsonify(
                {'erro': 'Dispositivo constitucional não encontrado.', 'codigo': 404}
            ), 404
        _, usuario, _, repo = ctx
        # Com `estudado` no corpo, o pedido diz como deve ficar; sem ele, alterna.
        desejado = (request.get_json(silent=True) or {}).get('estudado')
        if isinstance(desejado, bool):
            marcados = {e.dispositivo_slug for e in repo.listar_estudados(usuario.uid)}
            if (disp['slug'] in marcados) == desejado:
                return jsonify({'dispositivo_slug': disp['slug'], 'estudado': desejado}), 200
        estudado = Estudado(
            dispositivo_slug=disp['slug'],
            secao_id=disp['secao_id'],
            rotulo_completo=disp['rotulo_completo'],
        )
        ativo = repo.alternar_estudado(usuario.uid, estudado)
        if ativo:
            repo.registrar_sessao_estudo(
                usuario.uid,
                data_iso=data_hoje_iso(),
                segundos=0,
                dispositivos=1,
                pomodoros=0,
                sessoes=0,
            )
        return jsonify({'dispositivo_slug': disp['slug'], 'estudado': ativo}), 200

    # --- APIs de Ritmo, Meta Diária e Cronômetro de Estudo (S7.4) ---

    @app.get('/api/conta/ritmo-estudo')
    def api_conta_ritmo_estudo() -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, _, repo = ctx
        registros = repo.listar_estudo_diario(usuario.uid, limite_dias=35)
        ritmo = calcular_ritmo_estudo(
            registros,
            meta_diaria_minutos=usuario.meta_diaria_minutos,
            meta_diaria_dispositivos=usuario.meta_diaria_dispositivos,
        )
        return jsonify(ritmo), 200

    @app.get('/api/conta/hoje')
    def api_conta_hoje() -> tuple[Response, int]:
        """Resumo do plano de hoje para o painel da capa (somente leitura, sem cache)."""
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, _, repo = ctx
        fila = repo.resumir_fila_revisao(usuario.uid, data_hoje_iso())
        ritmo = calcular_ritmo_estudo(
            repo.listar_estudo_diario(usuario.uid, limite_dias=35),
            meta_diaria_minutos=usuario.meta_diaria_minutos,
            meta_diaria_dispositivos=usuario.meta_diaria_dispositivos,
        )
        trilha = trilha_do_dia(repo, usuario, data_hoje_iso())
        resposta = jsonify(
            {
                'trilha': (
                    {
                        'titulo': trilha['titulo'],
                        'pendentes_hoje': trilha['pendentes_hoje'],
                        'proximo': trilha['proximo'],
                    }
                    if trilha
                    else None
                ),
                'erros': int(fila.get('erros', 0)),
                'flashcards': int(fila.get('flashcards', 0)),
                'lacunas': int(fila.get('lacunas', 0)),
                'minutos_hoje': int(ritmo['hoje']['minutos_estudados']),
                'meta_minutos': int(ritmo['meta']['meta_diaria_minutos']),
                'meta_atingida': bool(ritmo['hoje']['meta_atingida']),
            }
        )
        resposta.headers['Cache-Control'] = 'private, no-store'
        return resposta, 200

    @app.get('/api/conta/cronometro')
    def api_conta_cronometro() -> tuple[Response, int]:
        """Tempo de hoje e metas que o cronômetro oferece como assunto da sessão."""
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, _, repo = ctx
        trilha = trilha_do_dia(repo, usuario, data_hoje_iso())
        dispositivos = carregar_dispositivos(db_path()) if trilha else {}
        resposta = jsonify(
            {
                'ritmo': calcular_ritmo_estudo(
                    repo.listar_estudo_diario(usuario.uid, limite_dias=35),
                    meta_diaria_minutos=usuario.meta_diaria_minutos,
                    meta_diaria_dispositivos=usuario.meta_diaria_dispositivos,
                ),
                'metas': [
                    {
                        'id': m['id'],
                        'trilha_id': trilha['id'],
                        'feita': m['feita'],
                        'rotulo': (
                            dispositivos.get(m['slug'], {}).get('rotulo', m['slug'])
                            if m['slug']
                            else m['assunto']
                        ),
                    }
                    for m in (trilha['metas_hoje'] if trilha else [])
                ],
            }
        )
        resposta.headers['Cache-Control'] = 'private, no-store'
        return resposta, 200

    @app.put('/api/conta/meta-estudo')
    def api_conta_meta_estudo() -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400
        try:
            meta_min = int(corpo.get('meta_diaria_minutos', 30))
            meta_disp = int(corpo.get('meta_diaria_dispositivos', 3))
        except (TypeError, ValueError):
            return jsonify(
                {'erro': 'Valores de meta devem ser números inteiros.', 'codigo': 400}
            ), 400
        if not (5 <= meta_min <= 480):
            return (
                jsonify(
                    {
                        'erro': 'Meta diária de minutos deve ficar entre 5 e 480 minutos.',
                        'codigo': 400,
                    }
                ),
                400,
            )
        if not (1 <= meta_disp <= 100):
            return (
                jsonify(
                    {
                        'erro': 'Meta diária de dispositivos deve ficar entre 1 e 100.',
                        'codigo': 400,
                    }
                ),
                400,
            )
        _, usuario, _, repo = ctx
        usuario.meta_diaria_minutos = meta_min
        usuario.meta_diaria_dispositivos = meta_disp
        repo.salvar_usuario(usuario)
        registros = repo.listar_estudo_diario(usuario.uid, limite_dias=35)
        ritmo = calcular_ritmo_estudo(
            registros,
            meta_diaria_minutos=usuario.meta_diaria_minutos,
            meta_diaria_dispositivos=usuario.meta_diaria_dispositivos,
        )
        return jsonify({'ok': True, 'ritmo': ritmo}), 200

    @app.post('/api/conta/sessoes-estudo')
    def api_conta_registrar_sessao_estudo() -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400
        try:
            segundos = int(corpo.get('segundos') or 0)
            pomodoros = int(corpo.get('pomodoros') or 0)
        except (TypeError, ValueError):
            return jsonify({'erro': 'Duração inválida.', 'codigo': 400}), 400
        if not (10 <= segundos <= 14_400):
            return (
                jsonify(
                    {
                        'erro': 'A sessão deve ter entre 10 segundos e 4 horas (14.400 s).',
                        'codigo': 400,
                    }
                ),
                400,
            )
        if not (0 <= pomodoros <= 10):
            return jsonify({'erro': 'Quantidade de pomodoros inválida.', 'codigo': 400}), 400
        hoje_iso = data_hoje_iso()
        data_iso = str(corpo.get('data') or '').strip() or hoje_iso
        _, usuario, _, repo = ctx
        meta = str(corpo.get('meta') or '').strip()
        trilha_id = str(corpo.get('trilha_id') or '').strip()
        rotulo = ''
        if meta.startswith('t:'):
            trilha = repo.obter_trilha_edital(usuario.uid, trilha_id) if trilha_id else None
            rotulo = rotulo_da_meta(meta, trilha)
        elif meta:
            disp = obter_dispositivo_por_slug(meta, caminho_banco=db_path())
            rotulo = disp['rotulo_completo'] if disp else ''
        if not rotulo:
            # A trilha pode ter sido excluída com o cronômetro ligado: o tempo não se perde.
            meta = trilha_id = ''
        origem = str(corpo.get('origem') or 'cronometro')
        if origem == 'cronometro':
            # Relógio adiantado no aparelho não pode descartar o tempo medido.
            data_iso = min(data_iso, hoje_iso)
        try:
            sessao = SessaoEstudo(
                id=str(corpo.get('id') or secrets.token_hex(12)),
                data=data_iso,
                segundos=segundos,
                atividade=str(corpo.get('atividade') or 'outro'),
                meta=meta,
                rotulo=rotulo,
                trilha_id=trilha_id,
                pomodoros=pomodoros,
                origem=origem,
            )
            if sessao.data > hoje_iso:
                raise ValueError('A data do estudo não pode ser futura.')
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        registro = repo.salvar_sessao_detalhada(usuario.uid, sessao)
        registros = repo.listar_estudo_diario(usuario.uid, limite_dias=35)
        ritmo = calcular_ritmo_estudo(
            registros,
            meta_diaria_minutos=usuario.meta_diaria_minutos,
            meta_diaria_dispositivos=usuario.meta_diaria_dispositivos,
        )
        return jsonify({'registro': registro.to_dict(), 'ritmo': ritmo}), 201

    # --- APIs de Cadernos Temáticos (S6.1) ---

    @app.delete('/api/conta/sessoes-estudo/<sessao_id>')
    def api_conta_remover_sessao_estudo(sessao_id: str) -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        if not repo.remover_sessao_estudo(usuario.uid, sessao_id):
            return jsonify({'erro': 'Registro não encontrado.', 'codigo': 404}), 404
        return jsonify({'ok': True}), 200

    @app.get('/api/conta/cadernos')
    def api_conta_listar_cadernos() -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, direitos, repo = ctx
        itens = [c.to_dict() for c in repo.listar_cadernos(usuario.uid)]
        return (
            jsonify(
                {
                    'cadernos': itens,
                    'total': len(itens),
                    'limite_cadernos': direitos.limite_cadernos,
                    'limite_itens_caderno': direitos.limite_itens_caderno,
                }
            ),
            200,
        )

    @app.post('/api/conta/cadernos')
    def api_conta_criar_caderno() -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400
        titulo = str(corpo.get('titulo') or '').strip()
        if not titulo:
            return jsonify({'erro': 'Título do caderno é obrigatório.', 'codigo': 400}), 400
        _, usuario, direitos, repo = ctx
        try:
            caderno = Caderno(id=f'cad-{secrets.token_hex(6)}', titulo=titulo)
            salvo = repo.criar_caderno(
                usuario.uid, caderno, limite_cadernos=direitos.limite_cadernos
            )
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        except LimitePlanoExcedidoError as exc:
            return (
                jsonify(
                    {
                        'erro': str(exc),
                        'codigo': 403,
                        'requer_pro': True,
                        'url_planos': '/planos',
                    }
                ),
                403,
            )
        return jsonify({'caderno': salvo.to_dict()}), 201

    @app.patch('/api/conta/cadernos/<caderno_id>')
    def api_conta_renomear_caderno(caderno_id: str) -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400
        titulo = str(corpo.get('titulo') or '').strip()
        if not titulo:
            return jsonify({'erro': 'Título do caderno é obrigatório.', 'codigo': 400}), 400
        _, usuario, _, repo = ctx
        try:
            atualizado = repo.renomear_caderno(usuario.uid, caderno_id.strip(), titulo)
        except RecursoNaoEncontradoError as exc:
            return jsonify({'erro': str(exc), 'codigo': 404}), 404
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        return jsonify({'caderno': atualizado.to_dict()}), 200

    @app.delete('/api/conta/cadernos/<caderno_id>')
    def api_conta_remover_caderno(caderno_id: str) -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        repo.remover_caderno(usuario.uid, caderno_id.strip())
        return jsonify({'ok': True}), 200

    @app.post('/api/conta/cadernos/<caderno_id>/itens')
    def api_conta_adicionar_item_caderno(caderno_id: str) -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400
        slug = str(corpo.get('dispositivo_slug') or '').strip()
        if not slug:
            return jsonify({'erro': 'Campo dispositivo_slug obrigatório.', 'codigo': 400}), 400
        disp = obter_dispositivo_por_slug(slug, caminho_banco=db_path())
        if disp is None:
            return jsonify(
                {'erro': 'Dispositivo constitucional não encontrado.', 'codigo': 404}
            ), 404
        _, usuario, direitos, repo = ctx
        item = ItemCaderno(
            dispositivo_slug=disp['slug'],
            secao_id=disp['secao_id'],
            rotulo_completo=disp['rotulo_completo'],
        )
        try:
            atualizado = repo.adicionar_item_caderno(
                usuario.uid,
                caderno_id.strip(),
                item,
                limite_itens=direitos.limite_itens_caderno,
            )
        except RecursoNaoEncontradoError as exc:
            return jsonify({'erro': str(exc), 'codigo': 404}), 404
        except LimitePlanoExcedidoError as exc:
            return (
                jsonify(
                    {
                        'erro': str(exc),
                        'codigo': 403,
                        'requer_pro': True,
                        'url_planos': '/planos',
                    }
                ),
                403,
            )
        return jsonify({'caderno': atualizado.to_dict()}), 200

    @app.delete('/api/conta/cadernos/<caderno_id>/itens/<slug>')
    def api_conta_remover_item_caderno(caderno_id: str, slug: str) -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        try:
            atualizado = repo.remover_item_caderno(usuario.uid, caderno_id.strip(), slug.strip())
        except RecursoNaoEncontradoError as exc:
            return jsonify({'erro': str(exc), 'codigo': 404}), 404
        return jsonify({'caderno': atualizado.to_dict()}), 200

    # --- APIs de Favoritos ---

    @app.get('/api/conta/favoritos')
    def api_conta_listar_favoritos() -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, direitos, repo = ctx
        itens = [f.to_dict() for f in repo.listar_favoritos(usuario.uid)]
        return (
            jsonify(
                {
                    'favoritos': itens,
                    'total': len(itens),
                    'limite': direitos.limite_favoritos,
                }
            ),
            200,
        )

    @app.post('/api/conta/favoritos')
    def api_conta_salvar_favorito() -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403

        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        slug = str(corpo.get('dispositivo_slug') or '').strip()
        if not slug:
            return jsonify({'erro': 'Campo dispositivo_slug obrigatório.', 'codigo': 400}), 400

        disp = obter_dispositivo_por_slug(slug, caminho_banco=db_path())
        if disp is None:
            return jsonify(
                {'erro': 'Dispositivo constitucional não encontrado.', 'codigo': 404}
            ), 404

        etiquetas_raw = corpo.get('etiquetas')
        if isinstance(etiquetas_raw, str):
            etiquetas = [e.strip() for e in etiquetas_raw.split(',') if e.strip()]
        elif isinstance(etiquetas_raw, list):
            etiquetas = [str(e).strip() for e in etiquetas_raw if str(e).strip()]
        else:
            etiquetas = []

        _, usuario, direitos, repo = ctx
        favorito = Favorito(
            dispositivo_slug=disp['slug'],
            dispositivo_id=disp['id'],
            rotulo_completo=disp['rotulo_completo'],
            secao_id=disp['secao_id'],
            etiquetas=etiquetas,
        )
        try:
            salvo = repo.salvar_favorito(usuario.uid, favorito, limite=direitos.limite_favoritos)
        except LimitePlanoExcedidoError as exc:
            return (
                jsonify(
                    {
                        'erro': str(exc),
                        'codigo': 403,
                        'requer_pro': True,
                        'url_planos': '/planos',
                    }
                ),
                403,
            )
        return jsonify({'favorito': salvo.to_dict()}), 201

    @app.delete('/api/conta/favoritos/<slug>')
    def api_conta_remover_favorito(slug: str) -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        repo.remover_favorito(usuario.uid, slug.strip())
        return jsonify({'ok': True}), 200

    # --- APIs de Notas Privadas (Pro) ---

    @app.get('/api/conta/notas')
    def api_conta_listar_notas() -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, direitos, repo = ctx
        itens = [n.to_dict() for n in repo.listar_notas(usuario.uid)]
        return jsonify({'notas': itens, 'pode_notas': direitos.pode_notas}), 200

    @app.put('/api/conta/notas/<slug>')
    def api_conta_salvar_nota(slug: str) -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403

        _, usuario, direitos, repo = ctx
        if not direitos.pode_notas:
            return _erro_requer_pro('Anotações privadas sincronizadas')

        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        conteudo_md = str(corpo.get('conteudo_md') or '').strip()
        if not conteudo_md:
            return jsonify(
                {'erro': 'Conteúdo da anotação não pode ficar vazio.', 'codigo': 400}
            ), 400
        if len(conteudo_md) > LIMITE_CARACTERES_NOTA:
            return (
                jsonify(
                    {
                        'erro': f'Nota excede o limite de {LIMITE_CARACTERES_NOTA} caracteres.',
                        'codigo': 400,
                    }
                ),
                400,
            )

        disp = obter_dispositivo_por_slug(slug.strip(), caminho_banco=db_path())
        if disp is None:
            return jsonify(
                {'erro': 'Dispositivo constitucional não encontrado.', 'codigo': 404}
            ), 404

        nota = Nota(
            dispositivo_slug=disp['slug'],
            rotulo_completo=disp['rotulo_completo'],
            conteudo_md=conteudo_md,
        )
        salva = repo.salvar_nota(usuario.uid, nota)
        return jsonify({'nota': salva.to_dict()}), 200

    @app.delete('/api/conta/notas/<slug>')
    def api_conta_remover_nota(slug: str) -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        repo.remover_nota(usuario.uid, slug.strip())
        return jsonify({'ok': True}), 200

    # --- APIs de Alertas Personalizados (Pro) ---

    @app.get('/api/conta/alertas')
    def api_conta_listar_alertas() -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, direitos, repo = ctx
        itens = [a.to_dict() for a in repo.listar_alertas(usuario.uid)]
        return jsonify({'alertas': itens, 'limite': direitos.limite_alertas}), 200

    @app.post('/api/conta/alertas')
    def api_conta_criar_alerta() -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403

        _, usuario, direitos, repo = ctx
        if direitos.limite_alertas <= 0:
            return _erro_requer_pro('Alertas personalizados do STF')

        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        tipo = str(corpo.get('tipo') or '').strip().lower()
        alvo = str(corpo.get('alvo') or '').strip()
        rotulo = str(corpo.get('rotulo') or '').strip()
        if tipo not in TIPOS_ALERTA_VALIDOS:
            return jsonify({'erro': 'Tipo de alerta inválido.', 'codigo': 400}), 400
        if not alvo or len(alvo) > 120:
            return jsonify(
                {'erro': 'Alvo do alerta obrigatório (máx. 120 chars).', 'codigo': 400}
            ), 400

        if tipo == 'dispositivo':
            disp = obter_dispositivo_por_slug(alvo, caminho_banco=db_path())
            if disp is None:
                return jsonify(
                    {'erro': 'Dispositivo não encontrado para o alerta.', 'codigo': 404}
                ), 404
            alvo = disp['slug']
            rotulo = rotulo or disp['rotulo_completo']
        elif tipo == 'secao':
            secoes_mapa = {
                s['id']: s['rotulo_curto'] for s in listar_secoes(caminho_banco=db_path())
            }
            if alvo not in secoes_mapa:
                return jsonify(
                    {'erro': 'Seção/Título não encontrado para o alerta.', 'codigo': 404}
                ), 404
            rotulo = rotulo or secoes_mapa[alvo]
        else:
            if len(alvo) < 2:
                return jsonify(
                    {'erro': 'Termo de alerta deve ter ao menos 2 caracteres.', 'codigo': 400}
                ), 400
            rotulo = rotulo or f'Termo: {alvo}'

        alerta = Alerta(
            alerta_id=f'al-{secrets.token_hex(6)}',
            tipo=tipo,
            alvo=alvo,
            rotulo=rotulo,
            ativo=True,
        )
        try:
            salvo = repo.salvar_alerta(usuario.uid, alerta, limite=direitos.limite_alertas)
        except LimitePlanoExcedidoError as exc:
            return jsonify({'erro': str(exc), 'codigo': 403}), 403
        return jsonify({'alerta': salvo.to_dict()}), 201

    @app.patch('/api/conta/alertas/<alerta_id>')
    def api_conta_atualizar_alerta(alerta_id: str) -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403

        _, usuario, direitos, repo = ctx
        if direitos.limite_alertas <= 0:
            return _erro_requer_pro('Alertas personalizados do STF')

        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict) or not isinstance(corpo.get('ativo'), bool):
            return jsonify({'erro': 'Campo booleano ativo obrigatório.', 'codigo': 400}), 400

        existentes = {a.alerta_id: a for a in repo.listar_alertas(usuario.uid)}
        alvo = existentes.get(alerta_id.strip())
        if alvo is None:
            return jsonify({'erro': 'Alerta não encontrado.', 'codigo': 404}), 404
        alvo.ativo = bool(corpo['ativo'])
        salvo = repo.salvar_alerta(usuario.uid, alvo, limite=direitos.limite_alertas)
        return jsonify({'alerta': salvo.to_dict()}), 200

    @app.delete('/api/conta/alertas/<alerta_id>')
    def api_conta_remover_alerta(alerta_id: str) -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        repo.remover_alerta(usuario.uid, alerta_id.strip())
        return jsonify({'ok': True}), 200

    # --- Exportação de Dossiê Jurisprudencial (Pro) ---

    @app.get('/api/conta/dossie/<slug>')
    def api_conta_exportar_dossie(slug: str) -> tuple[Response, int] | Response:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401

        _, usuario, direitos, repo = ctx
        if not direitos.pode_exportar_dossie:
            return _erro_requer_pro('Exportação de dossiê jurisprudencial')

        formato = (request.args.get('formato') or 'md').strip().lower()
        if formato not in {'md', 'html'}:
            return jsonify(
                {'erro': "Parâmetro 'formato' deve ser 'md' ou 'html'.", 'codigo': 400}
            ), 400

        categoria = (request.args.get('categoria') or 'todas').strip() or 'todas'
        q = (request.args.get('q') or '').strip()
        ordem = (request.args.get('ordem') or 'desc').strip().lower()
        relator = (request.args.get('relator') or '').strip()
        orgao = (request.args.get('orgao') or '').strip()
        pos_ec = (request.args.get('pos_ec') or '').strip().lower() in {'1', 'true', 'sim'}

        try:
            ano_min = _parse_int_opcional('ano_min', 1988, 2100)
            ano_max = _parse_int_opcional('ano_max', 1988, 2100)
            timeline = obter_timeline_dispositivo(
                slug.strip(),
                categoria=categoria,
                q=q,
                ordem=ordem,
                offset=0,
                limit=100,
                relator=relator,
                orgao=orgao,
                ano_min=ano_min,
                ano_max=ano_max,
                pos_ec=pos_ec,
                caminho_banco=db_path(),
            )
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400

        if timeline is None:
            return jsonify(
                {'erro': 'Dispositivo constitucional não encontrado.', 'codigo': 404}
            ), 404

        notas_mapa = {n.dispositivo_slug: n for n in repo.listar_notas(usuario.uid)}
        nota_disp = notas_mapa.get(timeline['dispositivo']['slug'])

        filtros_ativos: list[str] = []
        if categoria != 'todas':
            filtros_ativos.append(f'Categoria: {categoria}')
        if q:
            filtros_ativos.append(f'Busca: "{q}"')
        if relator:
            filtros_ativos.append(f'Relator: {relator}')
        if orgao:
            filtros_ativos.append(f'Órgão: {orgao}')
        if ano_min is not None or ano_max is not None:
            filtros_ativos.append(f'Período: {ano_min or "—"} a {ano_max or "—"}')
        if pos_ec:
            filtros_ativos.append('Somente pós-EC')
        filtros_resumo = ' · '.join(filtros_ativos)

        if formato == 'md':
            conteudo_md = gerar_dossie_markdown(
                timeline,
                nota=nota_disp,
                base_url=base_url_publica(),
                filtros_resumo=filtros_resumo,
            )
            resp = Response(conteudo_md, mimetype='text/markdown; charset=utf-8')
            resp.headers['Content-Disposition'] = (
                f'attachment; filename="dossie-{timeline["dispositivo"]["slug"]}.md"'
            )
            return resp

        seo = seo_pagina_simples(
            f'/api/conta/dossie/{timeline["dispositivo"]["slug"]}',
            f'Dossiê · {timeline["dispositivo"]["rotulo_completo"]}',
            f'Dossiê jurisprudencial de {timeline["dispositivo"]["rotulo_completo"]} (CF/88).',
        )
        return make_response(
            render_template(
                'dossie_impressao.html',
                timeline=timeline,
                nota=nota_disp,
                filtros_resumo=filtros_resumo,
                gerado_em_br=_formatar_data_iso_br(agora_utc_iso()),
                base_url=base_url_publica().rstrip('/'),
                **seo,
            )
        )

    # --- Perfil & Direitos LGPD (Art. 18) ---

    @app.patch('/api/conta/perfil')
    def api_conta_atualizar_perfil() -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403

        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        ident, usuario, _, repo = ctx
        if 'nome' in corpo:
            usuario.nome = str(corpo.get('nome') or '').strip()[:120]
        if isinstance(corpo.get('lgpd_radar_optin'), bool):
            usuario.lgpd_radar_optin = bool(corpo['lgpd_radar_optin'])
        atualizado = repo.salvar_usuario(usuario)
        return jsonify(gerenciador_auth.montar_payload_conta(ident, atualizado)), 200

    @app.get('/api/conta/exportar-lgpd')
    def api_conta_exportar_lgpd() -> tuple[Response, int] | Response:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, direitos, repo = ctx
        comp = competencia_utc()
        uso_ia = repo.obter_uso_ia(usuario.uid, comp, limite=direitos.cota_ia_mensal)
        pacote = {
            'exportado_em': agora_utc_iso(),
            'fundamento_legal': 'Lei nº 13.709/2018 (LGPD), art. 18, incisos II e V',
            'usuario': usuario.to_dict(),
            'direitos_atuais': direitos.to_dict(),
            'uso_ia_atual': uso_ia.to_dict(),
            'favoritos': [f.to_dict() for f in repo.listar_favoritos(usuario.uid)],
            'notas': [n.to_dict() for n in repo.listar_notas(usuario.uid)],
            'alertas': [a.to_dict() for a in repo.listar_alertas(usuario.uid)],
            'marcacoes': [m.to_dict() for m in repo.listar_marcacoes(usuario.uid)],
            'estudados': [e.to_dict() for e in repo.listar_estudados(usuario.uid)],
            'cadernos': [c.to_dict() for c in repo.listar_cadernos(usuario.uid)],
            'trilhas_edital': [t.to_dict() for t in repo.listar_trilhas_edital(usuario.uid)],
            'erros_treino': [e.to_dict() for e in repo.listar_erros_treino(usuario.uid)],
            'tentativas_questoes': [
                t.to_dict() for t in repo.listar_tentativas_questoes(usuario.uid)
            ],
            'flashcards': [f.to_dict() for f in repo.listar_flashcards(usuario.uid)],
            'lacunas': [r.to_dict() for r in repo.listar_revisoes_lacunas(usuario.uid)],
            'sessoes_tutor': [
                s.to_dict() for s in repo.listar_sessoes_tutor(usuario.uid, limite=None)
            ],
            'discursivas': [d.to_dict() for d in repo.listar_discursivas(usuario.uid, limite=None)],
            'sessoes_estudo': [
                s.to_dict() for s in repo.listar_sessoes_estudo(usuario.uid, limite=None)
            ],
            'estudo_diario': [
                r.to_dict() for r in repo.listar_estudo_diario(usuario.uid, limite_dias=None)
            ],
        }
        resp = jsonify(pacote)
        resp.headers['Content-Disposition'] = (
            f'attachment; filename="dados-lgpd-{usuario.uid}.json"'
        )
        return resp

    @app.post('/api/conta/excluir')
    def api_conta_excluir() -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403

        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        confirmacao = str(corpo.get('confirmacao') or '').strip()
        if confirmacao != FRASE_CONFIRMACAO_EXCLUSAO:
            return (
                jsonify(
                    {
                        'erro': (
                            f'Confirmação inválida. Digite exatamente: {FRASE_CONFIRMACAO_EXCLUSAO}'
                        ),
                        'codigo': 400,
                    }
                ),
                400,
            )

        _, usuario, _, repo = ctx

        # 1. Cancela assinatura Stripe ativa (quando existir)
        servico_billing = gerenciador_billing.obter_servico()
        if servico_billing is not None and usuario.stripe_subscription_id:
            try:
                servico_billing.cancelar_assinatura_usuario(usuario)
            except Exception as exc:
                app.logger.warning(
                    'Falha ao cancelar assinatura Stripe na exclusão LGPD (%s): %s',
                    usuario.uid,
                    exc,
                )

        # 2. Remove todos os documentos e subcoleções no Firestore
        repo.excluir_usuario_completo(usuario.uid)

        # 3. Remove usuário no Firebase Auth
        provedor_auth = gerenciador_auth.obter_provedor_auth()
        if provedor_auth is not None:
            try:
                provedor_auth.delete_user(usuario.uid)
            except Exception as exc:
                app.logger.warning(
                    'Falha ao excluir usuário no Firebase Auth (%s): %s', usuario.uid, exc
                )

        # 4. Limpa sessão local
        session.pop('fb_session', None)
        session.pop('revisao_autenticado', None)
        session.pop('revisor', None)
        session.pop('csrf_token', None)
        return jsonify({'ok': True, 'mensagem': 'Conta e dados excluídos com sucesso.'}), 200

    @app.post('/api/conta/trilhas/<trilha_id>/clonar')
    def api_conta_clonar_trilha(trilha_id: str) -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF inválido ou ausente.', 'codigo': 403}), 403
        _, usuario, direitos, repo = ctx
        if not direitos.pode_clonar_trilhas:
            return jsonify(
                {
                    'erro': 'Clonar trilhas prontas é um recurso exclusivo do Plano Pro.',
                    'codigo': 403,
                    'requer_pro': True,
                    'url_planos': '/planos',
                }
            ), 403

        trilha = obter_trilha_curada(trilha_id)
        if trilha is None:
            return jsonify({'erro': 'Trilha curada não encontrada.', 'codigo': 404}), 404

        itens: list[ItemCaderno] = []
        agora = agora_utc_iso()
        for slug in trilha.dispositivos_slugs[: direitos.limite_itens_caderno]:
            disp = obter_dispositivo_por_slug(slug, caminho_banco=db_path())
            if disp is None:
                continue
            itens.append(
                ItemCaderno(
                    dispositivo_slug=disp['slug'],
                    rotulo_completo=disp['rotulo_completo'],
                    secao_id=disp['secao_id'],
                    adicionado_em=agora,
                )
            )
        if not itens:
            return jsonify(
                {'erro': 'Nenhum dispositivo da trilha foi localizado na base.', 'codigo': 404}
            ), 404

        caderno = Caderno(
            id=f'cad-{secrets.token_hex(6)}',
            titulo=trilha.titulo[:80],
            itens=itens,
            criado_em=agora,
            atualizado_em=agora,
        )
        try:
            salvo = repo.criar_caderno(
                usuario.uid, caderno, limite_cadernos=direitos.limite_cadernos
            )
        except LimitePlanoExcedidoError as exc:
            return jsonify(
                {
                    'erro': str(exc),
                    'codigo': 403,
                    'limite_atingido': True,
                    'url_planos': '/planos',
                }
            ), 403
        return jsonify({'ok': True, 'caderno': salvo.to_dict(), 'trilha_id': trilha.trilha_id}), 201

    @app.post('/api/conta/treino/responder')
    def api_conta_treino_responder() -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400

        dispositivo_slug = str(corpo.get('dispositivo_slug') or '').strip()
        banca = str(corpo.get('banca') or 'cebraspe').strip().lower()
        resposta_usuario = str(corpo.get('resposta_usuario') or '').strip().upper()
        gabarito = str(corpo.get('gabarito') or '').strip().upper()
        alternativas = corpo.get('alternativas') if banca != 'cebraspe' else []
        enunciado = str(corpo.get('enunciado') or '').strip()
        comentario = str(corpo.get('comentario') or '').strip()
        pegadinha = str(corpo.get('pegadinha') or '').strip()
        erro_causal = str(corpo.get('erro_causal') or 'regra_desconhecida').strip()
        questao_hash = str(corpo.get('questao_hash') or '').strip()
        chave_cache = str(corpo.get('chave_cache') or '').strip()
        julgado_raw = corpo.get('julgado_id')
        julgado_id = str(julgado_raw).strip() if julgado_raw else None

        if not dispositivo_slug or not resposta_usuario or not gabarito or not enunciado:
            return jsonify(
                {'erro': 'Dados incompletos para registrar resposta.', 'codigo': 400}
            ), 400

        acertou = resposta_usuario == gabarito
        em_branco = resposta_usuario == RESPOSTA_EM_BRANCO
        if em_branco and banca != 'cebraspe':
            return jsonify(
                {'erro': 'Resposta em branco só é aceita em itens Certo/Errado.', 'codigo': 400}
            ), 400
        disp = obter_dispositivo_por_slug(dispositivo_slug, caminho_banco=db_path())
        rotulo = disp['rotulo_completo'] if disp else dispositivo_slug
        secao_id = disp['secao_id'] if disp else ''
        tentativa = str(corpo.get('tentativa_id') or secrets.token_hex(16))
        qhash_efetivo = (
            questao_hash
            or hashlib.sha256(f'{dispositivo_slug}|{banca}|{enunciado}'.encode()).hexdigest()[:16]
        )
        resultado_tentativa = 'acerto' if acertou else ('branco' if em_branco else 'erro')
        tentativa_salva = repo.registrar_tentativa_questao(
            usuario.uid,
            TentativaQuestao(
                questao_hash=qhash_efetivo,
                dispositivo_slug=dispositivo_slug,
                dispositivo_rotulo=rotulo,
                secao_id=secao_id,
                banca=banca,
                ultimo_resultado=resultado_tentativa,
                ultima_resposta=resposta_usuario,
                gabarito=gabarito,
                chave_cache=chave_cache,
                julgado_id=julgado_id,
                erro_causal=erro_causal if resultado_tentativa == 'erro' else '',
                ultima_tentativa_id=tentativa,
            ),
        )
        erro_salvo: dict[str, Any] | None = None
        if not acertou:
            identificador = hashlib.sha256(tentativa.encode()).hexdigest()[:32]
            erro_obj = ErroTreino(
                id=f'err-{identificador}',
                dispositivo_slug=dispositivo_slug,
                dispositivo_rotulo=rotulo,
                secao_id=secao_id,
                banca=banca,
                questao_hash=qhash_efetivo,
                enunciado=enunciado,
                resposta_usuario=resposta_usuario,
                gabarito=gabarito,
                comentario=comentario,
                pegadinha=pegadinha,
                erro_causal=erro_causal,
                julgado_id=julgado_id,
                alternativas=alternativas if isinstance(alternativas, list) else [],
            )
            erro_salvo = repo.salvar_erro_treino(usuario.uid, erro_obj).to_dict()

        return jsonify(
            {
                'ok': True,
                'acertou': acertou,
                'erro_registrado': erro_salvo,
                'tentativa': tentativa_salva.to_dict(),
            }
        ), 200

    @app.get('/api/conta/treino/erros')
    def api_conta_treino_erros() -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, _, repo = ctx
        slug = (request.args.get('dispositivo_slug') or '').strip()
        if not slug:
            return jsonify({'erro': 'Informe o dispositivo.', 'codigo': 400}), 400
        slugs = {slug}
        if (request.args.get('escopo') or '').strip().lower() == 'artigo':
            slugs |= slugs_do_artigo(slug, caminho_banco=db_path())
        erros = [
            {
                'id': e.id,
                'dispositivo_slug': e.dispositivo_slug,
                'dispositivo_rotulo': e.dispositivo_rotulo,
                'banca': e.banca,
                'enunciado': e.enunciado,
                'status': e.status,
                'causa': e.rotulo_causa,
            }
            for e in repo.listar_erros_treino(usuario.uid)
            if e.dispositivo_slug in slugs
        ]
        return jsonify({'erros': erros, 'total': len(erros)}), 200

    @app.patch('/api/conta/erros/<erro_id>')
    def api_conta_atualizar_erro(erro_id: str) -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400
        alteracoes = {k: corpo[k] for k in ('status', 'causa_aluno', 'adiar_dias') if k in corpo}
        try:
            atualizado = repo.atualizar_erro_treino(usuario.uid, erro_id, alteracoes)
        except RecursoNaoEncontradoError as exc:
            return jsonify({'erro': str(exc), 'codigo': 404}), 404
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        return jsonify({'ok': True, 'erro': atualizado.to_dict()}), 200

    @app.post('/api/conta/erros/<erro_id>/flashcard')
    def api_conta_erro_para_flashcard(erro_id: str) -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, direitos, repo = ctx
        erro = next((e for e in repo.listar_erros_treino(usuario.uid) if e.id == erro_id), None)
        if erro is None:
            return jsonify({'erro': 'Registro de erro não encontrado.', 'codigo': 404}), 404
        card_id = f'fc-{erro.id}'
        existente = repo.obter_flashcard(usuario.uid, card_id)
        if existente is not None:
            return jsonify({'ok': True, 'flashcard': existente.to_dict(), 'ja_existia': True}), 200
        card = flashcard_de_erro(erro, card_id)
        try:
            salvos = repo.salvar_flashcards(
                usuario.uid, [card], limite_ativos=direitos.limite_flashcards_ativos
            )
        except LimitePlanoExcedidoError as exc:
            return jsonify(
                {'erro': str(exc), 'codigo': 403, 'limite_atingido': True, 'url_planos': '/planos'}
            ), 403
        return jsonify({'ok': True, 'flashcard': salvos[0].to_dict(), 'ja_existia': False}), 201

    @app.post('/api/conta/flashcards/<card_id>/revisar')
    def api_conta_revisar_flashcard(card_id: str) -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        corpo = request.get_json(silent=True)
        if not isinstance(corpo, dict):
            return jsonify({'erro': 'Corpo JSON obrigatório.', 'codigo': 400}), 400
        qualidade = str(corpo.get('qualidade') or '').strip().lower()
        card = repo.obter_flashcard(usuario.uid, card_id)
        if card is None:
            return jsonify({'erro': 'Flashcard não encontrado.', 'codigo': 404}), 404
        try:
            atualizado = aplicar_revisao_sm2(card, qualidade)
            salvo = repo.atualizar_flashcard(usuario.uid, atualizado)
        except ValueError as exc:
            return jsonify({'erro': str(exc), 'codigo': 400}), 400
        return jsonify({'ok': True, 'flashcard': salvo.to_dict()}), 200

    @app.delete('/api/conta/flashcards/<card_id>')
    def api_conta_remover_flashcard(card_id: str) -> tuple[Response, int]:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        if not _validar_csrf_sessao(request.headers.get('X-CSRF-Token')):
            return jsonify({'erro': 'Token CSRF ausente ou inválido.', 'codigo': 403}), 403
        _, usuario, _, repo = ctx
        repo.remover_flashcard(usuario.uid, card_id)
        return jsonify({'ok': True}), 200

    @app.get('/api/conta/flashcards/exportar-anki')
    def api_conta_exportar_anki() -> tuple[Response, int] | Response:
        ctx = _carregar_contexto_autenticado()
        if ctx is None:
            return jsonify({'erro': 'Autenticação obrigatória.', 'codigo': 401}), 401
        _, usuario, direitos, repo = ctx
        if not direitos.pode_exportar_anki:
            return jsonify(
                {
                    'erro': 'A exportação de flashcards para o Anki é exclusiva do Plano Pro.',
                    'codigo': 403,
                    'requer_pro': True,
                    'url_planos': '/planos',
                }
            ), 403
        caderno_id = (request.args.get('caderno_id') or '').strip() or None
        cards = repo.listar_flashcards(usuario.uid, caderno_id=caderno_id)
        buf = io.StringIO()
        writer = csv.writer(buf, delimiter=';', quoting=csv.QUOTE_MINIMAL, lineterminator='\n')
        writer.writerow(['Frente', 'Verso', 'Tags'])
        for c in cards:
            tags = ['cf88', c.dispositivo_slug, c.tipo]
            if c.julgado_id:
                tags.append(c.julgado_id)
            writer.writerow([c.frente, c.verso, ' '.join(t for t in tags if t)])
        csv_bytes = ('\ufeff' + buf.getvalue()).encode('utf-8')
        resp = make_response(csv_bytes)
        resp.headers['Content-Type'] = 'text/csv; charset=utf-8'
        resp.headers['Content-Disposition'] = (
            'attachment; filename="constituicao-flashcards-anki.csv"'
        )
        resp.headers['Cache-Control'] = 'private, no-store'
        return resp
