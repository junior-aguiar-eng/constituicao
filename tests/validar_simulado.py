"""S25 em navegador real: montar, recarregar no meio, encerrar, corrigir e conferir os erros."""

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


def validar_simulado(page, url, nome, banca, gabarito, errada):
    page.goto(f'{url}/conta/simulado', wait_until='networkidle')
    page.get_by_role('combobox', name='Banca').select_option('vunesp')
    expect(page.locator('#simulado-aviso')).to_contain_text('Ainda não há questões prontas')
    expect(page.get_by_role('button', name='Começar simulado')).to_be_disabled()
    page.get_by_role('combobox', name='Banca').select_option(banca)
    page.get_by_role('combobox', name='Título').select_option('titulo-1')
    page.get_by_role('combobox', name='Questões').select_option('5')
    _checar_sem_overflow(page, f'{nome}: escolha')
    _checar_contraste(page, f'{nome}: escolha')
    page.get_by_role('button', name='Começar simulado').click()

    questoes = page.locator('#simulado-questoes > li')
    expect(questoes).to_have_count(3)
    expect(page.get_by_role('heading', name='3 questões')).to_be_focused()
    expect(page.locator('#simulado-aviso')).to_contain_text('Só havia 3 questões prontas')
    assert 'Gabarito' not in page.locator('#simulado-prova').inner_text()
    questoes.nth(0).locator(f'input[value="{gabarito}"]').check()
    _checar_sem_overflow(page, f'{nome}: prova')
    _checar_contraste(page, f'{nome}: prova')

    # Recarregar não perde a prova nem gasta outro treino
    page.reload(wait_until='networkidle')
    expect(questoes).to_have_count(3)
    expect(questoes.nth(0).locator(f'input[value="{gabarito}"]')).to_be_checked()
    questoes.nth(1).locator(f'input[value="{errada}"]').check()

    page.get_by_role('button', name='Encerrar e corrigir').click()
    expect(page.locator('#simulado-pendencia')).to_contain_text('1 questão está sem resposta')
    page.get_by_role('button', name='Corrigir assim mesmo').click()
    resultado = page.locator('#simulado-resultado')
    expect(resultado).to_be_focused()
    expect(resultado).to_contain_text('1 de 3 certas (33%)')
    expect(resultado).to_contain_text('O erro foi para o Caderno de Erros')
    assert ('Saldo líquido' in resultado.inner_text()) == (banca == 'cebraspe')
    expect(questoes.nth(1).locator('.treino-fb-status')).to_have_text('Erro')
    cor = 'e => getComputedStyle(e).backgroundColor'
    fundos = [
        questoes.nth(1).locator(f'.simulado-opcao.{c}').evaluate(cor)
        for c in ('correta', 'incorreta')
    ]
    assert fundos[0] != fundos[1], f'{nome}: erro com a cor do acerto'
    expect(questoes.nth(2).locator('.treino-fb-status')).to_have_text('Sem resposta')
    _checar_sem_overflow(page, f'{nome}: correção')
    _checar_contraste(page, f'{nome}: correção')

    page.reload(wait_until='networkidle')
    expect(page.locator('#simulado-prova')).to_be_hidden()


def executar():
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    banco, tmp = _garantir_banco()
    repo = RepositorioMemoria()
    auth = ProvedorAuthMemoria()
    guardar_bateria(repo, banco, 'art-1')
    guardar_bateria(repo, banco, 'art-1', banca='fgv')
    app = criar_app(
        {
            'DB_PATH': banco,
            'CONTAS_REPO': repo,
            'AUTH_FIREBASE_PROVEDOR': auth,
            'SECRET_KEY': 'segredo-de-teste',
        }
    )
    servidor = make_server('127.0.0.1', 0, app, threaded=True)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{servidor.server_port}'
    try:
        with sync_playwright() as p:
            navegador = _lancar_navegador(p)
            for nome, largura, altura in VIEWPORTS:
                for esquema, banca, gabarito, errada in (
                    ('light', 'cebraspe', 'C', 'E'),
                    ('dark', 'fgv', 'C', 'A'),
                ):
                    uid = f'{nome}-{esquema}'
                    repo.salvar_usuario(Usuario(uid=uid, email=f'{uid}@teste.local'))
                    auth.registrar_token(
                        uid, IdentidadeFirebase(uid=uid, email=f'{uid}@teste.local')
                    )
                    page = navegador.new_page(
                        viewport={'width': largura, 'height': altura}, color_scheme=esquema
                    )
                    page.set_default_timeout(10000)
                    erros: list[str] = []
                    page.on('pageerror', lambda e, erros=erros: erros.append(str(e)))
                    page.request.post(
                        f'{url}/api/auth/sessao',
                        data={'idToken': uid},
                        headers={'X-Requested-With': 'fetch'},
                    )
                    validar_simulado(page, url, f'{nome} {esquema}', banca, gabarito, errada)
                    assert len(repo.listar_erros_treino(uid)) == 1
                    assert not erros, f'{nome} {esquema}: {erros}'
                    page.close()
                print(f'ok {nome}: simulado por título e banca')
            navegador.close()
    finally:
        servidor.shutdown()
        if tmp:
            tmp.cleanup()


if __name__ == '__main__':
    executar()
