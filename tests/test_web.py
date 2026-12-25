"""Testes das rotas HTML, API JSON, headers de segurança e base completa (E2)."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path

from constituicao import SCHEMA_VERSION
from constituicao.ingestao import ingerir_dados
from constituicao.web import criar_app
from test_consultas import _payload_denso

RAIZ = Path(__file__).resolve().parents[1]
BANCO_LOCAL = RAIZ / 'instance' / 'cf-stf.sqlite3'


class WebAppSinteticoTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.banco = Path(self._tmp.name) / 'cf-stf.sqlite3'
        ingerir_dados(_payload_denso(18), self.banco, ano_maximo=2026)
        self.app = criar_app({'TESTING': True, 'DB_PATH': self.banco})
        self.client = self.app.test_client()

    def tearDown(self):
        self._tmp.cleanup()

    def test_rotas_html_headers_seguranca_e_invariantes_visuais(self):
        # Raiz renderiza capa editorial sóbria (200 OK, read-only, sem Set-Cookie)
        r_root = self.client.get('/')
        self.assertEqual(r_root.status_code, 200)
        self.assertNotIn('Set-Cookie', r_root.headers)
        self.assertIn('public', r_root.headers.get('Cache-Control', ''))
        self.assertEqual(r_root.headers['X-Frame-Options'], 'DENY')
        self.assertEqual(r_root.headers['X-Content-Type-Options'], 'nosniff')
        self.assertIn("default-src 'self'", r_root.headers['Content-Security-Policy'])
        html_root = r_root.get_data(as_text=True)
        self.assertIn('Constituição e o Supremo', html_root)
        self.assertIn('/titulo/titulo-1', html_root)
        self.assertNotIn('tl-ano-no', html_root)

        # Página de título renderiza exclusivamente o título ativo + pergunta final + nota editorial
        r_tit = self.client.get('/titulo/titulo-1')
        self.assertEqual(r_tit.status_code, 200)
        html = r_tit.get_data(as_text=True)
        self.assertIn('Constituição e o Supremo', html)
        self.assertIn('Título I — Dos Princípios Fundamentais', html)
        self.assertIn('Quer seguir para o próximo título?', html)
        self.assertIn('projeto independente de estudo', html)
        # Invariante de isolamento: texto do ADCT não entra na árvore do Título I
        self.assertNotIn('O Presidente da República...', html)
        # Invariante de limpeza visual: sem bolinhas/losangos decorativos
        self.assertNotIn('tl-ano-no', html)
        self.assertIn('aria-controls="toc-sublista-ativa"', html)
        self.assertIn('aria-expanded="true"', html)

        # Rotas públicas nunca emitem Set-Cookie e expõem Cache-Control para CDN
        self.assertNotIn('Set-Cookie', r_tit.headers)
        self.assertIn('public', r_tit.headers.get('Cache-Control', ''))
        self.assertIn('rel="canonical"', html)
        self.assertIn('property="og:title"', html)
        self.assertIn('name="description"', html)

        # ADCT responde 200 sem Set-Cookie
        r_adct = self.client.get('/titulo/adct')
        self.assertEqual(r_adct.status_code, 200)
        self.assertNotIn('Set-Cookie', r_adct.headers)

        # URL permanente /cf/<slug> abre o título e já injeta timeline inicial
        r_cf = self.client.get('/cf/art-1-inc-iii?julgado=adi-2649')
        self.assertEqual(r_cf.status_code, 200)
        html_cf = r_cf.get_data(as_text=True)
        m_estado = re.search(
            r'<script id="estado-inicial" type="application/json">(.*?)</script>',
            html_cf,
            re.DOTALL,
        )
        self.assertIsNotNone(m_estado)
        estado_json = json.loads(m_estado.group(1))
        self.assertEqual(estado_json['abertoId'], 'item-7')
        self.assertEqual(estado_json['destaqueJulgado'], 'adi-2649')
        titulos_iniciais = [j['titulo'] for j in estado_json['timelineInicial']['julgados']]
        self.assertIn('Súmula Vinculante 11', titulos_iniciais)

        # 404 HTML em título ou dispositivo inexistente
        r_404 = self.client.get('/titulo/nao-existe')
        self.assertEqual(r_404.status_code, 404)
        self.assertIn('text/html', r_404.content_type)
        self.assertEqual(self.client.get('/cf/art-9999').status_code, 404)

    def test_rotas_api_json_e_erros_padronizados(self):
        # Saúde
        r_saude = self.client.get('/saude')
        self.assertEqual(r_saude.status_code, 200)
        saude = r_saude.get_json()
        self.assertEqual(saude['status'], 'ok')
        self.assertEqual(saude['schema_version'], SCHEMA_VERSION)
        self.assertEqual(saude['secoes'], 3)

        # Seções
        r_sec = self.client.get('/api/secoes')
        self.assertEqual(r_sec.status_code, 200)
        self.assertEqual(len(r_sec.get_json()['secoes']), 3)

        # Timeline paginada (6 + 10)
        r_tl = self.client.get('/api/dispositivos/item-4/timeline?offset=0&limit=6')
        self.assertEqual(r_tl.status_code, 200)
        tl = r_tl.get_json()
        self.assertEqual(tl['total_dispositivo'], 18)
        self.assertEqual(tl['retornados'], 6)
        self.assertEqual(tl['restantes'], 12)

        r_tl2 = self.client.get('/api/dispositivos/item-4/timeline?offset=6&limit=10')
        self.assertEqual(r_tl2.status_code, 200)
        self.assertEqual(r_tl2.get_json()['retornados'], 10)

        # Busca FTS5
        r_busca = self.client.get('/api/busca?q=algemas')
        self.assertEqual(r_busca.status_code, 200)
        self.assertEqual(r_busca.get_json()['julgados'][0]['julgado_id'], 'sv-11')

        # Erros JSON padronizados em /api/* (400, 404, 405)
        r_400 = self.client.get('/api/dispositivos/item-4/timeline?limit=999')
        self.assertEqual(r_400.status_code, 400)
        self.assertEqual(r_400.get_json()['codigo'], 400)

        r_400_q = self.client.get(f'/api/busca?q={"a" * 205}')
        self.assertEqual(r_400_q.status_code, 400)

        r_404 = self.client.get('/api/dispositivos/item-inexistente/timeline')
        self.assertEqual(r_404.status_code, 404)
        self.assertEqual(r_404.get_json()['codigo'], 404)

        r_404_api = self.client.get('/api/rota-desconhecida')
        self.assertEqual(r_404_api.status_code, 404)
        self.assertEqual(r_404_api.get_json()['codigo'], 404)

        r_405 = self.client.post('/api/secoes')
        self.assertEqual(r_405.status_code, 405)
        self.assertEqual(r_405.get_json()['codigo'], 405)

    def test_seo_robots_sitemap_proxyfix_e_cookie_firebase_producao(self):
        app_prod = criar_app(
            {
                'TESTING': True,
                'DB_PATH': self.banco,
                'PUBLIC_BASE_URL': 'https://constituicaoeosupremo.com.br',
                'SESSION_COOKIE_SECURE': True,
                'REVISAO_TOKEN': 'tok-prod-123',
            }
        )
        self.assertEqual(app_prod.config['SESSION_COOKIE_NAME'], '__session')
        self.assertTrue(app_prod.config['SESSION_COOKIE_SECURE'])
        c = app_prod.test_client()

        r_rob = c.get('/robots.txt')
        self.assertEqual(r_rob.status_code, 200)
        rob = r_rob.get_data(as_text=True)
        self.assertIn('Disallow: /revisao', rob)
        self.assertIn('Disallow: /api/', rob)
        self.assertIn('Sitemap: https://constituicaoeosupremo.com.br/sitemap.xml', rob)

        r_sm = c.get('/sitemap.xml')
        self.assertEqual(r_sm.status_code, 200)
        self.assertIn('application/xml', r_sm.content_type)
        sm = r_sm.get_data(as_text=True)
        self.assertIn('<loc>https://constituicaoeosupremo.com.br/titulo/titulo-1</loc>', sm)
        self.assertIn('<loc>https://constituicaoeosupremo.com.br/cf/art-1-inc-iii</loc>', sm)

        # ProxyFix respeita X-Forwarded-Proto e X-Forwarded-Host sem PUBLIC_BASE_URL
        app_prox = criar_app({'TESTING': True, 'DB_PATH': self.banco, 'PUBLIC_BASE_URL': ''})
        r_px = app_prox.test_client().get(
            '/titulo/titulo-1',
            headers={
                'X-Forwarded-Proto': 'https',
                'X-Forwarded-Host': 'constituicaoeosupremo.com.br',
            },
        )
        self.assertIn(
            'href="https://constituicaoeosupremo.com.br/titulo/titulo-1"',
            r_px.get_data(as_text=True),
        )

        # /saude nunca é cacheado pelo CDN
        r_saude = c.get('/saude')
        self.assertEqual(r_saude.headers.get('Cache-Control'), 'no-store')

    def test_hardening_hsts_rate_limit_login_e_ocultacao_env(self):
        # Dev não envia HSTS
        r_dev = self.client.get('/titulo/titulo-1')
        self.assertNotIn('Strict-Transport-Security', r_dev.headers)

        # Produção envia HSTS e não vaza nome interno da env var no HTML do login
        app_prod = criar_app(
            {
                'TESTING': True,
                'DB_PATH': self.banco,
                'SESSION_COOKIE_SECURE': True,
                'REVISAO_TOKEN': 'tok-forte-prod',
            }
        )
        c = app_prod.test_client()
        r_prod = c.get('/titulo/titulo-1')
        self.assertIn('max-age=31536000', r_prod.headers.get('Strict-Transport-Security', ''))

        r_login = c.get('/revisao/entrar')
        self.assertEqual(r_login.status_code, 200)
        self.assertNotIn('CONSTITUICAO_REVISAO_TOKEN', r_login.get_data(as_text=True))

        # Rate-limit em tentativas falhas repetidas (10 falhas -> 401; 11ª -> 429)
        for _ in range(10):
            r_err = c.post(
                '/revisao/entrar',
                data={'revisor': 'Alguem', 'token': 'errado'},
                environ_base={'REMOTE_ADDR': '198.51.100.42'},
            )
            self.assertEqual(r_err.status_code, 401)
        r_bloq = c.post(
            '/revisao/entrar',
            data={'revisor': 'Alguem', 'token': 'tok-forte-prod'},
            environ_base={'REMOTE_ADDR': '198.51.100.42'},
        )
        self.assertEqual(r_bloq.status_code, 429)
        self.assertIn('tentativas', r_bloq.get_data(as_text=True).lower())

    def test_seo_assets_cache_busting_favicon_og_e_jsonld(self):
        app_pub = criar_app(
            {
                'TESTING': True,
                'DB_PATH': self.banco,
                'PUBLIC_BASE_URL': 'https://constituicaoeosupremo.com.br',
            }
        )
        c = app_pub.test_client()

        with c.get('/favicon.ico') as r_fav:
            self.assertEqual(r_fav.status_code, 200)
            self.assertNotIn('Set-Cookie', r_fav.headers)
            self.assertIn('public', r_fav.headers.get('Cache-Control', ''))
            self.assertGreater(len(r_fav.data), 64)

        for img_path in ('/static/img/og-card.png', '/static/img/apple-touch-icon.png'):
            with c.get(img_path) as r_img:
                self.assertEqual(r_img.status_code, 200, img_path)
                self.assertTrue(r_img.data.startswith(b'\x89PNG\r\n\x1a\n'), img_path)

        r_tit = c.get('/titulo/titulo-1')
        html = r_tit.get_data(as_text=True)
        self.assertRegex(html, r'/static/css/app\.css\?v=[0-9a-f]{10}')
        self.assertRegex(html, r'/static/js/app\.js\?v=[0-9a-f]{10}')
        self.assertIn('href="/favicon.ico"', html)
        self.assertIn('rel="apple-touch-icon"', html)
        self.assertIn(
            '<meta property="og:image" content="https://constituicaoeosupremo.com.br/static/img/og-card.png',
            html,
        )
        self.assertIn('<meta name="twitter:card" content="summary_large_image">', html)

        blocos_ld = re.findall(
            r'<script type="application/ld\+json">(.*?)</script>', html, re.DOTALL
        )
        self.assertGreaterEqual(len(blocos_ld), 1)
        grafo = [json.loads(b) for b in blocos_ld]
        tipos = {item.get('@type') for item in grafo}
        self.assertIn('WebSite', tipos)
        self.assertIn('BreadcrumbList', tipos)

        r_cf = c.get('/cf/art-1-inc-iii')
        blocos_cf = [
            json.loads(b)
            for b in re.findall(
                r'<script type="application/ld\+json">(.*?)</script>',
                r_cf.get_data(as_text=True),
                re.DOTALL,
            )
        ]
        leg = next((item for item in blocos_cf if item.get('@type') == 'Legislation'), None)
        self.assertIsNotNone(leg)
        self.assertIn('Art. 1º · Inciso III', leg['name'])

    def test_ssr_timeline_em_cf_slug_visivel_sem_js(self):
        r_cf = self.client.get('/cf/art-1-inc-iii?julgado=adi-2649')
        self.assertEqual(r_cf.status_code, 200)
        html_bruto = r_cf.get_data(as_text=True)
        html_sem_script = re.sub(r'<script\b[^>]*>.*?</script>', '', html_bruto, flags=re.DOTALL)

        self.assertIn('class="cf-bloco tipo-inciso aberto"', html_sem_script)
        self.assertIn('class="inline-tl mesa" data-ssr="true"', html_sem_script)
        self.assertIn('Súmula Vinculante 11', html_sem_script)
        self.assertIn('class="tl-card destaque-salto" open', html_sem_script)
        self.assertNotIn('tl-ano-no', html_sem_script)

    def test_paginas_institucionais_lgpd_e_indices_seo(self):
        app_pub = criar_app(
            {
                'TESTING': True,
                'DB_PATH': self.banco,
                'PUBLIC_BASE_URL': 'https://constituicaoeosupremo.com.br',
            }
        )
        c = app_pub.test_client()

        rotas_esperadas = {
            '/sobre': 'projeto independente',
            '/privacidade': 'LGPD',
            '/termos': 'sem vínculo institucional',
            '/contato': 'Reportar',
            '/sumulas-vinculantes': 'Súmula Vinculante 11',
            '/repercussao-geral': 'Tema 1375',
            '/atualizacoes': 'Atualizações editoriais',
        }
        for rota, trecho in rotas_esperadas.items():
            with self.subTest(rota=rota):
                r = c.get(rota)
                self.assertEqual(r.status_code, 200)
                self.assertNotIn('Set-Cookie', r.headers)
                self.assertIn('public', r.headers.get('Cache-Control', ''))
                html = r.get_data(as_text=True)
                self.assertIn(trecho, html)
                self.assertIn(
                    f'<link rel="canonical" href="https://constituicaoeosupremo.com.br{rota}">',
                    html,
                )
                self.assertIn('property="og:image"', html)
                self.assertIn('BreadcrumbList', html)

        # Filtros nas páginas-índice
        r_sv_q = c.get('/sumulas-vinculantes?q=algemas')
        self.assertEqual(r_sv_q.status_code, 200)
        self.assertIn('Súmula Vinculante 11', r_sv_q.get_data(as_text=True))
        self.assertNotIn('Súmula Vinculante 56', r_sv_q.get_data(as_text=True))

        r_rg_q = c.get('/repercussao-geral?q=1375')
        self.assertEqual(r_rg_q.status_code, 200)
        self.assertIn('Tema 1375', r_rg_q.get_data(as_text=True))

        # Sitemap inclui hubs orgânicos
        sm = c.get('/sitemap.xml').get_data(as_text=True)
        for rota_sm in ('/sumulas-vinculantes', '/repercussao-geral', '/atualizacoes', '/sobre'):
            self.assertIn(f'<loc>https://constituicaoeosupremo.com.br{rota_sm}</loc>', sm)

        # Navegação e rodapé do leitor expõem os novos links
        html_leitor = c.get('/titulo/titulo-1').get_data(as_text=True)
        for href in (
            '/sumulas-vinculantes',
            '/repercussao-geral',
            '/atualizacoes',
            '/sobre',
            '/privacidade',
            '/termos',
            '/contato',
        ):
            self.assertIn(f'href="{href}"', html_leitor)

    def test_copia_citacao_ssr_e_modo_impressao_css(self):
        r_cf = self.client.get('/cf/art-1-inc-iii?julgado=adi-2649')
        self.assertEqual(r_cf.status_code, 200)
        html_sem_script = re.sub(
            r'<script\b[^>]*>.*?</script>', '', r_cf.get_data(as_text=True), flags=re.DOTALL
        )
        self.assertIn('btn-copiar-link', html_sem_script)
        self.assertIn('btn-copiar-citacao', html_sem_script)

        css = (RAIZ / 'src/constituicao/static/css/app.css').read_text(encoding='utf-8')
        self.assertIn('@media print', css)

        js = (RAIZ / 'src/constituicao/static/js/app.js').read_text(encoding='utf-8')
        self.assertIn('formatarCitacaoForense', js)

    def test_capa_hero_em_duas_colunas_com_busca_e_previa(self):
        html = self.client.get('/').get_data(as_text=True)
        self.assertIn('class="pg-capa"', html)
        hero = html[html.index('class="capa-hero"') : html.index('id="sec-titulos"')]
        self.assertIn('capa-hero-principal', hero)
        self.assertIn('id="busca-global"', hero)
        self.assertIn('id="capa-previa-questao"', hero)
        self.assertIn('data-busca-exemplo="Súmula Vinculante 11"', hero)
        self.assertIn('id="link-continuar-leitura" hidden', hero)
        self.assertIn('vínculos norma\u2013precedente', hero)
        self.assertNotIn('Vínculos por dispositivo', html)
        css = (RAIZ / 'src/constituicao/static/css/app.css').read_text(encoding='utf-8')
        self.assertIn('.btn-titulo-anterior[hidden]', css)
        # Faixa de três colunas: mapa com barras sem style inline (CSP), novidades e atalhos.
        painel = html[html.index('class="capa-painel"') : html.index('class="rodape-editorial"')]
        self.assertIn('id="sec-novidades"', painel)
        self.assertIn('id="sec-destaques"', painel)
        self.assertIn('data-nivel="10"', painel)
        self.assertNotIn('style=', painel)
        self.assertIn('id="capa-hoje"', hero)
        self.assertIn('id="capa-hoje" aria-labelledby="titulo-capa-hoje" hidden', hero)

    def test_capa_editorial_raiz_newsletter_e_analytics_csp(self):
        app_growth = criar_app(
            {
                'TESTING': True,
                'DB_PATH': self.banco,
                'PUBLIC_BASE_URL': 'https://constituicaoeosupremo.com.br',
                'NEWSLETTER_ACTION': 'https://buttondown.com/api/emails/embed-subscribe/cf-stf',
                'ANALYTICS_SCRIPT_SRC': 'https://plausible.io/js/script.js',
                'ANALYTICS_DOMAIN': 'constituicaoeosupremo.com.br',
            }
        )
        c = app_growth.test_client()
        r = c.get('/')
        self.assertEqual(r.status_code, 200)
        self.assertNotIn('Set-Cookie', r.headers)
        html = r.get_data(as_text=True)
        self.assertIn('<link rel="canonical" href="https://constituicaoeosupremo.com.br/">', html)
        self.assertIn('Radar Semanal do Supremo', html)
        self.assertIn('action="https://buttondown.com/api/emails/embed-subscribe/cf-stf"', html)
        self.assertIn('src="https://plausible.io/js/script.js"', html)
        self.assertIn('data-domain="constituicaoeosupremo.com.br"', html)
        self.assertIn('/cf/art-1', html)
        self.assertIn('/sumulas-vinculantes', html)

        csp = r.headers['Content-Security-Policy']
        self.assertIn('https://buttondown.com', csp)
        self.assertIn('https://plausible.io', csp)

        # Sitemap inclui a raiz com prioridade 1.0
        sm = c.get('/sitemap.xml').get_data(as_text=True)
        self.assertIn(
            '<url><loc>https://constituicaoeosupremo.com.br/</loc><priority>1.0</priority></url>',
            sm,
        )

    def test_ssr_marcos_ec_divergencia_e_protecao_injecao_csp(self):
        from constituicao.db import conectar

        div_json = json.dumps({'julgamento': {'captura': '2019-01-01', 'indice_stf': '2019-01-02'}})
        with conectar(self.banco, escrita=True) as db:
            db.execute(
                """
                INSERT INTO marcos_emenda (
                    dispositivo_id, numero, ano, rotulo, acao, texto_original
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                ('item-7', 103, 2022, 'EC 103/2022', 'alterado', 'Redação pela EC 103/2022'),
            )
            db.execute(
                """
                UPDATE vinculos
                SET divergencia_data = ?
                WHERE dispositivo_id = 'item-7' AND julgado_id = 'adi-2649'
                """,
                (div_json,),
            )

        r_cf = self.client.get('/cf/art-1-inc-iii?julgado=adi-2649')
        self.assertEqual(r_cf.status_code, 200)
        html_sem_script = re.sub(
            r'<script\b[^>]*>.*?</script>', '', r_cf.get_data(as_text=True), flags=re.DOTALL
        )
        self.assertIn('tl-marco-ec', html_sem_script)
        self.assertIn('EC 103/2022', html_sem_script)
        self.assertIn('tl-divergencia', html_sem_script)
        self.assertIn('Divergência registrada na fonte oficial', html_sem_script)

        # Env vars malformadas não podem injetar diretivas na CSP nem no HTML
        app_mal = criar_app(
            {
                'TESTING': True,
                'DB_PATH': self.banco,
                'NEWSLETTER_ACTION': 'https://evil.com;script-src-elem *',
                'ANALYTICS_SCRIPT_SRC': 'https://evil.com/x.js\nX-Injected: 1',
            }
        )
        r_mal = app_mal.test_client().get('/')
        self.assertEqual(r_mal.status_code, 200)
        self.assertNotIn('evil.com', r_mal.headers['Content-Security-Policy'])
        self.assertNotIn('evil.com', r_mal.get_data(as_text=True))


