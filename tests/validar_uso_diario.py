"""S20 em navegador real: link direto, Modo Lacunas, menu e conta em 1440, 768 e 360 px."""

import logging
import threading

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import Usuario
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.web import criar_app
from validar_navegador import (
    BANCO_LOCAL,
    VIEWPORTS,
    _checar_sem_overflow,
    _garantir_banco,
    _lancar_navegador,
)

LACUNAS = {
    'idade mínima de vinte e um anos para Deputado': ['vinte e um anos'],
    'trinta e cinco anos para Presidente': ['trinta e cinco anos'],
    'mais de 65 anos de idade': ['65 anos de idade'],
    'no prazo de 10 (dez) anos': ['10 (dez) anos'],
    'prazo de cento e oitenta dias': ['cento e oitenta dias'],
    'nunca menos de vinte e cinco por cento': ['vinte e cinco por cento'],
    'dois inteiros e cinco décimos por cento': ['dois inteiros e cinco décimos por cento'],
    'um quarenta e cinco avos por mês': ['um quarenta e cinco avos'],
    'a cada cinco anos, por três quintos': ['cinco anos', 'três quintos'],
    'em algum dia de cada ano': [],
}

# Posição do alvo em relação ao cabeçalho fixo e à altura da tela.
JS_POSICAO = """(seletor) => {
  const alvo = document.querySelector(seletor).getBoundingClientRect();
  const topo = document.querySelector('.topo').getBoundingClientRect();
  return { distancia: alvo.top - topo.bottom, tela: innerHeight };
}"""

# Empurra o conteúdo como uma fonte que chega tarde. Sem overflow-anchor, reproduz o
# Safari, que não compensa a rolagem sozinho.
JS_EMPURRAR = """(altura) => {
  document.documentElement.style.overflowAnchor = 'none';
  const faixa = document.createElement('div');
  faixa.style.height = altura + 'px';
  document.getElementById('leitor-cf').prepend(faixa);
}"""


def _assert_no_alvo(page, seletor, contexto):
    pos = page.evaluate(JS_POSICAO, seletor)
    assert -1 <= pos['distancia'] <= pos['tela'] * 0.5, (contexto, pos)


def validar_link_direto(page, url, slug, nome):
    seletor = f'[data-dispositivo-slug="{slug}"]'
    page.goto(f'{url}/cf/{slug}', wait_until='load')
    page.wait_for_timeout(150)
    _assert_no_alvo(page, seletor, f'{nome}: ao carregar')
    page.evaluate(JS_EMPURRAR, 900)
    page.wait_for_timeout(150)
    _assert_no_alvo(page, seletor, f'{nome}: depois de mudar a altura da página')

    # O primeiro gesto da pessoa encerra a correção.
    page.mouse.move(page.viewport_size['width'] / 2, 400)
    page.mouse.wheel(0, 300)
    page.wait_for_timeout(200)
    antes = page.evaluate('scrollY')
    page.evaluate(JS_EMPURRAR, 500)
    page.wait_for_timeout(150)
    assert abs(page.evaluate('scrollY') - antes) < 2, f'{nome}: rolagem tomada da pessoa'


def validar_lacunas(page, url, nome):
    page.goto(f'{url}/titulo/titulo-1', wait_until='networkidle')
    page.evaluate(
        """(frases) => {
          const arvore = document.getElementById('cf-arvore');
          arvore.replaceChildren(...frases.map((frase) => {
            const p = document.createElement('p');
            p.className = 'cf-texto';
            p.textContent = frase;
            return p;
          }));
        }""",
        list(LACUNAS),
    )
    page.locator('#btn-modo-lacunas').click()
    obtidas = page.evaluate(
        """() => [...document.querySelectorAll('#cf-arvore p')].map((p) =>
          [...p.querySelectorAll('.cf-lacuna')].map((b) => b.textContent))"""
    )
    assert dict(zip(LACUNAS, obtidas, strict=True)) == LACUNAS, (nome, obtidas)

    lacuna = page.locator('#cf-arvore .cf-lacuna').first
    expect(lacuna).to_have_accessible_name('Lacuna 1: revelar termo')
    lacuna.click()
    expect(lacuna).to_have_accessible_name('vinte e um anos')
    anuncio = page.locator('#lacunas-anuncio')
    expect(anuncio).to_have_role('status')
    expect(anuncio).to_have_text('Termo revelado: vinte e um anos')


