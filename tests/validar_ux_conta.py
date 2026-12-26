"""Validação E2E em navegador real da reorganização de UX: Trilha visível, Conta e Flashcards."""

from __future__ import annotations

import logging
import threading

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import FlashcardEstudo, Usuario
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.web import criar_app
from validar_mesa import _checar_contraste
from validar_navegador import (
    VIEWPORTS,
    _checar_sem_overflow,
    _garantir_banco,
    _lancar_navegador,
)


def validar_fluxo(page, url: str, nome: str) -> None:
    # 1. Capa pública: Trilha visível nas ações e no Plano de hoje (quando sem trilha)
    page.goto(url, wait_until='networkidle')
    expect(page.locator('#link-montar-trilha')).to_be_visible()
    expect(page.locator('[data-hoje-item="trilha"]')).to_be_visible()
    expect(page.locator('[data-hoje-item="trilha"]')).to_contain_text('Montar trilha')
    _checar_sem_overflow(page, f'{nome}: capa')
    _checar_contraste(page, f'{nome}: capa')

    # 2. Conta: 4 grupos editoriais e convite de trilha no Plano de hoje
    page.goto(f'{url}/conta', wait_until='networkidle')
    expect(page.locator('#plano-hoje')).to_contain_text('Montar trilha do seu edital')
    if page.viewport_size['width'] > 680:
        for grupo in ('Hoje', 'Prática e revisão', 'Meu acervo na CF', 'Conta'):
            expect(page.locator('#secoes-conta .conta-abas-rotulo', has_text=grupo)).to_be_visible()
    else:
        page.locator('#btn-secoes-conta').click()
        expect(page.locator('#secoes-conta')).to_be_visible()
    _checar_sem_overflow(page, f'{nome}: conta')
    _checar_contraste(page, f'{nome}: conta')

    # 3. Flashcards: sessão focada 1-a-1, lacuna mascarada, teclado e acervo filtrável
    page.goto(f'{url}/conta/revisao-flashcards', wait_until='networkidle')
    expect(page.locator('#fc-sessao')).to_be_visible()
    expect(page.locator('#fc-acervo')).to_be_hidden()
    expect(page.locator('[data-fc-sessao-card]:not([hidden])')).to_have_count(1)
    expect(page.locator('.fc-frente-texto').first).not_to_contain_text('{{c1::')
    expect(page.locator('.fc-cloze-lacuna').first).to_be_visible()
    _checar_sem_overflow(page, f'{nome}: flashcards frente')
    _checar_contraste(page, f'{nome}: flashcards frente')

    # Revela resposta e avalia sem reload, avançando para o 2º cartão
    page.locator('[data-mostrar-verso="fc-ux-1"]').click()
    expect(page.locator('[data-fc-verso="fc-ux-1"]')).to_be_visible()
    expect(page.locator('.fc-cloze-revelado').first).to_contain_text('justificativa por escrito')
    _checar_contraste(page, f'{nome}: flashcards verso')

    with page.expect_response('**/api/conta/flashcards/fc-ux-1/revisar') as r1:
        page.locator('[data-revisar-fc="fc-ux-1"][data-qualidade="bom"]').click()
    assert r1.value.ok
    expect(page.locator('#fc-status')).to_contain_text('Revisão salva')
    expect(page.locator('[data-fc-sessao-card="fc-ux-2"]')).to_be_visible()

    # Atalhos de teclado: Espaço revela e 3 (Bom) conclui a fila
    page.keyboard.press('Space')
    expect(page.locator('[data-fc-verso="fc-ux-2"]')).to_be_visible()
    with page.expect_response('**/api/conta/flashcards/fc-ux-2/revisar') as r2:
        page.keyboard.press('3')
    assert r2.value.ok
    expect(page.locator('#fc-sessao-concluida')).to_be_visible()
    _checar_contraste(page, f'{nome}: flashcards concluida')

    # Alterna para Todos os cartões e filtra
    page.locator('#fc-btn-modo-acervo').click()
    expect(page.locator('#fc-acervo')).to_be_visible()
    page.locator('#fc-busca').fill('algemas')
    expect(page.locator('#lista-flashcards .conta-fc-card:not([hidden])')).to_have_count(1)
    page.locator('#fc-busca').fill('')
    expect(page.locator('#lista-flashcards .conta-fc-card:not([hidden])')).to_have_count(3)
    _checar_sem_overflow(page, f'{nome}: flashcards acervo')
    _checar_contraste(page, f'{nome}: flashcards acervo')


def executar() -> None:
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    banco, tmp = _garantir_banco()
    repo = RepositorioMemoria()
    auth = ProvedorAuthMemoria()
    auth.registrar_token('t', IdentidadeFirebase(uid='aluno', email='aluno@teste.local', nome='UX'))
    app = criar_app(
        {
            'DB_PATH': banco,
            'CONTAS_REPO': repo,
            'AUTH_FIREBASE_PROVEDOR': auth,
            'SECRET_KEY': 'segredo-ux',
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
                    repo.salvar_usuario(
                        Usuario(
                            uid='aluno',
                            email='aluno@teste.local',
                            nome='UX',
                            plano='pro_mensal',
                            status_assinatura='ativo',
                            pro_ate='2099-01-01T00:00:00Z',
                        )
                    )
                    for c in list(repo.listar_flashcards('aluno')):
                        repo.remover_flashcard('aluno', c.id)
                    repo.salvar_flashcards(
                        'aluno',
                        [
                            FlashcardEstudo(
                                id='fc-ux-1',
                                frente=(
                                    'Segundo a SV 11, o uso de algemas exige '
                                    '{{c1::justificativa por escrito}}.'
                                ),
                                verso=(
                                    'A excepcionalidade deve constar por escrito '
                                    'sob pena de nulidade.'
                                ),
                                tipo='omissao_cloze',
                                dispositivo_slug='art-1-inc-iii',
                                dispositivo_rotulo='Art. 1º · Inciso III',
                                proxima_revisao_em='2020-01-01',
                            ),
                            FlashcardEstudo(
                                id='fc-ux-2',
                                frente='Qual o fundamento constitucional do Art. 1º, III?',
                                verso='A dignidade da pessoa humana.',
                                tipo='pergunta_resposta',
                                dispositivo_slug='art-1-inc-iii',
                                dispositivo_rotulo='Art. 1º · Inciso III',
                                proxima_revisao_em='2020-01-02',
                            ),
                            FlashcardEstudo(
                                id='fc-ux-3',
                                frente='Cartão futuro agendado para revisão posterior.',
                                verso='Conteúdo agendado para data futura.',
                                tipo='pergunta_resposta',
                                dispositivo_slug='art-1',
                                dispositivo_rotulo='Art. 1º',
                                proxima_revisao_em='2099-12-31',
                            ),
                        ],
                        limite_ativos=None,
                    )
                    page = navegador.new_page(
                        viewport={'width': largura, 'height': altura}, color_scheme=esquema
                    )
                    page.set_default_timeout(10000)
                    erros: list[str] = []
                    page.on('pageerror', lambda e, erros=erros: erros.append(str(e)))
                    resp = page.request.post(
                        f'{url}/api/auth/sessao',
                        data={'idToken': 't'},
                        headers={'X-Requested-With': 'fetch'},
                    )
                    assert resp.ok
                    validar_fluxo(page, url, f'{nome} {esquema}')
                    assert not erros, f'{nome} {esquema}: {erros}'
                    page.close()
                print(f'ok {nome}: ux conta, trilha e flashcards')
            navegador.close()
    finally:
        servidor.shutdown()
        if tmp:
            tmp.cleanup()


if __name__ == '__main__':
    executar()
