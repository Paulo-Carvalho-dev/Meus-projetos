from contextlib import closing
import csv
import gc
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

import main as pipeline_main
from src import config, db, ingest, resolver


AMOSTRA_MD = """| id | identificador | sistema | data | cliente | valor | status |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | BR-SP-2024/000123-A | ERP | 2024-01-10 | Acme | R$ 1.000,00 | ATIVO |
| 2 | br_sp_2024_123a | CRM | 2024-01-11 | Acme | R$ 1.000,00 | ATIVO |
| 3 | BR-MS-2024/000045 | ERP | 2024-02-01 | Alpha | 500,00 | ATIVO |
| 4 | BRMS2024000045 | CRM | 2024-02-02 | Beta | 900,00 | ATIVO |
| 5 | BR-SP-2031/000001 | ERP | 2024-03-01 | Gamma | 100,00 | ATIVO |
| 6 | None | ERP | 2024-03-02 | Delta | null | INATIVO |
"""


def _patch_md_paths(md_path: Path) -> dict[tuple[object, str], object]:
    """Atualiza qualquer constante de caminho de arquivo em config e ingest."""
    candidatos = (
        "DADOS_BRUTOS_PATH",
        "ARQUIVO_MD_PATH",
        "MARKDOWN_PATH",
        "INPUT_MD_PATH",
        "CAMINHO_DADOS_BRUTOS",
    )
    originais: dict[tuple[object, str], object] = {}
    for modulo in (config, ingest):
        for nome in candidatos:
            if hasattr(modulo, nome):
                originais[(modulo, nome)] = getattr(modulo, nome)
                setattr(modulo, nome, md_path)
    return originais


class TestPipelineIntegracao(unittest.TestCase):
    def setUp(self) -> None:
        self._temp_ctx = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self._tmp_dir = Path(self._temp_ctx.name)
        self.db_path = self._tmp_dir / "teste.db"
        self.md_path = self._tmp_dir / "amostra.md"
        self.out_dir = self._tmp_dir / "output"
        self.md_path.write_text(AMOSTRA_MD, encoding="utf-8")

        self._orig_db_path = getattr(config, "DB_PATH", None)
        self._orig_md_attrs = _patch_md_paths(self.md_path)

        self._orig_db_get_conn = db.get_connection
        self._orig_ingest_get_conn = ingest.get_connection
        self._orig_resolver_get_conn = resolver.get_connection
        self._orig_main_get_conn = pipeline_main.get_connection

        conexoes_abertas: list[sqlite3.Connection] = []
        self._conexoes_abertas = conexoes_abertas
        db_path = self.db_path

        def _get_conn_temp(db_path_arg=None):
            _ = db_path_arg
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            conexoes_abertas.append(conn)
            return conn

        config.DB_PATH = self.db_path
        db.get_connection = _get_conn_temp
        ingest.get_connection = _get_conn_temp
        resolver.get_connection = _get_conn_temp
        pipeline_main.get_connection = _get_conn_temp

    def tearDown(self) -> None:
        for conn in self._conexoes_abertas:
            try:
                conn.close()
            except Exception:
                pass
        self._conexoes_abertas.clear()

        db.get_connection = self._orig_db_get_conn
        ingest.get_connection = self._orig_ingest_get_conn
        resolver.get_connection = self._orig_resolver_get_conn
        pipeline_main.get_connection = self._orig_main_get_conn

        if self._orig_db_path is not None:
            config.DB_PATH = self._orig_db_path

        for (modulo, nome), valor in self._orig_md_attrs.items():
            setattr(modulo, nome, valor)

        gc.collect()
        self._temp_ctx.cleanup()

    def test_ingestao_idempotente_resolucao_e_relatorios(self) -> None:
        with warnings_silenciados():
            db.init_db()

            res_ing_1 = ingest.ingerir_dados_brutos()
            res_ing_2 = ingest.ingerir_dados_brutos()

            self.assertGreater(res_ing_1["inseridos"], 0)
            self.assertEqual(res_ing_2["inseridos"], 0)

            res_res = resolver.resolver_identificadores(ano_referencia=2026)
            self.assertEqual(res_res["total_originais"], res_res["vinculos_criados"])
            self.assertGreaterEqual(res_res["entidades_em_conflito"], 1)

            arquivos = pipeline_main.gerar_relatorios(res_ing_2, res_res, self.out_dir)

            with closing(pipeline_main.get_connection()) as conn:
                total_orig = conn.execute("SELECT COUNT(*) FROM registro_original").fetchone()[0]
                total_vinc = conn.execute("SELECT COUNT(*) FROM vinculo_identificador").fetchone()[0]
                self.assertEqual(total_orig, total_vinc)

            resumo = json.loads(Path(arquivos["resumo_json"]).read_text(encoding="utf-8"))
            self.assertTrue(resumo["integridade_vinculos_ok"])

            with Path(arquivos["entidades_csv"]).open(encoding="utf-8", newline="") as f:
                entidades = list(csv.DictReader(f))
            self.assertGreater(len(entidades), 0)

            with Path(arquivos["fila_csv"]).open(encoding="utf-8", newline="") as f:
                fila = list(csv.DictReader(f))
            self.assertGreater(len(fila), 0)


class warnings_silenciados:
    def __enter__(self):
        import warnings

        self._ctx = warnings.catch_warnings()
        self._ctx.__enter__()
        warnings.simplefilter("ignore", ResourceWarning)

    def __exit__(self, exc_type, exc_val, exc_tb):
        return self._ctx.__exit__(exc_type, exc_val, exc_tb)


if __name__ == "__main__":
    unittest.main()