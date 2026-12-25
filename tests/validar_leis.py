"""S22/S24 em navegador real: leis na aba Relações, lei inteira, teclado e contraste em 3 telas."""

import logging
import threading

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from constituicao.leis import leis_do_dispositivo
from constituicao.web import criar_app
from validar_mesa import _checar_contraste, _tab_ate
from validar_navegador import (
    BANCO_LOCAL,
    VIEWPORTS,
    _checar_sem_overflow,
    _garantir_banco,
    _lancar_navegador,
)


def _abrir_relacoes(page, url, slug):
    page.goto(f'{url}/cf/{slug}', wait_until='networkidle')
    page.locator('#mesa-aba-relacoes').click()
    cartao = page.locator('.lei-cartao[data-lei="lei-12016"]')
    expect(cartao).to_be_visible()
    return cartao


def validar_leis(page, url, slug, nome):
    cartao = _abrir_relacoes(page, url, slug)

    # Só com teclado: abre a lei e, dentro dela, o primeiro artigo ligado
    page.locator('#mesa-aba-relacoes').focus()
    _tab_ate(page, '.lei-cartao[data-lei="lei-12016"] > summary')
    page.keyboard.press('Enter')
    artigos = cartao.locator('details.lei-artigo')
    ligados = len(leis_do_dispositivo('art-5-inc-lxix')[0]['artigos'])
    expect(artigos).to_have_count(ligados)
    _tab_ate(page, '.lei-artigo > summary')
    page.keyboard.press('Enter')
    expect(artigos.first).to_have_attribute('open', '')
    expect(artigos.first.locator('.lei-fonte')).to_contain_text('Texto conferido em')

    # Dispositivo inconstitucional: aviso, decisão com fonte e texto riscado
    art7 = artigos.filter(has=page.locator('summary strong', has_text='Art. 7º'))
    expect(art7.locator('summary .badge-cat')).to_have_text('Parte inconstitucional')
    art7.locator('summary').first.click()
    expect(art7.locator('.lei-nota.erro a')).to_contain_text('ADI 4.296')
    expect(art7.locator('.lei-parte s')).to_have_count(1)
    _checar_sem_overflow(page, f'{nome}: artigos ligados')
    _checar_contraste(page, f'{nome}: artigos ligados')

    # Lei inteira e volta, com o foco de novo no botão que a abre
    cartao.get_by_role('button', name='Ler a lei inteira (29 artigos)').click()
    expect(cartao.locator('section.lei-artigo')).to_have_count(29)
    cartao.locator('.lei-anterior summary').first.click()
    _checar_sem_overflow(page, f'{nome}: lei inteira')
    _checar_contraste(page, f'{nome}: lei inteira')
    cartao.get_by_role('button', name='Ver só os artigos ligados').last.click()
    expect(artigos).to_have_count(ligados)
    expect(cartao.get_by_role('button', name='Ler a lei inteira')).to_be_focused()


def executar():
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    banco, tmp = _garantir_banco()
    slug = 'art-5-inc-lxix' if banco == BANCO_LOCAL else 'art-1'
    servidor = make_server('127.0.0.1', 0, criar_app({'DB_PATH': banco}), threaded=True)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{servidor.server_port}'

    def com_leis(rota):
        """A base de teste não tem o art. 5º, LXIX: o art. 1º recebe as leis dele."""
        resposta = rota.fetch()
        dados = resposta.json()
        dados['leis'] = leis_do_dispositivo('art-5-inc-lxix')
        rota.fulfill(response=resposta, json=dados)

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
                    if slug == 'art-1':
                        page.route('**/api/dispositivos/art-1/remissoes', com_leis)
                    validar_leis(page, url, slug, f'{nome} {esquema}')
                    assert not erros, f'{nome} {esquema}: {erros}'
                    page.close()
                print(f'ok {nome}: leis na aba Relações')
            navegador.close()
    finally:
        servidor.shutdown()
        if tmp:
            tmp.cleanup()


if __name__ == '__main__':
    executar()
