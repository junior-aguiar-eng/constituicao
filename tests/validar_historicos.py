"""Julgados históricos em navegador real: fios, busca, endereço direto e mesa, em 3 telas."""

import logging
import sys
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


def validar_historicos(page, url, nome, capturas):
    def foto(etapa):
        if capturas:
            page.screenshot(path=capturas / f'{nome.replace(" ", "-")}-{etapa}.png')

    page.goto(f'{url}/julgados-historicos', wait_until='networkidle')
    cartoes = page.locator('.hist .tl-card:visible')
    contador = page.locator('#hist-contador')
    expect(cartoes).to_have_count(66)
    _checar_sem_overflow(page, f'{nome}: históricos')
    _checar_contraste(page, f'{nome}: históricos')
    foto('pagina')

    # Fio só com teclado, endereço compartilhável e volta do navegador
    chip = page.locator('.chip-filtro[data-fio="indigenas"]')
    chip.focus()
    page.keyboard.press('Enter')
    expect(chip).to_have_attribute('aria-current', 'true')
    expect(contador).to_have_text('5 julgados')
    expect(page.locator('#hist-resumo')).to_contain_text('marco temporal')
    assert page.url.endswith('/julgados-historicos?fio=indigenas'), page.url
    cartoes.last.locator('> summary').click()
    expect(cartoes.last.locator('.tl-ficha')).to_contain_text('Por que é histórico')
    # A cor dos fios muda com transição; mede só depois que ela termina.
    page.evaluate('() => Promise.all(document.getAnimations().map((a) => a.finished))')
    _checar_sem_overflow(page, f'{nome}: fio')
    _checar_contraste(page, f'{nome}: fio')
    foto('fio')
    page.go_back()
    expect(cartoes).to_have_count(66)

    # Busca sem acento e resultado vazio
    busca = page.get_by_label('Buscar por processo, tema ou relatoria')
    busca.fill('legitima defesa')
    expect(contador).to_have_text('1 julgado')
    busca.fill('zzz')
    expect(page.locator('#hist-vazio')).to_be_visible()

    # O endereço com o caso abre o cartão certo; dele se vai à mesa e se volta
    page.goto(f'{url}/julgados-historicos#adpf-779', wait_until='networkidle')
    caso = page.locator('#adpf-779')
    expect(caso).to_have_attribute('open', '')
    expect(caso).to_be_in_viewport()
    caso.get_by_role('link', name='Ler em').click()
    cartao = page.locator('.tl-card[data-julgado-id="adpf-779"]')
    expect(cartao.locator('.badge-cat.historico')).to_be_visible()
    expect(cartao.locator('.tl-historico a')).to_have_attribute(
        'href', '/julgados-historicos#adpf-779'
    )
    page.get_by_role('tab', name='Relações').click()
    fio = page.locator('.lei-cartao', has_text='Proteção da mulher')
    fio.locator('summary').click()
    expect(fio.locator('.fio-aqui')).to_have_count(1)
    _checar_sem_overflow(page, f'{nome}: relações')
    _checar_contraste(page, f'{nome}: relações')
    foto('relacoes')
    fio.get_by_role('link', name='Lei Maria da Penha', exact=True).click()
    expect(page.locator('#adc-19')).to_have_attribute('open', '')


def executar(capturas=None):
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
                        validar_historicos(page, url, f'{nome} {esquema}', capturas)
                        assert not erros, f'{nome} {esquema}: {erros}'
                        page.close()
                    print(f'ok {nome}: julgados históricos')
                navegador.close()
        finally:
            servidor.shutdown()


if __name__ == '__main__':
    executar(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
