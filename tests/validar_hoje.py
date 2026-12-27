"""Revista em três telas, com caixa de entrada sintética e sem acesso externo."""

import logging
import tempfile
import threading
from datetime import date
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from constituicao.hoje.coleta import atualizar
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_essenciais_s25 import payload_com_essenciais
from test_hoje import pesquisa, votacao
from validar_navegador import VIEWPORTS, _checar_sem_overflow, _lancar_navegador


def pesquisa_semanal(q):
    res = pesquisa(q)
    nota = res['documentos'][0]
    if 'volume_informativo' in nota:
        nota['titulo'] = f'ADI {nota["volume_informativo"]}'
        # As três semanas precisam de assuntos distintos. O par de recursos é uma ficha.
        nota['titulo_noticia'] += f' ({nota["volume_informativo"]})'
        nota['documental_legislacao_citada_texto'] = 'CF/1988: art. 1º'
        if nota['volume_informativo'] == 1240:
            nota.update(titulo='RE 55', is_repercussao_geral=True)
            res['documentos'].append(dict(nota, id='irmão', titulo='ARE 56'))
    return res


def validar(page, url):
    page.goto(url + '/hoje', wait_until='networkidle')
    _checar_sem_overflow(page, 'Hoje')
    assert page.locator('.livro').count() == 3
    page.locator('#prox').click()
    assert page.locator('.faixa:visible').count() == 31
    page.locator('#prox').click()
    assert page.locator('.faixa:visible').count() == 5
    page.locator('#depois').click()
    page.locator('[data-chamada]:visible a').click()
    # O hashchange roda depois do clique. Confirmar a nota de destino, não só a contagem.
    expect(page.locator('.assuntos details[open]:visible')).to_have_count(1)
    expect(page.locator('.assuntos details[open]:target')).to_contain_text('RE 55 · ARE 56')
    page.locator('[data-ed="1239"]').click()
    assert page.locator('.assuntos details:visible').count() == 1
    page.locator('#volume').select_option('')
    assert page.locator('.assuntos details:visible').count() == 3
    with page.expect_download() as download:
        page.locator('.baixar').first.click()
    assert download.value.path().read_bytes().startswith(b'%PDF')
    page.locator('.historico summary').first.focus()
    page.keyboard.press('Enter')
    assert page.locator('.periodo:visible').count()
    page.locator('a[href="/hoje/mensal"]').click()
    page.wait_for_url('**/hoje/mensal')
    _checar_sem_overflow(page, 'Mensal')
    assert page.locator('.mensal').count() == 3
    page.locator('.mensal a[href*="semana="]').first.click()
    page.wait_for_url('**/hoje?semana=2026-12-14#semana')
    page.select_option('[name=semana]', '2026-12-07')
    page.locator('.arquivo-semanas button').click()
    page.wait_for_url('**/hoje?semana=2026-12-07#semana')
    assert 'RE 55 · ARE 56' in page.locator('.semana-chamada').inner_text()
    assert page.locator('.semana-chamada a[href="/cf/art-1"]').count() == 1
    page.locator('.treinar-semana summary').focus()
    page.keyboard.press('Enter')
    page.locator('.treinar-semana a').click()
    ficha = page.locator('.assuntos details[open]:visible')
    expect(ficha).to_have_count(1)
    expect(page.locator('.assuntos details[open]:target')).to_be_visible()
    assert 'RE 55 · ARE 56' in ficha.inner_text()
    assert page.locator('#volume').input_value() == '1240'
    _checar_sem_overflow(page, 'Semana Constitucional')


def executar():
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pl:
        root = Path(tmp)
        banco = root / 'cf.sqlite3'
        ingerir_dados(payload_com_essenciais(), banco, ano_maximo=2026)
        dia = date(2026, 12, 27)
        atualizar(root, dia, pesquisa_semanal, votacao)
        app = criar_app({'TESTING': True, 'DB_PATH': banco, 'HOJE_DIR': root})
        servidor = make_server('127.0.0.1', 0, app, threaded=True)
        url = f'http://127.0.0.1:{servidor.server_port}'
        threading.Thread(target=servidor.serve_forever, daemon=True).start()
        navegador = _lancar_navegador(pl)
        try:
            with patch('constituicao.hoje.pagina.hoje_brasilia', return_value=dia):
                for nome, w, h in VIEWPORTS:
                    for tema in ('light', 'dark'):
                        page = navegador.new_page(
                            viewport={'width': w, 'height': h}, color_scheme=tema
                        )
                        page.clock.set_fixed_time('2026-12-27T15:00:00Z')
                        page.set_default_timeout(7000)
                        erros = []
                        page.on('pageerror', lambda e, erros=erros: erros.append(str(e)))
                        validar(page, url)
                        assert not erros, erros
                        page.close()
                        print(nome, tema, 'ok')
                page = navegador.new_page(java_script_enabled=False)
                page.goto(url + '/hoje')
                assert page.locator('.assuntos details:visible').count() == 3
                assert page.locator('.baixar:visible').count() == 3
        finally:
            navegador.close()
            servidor.shutdown()


if __name__ == '__main__':
    executar()
