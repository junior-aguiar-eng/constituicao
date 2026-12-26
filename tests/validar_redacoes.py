"""S25 em navegador real: redação anterior e atual na aba Relações, com teclado, em 3 telas."""

import logging
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_consultas import _payload_denso
from test_redacoes_s25 import REDACOES_DE_TESTE
from validar_mesa import _checar_contraste, _tab_ate
from validar_navegador import VIEWPORTS, _checar_sem_overflow, _lancar_navegador


def validar_redacoes(page, url, nome):
    page.goto(f'{url}/cf/art-1', wait_until='networkidle')
    page.locator('#mesa-aba-relacoes').click()
    cartoes = page.locator('.redacao-cartao')
    expect(cartoes).to_have_count(2)

    # A mudança mais recente abre pronta, com o que saiu e o que entrou
    recente, antiga = cartoes.first, cartoes.last
    expect(recente).to_have_attribute('open', '')
    expect(recente.locator('summary')).to_contain_text('Mudou a redação da EC 1/1992')
    expect(recente.locator('.redacao-titulo').last).to_contain_text('Hoje')
    expect(recente.locator('ins').first).to_be_visible()
    expect(recente.locator('.redacao-lado').first.locator('ins')).to_have_count(0)

    # Só com teclado: abre a mudança antiga, que trocou o texto inteiro
    page.locator('#mesa-aba-relacoes').focus()
    _tab_ate(page, '.redacao-cartao:not([open]) > summary')
    page.keyboard.press('Enter')
    expect(antiga).to_have_attribute('open', '')
    expect(antiga).to_contain_text('A emenda trocou o texto inteiro')
    expect(antiga.locator('del, ins')).to_have_count(0)
    _checar_sem_overflow(page, f'{nome}: redações')
    _checar_contraste(page, f'{nome}: redações')


def executar():
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch('constituicao.editorial.redacoes.carregar_redacoes', lambda: REDACOES_DE_TESTE),
    ):
        banco = Path(tmp) / 'cf-stf-e2e.sqlite3'
        ingerir_dados(_payload_denso(18), banco, ano_maximo=2026)
        servidor = make_server('127.0.0.1', 0, criar_app({'DB_PATH': banco}), threaded=True)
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
                        validar_redacoes(page, url, f'{nome} {esquema}')
                        assert not erros, f'{nome} {esquema}: {erros}'
                        page.close()
                    print(f'ok {nome}: redação anterior e atual')
                navegador.close()
        finally:
            servidor.shutdown()


if __name__ == '__main__':
    executar()