def validar_menu(page, url, nome):
    for rota in (
        '/',
        '/titulo/titulo-1',
        '/julgados-historicos',
        '/sumulas-vinculantes',
        '/planos',
        '/sobre',
        '/conta',
    ):
        page.goto(url + rota, wait_until='networkidle')
        contexto = f'{nome}{rota}'
        link = page.locator('.nav-lista a', has_text='Julgados históricos')
        botao = page.locator('.btn-menu')
        if nome == 'desktop':
            expect(botao).to_be_hidden()
            expect(link).to_be_visible()
        else:
            expect(link).to_be_hidden()
            expect(botao).to_be_visible()
            caixa_botao = botao.bounding_box()
            assert caixa_botao['height'] >= 24, (contexto, caixa_botao)
            botao.click()
            expect(link).to_be_visible()
            expect(page.locator('.nav-conta-item a')).to_have_text('Minha conta')
            caixa = page.locator('.nav-lista').bounding_box()
            assert caixa['y'] >= caixa_botao['y'] + caixa_botao['height'] - 1, (contexto, caixa)
            assert caixa['x'] + caixa['width'] <= page.viewport_size['width'], (contexto, caixa)
            page.keyboard.press('Escape')
            expect(link).to_be_hidden()
            expect(botao).to_be_focused()
        _checar_sem_overflow(page, contexto)


def validar_conta(page, url, nome):
    page.goto(url + '/conta', wait_until='networkidle')
    secoes = page.locator('#secoes-conta')
    botao = page.locator('#btn-secoes-conta')
    if nome != 'mobile':
        expect(botao).to_be_hidden()
        expect(secoes).to_be_visible()
        return
    expect(secoes).to_be_hidden()
    expect(botao).to_contain_text('Visão geral')
    plano = page.locator('#plano-hoje').bounding_box()
    altura = page.viewport_size['height']
    assert plano['y'] < altura * 0.5, f'{nome}: plano de hoje começa em {plano["y"]} px'
    botao.click()
    expect(botao).to_have_attribute('aria-expanded', 'true')
    page.locator('#secoes-conta a', has_text='Grifos').click()
    expect(page.locator('#btn-secoes-conta')).to_contain_text('Grifos')


def executar():
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    banco, tmp = _garantir_banco()
    slug = 'art-102-par-2' if banco == BANCO_LOCAL else 'art-1-inc-iii'
    repo = RepositorioMemoria()
    auth = ProvedorAuthMemoria()
    auth.registrar_token(
        'estudante', IdentidadeFirebase(uid='aluno', email='aluno@teste.local', nome='Teste')
    )
    repo.salvar_usuario(Usuario(uid='aluno', email='aluno@teste.local'))
    app = criar_app(
        {
            'DB_PATH': banco,
            'AUTH_FIREBASE_PROVEDOR': auth,
            'CONTAS_REPO': repo,
            'SECRET_KEY': 'teste-local',
        }
    )
    servidor = make_server('127.0.0.1', 0, app, threaded=True)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    url = f'http://127.0.0.1:{servidor.server_port}'
    try:
        with sync_playwright() as pw:
            browser = _lancar_navegador(pw)
            for nome, w, h in VIEWPORTS:
                context = browser.new_context(viewport={'width': w, 'height': h})
                page = context.new_page()
                page.set_default_timeout(5000)
                erros = []
                page.on('pageerror', lambda erro, erros=erros: erros.append(str(erro)))
                validar_link_direto(page, url, slug, nome)
                validar_lacunas(page, url, nome)
                resp = page.request.post(
                    url + '/api/auth/sessao',
                    data={'idToken': 'estudante'},
                    headers={'X-Requested-With': 'fetch'},
                )
                assert resp.ok
                validar_menu(page, url, nome)
                validar_conta(page, url, nome)
                assert not erros, erros
                print('OK', nome)
                context.close()
            browser.close()
    finally:
        servidor.shutdown()
        servidor.server_close()
        if tmp:
            tmp.cleanup()


if __name__ == '__main__':
    executar()
