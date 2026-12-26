"""Páginas HTML SSR do painel do usuário (`/conta*`)."""

from __future__ import annotations

import datetime as dt
from typing import Any

from flask import Flask, Response, make_response, redirect, render_template, url_for

from ...consultas import (
    listar_novidades_por_dispositivos,
    listar_secoes,
    obter_artigos_slugs_por_secao,
    resolver_chaves_julgados_ia,
)
from ...ia.schema_treino import ROTULO_BANCA
from ...ia.servico_banco_questoes import anotar_questoes_usuario, resumir_desempenho_banco
from ...ia.servico_simulado import QUANTIDADES_SIMULADO
from ..cronograma import (
    duracao,
    escolher_trilha_do_dia,
    resumir_semana_estudo,
    resumir_trilha,
    segunda_da_semana,
)
from ..modelos import (
    ATIVIDADES_ESTUDO,
    ROTULOS_ERRO_CAUSAL,
    calcular_ritmo_estudo,
    competencia_utc,
    data_hoje_iso,
)
from ..rotas_conta import _garantir_csrf_sessao
from ..servicos_conta import dias_ate_reset_utc
from ..trilhas_curadas import resumir_trilhas_com_progresso
from ..trilhas_edital import carregar_dispositivos
from .contexto import (
    FRASE_CONFIRMACAO_EXCLUSAO,
    ROTULO_PLANO,
    ROTULO_STATUS,
    ContextoPainelConta,
    _formatar_data_iso_br,
    _preparar_flashcards_ui,
)


def registrar_paginas_conta(app: Flask, painel: ContextoPainelConta) -> None:
    """Registra as 15 rotas HTML SSR do painel `/conta*`."""

    def _renderizar_aba_conta(aba: str, rota: str, titulo: str) -> Response:
        ctx = painel.carregar_autenticado()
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
            listar_secoes(caminho_banco=painel.db_path())
            if aba in ('estudados', 'simulado', 'questoes')
            else []
        )
        banco_questoes_ui: dict[str, Any] | None = None
        if aba == 'questoes':
            qs_anotadas = anotar_questoes_usuario(
                painel.indice_banco.obter(repo), tentativas_questoes
            )
            banco_questoes_ui = {
                'resumo': resumir_desempenho_banco(qs_anotadas, tentativas_questoes, secoes),
                'questoes': qs_anotadas,
            }
        artigos_por_secao = (
            obter_artigos_slugs_por_secao(caminho_banco=painel.db_path())
            if aba == 'estudados'
            else {}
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
        seo = painel.seo_pagina_simples(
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
            resolver_chaves_julgados_ia(uso_ia.desbloqueados_mes, caminho_banco=painel.db_path())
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
                    slugs_acompanhados, limite=5, caminho_banco=painel.db_path()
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
                dispositivos_trilha=carregar_dispositivos(painel.db_path())
                if trilhas_edital
                else {},
                novidades_estudados=novidades_estudados,
                erros_treino=erros_treino,
                flashcards=flashcards,
                flashcards_ui=(
                    _preparar_flashcards_ui(flashcards, hoje_iso) if aba == 'flashcards' else []
                ),
                lacunas=lacunas,
                banco_questoes=banco_questoes_ui,
                simulado_disponivel=painel.indice_simulado.contagem(repo)
                if aba == 'simulado'
                else {},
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
                billing_habilitado=painel.gerenciador_billing.billing_habilitado(),
                tem_portal_stripe=bool(
                    usuario.stripe_customer_id and painel.gerenciador_billing.provedor_habilitado()
                ),
                csrf_token=_garantir_csrf_sessao(),
                frase_exclusao=FRASE_CONFIRMACAO_EXCLUSAO,
                **seo,
            )
        )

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
