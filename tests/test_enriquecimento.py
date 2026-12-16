"""Testes de enriquecimento jurídico, migração v1->v2, link rot e backup/produção (E5)."""

from __future__ import annotations

import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from constituicao import SCHEMA_VERSION
from constituicao.backup import criar_backup, restaurar_backup
from constituicao.consultas import obter_timeline_dispositivo
from constituicao.db import (
    SchemaIncompativelError,
    conectar,
    extrair_marcos_emenda,
    migrar_banco,
)
from constituicao.enriquecimento_stf import (
    enriquecer_banco_com_espelhos,
    formatar_nome_ministro,
)
from constituicao.ingestao import ingerir_dados
from constituicao.persistencia_gcs import baixar_snapshot_gcs, enviar_snapshot_gcs
from constituicao.verificador_links import main as main_links
from constituicao.verificador_links import verificar_links_oficiais
from constituicao.web import criar_app
from test_ingestao import _payload_sintetico

RAIZ = Path(__file__).resolve().parents[1]
BANCO_LOCAL = RAIZ / 'instance' / 'cf-stf.sqlite3'


def _payload_com_emenda() -> dict:
    dados = _payload_sintetico()
    # Art. 1º, III com redação alterada por EC 103/2019 e julgados antes (2015) e depois (2025)
    dados['itens'][3]['texto'] = 'III — a dignidade da pessoa humana; (Redação da EC n. 103/2019)'
    return dados


class MarcosEmendaEMigracaoTest(unittest.TestCase):
    def test_extrair_marcos_emenda_multiplos_formatos(self):
        texto = (
            'Art. 40 — Regime próprio (Redação da EC n. 103/2019) '
            '(Incluído pela Emenda Constitucional nº 45/2004) '
            '(Alterado pela ECR 1/1994)'
        )
        marcos = extrair_marcos_emenda(texto)
        self.assertEqual([m['rotulo'] for m in marcos], ['ECR 1/1994', 'EC 45/2004', 'EC 103/2019'])
        self.assertEqual([m['acao'] for m in marcos], ['alterado', 'incluido', 'alterado'])

    def test_migracao_explicita_v1_para_v2_preserva_dados_e_extrai_marcos(self):
        with tempfile.TemporaryDirectory() as tmp:
            banco = Path(tmp) / 'legado-v1.sqlite3'
            ingerir_dados(_payload_com_emenda(), banco, ano_maximo=2026)

            # Simula banco legado v1 (remove tabelas v2 e rebaixa PRAGMA user_version = 1)
            raw = sqlite3.connect(banco)
            try:
                raw.execute('DROP TABLE marcos_emenda')
                raw.execute('DROP TABLE verificacao_links')
                raw.execute('PRAGMA user_version = 1')
                raw.commit()
            finally:
                raw.close()

            # Sem migração explícita, conectar() bloqueia com SchemaIncompativelError
            with (
                self.assertRaises(SchemaIncompativelError),
                conectar(banco, somente_leitura=True),
            ):
                pass

            # Migração explícita v1 -> v2
            de_v, para_v = migrar_banco(banco)
            self.assertEqual((de_v, para_v), (1, SCHEMA_VERSION))

            # Idempotência da migração
            self.assertEqual(migrar_banco(banco), (SCHEMA_VERSION, SCHEMA_VERSION))

            # Marcos de EC foram populados e aparecem na timeline
            tl = obter_timeline_dispositivo('item-7', caminho_banco=banco)
            self.assertEqual(len(tl['marcos_emenda']), 1)
            self.assertEqual(tl['marcos_emenda'][0]['rotulo'], 'EC 103/2019')
            self.assertEqual(tl['marcos_emenda'][0]['ano'], 2019)


