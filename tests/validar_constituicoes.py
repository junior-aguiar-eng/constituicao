"""Constituições do Brasil em navegador real (3 telas): faixa, comparador, treino, filme e voz."""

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

# Anota quando cada gravação começa e de que ponto, sem depender de placa de som.
JS_ESCUTA = """() => {
  window.vozes = [];
  const { start } = AudioBufferSourceNode.prototype;
  AudioBufferSourceNode.prototype.start = function (quando, em) {
    window.vozes.push([Math.round(this.buffer.duration), em]);
    return start.call(this, quando, em);
  };
}"""


def validar_constituicoes(page, url, nome, capturas):
    def foto(etapa):
        if capturas:
            page.screenshot(path=capturas / f'{nome.replace(" ", "-")}-{etapa}.png')

    page.add_init_script(f'({JS_ESCUTA})()')
    pagina = f'{url}/constituicoes-do-brasil'
    page.goto(pagina, wait_until='networkidle')
    faixas = page.locator('#ct-faixa a:visible')
    expect(faixas).to_have_count(7)
    foto('abertura')
    _checar_sem_overflow(page, f'{nome}: abertura')
    _checar_contraste(page, f'{nome}: abertura')

    for ano in (1824, 1891, 1934, 1937, 1946, 1967, 1969, 1988):
        page.locator(f'#ct-barra a[href="#c{ano}"]').click()
        expect(page.locator(f'#ct-barra a[href="#c{ano}"]')).to_have_attribute(
            'aria-current', 'location'
        )
        desenho = page.locator(f'#c{ano} img')
        if ano != 1969:
            expect(desenho).to_have_js_property('complete', True)
            assert desenho.evaluate('e => e.naturalWidth') > 0, f'{nome}: {ano} sem ilustração'
        page.wait_for_timeout(700)
        foto(str(ano))

    # A leitura escolhida para 1969 muda a faixa do tempo
    page.locator('.ct-lados button[data-conta="8"]').click()
    expect(faixas).to_have_count(8)
    expect(page.locator('#ct-faixa a.c1967 span')).to_have_text('3 anos')
    expect(page.locator('[data-se-conta="8"]')).to_be_visible()

    # Comparador
    expect(page.locator('.ct-tema:visible')).to_have_count(1)
    page.get_by_role('button', name='Remédios', exact=True).click()
    painel = page.locator('.ct-tema:visible')
    expect(painel.locator('li')).to_have_count(8)
    expect(painel).to_contain_text('habeas data')
    foto('comparador')

    # Treino até o fim: a primeira resposta certa, as demais erradas
    questoes = page.locator('.ct-questao:visible')
    questoes.locator('button[value="1824"]').click()
    expect(page.locator('#ct-resultado')).to_contain_text('Certo. Art. 178')
    _checar_contraste(page, f'{nome}: treino')
    foto('treino')
    page.keyboard.press('Enter')
    for n in range(2, 8):
        certa = page.locator('.ct-questao:visible').get_attribute('data-resposta')
        questoes.locator(f'button:not([value="{certa}"])').first.click()
        expect(questoes.locator('.certa')).to_have_attribute('value', certa)
        if n < 7:
            page.locator('#ct-proximo').click()
    expect(page.locator('#ct-resultado')).to_contain_text('Resultado: 1 de 7')

    # Filme: voz com legenda, pausa que retoma do mesmo ponto e fecho com link para a leitura
    page.locator('#c1988 [data-filme]').click()
    filme, conta = page.locator('#ct-filme'), page.locator('#ct-conta')
    expect(filme).to_be_visible()
    expect(conta).to_have_text('1 de 9')
    page.wait_for_timeout(800)
    foto('filme-1')
    for _ in range(3):
        page.locator('#ct-vai').click()
    expect(page.locator('#ct-legenda')).to_contain_text('como o vigia espera a aurora')
    page.wait_for_function('() => window.vozes.length === 1')
    page.locator('#ct-pausa').click()
    expect(page.locator('#ct-pausa')).to_have_text('Continuar')
    page.locator('#ct-pausa').click()
    page.wait_for_function('() => window.vozes.length === 2')
    page.keyboard.press('ArrowRight')
    page.wait_for_function('() => window.vozes.length === 3')
    expect(page.locator('#ct-legenda')).to_contain_text('o documento da liberdade', timeout=12000)
    foto('filme-5')
    for _ in range(4):
        page.locator('#ct-vai').click()
    page.wait_for_timeout(3500)
    foto('filme-9')
    vozes = page.evaluate('() => window.vozes')
    assert vozes[0][0] == vozes[1][0] == 6 and vozes[2] == [23, 0], f'{nome}: {vozes}'
    expect(page.locator('#ct-legenda a')).to_have_attribute('href', '/titulo/preambulo')
    expect(page.locator('#ct-vai')).to_be_disabled()
    page.keyboard.press('Escape')
    if filme.is_visible():  # em tela cheia, o primeiro Esc só sai dela
        page.keyboard.press('Escape')
    expect(filme).to_be_hidden()

    # Gravação avulsa, com o controle do próprio navegador
    tempo = page.locator('audio').first.evaluate(
        """async (a) => { await a.play(); await new Promise((r) => setTimeout(r, 600));
          a.pause(); return a.currentTime; }"""
    )
    assert tempo > 0, f'{nome}: gravação não tocou'
    page.locator('#voz').scroll_into_view_if_needed()
    _checar_sem_overflow(page, f'{nome}: fim')
    _checar_contraste(page, f'{nome}: fim')
    page.locator('#voz h2').evaluate('e => e.scrollIntoView({behavior: "instant"})')
    foto('voz')


def validar_sem_javascript(navegador, url):
    contexto = navegador.new_context(java_script_enabled=False)
    page = contexto.new_page()
    page.goto(f'{url}/constituicoes-do-brasil')
    expect(page.locator('#ct-faixa a:visible')).to_have_count(7)
    expect(page.locator('.ct-tema:visible')).to_have_count(10)
    expect(page.locator('.ct-questao:visible')).to_have_count(7)
    expect(page.locator('[data-filme]:visible')).to_have_count(0)
    page.locator('.ct-questao summary').first.click()
    expect(page.locator('.ct-questao details').first).to_contain_text('1824. Art. 178')
    contexto.close()
    print('ok sem JavaScript: constituições')


def validar_movimento_reduzido(navegador, url):
    contexto = navegador.new_context(reduced_motion='reduce')
    page = contexto.new_page()
    page.goto(f'{url}/constituicoes-do-brasil')
    page.locator('#c1988 [data-filme]').click()
    expect(page.locator('#ct-pausa')).to_have_text('Continuar')
    page.locator('#ct-vai').click()
    expect(page.locator('#ct-legenda')).to_contain_text('559')
    contexto.close()
    print('ok movimento reduzido: constituições')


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
                    page = navegador.new_page(viewport={'width': largura, 'height': altura})
                    page.set_default_timeout(10000)
                    erros: list[str] = []
                    page.on('pageerror', lambda e, erros=erros: erros.append(str(e)))
                    page.on(
                        'console',
                        lambda m, erros=erros: m.type == 'error' and erros.append(m.text),
                    )
                    validar_constituicoes(page, url, nome, capturas)
                    assert not erros, f'{nome}: {erros}'
                    page.close()
                    print(f'ok {nome}: constituições')
                validar_sem_javascript(navegador, url)
                validar_movimento_reduzido(navegador, url)
                navegador.close()
        finally:
            servidor.shutdown()


if __name__ == '__main__':
    executar(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
