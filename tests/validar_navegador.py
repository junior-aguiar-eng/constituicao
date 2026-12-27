"""Validação visual e funcional E2E em navegador real (Playwright: 1440, 768 e 360 px).

Execução local recomendada:
    uv run --with playwright python -X utf8 tests/validar_navegador.py
"""

from __future__ import annotations

import argparse
import re
import sys
import tempfile
import threading
from pathlib import Path

from werkzeug.serving import make_server

RAIZ = Path(__file__).resolve().parents[1]
BANCO_LOCAL = RAIZ / 'instance' / 'cf-stf.sqlite3'

VIEWPORTS: tuple[tuple[str, int, int], ...] = (
    ('desktop', 1440, 920),
    ('tablet', 768, 1024),
    ('mobile', 360, 800),
)


def _garantir_banco() -> tuple[Path, tempfile.TemporaryDirectory[str] | None]:
    if BANCO_LOCAL.is_file():
        return BANCO_LOCAL, None
    from constituicao.ingestao import ingerir_dados
    from test_consultas import _payload_denso

    tmp = tempfile.TemporaryDirectory()
    banco = Path(tmp.name) / 'cf-stf-e2e.sqlite3'
    ingerir_dados(_payload_denso(18), banco, ano_maximo=2026)
    return banco, tmp


def _lancar_navegador(playwright_ctx):
    for canal in ('chrome', 'msedge', None):
        try:
            if canal:
                return playwright_ctx.chromium.launch(channel=canal, headless=True)
            return playwright_ctx.chromium.launch(headless=True)
        except Exception:
            continue
    raise RuntimeError(
        'Nenhum navegador Chromium/Chrome/Edge disponível para o Playwright. '
        'Instale com `uv run --with playwright playwright install chromium`.'
    )


def _checar_sem_overflow(page, contexto: str) -> None:
    medidas = page.evaluate(
        '() => ({ scrollW: document.documentElement.scrollWidth, innerW: window.innerWidth })'
    )
    if medidas['scrollW'] > medidas['innerW'] + 1:
        raise AssertionError(
            f'Overflow horizontal em {contexto}: '
            f'scrollWidth={medidas["scrollW"]} > innerWidth={medidas["innerW"]}'
        )