class VerificadorLinksEBackupTest(unittest.TestCase):
    def test_verificador_links_marca_quebrado_sem_remover_referencia_historica(self):
        with tempfile.TemporaryDirectory() as tmp:
            banco = Path(tmp) / 'cf-stf.sqlite3'
            ingerir_dados(_payload_com_emenda(), banco, ano_maximo=2026)

            with conectar(banco, somente_leitura=True) as db:
                total_fontes_antes = int(
                    db.execute('SELECT COUNT(*) FROM fontes_julgado').fetchone()[0]
                )

            pausas: list[float] = []

            def verificador_simulado(
                url: str, _timeout: float
            ) -> tuple[str, int | None, str | None]:
                if 'sjur87237' in url:
                    return 'quebrado', 404, 'HTTP 404'
                if 'tema.asp' in url:
                    return 'erro', None, 'Timeout simulado'
                return 'ok', 200, None

            rel = verificar_links_oficiais(
                banco,
                limite=10,
                intervalo_segundos=0.25,
                verificador=verificador_simulado,
                dormir=pausas.append,
            )
            self.assertEqual(rel.verificados, total_fontes_antes)
            self.assertEqual(rel.quebrados, 1)
            self.assertEqual(rel.erros_transporte, 1)
            self.assertEqual(rel.ok, total_fontes_antes - 2)
            # Respeitou rate-limit entre requisições
            self.assertEqual(len(pausas), total_fontes_antes - 1)

            # Referência histórica permanece intacta em fontes_julgado
            with conectar(banco, somente_leitura=True) as db:
                total_fontes_depois = int(
                    db.execute('SELECT COUNT(*) FROM fontes_julgado').fetchone()[0]
                )
            self.assertEqual(total_fontes_depois, total_fontes_antes)

            # Timeline sinaliza `status_link='quebrado'` preservando a URL
            tl = obter_timeline_dispositivo('item-2', caminho_banco=banco)
            link_adi = tl['julgados'][0]['links'][0]
            self.assertEqual(link_adi['status_link'], 'quebrado')
            self.assertIn('sjur87237', link_adi['url'])

            # `--somente-pendentes` na 2ª rodada verifica 0 links
            buf = io.StringIO()
            with redirect_stdout(buf):
                cod = main_links(
                    ['--db', str(banco), '--somente-pendentes', '--intervalo', '0', '--json'],
                    verificador=verificador_simulado,
                )
            self.assertEqual(cod, 0)
            self.assertEqual(json.loads(buf.getvalue())['verificados'], 0)

    def test_backup_online_restauracao_checksum_e_saude_wsgi(self):
        with tempfile.TemporaryDirectory() as tmp:
            banco = Path(tmp) / 'origem.sqlite3'
            arq_backup = Path(tmp) / 'backups' / 'copia.sqlite3'
            banco_restaurado = Path(tmp) / 'restaurado.sqlite3'

            ingerir_dados(_payload_com_emenda(), banco, ano_maximo=2026)

            recibo = criar_backup(banco, arq_backup)
            self.assertTrue(arq_backup.is_file())
            self.assertTrue(arq_backup.with_suffix('.sqlite3.sha256').is_file())
            self.assertEqual(recibo.schema_version, SCHEMA_VERSION)

            rec_rest = restaurar_backup(arq_backup, banco_restaurado)
            self.assertEqual(rec_rest.sha256, recibo.sha256)

            app = criar_app({'TESTING': True, 'DB_PATH': banco_restaurado})
            r_saude = app.test_client().get('/saude')
            self.assertEqual(r_saude.status_code, 200)
            self.assertEqual(r_saude.get_json()['schema_version'], SCHEMA_VERSION)

            # Checksum adulterado deve impedir a restauração
            arq_backup.with_suffix('.sqlite3.sha256').write_text(
                '0' * 64 + '  copia.sqlite3\n', encoding='utf-8'
            )
            with self.assertRaises(ValueError):
                restaurar_backup(arq_backup, banco_restaurado)

    def test_persistencia_gcs_upload_download_e_primeiro_boot(self):
        with tempfile.TemporaryDirectory() as tmp:
            banco_origem = Path(tmp) / 'origem.sqlite3'
            banco_destino = Path(tmp) / 'destino.sqlite3'
            ingerir_dados(_payload_com_emenda(), banco_origem, ano_maximo=2026)

            armazenamento: dict[str, bytes] = {}

            def token_fake() -> str:
                return 'ya29.fake-token'

            def enviar_fake(
                url: str, dados: bytes, headers: dict[str, str], _timeout: float
            ) -> None:
                self.assertEqual(headers['Authorization'], 'Bearer ya29.fake-token')
                nome = url.split('name=', 1)[1]
                armazenamento[nome] = dados

            def baixar_fake(url: str, headers: dict[str, str], _timeout: float) -> bytes | None:
                self.assertEqual(headers['Authorization'], 'Bearer ya29.fake-token')
                nome = url.split('/o/', 1)[1].split('?', 1)[0]
                return armazenamento.get(nome)

            # Primeiro boot com bucket vazio retorna False sem erro
            self.assertFalse(
                baixar_snapshot_gcs(
                    bucket='meu-bucket',
                    objeto='producao/cf-stf.sqlite3',
                    destino=banco_destino,
                    obter_token=token_fake,
                    baixar=baixar_fake,
                )
            )

            # Upload envia .sqlite3 e .sha256
            sha = enviar_snapshot_gcs(
                bucket='meu-bucket',
                objeto='producao/cf-stf.sqlite3',
                origem=banco_origem,
                obter_token=token_fake,
                enviar=enviar_fake,
            )
            self.assertEqual(len(sha), 64)
            self.assertEqual(len(armazenamento), 2)

            # Download valida checksum + schema e restaura banco funcional
            self.assertTrue(
                baixar_snapshot_gcs(
                    bucket='meu-bucket',
                    objeto='producao/cf-stf.sqlite3',
                    destino=banco_destino,
                    obter_token=token_fake,
                    baixar=baixar_fake,
                )
            )
            tl = obter_timeline_dispositivo('item-7', caminho_banco=banco_destino)
            self.assertEqual(tl['marcos_emenda'][0]['rotulo'], 'EC 103/2019')

    def test_migracao_v3_para_v4_e_enriquecimento_espelhos_stf_s7_2(self):
        self.assertEqual(formatar_nome_ministro('CARLOS BRITTO'), 'Min. Carlos Britto')
        self.assertEqual(formatar_nome_ministro('CÁRMEN LÚCIA'), 'Min. Cármen Lúcia')
        self.assertEqual(formatar_nome_ministro('LUIZ EDSON FACHIN'), 'Min. Luiz Edson Fachin')
        self.assertEqual(formatar_nome_ministro('Min. Gilmar de Mendes'), 'Min. Gilmar de Mendes')

        with tempfile.TemporaryDirectory() as tmp:
            banco = Path(tmp) / 'v3.sqlite3'
            ingerir_dados(_payload_com_emenda(), banco, ano_maximo=2026)

            # Rebaixa para v3 sem a coluna relator_acordao (recria tabela ou remove via DROP COLUMN)
            raw = sqlite3.connect(banco)
            try:
                raw.execute('ALTER TABLE julgados DROP COLUMN relator_acordao')
                raw.execute('PRAGMA user_version = 3')
                # Anexa uma URL com sjur a um julgado existente e deixa outro sem data
                julgado_row = raw.execute(
                    """
                    SELECT id_canonico, titulo, data_julgamento
                    FROM julgados
                    ORDER BY id_canonico
                    LIMIT 1
                    """
                ).fetchone()
                julgado_id, titulo_j, data_j = julgado_row
                raw.execute(
                    """
                    INSERT OR IGNORE INTO fontes_julgado (
                        julgado_id, texto, rotulo, tipo_destino, url
                    )
                    VALUES (?, ?, 'Espelho do acórdão', 'espelho_do_acordao',
                            'https://jurisprudencia.stf.jus.br/pages/search/sjur999111/false')
                    """,
                    (julgado_id, titulo_j),
                )
                raw.execute(
                    """
                    UPDATE julgados
                    SET relator = 'Min. Marco Aurélio',
                        data_julgamento = NULL,
                        data_publicacao = NULL
                    WHERE id_canonico = ?
                    """,
                    (julgado_id,),
                )
                raw.commit()
            finally:
                raw.close()

            with self.assertRaises(SchemaIncompativelError), conectar(banco, somente_leitura=True):
                pass

            de_v, para_v = migrar_banco(banco)
            self.assertEqual((de_v, para_v), (3, SCHEMA_VERSION))

            arq_espelhos = Path(tmp) / 'espelhos.json'
            arq_espelhos.write_text(
                json.dumps(
                    {
                        'documentos': {
                            'sjur999111': {
                                'id': 'sjur999111',
                                'titulo': titulo_j,
                                'processo_codigo_completo': titulo_j,
                                'relator_processo_nome': 'MARCO AURÉLIO',
                                'relator_acordao_nome': 'CARLOS BRITTO',
                                'julgamento_data': data_j or '2020-05-14',
                                'publicacao_data': '2020-06-20',
                                'acompanhamento_processual_url': 'https://portal.stf.jus.br/processos/listarProcessos.asp?numeroProcesso=1000&classe=ADI',
                                'inteiro_teor_url': 'https://portal.stf.jus.br/jurisprudencia/obterInteiroTeor.asp?numero=1000&classe=ADI',
                            }
                        }
                    },
                    ensure_ascii=False,
                ),
                encoding='utf-8',
            )

            res1 = enriquecer_banco_com_espelhos(banco, caminho_espelhos=arq_espelhos)
            self.assertEqual(res1['julgados_casados'], 1)
            self.assertEqual(res1['redatores_atualizados'], 1)
            self.assertEqual(res1['datas_julgamento_recuperadas'], 1)
            self.assertEqual(res1['datas_publicacao_recuperadas'], 1)
            self.assertEqual(res1['links_acompanhamento_inseridos'], 1)

            # Segunda execução é 100% idempotente
            res2 = enriquecer_banco_com_espelhos(banco, caminho_espelhos=arq_espelhos)
            self.assertEqual(res2['redatores_atualizados'], 0)
            self.assertEqual(res2['links_acompanhamento_inseridos'], 0)
            self.assertEqual(res2['links_inteiro_teor_inseridos'], 0)

            # Verifica exposição na timeline (API e filtro por redator) e no SSR
            with conectar(banco, somente_leitura=True) as db:
                disp_row = db.execute(
                    """
                    SELECT d.id, d.slug
                    FROM vinculos v
                    JOIN dispositivos d ON d.id = v.dispositivo_id
                    WHERE v.julgado_id = ?
                    LIMIT 1
                    """,
                    (julgado_id,),
                ).fetchone()
            tl = obter_timeline_dispositivo(
                disp_row['id'], relator='Carlos Britto', caminho_banco=banco
            )
            self.assertIsNotNone(tl)
            j_encontrado = next(j for j in tl['julgados'] if j['julgado_id'] == julgado_id)
            self.assertEqual(j_encontrado['relator_acordao'], 'Min. Carlos Britto')
            self.assertTrue(
                any(lk['tipo_destino'] == 'andamento_processual' for lk in j_encontrado['links'])
            )

            app = criar_app({'TESTING': True, 'DB_PATH': banco})
            r_ssr = app.test_client().get(f'/cf/{disp_row["slug"]}?julgado={julgado_id}')
            self.assertEqual(r_ssr.status_code, 200)
            html_ssr = r_ssr.get_data(as_text=True)
            self.assertIn('Redator p/ o acórdão', html_ssr)
            self.assertIn('Min. Carlos Britto', html_ssr)
            self.assertIn('Acompanhamento processual', html_ssr)


@unittest.skipUnless(
    BANCO_LOCAL.is_file(),
    'Banco local instance/cf-stf.sqlite3 ausente (esperado no CI sem captura bruta).',
)
class EnriquecimentoBaseCompletaLocalTest(unittest.TestCase):
    def test_marcos_de_emenda_na_cf88_real(self):
        with conectar(BANCO_LOCAL, somente_leitura=True) as db:
            total_marcos = int(db.execute('SELECT COUNT(*) FROM marcos_emenda').fetchone()[0])
            ec103 = int(
                db.execute(
                    "SELECT COUNT(*) FROM marcos_emenda WHERE rotulo = 'EC 103/2019'"
                ).fetchone()[0]
            )
        self.assertGreater(total_marcos, 1700)
        self.assertGreater(ec103, 10)

        # Art. 6º (item-136) tem Redação da EC 90/2015 e julgados antes e depois de 2015
        tl_art6 = obter_timeline_dispositivo('item-136', limit=30, caminho_banco=BANCO_LOCAL)
        self.assertTrue(any(m['rotulo'] == 'EC 90/2015' for m in tl_art6['marcos_emenda']))


if __name__ == '__main__':
    unittest.main()
