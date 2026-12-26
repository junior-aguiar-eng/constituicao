"""S21 em navegador real: mesa só com teclado, artigo completo, tema e contraste em 3 telas."""

import logging
import threading

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from constituicao.contas.auth_firebase import IdentidadeFirebase, ProvedorAuthMemoria
from constituicao.contas.modelos import Usuario
from constituicao.contas.repositorio import RepositorioMemoria
from constituicao.ia.cliente_gemini import ClienteGeminiMemoria
from constituicao.web import criar_app
from validar_navegador import (
    BANCO_LOCAL,
    VIEWPORTS,
    _checar_sem_overflow,
    _garantir_banco,
    _lancar_navegador,
)

PAGINAS_CONTRASTE = (
    '/',
    '/planos',
    '/sobre',
    '/sumulas-vinculantes',
    '/atualizacoes',
    '/conta',
    '/conta/estudados',
    '/conta/erros',
    '/conta/privacidade',
)

# Razão de contraste (WCAG 2.x) de cada texto visível contra o fundo composto dos ancestrais.
# Texto sobre gradiente ou imagem fica de fora: o fundo não é uma cor só.
JS_CONTRASTE = """() => {
  const tela = document.createElement('canvas');
  tela.width = tela.height = 1;
  const ctx = tela.getContext('2d', { willReadFrequently: true });
  const cache = new Map();
  const cor = (texto) => {
    if (!cache.has(texto)) {
      ctx.clearRect(0, 0, 1, 1);
      ctx.fillStyle = texto;
      ctx.fillRect(0, 0, 1, 1);
      const [r, g, b, a] = ctx.getImageData(0, 0, 1, 1).data;
      cache.set(texto, [r, g, b, a / 255]);
    }
    return cache.get(texto);
  };
  const sobre = (c, f) => [0, 1, 2].map((i) => c[i] * c[3] + f[i] * (1 - c[3]));
  const luz = (c) => {
    const [r, g, b] = c.map((v) => {
      const s = v / 255;
      return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const fundoDe = (no) => {
    const camadas = [];
    for (let e = no; e; e = e.parentElement) {
      const estilo = getComputedStyle(e);
      if (estilo.backgroundImage !== 'none') return null;
      const c = cor(estilo.backgroundColor);
      if (c[3] > 0) camadas.push(c);
      if (c[3] === 1) break;
    }
    return camadas.reverse().reduce((base, c) => sobre(c, base), [255, 255, 255]);
  };
  const falhas = new Map();
  const vistos = new Set();
  const nos = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (nos.nextNode()) {
    const e = nos.currentNode.parentElement;
    if (!nos.currentNode.textContent.trim() || vistos.has(e)) continue;
    vistos.add(e);
    if (e.closest('script, style, :disabled, [aria-hidden="true"]')) continue;
    // Termo oculto de propósito no Modo Lacunas
    if (e.matches('.cf-lacuna[data-revelada="false"]')) continue;
    if (!e.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
    const fundo = fundoDe(e);
    if (!fundo) continue;
    const estilo = getComputedStyle(e);
    const frente = cor(estilo.color).slice();
    for (let p = e; p; p = p.parentElement) frente[3] *= Number(getComputedStyle(p).opacity);
    const [a, b] = [luz(sobre(frente, fundo)), luz(fundo)].sort((x, y) => y - x);
    const razao = (a + 0.05) / (b + 0.05);
    const px = parseFloat(estilo.fontSize);
    const grande = px >= 24 || (px >= 18.66 && Number(estilo.fontWeight) >= 700);
    if (razao < (grande ? 3 : 4.5) - 0.005) {
      const chave = `${e.tagName.toLowerCase()}.${e.className}`;
      falhas.set(chave, `${chave} ${razao.toFixed(2)} "${e.textContent.trim().slice(0, 40)}"`);
    }
  }
  return [...falhas.values()];
}"""


