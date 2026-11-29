"""verificar_pc.py: relatorio do PC (sem CATIA e sem rodar a suite dentro da suite)."""
import contextlib
import io
import logging
import shutil
import tempfile
import unittest
from pathlib import Path

import verificar_pc

try:
    import openpyxl
except ImportError:   # pragma: no cover
    openpyxl = None


class TesteVerificarPC(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ciclopn_verif_"))

    def tearDown(self):
        logger = logging.getLogger("ciclopn")
        for h in list(logger.handlers):
            if not isinstance(h, logging.NullHandler):
                logger.removeHandler(h)
                h.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def rodar(self, pasta_crf):
        with contextlib.redirect_stdout(io.StringIO()):
            return verificar_pc.verificar(self.tmp, pasta_crf, com_catia=False, rodar_testes=False)

    def test_sem_crf_avisa_onde_colocar_e_grava_o_relatorio(self):
        texto = self.rodar(self.tmp / "crf")
        self.assertIn("1. AMBIENTE", texto)
        self.assertIn("Nenhum CRF em", texto)
        self.assertEqual((self.tmp / "relatorio_pc.txt").read_text(encoding="utf-8"), texto)

    @unittest.skipIf(openpyxl is None, "openpyxl nao instalado")
    def test_le_cada_crf_da_pasta(self):
        pasta = self.tmp / "crf"
        pasta.mkdir()
        livro = openpyxl.Workbook()
        aba = livro.active
        aba.title = "Design Impact"
        aba.append(["AFFECTED P/N", "P/N REVISION AFFECTED", "NEW P/N OR REVISION", "P/N NEW REVISION"])
        aba.append(["A-1", "NC", "A-2", "NC"])
        livro.save(pasta / "crf_teste.xlsx")
        (pasta / "nao_e_crf.txt").write_text("ignorar", encoding="utf-8")
        texto = self.rodar(pasta)
        self.assertIn("4.1 CRF crf_teste.xlsx", texto)
        self.assertIn("cabecalho na linha 1", texto)
        self.assertIn("Pedido: reidentificacao A-1 -> A-2", texto)
        self.assertNotIn("nao_e_crf", texto)

    def test_erro_inesperado_aparece_no_relatorio_sem_parar(self):
        texto = verificar_pc._capturar(lambda: 1 / 0)
        self.assertIn("ERRO INESPERADO", texto)
        self.assertIn("ZeroDivisionError", texto)


if __name__ == "__main__":
    unittest.main()
