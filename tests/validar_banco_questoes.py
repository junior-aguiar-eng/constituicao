"""Validação Playwright do Banco de Questões e painel de desempenho (/conta/questoes).

Testa em 1440x920, 768x1024 e 360x800, nos temas claro e escuro, checando
contraste (>= 4.5:1), zero overflow horizontal, zero violações de CSP,
filtros por banca/título, resolução interativa e atualização ao vivo dos KPIs.
"""

from __future__ import annotations

import logging
import threading

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import Usuario
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.web import criar_app
from test_simulado_s25 import guardar_bateria
from validar_mesa import _checar_contraste
from validar_navegador import (
    VIEWPORTS,
    _checar_sem_overflow,
    _garantir_banco,
    _lancar_navegador,
)


def validar_dashboard_questoes(page, url, nome, repo, uid):
    page.goto(f'{url}/conta/questoes', wait_until='networkidle')
    expect(page.locator('#bq-painel')).to_be_visible()
    expect(page.locator('#bq-kpi-taxa')).to_have_text('—')
    expect(page.locator('#bq-kpi-cobertura')).to_contain_text('0 de 6')
    expect(page.locator('#bq-contador')).to_contain_text('Mostrando 6 de 6 questões')
    _checar_sem_overflow(page, f'{nome}: inicial')
    _checar_contraste(page, f'{nome}: inicial')

    # Filtra clicando no cartão da banca FGV
    btn_fgv = page.locator('.bq-banca-item[data-bq-banca="fgv"]')
    btn_fgv.click()
    expect(btn_fgv).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('#bq-contador')).to_contain_text('Mostrando 3 de 6 questões')

    # Responde errado a primeira questão FGV (marca A, gabarito C)
    page.locator('#bq-palco .btn-treino-opcao[data-valor="A"]').click()
    page.locator('#bq-palco .bq-btn-confirmar').click()
    fb = page.locator('#bq-palco .bq-feedback')
    expect(fb).to_be_visible()
    expect(fb).to_contain_text('Salva no Caderno de Erros')

    # Dashboard atualiza ao vivo sem recarregar a página
    expect(page.locator('#bq-kpi-taxa')).to_have_text('0%')
    expect(page.locator('#bq-kpi-cobertura')).to_contain_text('1 de 6')
    expect(page.locator('#bq-causas-box')).to_be_visible()
    _checar_sem_overflow(page, f'{nome}: apos erro')
    _checar_contraste(page, f'{nome}: apos erro')

    # Limpa filtros, abre Lista completa e entra em uma questão Cebraspe
    page.locator('#bq-limpar-filtros').click()
    expect(page.locator('#bq-contador')).to_contain_text('Mostrando 6 de 6 questões')
    page.locator('#bq-modo-lista').click()
    expect(page.locator('#bq-lista > li')).to_have_count(6)
    _checar_sem_overflow(page, f'{nome}: lista')
    _checar_contraste(page, f'{nome}: lista')

    # Resolve a primeira questão da lista (Cebraspe, gabarito C)
    page.locator('#bq-lista > li').first.get_by_role('button', name='Resolver agora').click()
    expect(page.locator('#bq-palco')).to_be_visible()
    page.locator('#bq-palco .btn-treino-opcao[data-valor="C"]').click()
    page.locator('#bq-palco .bq-btn-confirmar').click()
    expect(page.locator('#bq-palco .bq-feedback')).to_contain_text('Acerto · Gabarito: Certo')

    # KPIs atualizam ao vivo para 50% (1 acerto, 1 erro), cobertura 2 de 6 e saldo Cebraspe +1
    expect(page.locator('#bq-kpi-taxa')).to_have_text('50%')
    expect(page.locator('#bq-kpi-cobertura')).to_contain_text('2 de 6')
    expect(page.locator('#bq-kpi-dominadas')).to_contain_text('1 dominada')
    expect(page.locator('#bq-kpi-saldo-ceb')).to_have_text('+1')
    _checar_sem_overflow(page, f'{nome}: apos acerto')
    _checar_contraste(page, f'{nome}: apos acerto')

    # Recarregar preserva todo o histórico e métricas
    page.reload(wait_until='networkidle')
    expect(page.locator('#bq-kpi-taxa')).to_have_text('50%')
    expect(page.locator('#bq-kpi-cobertura')).to_contain_text('2 de 6')
    assert len(repo.listar_erros_treino(uid)) == 1
    assert len(repo.listar_tentativas_questoes(uid)) == 2


def executar() -> None:
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    banco, tmp = _garantir_banco()
    repo = RepositorioMemoria()
    auth = ProvedorAuthMemoria()
    guardar_bateria(repo, banco, 'art-1', banca='cebraspe', n=1)
    guardar_bateria(repo, banco, 'art-1', banca='fgv', n=10)
    app = criar_app(
        {
            'DB_PATH': banco,
            'CONTAS_REPO': repo,
            'AUTH_FIREBASE_PROVEDOR': auth,
            'SECRET_KEY': 'segredo-bq-playwright',
        }
    )
    servidor = make_server('127.0.0.1', 0, app, threaded=True)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{servidor.server_port}'
    try:
        with sync_playwright() as p:
            navegador = _lancar_navegador(p)
            for nome, largura, altura in VIEWPORTS:
                for esquema in ('light', 'dark'):
                    uid = f'bq-{nome}-{esquema}'
                    repo.salvar_usuario(Usuario(uid=uid, email=f'{uid}@teste.local', nome='Aluna'))
                    auth.registrar_token(
                        uid, IdentidadeFirebase(uid=uid, email=f'{uid}@teste.local')
                    )
                    page = navegador.new_page(
                        viewport={'width': largura, 'height': altura}, color_scheme=esquema
                    )
                    page.set_default_timeout(10000)
                    erros: list[str] = []
                    page.on('pageerror', lambda e, erros=erros: erros.append(str(e)))
                    page.on(
                        'console',
                        lambda msg, erros=erros: (
                            erros.append(msg.text) if msg.type == 'error' else None
                        ),
                    )
                    page.request.post(
                        f'{url}/api/auth/sessao',
                        data={'idToken': uid},
                        headers={'X-Requested-With': 'fetch'},
                    )
                    validar_dashboard_questoes(page, url, f'{nome} {esquema}', repo, uid)
                    assert not erros, f'{nome} {esquema}: {erros}'
                    page.close()
                print(f'ok {nome}: banco de questões e dashboard')
            navegador.close()
    finally:
        servidor.shutdown()
        if tmp:
            tmp.cleanup()


if __name__ == '__main__':
    executar()
