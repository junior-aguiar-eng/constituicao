"""S25 em navegador real: essenciais e situação do precedente, com teclado, em 3 telas."""

import logging
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_essenciais_s25 import payload_com_essenciais
from validar_mesa import _checar_contraste
from validar_navegador import VIEWPORTS, _checar_sem_overflow, _lancar_navegador


def validar_essenciais(page, url, nome):
    # A mesa abre na seleção, com o motivo visível no cartão fechado
    page.goto(f'{url}/cf/art-1-inc-iii', wait_until='networkidle')
    chip = page.get_by_role('button', name='Essenciais (3)')
    todos = page.get_by_role('button', name='Todos (', exact=False)
    cartoes = page.locator('.tl-card')
    selecao = page.locator('.tl-selecao')
    expect(chip).to_have_attribute('aria-pressed', 'true')
    expect(cartoes).to_have_count(3)
    expect(selecao).to_contain_text('Comece por estes 3 de')
    expect(page.locator('[data-julgado-id="adpf-779"] .tl-card-motivo')).to_contain_text(
        'Afasta a tese da legítima defesa da honra.'
    )
    _checar_sem_overflow(page, f'{nome}: essenciais')
    _checar_contraste(page, f'{nome}: essenciais')

    # Buscar sai da seleção e procura no dispositivo inteiro
    page.get_by_label('Filtrar julgados deste dispositivo').fill('execução provisória')
    expect(cartoes).to_have_count(1)
    expect(todos).to_have_attribute('aria-pressed', 'true')
    expect(selecao).to_be_hidden()
    page.get_by_label('Filtrar julgados deste dispositivo').fill('')
    expect(page.locator('[data-julgado-id="adpf-779"]')).to_be_visible()

    # Só com teclado: abre o precedente superado e segue até o acórdão que o superou
    superado = page.locator('[data-julgado-id="are-964246-rg"]')
    expect(superado.locator('.badge-cat.situacao')).to_have_text('Superado')
    superado.locator('> summary').focus()
    page.keyboard.press('Enter')
    aviso = superado.locator('.tl-situacao')
    expect(aviso).to_contain_text('a condicionar o início do cumprimento da pena')
    expect(aviso).to_contain_text('A conclusão é da revisão editorial')
    expect(aviso.get_by_role('link', name='no site do STF')).to_have_attribute('target', '_blank')
    _checar_sem_overflow(page, f'{nome}: situação')
    _checar_contraste(page, f'{nome}: situação')
    page.keyboard.press('Tab')
    ligacao = aviso.get_by_role('link', name='ADC 43, ADC 44 e ADC 54, j. 07/11/2019')
    expect(ligacao).to_be_focused()
    page.keyboard.press('Enter')
    destaque = page.locator('.tl-card.destaque-salto')
    expect(destaque).to_have_attribute('data-julgado-id', 'adc-43-adc-44-e-adc-54')

    # Voltar à seleção só com teclado
    chip.focus()
    page.keyboard.press('Enter')
    expect(cartoes).to_have_count(3)

    page.goto(f'{url}/repercussao-geral', wait_until='networkidle')
    expect(page.locator('.badge-cat.situacao')).to_have_text('Superado')
    _checar_sem_overflow(page, f'{nome}: índice')
    _checar_contraste(page, f'{nome}: índice')


def executar():
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    with tempfile.TemporaryDirectory() as tmp:
        banco = Path(tmp) / 'cf-stf-e2e.sqlite3'
        ingerir_dados(payload_com_essenciais(), banco, ano_maximo=2026)
        app = criar_app({'DB_PATH': banco, 'SECRET_KEY': 'segredo-de-teste'})
        servidor = make_server('127.0.0.1', 0, app, threaded=True)
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        url = f'http://127.0.0.1:{servidor.server_port}'
        try:
            with sync_playwright() as p:
                navegador = _lancar_navegador(p)
                for nome, largura, altura in VIEWPORTS:
                    for esquema in ('light', 'dark'):
                        page = navegador.new_page(
                            viewport={'width': largura, 'height': altura}, color_scheme=esquema
                        )
                        page.set_default_timeout(10000)
                        erros: list[str] = []
                        page.on('pageerror', lambda e, erros=erros: erros.append(str(e)))
                        validar_essenciais(page, url, f'{nome} {esquema}')
                        assert not erros, f'{nome} {esquema}: {erros}'
                        page.close()
                    print(f'ok {nome}: essenciais e situação')
                navegador.close()
        finally:
            servidor.shutdown()


if __name__ == '__main__':
    executar()
