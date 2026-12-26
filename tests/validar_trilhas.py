"""S23 em navegador real: colar o edital, conferir só com teclado, salvar e estudar, em 3 telas."""

import logging
import threading

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import Usuario
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.web import criar_app
from validar_mesa import _checar_contraste, _tab_ate
from validar_navegador import (
    VIEWPORTS,
    _checar_sem_overflow,
    _garantir_banco,
    _lancar_navegador,
)

EDITAL = """DIREITO CONSTITUCIONAL
1. Neoconstitucionalismo. Fundamentos constitucionais. Teorias da Justiça.
2. Dignidade da pessoa humana. Lei Orgânica da Magistratura Nacional.
DIREITO CIVIL
1. Pessoas naturais."""


def validar_trilhas(page, url, nome):
    page.goto(f'{url}/conta/trilhas', wait_until='networkidle')
    _checar_sem_overflow(page, f'{nome}: colar')
    _checar_contraste(page, f'{nome}: colar')

    # Texto que não é conteúdo programático: erro no lugar, com o foco de volta no campo
    campo = page.get_by_label('Conteúdo programático')
    campo.fill('Receita de bolo de fubá.')
    page.get_by_role('button', name='Ligar aos artigos').click()
    expect(page.locator('#trilha-colar-erro')).to_contain_text('Nenhum assunto')
    expect(campo).to_be_focused()

    campo.fill(EDITAL)
    page.get_by_role('button', name='Ligar aos artigos').click()
    expect(page.get_by_role('heading', name='Confira antes de salvar')).to_be_focused()
    linhas = page.locator('#trilha-conferencia .trilha-assuntos > li')
    expect(linhas).to_have_count(5)
    expect(linhas.nth(0)).to_contain_text('Doutrina, sem artigo próprio')
    expect(linhas.nth(1).locator('.trilha-bloco')).to_contain_text('Art. 1º')
    expect(linhas.nth(2)).to_contain_text('Sem artigo reconhecido')
    expect(linhas.nth(4)).to_contain_text('não está na base')

    # Só com teclado: acrescenta um artigo ao assunto não reconhecido e corrige um engano
    linhas.nth(1).locator('.trilha-abrir').focus()
    _tab_ate(page, '.trilha-abrir')
    page.keyboard.press('Enter')
    page.keyboard.type('999')
    page.keyboard.press('Enter')
    expect(linhas.nth(2).get_by_role('alert')).to_contain_text('Não achei esse artigo')
    _checar_contraste(page, f'{nome}: erro no artigo')
    page.keyboard.press('Control+A')
    page.keyboard.type('art. 1º')
    page.keyboard.press('Enter')
    expect(linhas.nth(2)).to_contain_text('Ajustado por você')
    expect(linhas.nth(2).locator('.trilha-abrir')).to_be_focused()

    page.get_by_label('Só os que ficaram sem artigo').check()
    expect(page.locator('#trilha-conferencia .trilha-assuntos > li:visible')).to_have_count(2)
    page.get_by_label('Todos').check()
    _checar_sem_overflow(page, f'{nome}: conferir')
    _checar_contraste(page, f'{nome}: conferir')

    page.get_by_label('Nome da trilha').fill('ENAM de teste')
    page.get_by_label('Data da prova').fill('2099-03-14')
    page.get_by_role('button', name='Salvar trilha').click()
    cartao = page.locator('.trilha-cartao')
    expect(cartao).to_contain_text('Prova em 14/03/2099')
    expect(cartao).to_contain_text('0 de 2 dispositivos estudados')
    cartao.get_by_text('Conteúdo do edital').click()
    _checar_sem_overflow(page, f'{nome}: trilha salva')
    _checar_contraste(page, f'{nome}: trilha salva')

    # Revisar a trilha salva e voltar sem perder o lugar
    editar = cartao.get_by_role('button', name='Revisar associações')
    editar.click()
    expect(linhas.nth(2)).to_contain_text('Ajustado por você')
    linhas.nth(2).get_by_role('button', name='Tirar Art. 1º').click()
    page.get_by_role('button', name='Voltar sem salvar').click()
    expect(editar).to_be_focused()
    expect(cartao).to_contain_text('de 2 dispositivos')

    # Plano de hoje na conta e na capa
    page.goto(f'{url}/conta', wait_until='networkidle')
    expect(page.locator('#plano-hoje')).to_contain_text('da trilha ENAM de teste')
    _checar_sem_overflow(page, f'{nome}: plano de hoje')
    page.goto(url, wait_until='networkidle')
    expect(page.locator('[data-hoje-item="trilha"]')).to_contain_text('1 dispositivo da trilha')
    expect(page.locator('[data-hoje="comecar"]')).to_have_attribute('href', '/cf/art-1')

    # Excluir pede confirmação no próprio botão
    page.goto(f'{url}/conta/trilhas', wait_until='networkidle')
    page.get_by_role('button', name='Excluir trilha').click()
    page.get_by_role('button', name='Confirmar exclusão').click()
    expect(cartao).to_have_count(0)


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
            for nome, largura, altura in VIEWPORTS:
                for esquema in ('light', 'dark'):
                    page = navegador.new_page(
                        viewport={'width': largura, 'height': altura}, color_scheme=esquema
                    )
                    page.set_default_timeout(10000)
                    erros: list[str] = []
                    page.on('pageerror', lambda e, erros=erros: erros.append(str(e)))
                    page.request.post(
                        f'{url}/api/auth/sessao',
                        data={'idToken': 't'},
                        headers={'X-Requested-With': 'fetch'},
                    )
                    validar_trilhas(page, url, f'{nome} {esquema}')
                    assert not erros, f'{nome} {esquema}: {erros}'
                    page.close()
                print(f'ok {nome}: trilhas por edital')
            navegador.close()
    finally:
        servidor.shutdown()
        if tmp:
            tmp.cleanup()


if __name__ == '__main__':
    executar()