def executar_validacao(*, salvar_screenshots: Path | None = None) -> None:
    try:
        from playwright.sync_api import expect, sync_playwright
    except ImportError as exc:
        raise SystemExit(
            'Playwright não instalado. Execute com:\n'
            '  uv run --with playwright python -X utf8 tests/validar_navegador.py'
        ) from exc

    from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
    from constituicao.contas.repositorio import RepositorioMemoria
    from constituicao.ia.cliente_gemini import ClienteGeminiMemoria
    from constituicao.web import criar_app

    banco, tmp_dir = _garantir_banco()
    usando_base_completa = banco == BANCO_LOCAL
    token_e2e = 'token-playwright-local-only'
    repo_e2e = RepositorioMemoria()
    auth_e2e = ProvedorAuthMemoria()
    gemini_e2e = ClienteGeminiMemoria(modelo='gemini-4-hydrogen')
    auth_e2e.registrar_token(
        'tok-playwright-e2e',
        IdentidadeFirebase(
            uid='uid-e2e',
            email='e2e@constituicaoeosupremo.com.br',
            nome='Usuário E2E',
            email_verified=True,
            role='leitor',
        ),
    )
    auth_e2e.registrar_token(
        'tok-playwright-owner',
        IdentidadeFirebase(
            uid='uid-owner-e2e',
            email='owner@constituicaoeosupremo.com.br',
            nome='Proprietário E2E',
            email_verified=True,
            role='owner',
        ),
    )
    app = criar_app(
        {
            'TESTING': False,
            'DB_PATH': banco,
            'REVISAO_TOKEN': token_e2e,
            'FIREBASE_WEB_API_KEY': 'AIzaSyFakeKeyE2E',
            'CONTAS_REPO': repo_e2e,
            'AUTH_FIREBASE_PROVEDOR': auth_e2e,
            'IA_CLIENTE_GEMINI': gemini_e2e,
        }
    )
    servidor = make_server('127.0.0.1', 0, app, threaded=True)
    porta = servidor.server_port
    base_url = f'http://127.0.0.1:{porta}'

    thread = threading.Thread(target=servidor.serve_forever, daemon=True)
    thread.start()

    erros_console: list[str] = []
    erros_pagina: list[str] = []
    falhas_rede: list[str] = []

    try:
        with sync_playwright() as p:
            browser = _lancar_navegador(p)
            try:
                for nome_vp, largura, altura in VIEWPORTS:
                    context = browser.new_context(viewport={'width': largura, 'height': altura})
                    page = context.new_page()
                    page.on(
                        'console',
                        lambda msg, vp=nome_vp: (
                            erros_console.append(f'[{vp}] {msg.text}')
                            if msg.type == 'error'
                            else None
                        ),
                    )
                    page.on(
                        'pageerror',
                        lambda exc, vp=nome_vp: erros_pagina.append(f'[{vp}] {exc}'),
                    )
                    page.on(
                        'response',
                        lambda resp, vp=nome_vp: (
                            falhas_rede.append(f'[{vp}] {resp.status} {resp.url}')
                            if resp.status >= 400
                            else None
                        ),
                    )

                    # 1. Abre capa editorial na raiz / (pública) e autentica leitor (ADR-0006)
                    page.goto(f'{base_url}/', wait_until='networkidle')
                    assert 'Constituição e o Supremo' in page.locator('.marca-nome').inner_text()
                    assert page.locator('.tl-ano-no').count() == 0, 'Bolinha proibida encontrada!'
                    assert 'projeto independente' in page.locator('.rodape-editorial').inner_text()
                    _checar_sem_overflow(page, f'{nome_vp}/capa')

                    resp_leitor = page.request.post(
                        f'{base_url}/api/auth/sessao',
                        data={'idToken': 'tok-playwright-e2e', 'aceitouTermos': True},
                        headers={'X-Requested-With': 'fetch'},
                    )
                    assert resp_leitor.status == 200

                    page.locator('.capa-acoes .btn-proximo-titulo').click()
                    page.wait_for_load_state('networkidle')
                    assert '/titulo/titulo-1' in page.url, f'URL inesperada: {page.url}'
                    assert '/entrar' not in page.url, f'Redirecionamento indevido: {page.url}'
                    assert page.locator('.tl-ano-no').count() == 0, 'Bolinha proibida encontrada!'
                    assert 'projeto independente' in page.locator('.rodape-editorial').inner_text()
                    _checar_sem_overflow(page, f'{nome_vp}/titulo-1')

                    # 1b. Recolher e reabrir sublista do título ativo no sumário (desktop)
                    if nome_vp == 'desktop':
                        btn_sec = page.locator('.toc-secao-btn[aria-current="true"]')
                        sub_sec = page.locator('#toc-sublista-ativa')
                        assert sub_sec.is_visible(), (
                            'Sublista do título ativo deveria iniciar visível.'
                        )
                        btn_sec.click()
                        assert not sub_sec.is_visible(), (
                            'Clicar no título ativo deveria recolher a sublista.'
                        )
                        assert btn_sec.get_attribute('aria-expanded') == 'false'
                        btn_sec.click()
                        assert sub_sec.is_visible(), 'Clicar novamente deveria reabrir a sublista.'
                        assert btn_sec.get_attribute('aria-expanded') == 'true'

                    # 1c. Modo Lacunas: ativa, cria lacunas reais, revela 1 termo e desativa
                    page.locator('#btn-modo-lacunas').click()
                    page.locator('#barra-lacunas').wait_for(state='visible')
                    total_lac = page.locator('button.cf-lacuna').count()
                    assert total_lac > 0, (
                        f'[{nome_vp}] Modo Lacunas nao criou nenhuma lacuna no Titulo I.'
                    )
                    assert (
                        f'Reveladas 0 de {total_lac}'
                        in page.locator('#lacunas-contador').inner_text()
                    )
                    page.locator('button.cf-lacuna').first.click()
                    assert (
                        f'Reveladas 1 de {total_lac}'
                        in page.locator('#lacunas-contador').inner_text()
                    )
                    _checar_sem_overflow(page, f'{nome_vp}/modo-lacunas')
                    page.locator('#btn-lacunas-sair').click()
                    assert page.locator('button.cf-lacuna').count() == 0

                    # 2. Linha do tempo inline + trava de 1 dispositivo aberto por vez
                    botoes = page.locator('.btn-timeline:not(.btn-estudar)')
                    assert botoes.count() >= 2, 'Esperava ao menos 2 dispositivos com julgados.'
                    botoes.nth(0).click()
                    page.locator('.cf-bloco.aberto .inline-tl .tl-eixo').wait_for(state='visible')
                    assert page.locator('.cf-bloco.aberto').count() == 1
                    _checar_sem_overflow(page, f'{nome_vp}/timeline-aberta')

                    # Abrir 2º dispositivo recolhe automaticamente o 1º
                    botoes.nth(1).click()
                    page.locator('.cf-bloco.aberto .inline-tl .tl-eixo').wait_for(state='visible')
                    assert page.locator('.cf-bloco.aberto').count() == 1

                    # Recolher ↑ fecha a timeline
                    page.locator('.mesa-recolher').click()
                    assert page.locator('.cf-bloco.aberto').count() == 0

                    # 3. Troca de título (saída de cena + scrollY = 0)
                    page.evaluate('window.scrollTo(0, document.body.scrollHeight)')
                    assert page.locator('.fim-titulo h2').inner_text() == (
                        'Quer seguir para o próximo título?'
                    )
                    page.locator('.fim-titulo .btn-proximo-titulo').click()
                    page.wait_for_load_state('networkidle')
                    scroll_y = page.evaluate('window.scrollY')
                    assert scroll_y == 0, f'Esperava scrollY=0 após trocar título, veio {scroll_y}'
                    assert 'Título I — Dos Princípios Fundamentais' not in (
                        page.locator('#titulo-secao-atual').inner_text()
                    )
                    _checar_sem_overflow(page, f'{nome_vp}/proximo-titulo')

                    # 4. Paginação progressiva 6 + 10 em dispositivo denso (SSR sem duplicação)
                    alvo_denso = '/cf/art-5-inc-lv' if usando_base_completa else '/cf/art-1'
                    page.goto(f'{base_url}{alvo_denso}', wait_until='networkidle')
                    page.locator('.cf-bloco.aberto .tl-card').first.wait_for(state='visible')
                    assert page.locator('.cf-bloco.aberto .inline-tl').count() == 1, (
                        'Hidratação SSR não pode duplicar .inline-tl.'
                    )
                    if usando_base_completa:
                        # A ADR-0014 exibe a seleção inteira. A paginação 6+10 é de Todos.
                        filtros = page.locator('.cf-bloco.aberto .chip-filtro')
                        essenciais = filtros.filter(has_text='Essenciais (8)')
                        expect(essenciais).to_have_attribute('aria-pressed', 'true')
                        cards = page.locator('.cf-bloco.aberto .tl-card')
                        expect(cards).to_have_count(8)
                        filtros.filter(has_text='Todos (').click()
                        expect(cards).to_have_count(6)
                    cards_iniciais = page.locator('.cf-bloco.aberto .tl-card').count()
                    assert cards_iniciais == 6, (
                        f'Esperava 6 cards iniciais em {alvo_denso}, veio {cards_iniciais}'
                    )
                    btn_mais = page.locator('.btn-ver-mais')
                    assert btn_mais.is_visible(), 'Botão Mostrar mais 10 deveria estar visível.'
                    btn_mais.click()
                    page.wait_for_function(
                        "() => document.querySelectorAll('.cf-bloco.aberto .tl-card').length === 16"
                    )
                    # Cópia de citação forense em cartão expandido
                    primeiro_card = page.locator('.cf-bloco.aberto .tl-card').first
                    primeiro_card.locator('summary').first.click()
                    primeiro_card.locator('.acoes-mais-botao').click()
                    btn_copiar = primeiro_card.locator('.btn-copiar-citacao')
                    btn_copiar.wait_for(state='visible')
                    btn_copiar.click()
                    page.wait_for_function(
                        "() => (document.querySelector('.cf-bloco.aberto .tl-card"
                        " .btn-copiar-citacao')?.textContent || '').includes('Copiado')"
                    )
                    assert 'Copiado' in btn_copiar.inner_text()
                    _checar_sem_overflow(page, f'{nome_vp}/denso-16')

                    # 4b. Índices orgânicos e páginas institucionais sem overflow
                    for rota_extra in (
                        '/sumulas-vinculantes',
                        '/repercussao-geral',
                        '/hoje',
                        '/hoje/mensal',
                        '/atualizacoes',
                        '/planos',
                        '/sobre',
                        '/privacidade',
                        '/entrar',
                        '/criar-conta',
                    ):
                        page.goto(f'{base_url}{rota_extra}', wait_until='networkidle')
                        _checar_sem_overflow(page, f'{nome_vp}{rota_extra}')
                    page.goto(f'{base_url}{alvo_denso}', wait_until='networkidle')

                    # 5. Leitura focada no desktop (1440px) / Drawer no mobile (360px)
                    if nome_vp == 'desktop':
                        page.locator('#btn-leitura-focada').click()
                        assert page.locator('.workspace.sem-sumario').count() == 1
                        assert page.locator('.seletor-titulo-inline').is_visible()
                        _checar_sem_overflow(page, 'desktop/leitura-focada')
                        if salvar_screenshots:
                            salvar_screenshots.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(salvar_screenshots / 'desktop-focado.png'))
                        page.keyboard.press('f')
                        assert page.locator('.workspace.sem-sumario').count() == 0
                    elif nome_vp == 'mobile':
                        page.locator('#btn-toc-mobile').click()
                        assert page.locator('#sumario-cf.aberto').count() == 1
                        page.locator('#btn-fechar-toc').click()
                        assert page.locator('#sumario-cf.aberto').count() == 0

                    # 6. Busca global FTS5
                    if nome_vp == 'mobile':
                        page.locator('#btn-busca-mobile').click()
                        expect(page.locator('#busca-global')).to_be_focused()
                    page.locator('#busca-global').fill('algemas')
                    page.locator('#busca-painel .busca-item').first.wait_for(state='visible')
                    assert 'Súmula Vinculante 11' in page.locator('#busca-painel').inner_text()
                    _checar_sem_overflow(page, f'{nome_vp}/busca-aberta')

                    if salvar_screenshots:
                        salvar_screenshots.mkdir(parents=True, exist_ok=True)
                        page.screenshot(path=str(salvar_screenshots / f'{nome_vp}.png'))

                    # 6b. Divisor de Emenda Constitucional (EC 90/2015 no Art. 6º) na base completa
                    if usando_base_completa:
                        page.goto(f'{base_url}/cf/art-6', wait_until='networkidle')
                        page.locator('.cf-bloco.aberto .btn-ver-mais').click()
                        page.locator('.cf-bloco.aberto .tl-marco-ec').first.wait_for(
                            state='visible'
                        )
                        assert (
                            'EC 90/2015'
                            in page.locator('.cf-bloco.aberto .tl-marco-ec').first.inner_text()
                        )
                        _checar_sem_overflow(page, f'{nome_vp}/art-6-ec')
                        if salvar_screenshots and nome_vp == 'desktop':
                            salvar_screenshots.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(salvar_screenshots / 'desktop-ec.png'))

                    # 7. Painel editorial protegido (/revisao/entrar -> /revisao)
                    context.clear_cookies()
                    page.goto(f'{base_url}/revisao', wait_until='networkidle')
                    assert '/revisao/entrar' in page.url
                    _checar_sem_overflow(page, f'{nome_vp}/revisao-login')
                    page.locator('input[name="revisor"]').fill('Playwright')
                    page.locator('input[name="token"]').fill(token_e2e)
                    page.locator('button[type="submit"]').click()
                    page.wait_for_load_state('networkidle')
                    assert page.url.endswith('/revisao')
                    assert 'Fila de revisão editorial' in page.locator('h1').inner_text()
                    _checar_sem_overflow(page, f'{nome_vp}/revisao')

                    # 8. Painel do usuário (/conta e sub-abas autenticado)
                    resp_sess = page.request.post(
                        f'{base_url}/api/auth/sessao',
                        data={'idToken': 'tok-playwright-e2e', 'aceitouTermos': True},
                        headers={'X-Requested-With': 'fetch'},
                    )
                    assert resp_sess.status == 200
                    for rota_conta in (
                        '/conta',
                        '/conta/favoritos',
                        '/conta/cadernos',
                        '/conta/estudados',
                        '/conta/grifos',
                        '/conta/notas',
                        '/conta/alertas',
                        '/conta/privacidade',
                    ):
                        page.goto(f'{base_url}{rota_conta}', wait_until='networkidle')
                        assert rota_conta in page.url
                        _checar_sem_overflow(page, f'{nome_vp}{rota_conta}')

                    # 8b. Botão "Entenda melhor com IA" autenticado no leitor (S5)
                    page.goto(f'{base_url}{alvo_denso}', wait_until='networkidle')
                    card_ia = page.locator('.cf-bloco.aberto .tl-card').first
                    card_ia.locator('summary').first.click()
                    btn_ia = card_ia.locator('.btn-ia-explicar')
                    btn_ia.wait_for(state='visible')
                    assert 'Entenda melhor com IA' in btn_ia.inner_text()
                    btn_ia.click()
                    bloco_ia = card_ia.locator('section.ia-bloco-explicacao')
                    selo = bloco_ia.locator('.ia-badge-auxiliar')
                    expect(selo).to_be_visible()
                    expect(selo).to_have_text('IA · Auxiliar')
                    assert bloco_ia.locator('.ia-ficha-tecnica').is_visible()
                    processo = (
                        bloco_ia.locator('.ia-ficha-tecnica dt')
                        .filter(has_text='Classe / Processo')
                        .locator('+ dd')
                    )
                    expect(processo).to_have_text(card_ia.locator('.tl-card-titulo').inner_text())
                    assert bloco_ia.locator('.ia-barra-saldo').is_visible()
                    _checar_sem_overflow(page, f'{nome_vp}/ia-explicacao')
                    if salvar_screenshots:
                        selo.evaluate("el => el.scrollIntoView({block: 'center'})")
                        page.screenshot(path=str(salvar_screenshots / f'{nome_vp}-ia.png'))

                    # 8c. Mesa de estudo (S21) e grifo E2E (S6.2) sem overflow
                    bloco_estudo = page.locator('.cf-bloco[data-dispositivo-tipo="artigo"]').first
                    bloco_estudo.locator('.cf-texto').click()
                    mesa = bloco_estudo.locator('.mesa')
                    expect(mesa).to_be_visible()
                    _checar_sem_overflow(page, f'{nome_vp}/mesa')

                    mesa.locator('[data-mesa-acao="grifar"]').click()
                    bloco_estudo.locator('.cf-texto').evaluate(
                        """el => {
                            const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
                            let n = walker.nextNode();
                            while (n && n.textContent.trim().length < 5) n = walker.nextNode();
                            if (!n) return;
                            const r = document.createRange();
                            r.setStart(n, 0);
                            r.setEnd(n, Math.min(8, n.textContent.length));
                            const s = window.getSelection();
                            s.removeAllRanges();
                            s.addRange(r);
                            el.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
                        }"""
                    )
                    pop_conf = page.locator('.cf-grifo-popover')
                    expect(pop_conf).to_be_visible()
                    pop_conf.locator('button', has_text='Grifar').click()
                    mark_el = bloco_estudo.locator('mark.cf-grifo').first
                    expect(mark_el).to_be_visible()
                    _checar_sem_overflow(page, f'{nome_vp}/grifo-criado')
                    # O mark otimista (tmp-) ainda não aceita ações até o POST ser confirmado.
                    expect(mark_el).to_have_attribute('data-grifo-id', re.compile(r'^(?!tmp-).+'))
                    grifo_id = mark_el.get_attribute('data-grifo-id')
                    mark_el.click()
                    with page.expect_response(
                        lambda resp, grifo_id=grifo_id: (
                            resp.request.method == 'DELETE'
                            and resp.url.endswith(f'/api/conta/marcacoes/{grifo_id}')
                        )
                    ) as remocao:
                        page.locator('.cf-grifo-popover .cf-grifo-remover').click()
                    assert remocao.value.ok, remocao.value.status
                    expect(bloco_estudo.locator('mark.cf-grifo')).to_have_count(0)

                    # 8d. Aba Relações (S6.3) + prévia inline (S7.1) sem overflow
                    mesa.get_by_role('tab', name='Relações').click()
                    painel_relacoes = bloco_estudo.locator('#mesa-painel-relacoes')
                    expect(painel_relacoes).to_be_visible()
                    expect(painel_relacoes).not_to_contain_text('Carregando')
                    _checar_sem_overflow(page, f'{nome_vp}/mesa-relacoes')
                    btn_prev = bloco_estudo.locator('.btn-previa-remissao').first
                    if btn_prev.count() > 0:
                        btn_prev.click()
                        expect(
                            bloco_estudo.locator('.remissao-previa-expandida').first
                        ).to_be_visible()
                        _checar_sem_overflow(page, f'{nome_vp}/previa-remissao')

                    mesa.locator('.mesa-recolher').click()
                    expect(mesa).to_have_count(0)

                    # 9. Painel do proprietário (/admin* como owner)
                    resp_owner = page.request.post(
                        f'{base_url}/api/auth/sessao',
                        data={'idToken': 'tok-playwright-owner', 'aceitouTermos': True},
                        headers={'X-Requested-With': 'fetch'},
                    )
                    assert resp_owner.status == 200
                    for rota_admin in (
                        '/admin',
                        '/admin/usuarios',
                        '/admin/b2b',
                        '/admin/pagamentos',
                        '/admin/ia',
                        '/admin/auditoria',
                    ):
                        page.goto(f'{base_url}{rota_admin}', wait_until='networkidle')
                        assert rota_admin in page.url
                        _checar_sem_overflow(page, f'{nome_vp}{rota_admin}')

                    print(
                        f'  [OK] {nome_vp} ({largura}x{altura}) verificado sem erros ou overflow.'
                    )
                    context.close()
            finally:
                browser.close()
    finally:
        servidor.shutdown()
        if tmp_dir is not None:
            tmp_dir.cleanup()

    if erros_console or erros_pagina or falhas_rede:
        detalhes = '\n'.join([*erros_console, *erros_pagina, *falhas_rede])
        raise AssertionError(f'Falhas de runtime no navegador:\n{detalhes}')

    print('Validação Playwright concluída com sucesso em 1440x920, 768x1024 e 360x800.')


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Validação visual e E2E com Playwright.')
    parser.add_argument(
        '--screenshots',
        type=Path,
        default=None,
        help='Diretório opcional fora do Git para salvar capturas de tela.',
    )
    args = parser.parse_args(argv)
    executar_validacao(salvar_screenshots=args.screenshots)
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
