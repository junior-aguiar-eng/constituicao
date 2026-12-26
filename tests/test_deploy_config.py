"""Testes de integridade dos artefatos de empacotamento e deploy Google Cloud / Firebase (P1)."""

from __future__ import annotations

import json
import tomllib
import unittest
from pathlib import Path

import constituicao

RAIZ = Path(__file__).resolve().parents[1]


class DeployConfigTest(unittest.TestCase):
    def test_dockerfile_seguro_e_desacoplado_de_instance_local(self):
        texto = (RAIZ / 'Dockerfile').read_text(encoding='utf-8')
        self.assertIn('FROM python:3.12-slim', texto)
        self.assertIn('CONSTITUICAO_ENV=production', texto)
        self.assertIn('USER appuser', texto)
        self.assertIn('ENTRYPOINT ["/app/entrypoint_cloudrun.sh"]', texto)
        self.assertNotIn('COPY instance/', texto)
        self.assertIn('uv export --locked --no-dev', texto)
        self.assertIn('--require-hashes', texto)

    def test_entrypoint_cloudrun_tem_lf_e_fail_fast(self):
        bruto = (RAIZ / 'scripts/entrypoint_cloudrun.sh').read_bytes()
        self.assertNotIn(b'\r\n', bruto, 'entrypoint_cloudrun.sh deve usar finais de linha LF')
        texto = bruto.decode('utf-8')
        self.assertTrue(texto.startswith('#!/usr/bin/env sh\n'))
        self.assertIn('set -eu', texto)
        self.assertIn('constituicao.persistencia_gcs baixar', texto)
        self.assertIn('constituicao.wsgi:app', texto)
        self.assertIn('if [ ! -f "${DB_PATH}" ]', texto)

    def test_dockerignore_e_gcloudignore_protegem_segredos_e_dados_brutos(self):
        for nome in ('.dockerignore', '.gcloudignore'):
            linhas = {
                linha.strip()
                for linha in (RAIZ / nome).read_text(encoding='utf-8').splitlines()
                if linha.strip() and not linha.strip().startswith('#')
            }
            with self.subTest(arquivo=nome):
                self.assertIn('.env', linhas)
                self.assertIn('.env.*', linhas)
                self.assertIn('data/', linhas)
                self.assertIn('backups/', linhas)
        gcloud_linhas = {
            linha.strip()
            for linha in (RAIZ / '.gcloudignore').read_text(encoding='utf-8').splitlines()
        }
        self.assertIn('instance/', gcloud_linhas)

    def test_firebase_hosting_rewrites_para_cloud_run_sem_sobrescrever_cache(self):
        config = json.loads((RAIZ / 'firebase.json').read_text(encoding='utf-8'))
        hosting = config['hosting']
        self.assertEqual(hosting['public'], 'firebase-public')
        self.assertNotIn('headers', hosting)
        rewrites = hosting['rewrites']
        self.assertEqual(len(rewrites), 1)
        self.assertEqual(rewrites[0]['source'], '**')
        self.assertEqual(
            rewrites[0]['run'],
            {'serviceId': 'constituicao-e-o-supremo', 'region': 'southamerica-east1'},
        )
        # Nenhum arquivo estático público deve sombrear rotas dinâmicas do Flask
        public_dir = RAIZ / 'firebase-public'
        arquivos_publicos = [p.name for p in public_dir.iterdir() if not p.name.startswith('.')]
        self.assertEqual(arquivos_publicos, [])

    def test_firebaserc_example_valido_e_firebaserc_ignorado(self):
        exemplo = json.loads((RAIZ / '.firebaserc.example').read_text(encoding='utf-8'))
        self.assertIn('default', exemplo['projects'])
        gitignore = (RAIZ / '.gitignore').read_text(encoding='utf-8')
        self.assertIn('.firebaserc', gitignore)
        self.assertIn('backups/', gitignore)

    def test_scripts_gcp_presentes_com_controles_de_seguranca(self):
        setup = (RAIZ / 'scripts/setup_gcp.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('constituicao-run', setup)
        self.assertIn('--public-access-prevention', setup)
        self.assertIn('--uniform-bucket-level-access', setup)
        self.assertIn('--versioning', setup)
        self.assertIn('CONSTITUICAO_SECRET_KEY', setup)
        self.assertIn('CONSTITUICAO_REVISAO_TOKEN', setup)
        self.assertIn('roles/storage.objectAdmin', setup)
        self.assertIn('roles/secretmanager.secretAccessor', setup)

        publicar = (RAIZ / 'scripts/publicar_gcp.ps1').read_text(encoding='utf-8-sig')
        self.assertIn("'--max-instances', '1'", publicar)
        self.assertIn("'--memory', '1Gi'", publicar)
        self.assertIn('CONSTITUICAO_ENV=production', publicar)
        self.assertIn('CONSTITUICAO_GCS_BUCKET=', publicar)
        self.assertIn('https://constituicaoeosupremo.com.br', publicar)
        self.assertIn('/saude', publicar)
        self.assertIn('/robots.txt', publicar)
        self.assertIn('/sitemap.xml', publicar)
        self.assertIn('/revisao/entrar', publicar)
        self.assertIn("'--update-env-vars'", publicar)
        self.assertNotIn("'--set-env-vars'", publicar)
        self.assertIn('/planos', publicar)
        self.assertIn('/entrar', publicar)
        self.assertIn('/api/conta/me', publicar)

    def test_script_vigilancia_cloud_tem_lf_e_fluxo_completo(self):
        alvo = RAIZ / 'scripts/executar_vigilancia_cloud.sh'
        self.assertTrue(alvo.is_file(), 'scripts/executar_vigilancia_cloud.sh ausente')
        bruto = alvo.read_bytes()
        self.assertNotIn(b'\r\n', bruto, 'executar_vigilancia_cloud.sh deve usar finais LF')
        texto = bruto.decode('utf-8')
        self.assertTrue(texto.startswith('#!/usr/bin/env sh\n'))
        self.assertIn('set -eu', texto)
        self.assertIn('constituicao.persistencia_gcs baixar', texto)
        self.assertIn('constituicao.vigilancia', texto)
        self.assertIn('constituicao.persistencia_gcs enviar', texto)

        dockerfile = (RAIZ / 'Dockerfile').read_text(encoding='utf-8')
        self.assertIn('executar_vigilancia_cloud.sh', dockerfile)

        setup = (RAIZ / 'scripts/setup_gcp.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('cloudscheduler.googleapis.com', setup)

        publicar = (RAIZ / 'scripts/publicar_gcp.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('AtualizarJobVigilancia', publicar)

    def test_fundacao_firestore_rules_indexes_e_setup_saas_s0(self):
        rules = (RAIZ / 'firestore.rules').read_text(encoding='utf-8')
        self.assertIn("rules_version = '2';", rules)
        self.assertIn('allow write: if false;', rules)
        self.assertIn('match /stripe_eventos/{eventId}', rules)
        self.assertIn('match /explicacoes_ia/{cacheId}', rules)
        self.assertIn('match /{document=**}', rules)
        for subcolecao in (
            'favoritos',
            'notas',
            'alertas',
            'uso_ia',
            'marcacoes',
            'estudados',
            'cadernos',
            'trilhas_edital',
            'lacunas',
            'estudo_diario',
            'sessoes_estudo',
            'erros_treino',
            'tentativas_questoes',
            'flashcards',
            'sessoes_tutor',
            'discursivas',
        ):
            self.assertIn(f'match /{subcolecao}/{{', rules)

        indexes = json.loads((RAIZ / 'firestore.indexes.json').read_text(encoding='utf-8'))
        colecoes_idx = {idx['collectionGroup'] for idx in indexes['indexes']}
        self.assertTrue({'usuarios', 'stripe_eventos', 'explicacoes_ia'}.issubset(colecoes_idx))

        fb = json.loads((RAIZ / 'firebase.json').read_text(encoding='utf-8'))
        self.assertEqual(
            fb.get('firestore'),
            {'rules': 'firestore.rules', 'indexes': 'firestore.indexes.json'},
        )

        setup = (RAIZ / 'scripts/setup_gcp.ps1').read_text(encoding='utf-8-sig')
        self.assertIn('HabilitarSaaS', setup)
        self.assertIn('aiplatform.googleapis.com', setup)
        self.assertIn('firestore.googleapis.com', setup)
        self.assertIn('roles/datastore.user', setup)
        self.assertIn('roles/firebaseauth.admin', setup)
        self.assertIn('roles/aiplatform.user', setup)

    def test_versao_consistente_entre_pyproject_e_pacote(self):
        dados = tomllib.loads((RAIZ / 'pyproject.toml').read_text(encoding='utf-8'))
        self.assertEqual(dados['project']['version'], constituicao.__version__)


class DeployPeloGitHubTest(unittest.TestCase):
    def setUp(self):
        self.fluxo = (RAIZ / '.github/workflows/deploy.yml').read_text(encoding='utf-8')
        self.acesso = (RAIZ / 'scripts/setup_deploy_github.sh').read_text(encoding='utf-8')

    def test_so_publica_main_deste_repositorio_apos_ci_e_aprovacao(self):
        self.assertIn("workflow_run.conclusion == 'success'", self.fluxo)
        self.assertIn("workflow_run.event == 'push'", self.fluxo)
        self.assertIn('head_repository.id == github.event.repository.id', self.fluxo)
        self.assertIn('needs: conferir', self.fluxo)
        self.assertIn('name: producao', self.fluxo)

    def test_revisao_e_conferida_antes_de_receber_trafego(self):
        etapas = ('--no-traffic', 'verificar_publicacao.sh "$url"', 'update-traffic')
        posicoes = [self.fluxo.index(etapa) for etapa in etapas]
        self.assertEqual(posicoes, sorted(posicoes))

    def test_actions_fixadas_por_commit_e_sem_chave(self):
        for linha in self.fluxo.splitlines():
            if 'uses:' in linha:
                self.assertRegex(linha, r'@[0-9a-f]{40} # v')
        self.assertNotIn('credentials_json', self.fluxo)
        self.assertNotIn('secrets.', self.fluxo)

    def test_google_cloud_restringe_repositorio_ambiente_e_branch(self):
        for trecho in (
            'assertion.repository_id ==',
            "assertion.environment == 'producao'",
            "assertion.ref == 'refs/heads/main'",
        ):
            self.assertIn(trecho, self.acesso)
        self.assertNotIn('keys create', self.acesso)


if __name__ == '__main__':
    unittest.main()