@unittest.skipUnless(
    BANCO_LOCAL.is_file(),
    'Banco local instance/cf-stf.sqlite3 ausente (esperado no CI sem captura bruta).',
)
class WebBaseCompletaLocalTest(unittest.TestCase):
    def setUp(self):
        self.app = criar_app({'TESTING': True, 'DB_PATH': BANCO_LOCAL})
        self.client = self.app.test_client()

    def test_todas_as_11_secoes_art_5_lv_e_conexoes_cruzadas(self):
        secoes = self.client.get('/api/secoes').get_json()['secoes']
        self.assertEqual(len(secoes), 11)

        for sec in secoes:
            with self.subTest(secao=sec['id']):
                r = self.client.get(f'/titulo/{sec["id"]}')
                self.assertEqual(r.status_code, 200)
                self.assertIn(sec['rotulo'], r.get_data(as_text=True))

        # Art. 5º, LV (dispositivo mais denso: >200 julgados)
        r_lv_html = self.client.get('/cf/art-5-inc-lv')
        self.assertEqual(r_lv_html.status_code, 200)
        self.assertIn('Art. 5º · Inciso LV', r_lv_html.get_data(as_text=True))

        r_lv_api = self.client.get('/api/dispositivos/art-5-inc-lv/timeline?offset=0&limit=6')
        self.assertEqual(r_lv_api.status_code, 200)
        tl_lv = r_lv_api.get_json()
        self.assertGreater(tl_lv['total_dispositivo'], 200)
        self.assertEqual(tl_lv['retornados'], 6)
        self.assertEqual(tl_lv['restantes'], tl_lv['total_dispositivo'] - 6)

        # Busca global FTS5 na CF/88 inteira
        r_busca = self.client.get('/api/busca?q=Art.+5%C2%BA+LV')
        self.assertEqual(r_busca.status_code, 200)
        self.assertEqual(r_busca.get_json()['dispositivos'][0]['slug'], 'art-5-inc-lv')

        # Conexão cruzada entre Preâmbulo e Título I
        r_pre = self.client.get('/api/dispositivos/preambulo/timeline')
        self.assertEqual(r_pre.status_code, 200)
        julgados_pre = r_pre.get_json()['julgados']
        adi2649 = next(j for j in julgados_pre if j['julgado_id'] == 'adi-2649')
        secoes_cruzadas = {o['secao_id'] for o in adi2649['outros_dispositivos']}
        self.assertIn('titulo-1', secoes_cruzadas)


if __name__ == '__main__':
    unittest.main()
