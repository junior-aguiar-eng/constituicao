"""Julgados históricos em navegador real (3 telas): salas, visitas, busca, endereço direto, mesa."""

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


def _assentar(page):
    """Espera as animações com relógio; as ligadas à rolagem só terminam rolando."""
    page.evaluate(
        """() => Promise.all(document.getAnimations()
          .filter((a) => a.timeline === document.timeline).map((a) => a.finished))"""
    )


def validar_historicos(page, url, nome, capturas):
    def foto(etapa):
        if capturas:
            page.screenshot(path=capturas / f'{nome.replace(" ", "-")}-{etapa}.png')

    def conferir(etapa):
        _assentar(page)
        _checar_sem_overflow(page, f'{nome}: {etapa}')
        _checar_contraste(page, f'{nome}: {etapa}')
        foto(etapa)

    pagina = f'{url}/julgados-historicos'
    page.goto(pagina, wait_until='networkidle')
    tela, quadro = page.locator('#mu-tela'), page.locator('#mu-quadro')
    conta = page.locator('#mu-conta')
    expect(page.locator('.mu-caso:visible')).to_have_count(66)
    conferir('abertura')
    for n in range(1, 7):
        page.locator(f'#sala-{n} .mu-porta').scroll_into_view_if_needed()
        page.locator(f'#sala-{n} .mu-placa').scroll_into_view_if_needed()
        desenho = page.locator(f'#sala-{n} .mu-peca img')
        expect(desenho).to_have_js_property('complete', True)
        assert desenho.evaluate('e => e.naturalWidth') > 0, f'{nome}: sala {n} sem ilustração'
        foto(f'sala-{n}')
        page.locator(f'#sala-{n} .mu-caso').first.scroll_into_view_if_needed()
        foto(f'sala-{n}-eixo')
    expect(page.locator('#mu-onde')).to_have_text('Sala 6, 2024 a 2025')

    # Visita guiada só com teclado, endereço compartilhável e volta do navegador
    visita = page.locator('.mu-visitas a[data-fio="indigenas"]')
    visita.focus()
    page.keyboard.press('Enter')
    expect(tela).to_be_visible()
    expect(conta).to_have_text('1 de 5')
    expect(page.locator('#mu-visita')).to_have_text('Visita guiada: Povos indígenas')
    expect(quadro).to_contain_text('Por que é histórico')
    expect(page.locator('#mu-volta')).to_be_disabled()
    conferir('visita')
    for _ in range(6):
        page.keyboard.press('ArrowRight')
    expect(conta).to_have_text('5 de 5')
    expect(page.locator('#mu-vai')).to_be_disabled()
    assert '?fio=indigenas#' in page.url, page.url
    page.go_back()
    expect(tela).to_be_hidden()
    page.go_forward()
    expect(conta).to_have_text('5 de 5')
    page.keyboard.press('Escape')
    expect(tela).to_be_hidden()
    page.wait_for_url(pagina)

    # Todas as cores de sala na apresentação; ao fechar, o foco volta ao caso visto
    for caso in ('ms-22164', 'adi-3510', 'adc-19', 'adpf-378-mc', 'adpf-347', 're-1017365'):
        page.goto(f'{pagina}#{caso}', wait_until='networkidle')
        expect(tela).to_be_visible()
        conferir(f'caso-{caso}')
    page.locator('#mu-vai').click()
    seguinte = page.url.split('#')[1]
    page.locator('#mu-fechar').click()
    expect(page.locator(f'#{seguinte} h4 a')).to_be_focused()
    expect(page.locator(f'#{seguinte}')).to_be_in_viewport()

    # Tela cheia
    page.evaluate('() => window.scrollTo({ top: 0, behavior: "instant" })')
    page.locator('#mu-apresentar').click()
    expect(conta).to_have_text('1 de 66')
    page.locator('#mu-vai').click()
    expect(conta).to_have_text('2 de 66')
    page.locator('#mu-fechar').click()

    # Busca sem acento, sem ponto e sem resultado
    page.locator('#mu-abrir-busca').click()
    campo = page.locator('#mu-busca').get_by_label('Buscar por processo, tema ou relatoria')
    contador = page.locator('#mu-contador')
    expect(campo).to_be_focused()
    expect(contador).to_have_text('66 julgados')
    campo.fill('legitima defesa')
    expect(contador).to_have_text('1 julgado')
    conferir('busca')
    campo.fill('zzz')
    expect(contador).to_contain_text('Nenhum julgado encontrado')
    campo.fill('adi 4277')
    page.locator('#mu-resultados a').click()
    expect(quadro.locator('h2')).to_have_text('União homoafetiva')
    page.goto(f'{pagina}?materia=ambiente', wait_until='networkidle')
    expect(page.locator('#mu-busca')).to_be_visible()

    # O endereço com o caso abre a apresentação nele; dela se vai à mesa e se volta
    page.goto(f'{pagina}#adpf-779', wait_until='networkidle')
    expect(tela).to_be_visible()
    caso = quadro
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
    expect(page.locator('#mu-visita')).to_have_text('Visita guiada: Proteção da mulher')
    expect(quadro.locator('.mu-processo')).to_contain_text('ADC 19')


def validar_sem_javascript(navegador, url):
    contexto = navegador.new_context(java_script_enabled=False)
    page = contexto.new_page()
    page.goto(f'{url}/julgados-historicos?fio=indigenas')
    expect(page.locator('.mu-caso:visible')).to_have_count(5)
    ficha = page.locator('.mu-caso:visible .mu-ficha').first
    ficha.locator('summary').click()
    expect(ficha).to_contain_text('Por que é histórico')
    page.locator('.mu-busca-simples [name="q"]').fill('homoafetiva')
    page.locator('.mu-busca-simples button').click()
    expect(page.locator('#adi-4277-e-adpf-132')).to_be_visible()
    contexto.close()
    print('ok sem JavaScript: julgados históricos')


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
                validar_sem_javascript(navegador, url)
                navegador.close()
        finally:
            servidor.shutdown()


if __name__ == '__main__':
    executar(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
