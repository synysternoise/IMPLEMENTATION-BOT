"""Leitura do CRF (Fase 2) em todos os formatos aceitos."""
import tempfile
import unittest
from pathlib import Path

from ciclopn.config import Config
from ciclopn.crf import ErroCRF, ler_crf, normalizar
from ciclopn.modelos import REIDENTIFICACAO, REVISAO


def _tem(modulo: str) -> bool:
    try:
        __import__(modulo)
        return True
    except ImportError:
        return False


class TesteCRF(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.pasta = Path(self._dir.name)
        self.config = Config({})

    def tearDown(self):
        self._dir.cleanup()

    def _txt(self, conteudo: str, nome="crf.txt") -> Path:
        p = self.pasta / nome
        p.write_text(conteudo, encoding="utf-8")
        return p

    # texto e CSV
    def test_reidentificacao_em_texto_com_dois_pontos(self):
        p = self._txt("CHANGE REQUEST FORM\nPN antigo: 1234-567\nPN novo: 1234-890\nTipo de mudança: Reidentificação\n")
        pedido = ler_crf(p, self.config)
        self.assertEqual((pedido.pn_antigo, pedido.pn_novo, pedido.tipo), ("1234-567", "1234-890", REIDENTIFICACAO))

    def test_revisao_sem_pn_novo_usa_o_mesmo_pn(self):
        pedido = ler_crf(self._txt("PN atual: AB.100\nTipo de alteração: Revisão\n"), self.config)
        self.assertEqual((pedido.pn_novo, pedido.tipo), ("AB.100", REVISAO))

    def test_csv_com_rotulo_e_valor_na_celula_ao_lado(self):
        p = self._txt("Campo;Valor\nPN Antigo;X-1\nPN Novo;X-2\nTipo de Mudanca;REID\n", "crf.csv")
        self.assertEqual(ler_crf(p, self.config).pn_novo, "X-2")

    def test_csv_com_valor_na_linha_de_baixo(self):
        p = self._txt("PN Antigo;PN Novo;Tipo de Mudanca\nX-1;X-2;Reidentificacao\n", "crf.csv")
        pedido = ler_crf(p, self.config)
        self.assertEqual((pedido.pn_antigo, pedido.pn_novo), ("X-1", "X-2"))

    # erros
    def test_reidentificacao_sem_pn_novo_e_recusada(self):
        with self.assertRaisesRegex(ErroCRF, "sem PN novo"):
            ler_crf(self._txt("PN antigo: A1\nTipo: Reidentificacao\n"), self.config)

    def test_revisao_com_pn_diferente_e_recusada(self):
        with self.assertRaisesRegex(ErroCRF, "confira o tipo"):
            ler_crf(self._txt("PN antigo: A1\nPN novo: A2\nTipo: Revisao\n"), self.config)

    def test_tipo_desconhecido_e_recusado(self):
        with self.assertRaisesRegex(ErroCRF, "nao reconhecido"):
            ler_crf(self._txt("PN antigo: A1\nTipo de mudanca: Cancelamento\n"), self.config)

    def test_sem_pn_antigo_e_recusado(self):
        with self.assertRaisesRegex(ErroCRF, "nao achei o PN antigo"):
            ler_crf(self._txt("Tipo de mudanca: Revisao\n"), self.config)

    def test_varios_pns_sao_recusados(self):
        with self.assertRaisesRegex(ErroCRF, "mais de um PN"):
            ler_crf(self._txt("PN antigo: A1\nPN antigo: A9\nTipo: Revisao\n"), self.config)

    def test_pn_com_caractere_invalido_e_recusado(self):
        with self.assertRaisesRegex(ErroCRF, "invalido"):
            ler_crf(self._txt("PN antigo: A 1/2\nTipo: Revisao\n"), self.config)

    def test_formato_nao_suportado(self):
        with self.assertRaisesRegex(ErroCRF, "nao suportado"):
            ler_crf(self._txt("x", "crf.odt"), self.config)

    def test_rotulos_configuraveis(self):
        config = Config({"CRF_ROTULO_PN_ANTIGO": "Codigo atual", "CRF_ROTULO_TIPO": "Natureza"})
        pedido = ler_crf(self._txt("Código atual: K-77\nNatureza: Revisão\n"), config)
        self.assertEqual(pedido.pn_antigo, "K-77")

    def test_normalizar(self):
        self.assertEqual(normalizar("  Tipo de Mudança: "), "TIPO DE MUDANCA")

    # Excel, Word e PDF
    @unittest.skipUnless(_tem("openpyxl"), "openpyxl nao instalado")
    def test_excel(self):
        import openpyxl
        livro = openpyxl.Workbook()
        aba = livro.active
        aba["A1"], aba["B1"] = "CHANGE REQUEST FORM", None
        aba["A3"], aba["C3"] = "PN Antigo", "777-1"      # valor duas colunas a direita
        aba["A4"], aba["C4"] = "PN Novo", "777-2"
        aba["A5"], aba["C5"] = "Tipo de Mudança", "Reidentificação"
        p = self.pasta / "crf.xlsx"
        livro.save(p)
        pedido = ler_crf(p, self.config)
        self.assertEqual((pedido.pn_antigo, pedido.pn_novo, pedido.tipo), ("777-1", "777-2", REIDENTIFICACAO))

    @unittest.skipUnless(_tem("docx"), "python-docx nao instalado")
    def test_word_com_tabela(self):
        import docx
        documento = docx.Document()
        documento.add_paragraph("Change Request Form 42")
        tabela = documento.add_table(rows=3, cols=2)
        for i, (rotulo, valor) in enumerate([("PN antigo", "W-1"), ("PN novo", "W-2"), ("Tipo de mudança", "REID")]):
            tabela.cell(i, 0).text, tabela.cell(i, 1).text = rotulo, valor
        p = self.pasta / "crf.docx"
        documento.save(p)
        self.assertEqual(ler_crf(p, self.config).pn_novo, "W-2")

    @unittest.skipUnless(_tem("pdfplumber") and _tem("reportlab"), "pdfplumber/reportlab nao instalados")
    def test_pdf(self):
        from reportlab.pdfgen import canvas
        p = self.pasta / "crf.pdf"
        c = canvas.Canvas(str(p))
        c.drawString(72, 750, "CHANGE REQUEST FORM")
        c.drawString(72, 720, "PN antigo: P-10")
        c.drawString(72, 700, "PN novo: P-20")
        c.drawString(72, 680, "Tipo de mudanca: Reidentificacao")
        c.save()
        pedido = ler_crf(p, self.config)
        self.assertEqual((pedido.pn_antigo, pedido.pn_novo), ("P-10", "P-20"))


if __name__ == "__main__":
    unittest.main()
