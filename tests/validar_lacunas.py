"""S25 em navegador real: responder lacunas, guardar, revisar no prazo e treinar sem conta."""

import logging
import threading

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import Usuario
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.web import criar_app
from validar_mesa import _checar_contraste
from validar_navegador import (
    VIEWPORTS,
    _checar_sem_overflow,
    _garantir_banco,
    _lancar_navegador,
)


def _abrir_treino(page, url):
    page.goto(f'{url}/titulo/titulo-1?lacunas=inicio', wait_until='networkidle')
    expect(page.locator('#painel-lacuna')).to_be_visible()
    expect(page.get_by_label('Que termo completa o texto?')).to_be_focused()


def _termo_atual(page):
    return page.locator('.cf-lacuna.atual').text_content()


def validar_visitante(page, url, nome):
    _abrir_treino(page, url)
    campo = page.get_by_label('Que termo completa o texto?')
    _checar_sem_overflow(page, f'{nome}: painel')
    _checar_contraste(page, f'{nome}: painel')
    # A lacuna em foco não pode ficar atrás do painel nem do topo
    posicao = page.evaluate(
        """() => {
          const l = document.querySelector('.cf-lacuna.atual').getBoundingClientRect();
          const painel = document.getElementById('painel-lacuna').getBoundingClientRect();
          return [l.top, l.bottom, painel.top,
                  document.querySelector('.topo').getBoundingClientRect().bottom];
        }"""
    )
    assert posicao[3] <= posicao[0] and posicao[1] <= posicao[2], f'{nome}: coberta {posicao}'

    # Só teclado: maiúsculas e acentos não contam como erro
    campo.fill(_termo_atual(page).upper())
    page.keyboard.press('Enter')
    expect(page.locator('#painel-lacuna-correcao')).to_contain_text('Certo')
    expect(page.locator('#painel-lacuna-placar')).to_contain_text('Entre na sua conta')
    _checar_contraste(page, f'{nome}: acerto')
    seguinte = page.get_by_role('button', name='Próxima lacuna')
    expect(seguinte).to_be_focused()
    page.keyboard.press('Enter')
    # A base pequena do CI tem uma lacuna só: o painel avisa que acabou e oferece recomeçar
    expect(page.locator('#painel-lacuna')).to_contain_text('Não há mais lacunas')
    page.keyboard.press('Enter')
    expect(campo).to_be_focused()

    campo.fill('resposta errada')
    page.keyboard.press('Enter')
    expect(page.locator('#painel-lacuna-correcao')).to_contain_text('O texto diz')
    expect(page.get_by_role('button', name='Errei')).to_be_focused()
    _checar_sem_overflow(page, f'{nome}: erro')
    _checar_contraste(page, f'{nome}: erro')
    page.get_by_role('button', name='Disse o mesmo').click()

    page.keyboard.press('Escape')
    expect(page.locator('#painel-lacuna')).to_be_hidden()


def validar_equivalencias(page, url):
    _abrir_treino(page, url)
    for termo, resposta, certo in (
        ('30 (trinta) dias', 'trinta dias', True),
        ('vinte e cinco anos', '25 anos', True),
        ('cento e oitenta dias', '180 dias', True),
        ('três quintos', 'tres quintos', True),
        ('dois terços', 'três terços', False),
        ('maioria absoluta', 'maioria simples', False),
        ('5%', 'cinco por cento', True),
    ):
        page.evaluate("t => { document.querySelector('.cf-lacuna.atual').textContent = t; }", termo)
        page.get_by_label('Que termo completa o texto?').fill(resposta)
        page.keyboard.press('Enter')
        esperado = 'Certo' if certo else 'O texto diz'
        expect(page.locator('#painel-lacuna-resultado')).to_contain_text(esperado)
        page.reload(wait_until='networkidle')


def validar_conta(page, url, nome, repo):
    _abrir_treino(page, url)
    slug = page.locator('.cf-lacuna.atual').evaluate(
        "b => b.closest('.cf-bloco').dataset.dispositivoSlug"
    )
    page.get_by_role('button', name='Mostrar e me avaliar').click()
    page.get_by_role('button', name='Não lembrava').click()
    expect(page.locator('#painel-lacuna-placar')).to_contain_text('Guardado. Próxima revisão em')

    revisao = repo.obter_revisao_lacunas('aluno', slug)
    revisao.proxima_revisao_em = revisao.ultima_revisao_em = '2026-01-01'
    repo.salvar_revisao_lacunas('aluno', revisao)

    page.goto(f'{url}/conta', wait_until='networkidle')
    expect(page.locator('#plano-hoje')).to_contain_text('com lacunas para rever')
    _checar_sem_overflow(page, f'{nome}: plano de hoje')
    page.goto(url, wait_until='networkidle')
    expect(page.locator('[data-hoje-item="lacunas"]')).to_be_visible()

    page.goto(f'{url}/conta/lacunas', wait_until='networkidle')
    _checar_sem_overflow(page, f'{nome}: lista')
    _checar_contraste(page, f'{nome}: lista')
    page.get_by_role('link', name='Revisar 1 agora').click()
    page.get_by_label('Que termo completa o texto?').fill(_termo_atual(page))
    page.keyboard.press('Enter')
    fim = page.get_by_role('link', name='Revisão de hoje concluída')
    expect(fim).to_be_focused()
    fim.click()
    page.get_by_role('button', name='da revisão').click()
    expect(page.locator('#lacunas')).to_contain_text('Você ainda não respondeu lacunas')
    _checar_contraste(page, f'{nome}: lista vazia')


def executar():
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    banco, tmp = _garantir_banco()
    repo = RepositorioMemoria()
    auth = ProvedorAuthMemoria()
    repo.salvar_usuario(Usuario(uid='aluno', email='aluno@teste.local'))
    auth.registrar_token('t', IdentidadeFirebase(uid='aluno', email='aluno@teste.local'))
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
            for i, (nome, largura, altura) in enumerate(VIEWPORTS):
                for esquema in ('light', 'dark'):
                    page = navegador.new_page(
                        viewport={'width': largura, 'height': altura}, color_scheme=esquema
                    )
                    page.set_default_timeout(10000)
                    erros: list[str] = []
                    page.on('pageerror', lambda e, erros=erros: erros.append(str(e)))
                    rotulo = f'{nome} {esquema}'
                    validar_visitante(page, url, rotulo)
                    if i == 0 and esquema == 'light':
                        validar_equivalencias(page, url)
                    page.request.post(
                        f'{url}/api/auth/sessao',
                        data={'idToken': 't'},
                        headers={'X-Requested-With': 'fetch'},
                    )
                    validar_conta(page, url, rotulo, repo)
                    assert not erros, f'{rotulo}: {erros}'
                    page.close()
                print(f'ok {nome}: lacunas com revisão')
            navegador.close()
    finally:
        servidor.shutdown()
        if tmp:
            tmp.cleanup()


if __name__ == '__main__':
    executar()