def _checar_contraste(page, contexto):
    falhas = page.evaluate(JS_CONTRASTE)
    assert not falhas, f'{contexto}: contraste abaixo do mínimo\n  ' + '\n  '.join(falhas)


def _tab_ate(page, seletor, limite=40):
    """Avança com Tab até o foco chegar ao seletor, como faz quem não usa o mouse."""
    for _ in range(limite):
        page.keyboard.press('Tab')
        if page.evaluate('(s) => document.activeElement.matches(s)', seletor):
            foco = page.evaluate(
                """() => {
                  const e = document.activeElement;
                  const c = e.getBoundingClientRect();
                  const alvo = document.elementFromPoint(c.x + c.width / 2, c.y + c.height / 2);
                  return { contorno: getComputedStyle(e).outlineStyle, coberto: !e.contains(alvo) };
                }"""
            )
            assert foco['contorno'] != 'none', f'{seletor}: foco invisível'
            assert not foco['coberto'], f'{seletor}: foco escondido atrás de outra camada'
            return
    raise AssertionError(f'{seletor}: inalcançável com Tab')


def validar_teclado(page, url, slug, nome):
    """Percurso completo sem mouse: abrir, agir, trocar de aba, treinar, anotar e recolher."""
    page.goto(f'{url}/cf/{slug}', wait_until='networkidle')
    bloco = page.locator('.cf-bloco.aberto')
    botao = bloco.locator('.btn-timeline')
    tecla = page.keyboard.press

    botao.focus()
    tecla('Enter')
    expect(bloco).to_have_count(0)
    tecla('Enter')
    expect(bloco.locator('.tl-card').first).to_be_visible()
    altura = bloco.locator('.mesa-cabeca').evaluate('e => e.offsetHeight')

    botao.focus()
    _tab_ate(page, '[data-mesa-acao="estudado"]')
    estudado = bloco.locator('[data-mesa-acao="estudado"]')
    antes = estudado.get_attribute('aria-pressed')
    tecla('Enter')
    expect(estudado).not_to_have_attribute('aria-pressed', antes)
    expect(bloco.locator('.mesa-dica')).not_to_be_empty()
    _tab_ate(page, '[data-mesa-acao="grifar"]')
    tecla('Enter')
    expect(bloco.locator('[data-mesa-acao="grifar"]')).to_have_attribute('aria-pressed', 'true')
    tecla('Enter')
    expect(bloco.locator('[data-mesa-acao="grifar"]')).to_have_attribute('aria-pressed', 'false')
    assert abs(bloco.locator('.mesa-cabeca').evaluate('e => e.offsetHeight') - altura) <= 1, (
        f'{nome}: ligar uma ação deslocou as abas'
    )

    _tab_ate(page, '#mesa-aba-julgados')
    for aba in ('treinar', 'notas', 'relacoes', 'julgados'):
        tecla('ArrowRight')
        expect(page.locator(f'#mesa-aba-{aba}')).to_be_focused()
        expect(page.locator(f'#mesa-painel-{aba}')).to_be_visible()
    tecla('End')
    expect(page.locator('#mesa-aba-relacoes')).to_be_focused()
    tecla('Home')
    tecla('ArrowRight')

    # Treinar: gerar, responder e ouvir a correção sem perder o lugar.
    _tab_ate(page, '.btn-banca-opcao')
    tecla('Enter')
    expect(page.locator('.treino-questao-item').first).to_be_visible()
    _tab_ate(page, '.btn-treino-opcao')
    tecla('Space')
    _tab_ate(page, '.btn-treino-confirmar')
    tecla('Enter')
    expect(page.locator('.treino-feedback').first).to_be_focused()
    _checar_sem_overflow(page, f'{nome}/treinar')

    page.locator('#mesa-aba-treinar').focus()
    tecla('ArrowRight')
    _tab_ate(page, '#mesa-nota')
    page.keyboard.type(f'Nota escrita só com o teclado em {nome}')
    expect(page.locator('.nota-estado')).to_have_text('Nota salva.')

    page.locator('#mesa-aba-notas').focus()
    _tab_ate(page, '.mesa-recolher')
    tecla('Enter')
    expect(bloco).to_have_count(0)
    expect(page.locator(f'[data-dispositivo-slug="{slug}"] .btn-timeline')).to_be_focused()


