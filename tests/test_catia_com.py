"""CatiaCOM com objetos COM falsos: so a logica em volta das chamadas ao CATIA (roda sem CATIA)."""
import shutil
import tempfile
import unittest
from pathlib import Path

from ciclopn.catia.base import ErroCatia
from ciclopn.catia.com import CatiaCOM


class AppCOM(object):
    DisplayFileAlerts = True


class DocumentoCOM(object):
    """Imita um Document do CATIA. grava=False imita o R20: aceita o comando e nao grava nada."""

    def __init__(self, caminho, grava=True, somente_leitura=False, erro=None):
        self.FullName = str(caminho)
        self.ReadOnly = somente_leitura
        self.grava, self.erro = grava, erro
        self.chamadas = []

    def Save(self):
        self.chamadas.append(("Save",))

    def SaveAs(self, caminho):
        self.chamadas.append(("SaveAs", caminho))
        if self.erro:
            raise RuntimeError(self.erro)
        if self.grava:
            Path(caminho).write_text("conteudo gravado pelo CATIA", encoding="utf-8")


class TesteSalvar(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ciclopn_com_"))
        self.arquivo = self.tmp / "PN2000_A.CATPart"
        self.arquivo.write_text("original", encoding="utf-8")
        self.catia = CatiaCOM(app=AppCOM())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_desliga_alertas_ao_conectar(self):
        self.assertFalse(self.catia.app.DisplayFileAlerts)

    def test_grava_com_saveas_no_mesmo_caminho(self):
        doc = DocumentoCOM(self.arquivo)
        self.catia.salvar(doc)
        self.assertEqual(doc.chamadas, [("SaveAs", str(self.arquivo))])
        self.assertEqual(self.arquivo.read_text(encoding="utf-8"), "conteudo gravado pelo CATIA")

    def test_arquivo_inalterado_depois_de_salvar_e_erro(self):
        with self.assertRaises(ErroCatia) as ctx:
            self.catia.salvar(DocumentoCOM(self.arquivo, grava=False))
        self.assertIn("nao regravou", str(ctx.exception))

    def test_somente_leitura_nao_tenta_salvar(self):
        doc = DocumentoCOM(self.arquivo, somente_leitura=True)
        with self.assertRaises(ErroCatia):
            self.catia.salvar(doc)
        self.assertEqual(doc.chamadas, [])

    def test_erro_do_catia_vira_errocatia(self):
        with self.assertRaises(ErroCatia) as ctx:
            self.catia.salvar(DocumentoCOM(self.arquivo, erro="disco cheio"))
        self.assertIn("disco cheio", str(ctx.exception))


class TesteArquivoDoComponente(unittest.TestCase):
    def test_le_o_arquivo_da_referencia(self):
        class Doc(object):
            FullName = r"C:\v\PN2000_A.CATPart"

        class Ref(object):
            Parent = Doc()

        class Instancia(object):
            ReferenceProduct = Ref()

        self.assertEqual(CatiaCOM._arquivo_do_componente(Instancia()), r"C:\v\PN2000_A.CATPart")

    def test_sem_referencia_devolve_none(self):
        self.assertIsNone(CatiaCOM._arquivo_do_componente(object()))


if __name__ == "__main__":
    unittest.main()


class DocsCOM(object):
    def __init__(self, docs):
        self.docs = docs
        self.Count = len(docs)

    def Item(self, i):
        return self.docs[i - 1]


class TesteSessao(unittest.TestCase):
    def doc(self, caminho, salvo=True):
        d = DocumentoCOM(caminho)
        d.Name = Path(caminho).name
        d.Saved = salvo
        return d

    def catia(self, docs):
        app = AppCOM()
        app.Documents = DocsCOM(docs)
        return CatiaCOM(app=app)

    def test_componente_da_troca_aberto_de_outra_pasta_ou_modificado_para(self):
        alvo = Path("C:/Work/P-2.CATPart")
        with self.assertRaisesRegex(ErroCatia, "outra pasta"):
            self.catia([self.doc("C:/Outra/P-2.CATPart")])._conferir_sessao(alvo)
        with self.assertRaisesRegex(ErroCatia, "modificado"):
            self.catia([self.doc(str(alvo), salvo=False)])._conferir_sessao(alvo)
        self.catia([self.doc(str(alvo)), self.doc("C:/Outra/X.CATPart")])._conferir_sessao(alvo)   # ok
