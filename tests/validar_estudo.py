"""Fluxos do estudante com provedores em memória e banco local ou descartável."""

import logging
import threading

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import Usuario
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.ia.cliente_gemini import ClienteGeminiMemoria
from constituicao.web import criar_app
from validar_navegador import BANCO_LOCAL, VIEWPORTS, _garantir_banco, _lancar_navegador


def validar(page, url, alvo, repo):
    page.set_default_timeout(5000)
    resp = page.request.post(
        url + '/api/auth/sessao',
        data={'idToken': 'estudante'},
        headers={'X-Requested-With': 'fetch'},
    )
    assert resp.ok
    page.goto(url + '/cf/' + alvo, wait_until='networkidle')
    loc = page.locator
    bloco = loc('.cf-bloco.aberto')

    def aba(nome):
        bloco.get_by_role('tab', name=nome).click()

    # A nota salva sozinha e continua lá depois de recarregar.
    texto = f'Anotação em {page.viewport_size["width"]} px'
    aba('Notas')
    with page.expect_response('**/api/conta/notas/*') as nota:
        loc('#mesa-nota').fill(texto)
    assert nota.value.ok
    expect(loc('.nota-estado')).to_have_text('Nota salva.')
    salvar = bloco.locator('[data-mesa-acao="salvar"]')
    salvar.click()
    expect(salvar).to_have_attribute('aria-pressed', 'true')
    assert [f.dispositivo_slug for f in repo.listar_favoritos('aluno')] == [alvo]
    page.reload(wait_until='networkidle')
    expect(salvar).to_have_attribute('aria-pressed', 'true')
    aba('Notas')
    expect(loc('#mesa-nota')).to_have_value(texto)
    aba('Julgados')
    loc('.cf-bloco.aberto .tl-card summary').first.click()
    loc('.btn-treinar-julgado').first.click()
    expect(bloco.get_by_role('tab', name='Treinar')).to_have_attribute('aria-selected', 'true')
    loc('.treino-seletor-banca button').first.click()
    loc('.btn-treino-opcao').nth(1).click()
    antes = len(repo.listar_erros_treino('aluno'))
    page.route(
        '**/api/conta/treino/responder',
        lambda route: route.fulfill(status=503, json={'erro': 'indisponível'}),
        times=1,
    )
    loc('.btn-treino-confirmar').first.click()
    status = loc('.treino-fb-status').first
    expect(status).not_to_contain_text('Salva no Caderno')
    loc('.treino-feedback button', has_text='Tentar novamente').click()
    expect(status).to_contain_text('Salva no Caderno')
    assert len(repo.listar_erros_treino('aluno')) == antes + 1
    questao = loc('.treino-questao-item').first
    expect(questao.locator('.btn-treino-opcao.correta')).to_have_count(1)
    expect(questao.locator('.btn-treino-opcao.incorreta')).to_have_count(1)
    expect(loc('.treino-placar')).to_contain_text('Saldo líquido (Cebraspe): -1')
    loc('.treino-questao-item').nth(1).locator('.btn-treino-branco').click()
    loc('.btn-treino-confirmar').nth(1).click()
    expect(loc('.treino-fb-status').nth(1)).to_contain_text('Em branco')
    expect(loc('.treino-placar')).to_contain_text('1 em branco')
    aba('Julgados')
    loc('.tl-card .acoes-mais-botao').first.click()
    loc('.btn-gerar-flashcards').first.click()
    area_flashcards = loc('.tl-card .treino-area-inline').first
    expect(area_flashcards).to_contain_text('3 flashcards')

    assert loc('.btn-abrir-tutor').count() == 6, 'Tutor ausente nas fichas'
    area_flashcards.evaluate("el => el.scrollIntoView({block:'center',behavior:'instant'})")
    topo = loc('.topo').bounding_box()
    abas = loc('.mesa-abas').bounding_box()
    assert abas['y'] + 1 >= topo['height'], (topo, abas)
    if page.viewport_size['width'] == 360:
        assert topo['height'] < 64, topo
        loc('#btn-busca-mobile').click()
    loc('#busca-global').fill('dignidade da pessoa humana')
    painel = loc('#busca-painel')
    expect(painel).to_be_visible()
    caixa = painel.bounding_box()
    assert caixa['x'] >= 0 and caixa['x'] + caixa['width'] <= page.viewport_size['width'] + 1
    if page.viewport_size['width'] == 1440:
        assert caixa['width'] >= 360, caixa
    painel.get_by_role('button', name='Busca semântica', exact=False).click()
    expect(painel).to_contain_text('sem desconto')
    # Simula o formato do índice existente sem metadados adicionais da FTS.
    page.route(
        '**/api/busca?*modo=hibrido',
        lambda route: route.fulfill(
            json={
                'modo_efetivo': 'hibrido',
                'uso_busca_semantica': {'restantes': 2},
                'dispositivos': [
                    {
                        'slug': 'art-1',
                        'secao_id': 'titulo-1',
                        'rotulo_completo': 'Art. 1º',
                        'id': 'item-4',
                        'texto': 'Resultado exclusivamente vetorial',
                    }
                ],
            }
        ),
        times=1,
    )
    loc('#busca-global').fill('outra consulta constitucional')
    painel.get_by_role('button', name='Busca semântica', exact=False).click()
    expect(painel).to_contain_text('Resultado exclusivamente vetorial')
    expect(painel).not_to_contain_text('undefined')
    page.keyboard.press('Escape')
    menu_mais = loc('.tl-card[open] .acoes-mais-botao').first
    if not loc('.btn-abrir-tutor').first.is_visible():
        menu_mais.click()
    loc('.btn-abrir-tutor').first.click()
    for turno in range(1, 3):
        loc('#tutor-input').fill('Qual o alcance deste dispositivo?')
        loc('#tutor-form button[type="submit"]').click()
        expect(loc('#tutor-turnos')).to_have_text(f'Turno {turno} de 8')
    loc('#tutor-drawer').get_by_text('Nova sessão').click()
    expect(loc('.tutor-msg')).to_have_count(0)
    loc('#tutor-drawer').get_by_text('Fechar').click()
    expect(menu_mais).to_be_focused()
    loc('.btn-ver-mais').first.click()
    expect(loc('.tl-card')).to_have_count(16)
    expect(loc('.mesa-recolher')).to_be_visible()
    loc('.btn-panorama-stf').click()
    expect(loc('.panorama-bloco-ia')).to_be_visible()
    page.goto(url + '/conta/discursivas', wait_until='networkidle')
    loc('#form-gerar-discursiva [name=dispositivo_id]').fill('art-1')
    loc('#form-gerar-discursiva button[type=submit]').click()
    form = loc('.form-corrigir-discursiva').first
    form.locator('textarea').fill('Resposta com fundamentação constitucional para correção.')
    with page.expect_response('**/api/ia/discursiva/corrigir') as info:
        form.locator('button').click()
    assert info.value.status == 200
    expect(loc('.conta-disc-correcao').first).to_be_visible()
    expect(loc('.conta-disc-resposta-texto').first).to_contain_text('Resposta com fundamentação')
    expect(loc('.form-corrigir-discursiva')).to_have_count(0)
    page.goto(url + '/conta', wait_until='networkidle')
    expect(loc('#plano-hoje')).to_contain_text('questões erradas para refazer')
    loc('.conta-hoje-comecar').click()
    page.wait_for_url('**/conta/erros?fila=hoje')
    card = loc('.conta-erro-card:not([hidden])').first
    expect(card.locator('.conta-erro-solucao')).to_be_hidden()
    card.locator('[data-refazer]').first.click()
    expect(card.locator('.conta-erro-solucao')).to_be_visible()
    expect(card.locator('[data-refazer].correta')).to_have_count(1)
    with page.expect_response('**/api/conta/erros/*') as causa:
        card.locator('[data-causa-erro]').select_option('leitura_comando')
    assert causa.value.ok
    expect(card.locator('[data-rotulo-causa]')).to_have_text('Li mal o comando da questão')
    with page.expect_response('**/api/conta/erros/*') as adiar:
        card.locator('[data-adiar-erro][data-dias="3"]').click()
    assert adiar.value.ok
    with page.expect_response('**/api/conta/erros/*/flashcard') as fc:
        card.locator('[data-erro-flashcard]').click()
    assert fc.value.status in (200, 201)
    expect(card.locator('[data-erro-flashcard]')).to_contain_text('✓')
    for rota in ('/conta/revisao-flashcards', '/conta/erros', '/planos'):
        page.goto(url + rota, wait_until='networkidle')
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1'), rota
    page.goto(url + '/conta/revisao-flashcards', wait_until='networkidle')
    loc('[data-mostrar-verso]').first.click()
    with page.expect_response('**/api/conta/flashcards/*/revisar') as revisao:
        loc('[data-qualidade=bom]').first.click()
    assert revisao.value.ok