def validar_artigo_completo(page, url, artigo, nome):
    page.goto(f'{url}/cf/{artigo}', wait_until='networkidle')
    bloco = page.locator('.cf-bloco.aberto')
    completo = bloco.get_by_role('button', name='Estudar artigo completo')
    completo.click()
    expect(completo).to_have_attribute('aria-pressed', 'true')
    expect(bloco.locator('.badge-cat.origem').first).to_be_visible()
    _checar_sem_overflow(page, f'{nome}/artigo-completo')
    bloco.get_by_role('button', name='Só o caput').click()
    expect(bloco.locator('.badge-cat.origem')).to_have_count(0)


def validar_tema(page, url, nome):
    page.goto(f'{url}/sobre', wait_until='networkidle')
    fundo = 'getComputedStyle(document.body).backgroundColor'
    claro = page.evaluate(fundo)
    page.locator('.seletor-tema').get_by_label('Escuro').check(force=True)
    escuro = page.evaluate(fundo)
    assert claro != escuro, f'{nome}: o tema não mudou a página'
    page.goto(f'{url}/planos', wait_until='networkidle')
    assert page.evaluate(fundo) == escuro, f'{nome}: o tema não foi lembrado'
    expect(page.locator('.seletor-tema').get_by_label('Escuro')).to_be_checked()
    page.locator('.seletor-tema').get_by_label('Sistema').check(force=True)
    assert page.evaluate(fundo) == claro


def validar_contraste(page, url, slug, nome):
    for tema in ('light', 'dark'):
        page.emulate_media(color_scheme=tema, reduced_motion='reduce')
        for rota in PAGINAS_CONTRASTE:
            page.goto(url + rota, wait_until='networkidle')
            _checar_contraste(page, f'{nome}/{tema}{rota}')
        visitante = page.context.browser.new_page(
            viewport=page.viewport_size, color_scheme=tema, reduced_motion='reduce'
        )
        visitante.goto(f'{url}/entrar', wait_until='networkidle')
        _checar_contraste(visitante, f'{nome}/{tema}/entrar')
        _checar_sem_overflow(visitante, f'{nome}/{tema}/entrar')
        visitante.close()
        page.goto(f'{url}/cf/{slug}', wait_until='networkidle')
        page.locator('.tl-card summary').first.click()
        _checar_contraste(page, f'{nome}/{tema}/julgados')
        page.locator('[data-mesa-acao="salvar"]').click()
        for aba in ('treinar', 'notas', 'relacoes'):
            page.locator(f'#mesa-aba-{aba}').click()
            if aba == 'treinar':
                page.locator('.btn-banca-opcao').first.click()
                page.locator('.btn-treino-opcao').first.click()
                page.locator('.btn-treino-confirmar').first.click()
                expect(page.locator('.treino-feedback').first).to_be_visible()
            page.wait_for_load_state('networkidle')
            _checar_contraste(page, f'{nome}/{tema}/{aba}')


def executar():
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    banco, tmp = _garantir_banco()
    slug = 'art-5-inc-lv' if banco == BANCO_LOCAL else 'art-1'
    artigo = 'art-5' if banco == BANCO_LOCAL else 'art-1'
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
                resp = page.request.post(
                    url + '/api/auth/sessao',
                    data={'idToken': 'estudante'},
                    headers={'X-Requested-With': 'fetch'},
                )
                assert resp.ok
                validar_teclado(page, url, slug, nome)
                validar_artigo_completo(page, url, artigo, nome)
                validar_tema(page, url, nome)
                validar_contraste(page, url, slug, nome)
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
