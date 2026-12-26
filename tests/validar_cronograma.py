"""Cronograma, cronômetro e painel em navegador real, em 3 telas e 2 temas (ADR-0016)."""

import logging
import re
import threading

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import TrilhaEdital, Usuario, data_hoje_iso
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.web import criar_app
from validar_mesa import _checar_contraste
from validar_navegador import (
    VIEWPORTS,
    _checar_sem_overflow,
    _garantir_banco,
    _lancar_navegador,
)


def _assunto(texto, *slugs):
    return {'texto': texto, 'dispositivos': list(slugs), 'leis': [], 'nota': ''}


def _trilha():
    itens = [
        {
            'numero': '1',
            'assuntos': [_assunto('Teoria da Constituição'), _assunto('Fundamentos', 'art-1')],
        },
        {'numero': '2', 'assuntos': [_assunto('Dignidade da pessoa humana', 'art-1-inc-iii')]},
    ]
    return TrilhaEdital(id='edital-1', titulo='ENAM de teste', itens=itens)


def validar(page, url, nome, repo):
    page.clock.install()
    page.goto(f'{url}/conta', wait_until='networkidle')
    hoje = page.locator('#plano-hoje')
    expect(hoje).to_contain_text('3 metas da trilha ENAM de teste')
    _checar_sem_overflow(page, f'{nome}: painel')
    _checar_contraste(page, f'{nome}: painel')

    # Concluir uma meta atualiza os números sem recarregar e mantém o foco.
    visto = hoje.get_by_role('button', name='Teoria da Constituição: estudado')
    visto.click()
    expect(visto).to_have_attribute('aria-pressed', 'true')
    expect(hoje).to_contain_text('2 metas da trilha')
    expect(visto).to_be_focused()
    expect(page.locator('#painel-registro')).to_contain_text('1 feitas, 2 pendentes')

    # Estudar liga o cronômetro no assunto e abre o artigo.
    hoje.get_by_role('button', name='Estudar Art. 1º com o cronômetro').click()
    page.wait_for_url('**/cf/art-1')
    botao = page.locator('#btn-cronometro-topo')
    expect(botao).to_have_class(re.compile('cronometro-rodando'))
    page.clock.fast_forward('10:00')
    botao.click()
    crono = page.locator('#popover-cronometro')
    expect(crono.get_by_label('Assunto')).to_have_value('art-1')
    _checar_sem_overflow(page, f'{nome}: cronômetro')
    _checar_contraste(page, f'{nome}: cronômetro')
    crono.get_by_role('button', name='Encerrar').click()
    expect(crono.get_by_label('Minutos estudados')).to_have_value('10')
    crono.get_by_label('Concluí Art. 1º').check()
    _checar_contraste(page, f'{nome}: encerrar')
    crono.get_by_role('button', name='Salvar tempo').click()
    expect(crono.get_by_role('status')).to_contain_text('10 min registrados e meta concluída')
    assert [e.dispositivo_slug for e in repo.listar_estudados('aluno')] == ['art-1']
    page.keyboard.press('Escape')
    expect(botao).to_be_focused()

    # Bloco de 25 min termina com a página fechada: vale a duração do bloco, uma vez só.
    page.goto(f'{url}/conta', wait_until='networkidle')
    painel = page.locator('.painel-cronometro')
    painel.get_by_role('button', name='Iniciar').click()
    page.goto('about:blank')
    page.clock.fast_forward('02:00:00')
    page.goto(f'{url}/conta', wait_until='networkidle')
    expect(painel.get_by_role('status')).to_contain_text('terminou com a página fechada')
    sessoes = repo.listar_sessoes_estudo('aluno')
    assert sorted(s.segundos // 60 for s in sessoes) == [10, 25], sessoes

    # Registro de fora e exclusão em dois toques.
    painel.get_by_text('Registrar estudo feito fora do site').click()
    painel.get_by_label('Dia').fill(data_hoje_iso())
    painel.get_by_label('Minutos', exact=True).fill('40')
    painel.get_by_role('button', name='Registrar').click()
    registros = page.locator('.registros-lista li')
    expect(registros).to_have_count(3)
    _checar_sem_overflow(page, f'{nome}: registros')
    _checar_contraste(page, f'{nome}: registros')
    excluir = registros.filter(has_text='40 min').get_by_role('button')
    excluir.click()
    excluir.click()
    expect(registros).to_have_count(2)

    # Cronograma: ajustar dias e reserva refaz a semana.
    page.goto(f'{url}/conta/trilhas', wait_until='networkidle')
    cartao = page.locator('.trilha-cartao')
    expect(cartao).to_contain_text('3 de 3 metas feitas')
    expect(cartao.locator('.crono-dias > li')).to_have_count(7)
    cartao.get_by_role('button', name='Ajustar cronograma').click()
    cartao.get_by_label('Data da prova').fill('2099-03-14')
    cartao.get_by_label('Dom').uncheck()
    cartao.get_by_label('Só revisão antes da prova').select_option('2')
    _checar_sem_overflow(page, f'{nome}: ajuste')
    _checar_contraste(page, f'{nome}: ajuste')
    cartao.get_by_role('button', name='Refazer cronograma').click()
    expect(cartao).to_contain_text('Prova em 14/03/2099')
    assert repo.obter_trilha_edital('aluno', 'edital-1').dias_semana == [0, 1, 2, 3, 4, 5]
    cartao.locator('.crono-edital > details > summary').first.click()
    _checar_sem_overflow(page, f'{nome}: edital')
    _checar_contraste(page, f'{nome}: edital')


def executar():
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    banco, tmp = _garantir_banco()
    repo = RepositorioMemoria()
    auth = ProvedorAuthMemoria()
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
                    repo.excluir_usuario_completo('aluno')
                    repo.salvar_usuario(Usuario(uid='aluno', email='aluno@teste.local'))
                    repo.salvar_trilha_edital('aluno', _trilha(), limite=1)
                    contexto = navegador.new_context(
                        viewport={'width': largura, 'height': altura}, color_scheme=esquema
                    )
                    page = contexto.new_page()
                    page.set_default_timeout(10000)
                    erros: list[str] = []
                    page.on('pageerror', lambda e, erros=erros: erros.append(str(e)))
                    page.on(
                        'console',
                        lambda m, erros=erros: (
                            erros.append(m.text) if 'Content Security Policy' in m.text else None
                        ),
                    )
                    page.request.post(
                        f'{url}/api/auth/sessao',
                        data={'idToken': 't'},
                        headers={'X-Requested-With': 'fetch'},
                    )
                    validar(page, url, f'{nome} {esquema}', repo)
                    assert not erros, f'{nome} {esquema}: {erros}'
                    contexto.close()
                print(f'ok {nome}: cronograma e cronômetro')
            navegador.close()
    finally:
        servidor.shutdown()
        if tmp:
            tmp.cleanup()


if __name__ == '__main__':
    executar()