def executar():
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    banco, tmp = _garantir_banco()
    alvo = 'art-5-inc-lv' if banco == BANCO_LOCAL else 'art-1'
    repo = RepositorioMemoria()
    auth = ProvedorAuthMemoria()
    auth.registrar_token(
        'estudante', IdentidadeFirebase(uid='aluno', email='aluno@teste.local', nome='Teste')
    )
    repo.salvar_usuario(
        Usuario(
            uid='aluno',
            email='aluno@teste.local',
            plano='pro_plus_mensal',
            status_assinatura='ativo',
        )
    )
    app = criar_app(
        {
            'DB_PATH': banco,
            'AUTH_FIREBASE_PROVEDOR': auth,
            'CONTAS_REPO': repo,
            'IA_CLIENTE_GEMINI': ClienteGeminiMemoria(),
            'SECRET_KEY': 'teste-local',
            'EMBEDDINGS_PATH': str(banco.with_suffix('.ausente')),
            'IA_VERTEX_PROJECT': '',
        }
    )
    servidor = make_server('127.0.0.1', 0, app, threaded=True)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            browser = _lancar_navegador(pw)
            for nome, w, h in VIEWPORTS:
                page = browser.new_page(viewport={'width': w, 'height': h})
                erros = []
                page.on('pageerror', lambda erro, erros=erros: erros.append(str(erro)))
                validar(page, f'http://127.0.0.1:{servidor.server_port}', alvo, repo)
                assert not erros, erros
                print('OK', nome)
                page.close()
            browser.close()
    finally:
        servidor.shutdown()
        servidor.server_close()
        if tmp:
            tmp.cleanup()


if __name__ == '__main__':
    executar()
