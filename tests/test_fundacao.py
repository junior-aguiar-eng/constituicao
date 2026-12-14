"""Testes de integridade da fundação, governança e documentação do repositório."""

import re
import unittest
from pathlib import Path

import constituicao

RAIZ = Path(__file__).resolve().parents[1]
LINK_MD = re.compile(r'\[[^\]]+\]\(([^)]+)\)')


class FundacaoTest(unittest.TestCase):
    def test_metadados_do_pacote(self):
        self.assertRegex(constituicao.__version__, r'^\d+\.\d+\.\d+$')
        self.assertIsInstance(constituicao.SCHEMA_VERSION, int)
        self.assertGreaterEqual(constituicao.SCHEMA_VERSION, 1)

    def test_arquivos_de_governanca_obrigatorios_existem(self):
        obrigatorios = (
            'AGENTS.md',
            'CLAUDE.md',
            'CONTRIBUTING.md',
            'LICENSE',
            'README.md',
            'pyproject.toml',
            '.gitignore',
            '.editorconfig',
            '.github/CODEOWNERS',
            '.github/pull_request_template.md',
            '.github/workflows/ci.yml',
            'docs/ESCOPO_APROVADO.md',
            'docs/PLANO.md',
            'docs/PROGRESSO.md',
            'docs/ARQUITETURA.md',
            'docs/GOVERNANCA.md',
            'docs/adr/README.md',
            'docs/prototipo/constituicao-timeline.html',
        )
        for relativo in obrigatorios:
            with self.subTest(arquivo=relativo):
                self.assertTrue((RAIZ / relativo).is_file(), f'Ausente: {relativo}')

    def test_links_locais_da_documentacao_sao_validos(self):
        arquivos = [
            RAIZ / 'README.md',
            RAIZ / 'AGENTS.md',
            RAIZ / 'CLAUDE.md',
            RAIZ / 'CONTRIBUTING.md',
            *sorted((RAIZ / 'docs').rglob('*.md')),
        ]
        for arquivo in arquivos:
            texto = arquivo.read_text(encoding='utf-8')
            for alvo in LINK_MD.findall(texto):
                if alvo.startswith(('http://', 'https://', '#', 'mailto:')):
                    continue
                caminho = alvo.split('#', 1)[0]
                if not caminho:
                    continue
                destino = (arquivo.parent / caminho).resolve()
                with self.subTest(origem=arquivo.relative_to(RAIZ), link=alvo):
                    self.assertTrue(destino.exists(), f'Link quebrado em {arquivo}: {alvo}')

    def test_prototipo_aprovado_preserva_identidade_e_limpeza_visual(self):
        html = (RAIZ / 'docs/prototipo/constituicao-timeline.html').read_text(encoding='utf-8')
        self.assertIn('Constituição e o Supremo', html)
        self.assertIn('Quer seguir para o próximo título?', html)
        self.assertNotIn('tl-ano-no', html)
        self.assertNotIn("class: 'marcador'", html)


if __name__ == '__main__':
    unittest.main()
