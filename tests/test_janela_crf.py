"""Janela da ferramenta Preencher CRF: tabela, botoes, trabalho em segundo plano e erros na propria janela.

Usa o SmarTeam falso de test_preencher_crf. Pula se nao houver tela (tkinter sem display).
"""
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from ciclopn import janela_crf
from ciclopn import preencher_crf as preencher
from ciclopn.config import Config
from ciclopn.erros import ErroCicloPN

from .test_preencher_crf import LINHAS, Meta, Store, grade

try:
    import tkinter
    _raiz = tkinter.Tk()
    _raiz.destroy()
    TEM_TELA = True
except Exception:   # pragma: no cover
    TEM_TELA = False


@unittest.skipUnless(TEM_TELA, "sem tela para o tkinter")
class TesteJanela(unittest.TestCase):
    def setUp(self):
        import csv
        self.pasta = Path(tempfile.mkdtemp(prefix="ciclopn_janela_"))
        (self.pasta / "crf").mkdir()
        self.crf = self.pasta / "crf" / "crf_teste.xlsb"   # o leitor e trocado: so o nome importa
        self.csv = self.pasta / "crf_teste.csv"
        with open(str(self.csv), "w", encoding="utf-8", newline="") as f:
            csv.writer(f, delimiter=";").writerows(grade(LINHAS))
        self.crf.write_bytes(b"crf")
        self.config = Config({}, raiz=self.pasta)
        self.raiz = tkinter.Tk()
        self.raiz.withdraw()
        self.threads = []
        self.gravados = []
        self.bloqueio = threading.Event()
        self.bloqueio.set()
        dialogos = mock.patch("tkinter.messagebox.showerror", side_effect=AssertionError("caixa de dialogo"))
        dialogos.start()
        self.addCleanup(dialogos.stop)

    def tearDown(self):
        self.raiz.destroy()
        shutil.rmtree(str(self.pasta), ignore_errors=True)

    def ensaiar(self, config, arquivo, anotar):
        self.threads.append(threading.current_thread() is not threading.main_thread())
        self.bloqueio.wait(5)
        return preencher.ensaiar(config, self.csv, anotar, conexao=(Store(), Meta()))

    def gravar(self, config, resultado, valores, anotar):
        self.gravados.append(valores)
        anotar("etapa: copia")
        return self.pasta / "preencher_crf" / "copia.xlsb"

    def janela(self, **kw):
        kw.setdefault("ensaiar", self.ensaiar)
        kw.setdefault("gravar", self.gravar)
        return janela_crf.JanelaCRF(self.raiz, self.config, **kw)

    def esperar(self, janela):
        limite = time.time() + 10
        while janela.ocupado and time.time() < limite:
            self.raiz.update()
            time.sleep(0.01)
        self.raiz.update()
        self.assertFalse(janela.ocupado)

    def test_crf_da_pasta_vem_escolhida(self):
        self.assertEqual(self.janela().arquivo.get(), str(self.crf))

    def test_pesquisa_em_segundo_plano_mostra_a_tabela_e_libera_a_copia(self):
        janela = self.janela()
        self.assertEqual(str(janela.bt_gravar["state"]), "disabled")
        self.bloqueio.clear()
        janela.pesquisar()
        self.raiz.update()
        self.assertTrue(janela.ocupado)                       # a janela segue respondendo durante a consulta
        self.assertEqual(str(janela.bt_pesquisar["state"]), "disabled")
        self.bloqueio.set()
        self.esperar(janela)
        self.assertEqual(self.threads, [True])
        linhas = [janela.tabela.item(i, "values") for i in janela.tabela.get_children()]
        self.assertEqual(len(linhas), 5)
        self.assertEqual(linhas[0][:7], ("9", "H-1000", "3D rev C (classe 687)", "BRACKET", preencher.CRF_VAZIO,
                                         "IN", preencher.CRF_VAZIO))
        self.assertEqual(janela.tabela.item(janela.tabela.get_children()[0], "tags"), (preencher.CRF_VAZIO,))
        self.assertEqual(str(janela.bt_gravar["state"]), "normal")
        self.assertEqual(janela.contagem.get(), "Vai preencher 3 celula(s)")
        janela.fora_do_ciclo.set(False)
        janela._atualizar_contagem()
        self.assertEqual(janela.contagem.get(), "Vai preencher 2 celula(s)")
        registro = janela.registro.get("1.0", "end")
        self.assertIn("etapa: pesquisa", registro)
        self.assertNotIn("linha 9:", registro)                # as linhas por PN ficam so na tabela
        self.assertIn("Resumo: 5 linha(s)", janela.status.get())

        janela.gerar_copia()
        self.esperar(janela)
        self.assertEqual(self.gravados, [[(9, 16, "BRACKET"), (9, 7, "IN")]])
        self.assertIn("copia.xlsb", janela.status.get())
        self.assertIn("etapa: copia", janela.registro.get("1.0", "end"))

    def test_erro_aparece_na_janela_sem_caixa_de_dialogo(self):
        def falha(config, arquivo, anotar):
            raise ErroCicloPN("nao conectei no SmarTeam")
        janela = self.janela(ensaiar=falha)
        janela.pesquisar()
        self.esperar(janela)
        self.assertEqual(janela.status.get(), "ERRO: nao conectei no SmarTeam")
        self.assertIn("ERRO: nao conectei no SmarTeam", janela.registro.get("1.0", "end"))
        self.assertEqual(str(janela.bt_gravar["state"]), "disabled")
        self.assertEqual(str(janela.bt_pesquisar["state"]), "normal")

    def test_erro_inesperado_tambem_aparece(self):
        def quebra(config, arquivo, anotar):
            raise KeyError("x")
        janela = self.janela(ensaiar=quebra)
        janela.pesquisar()
        self.esperar(janela)
        self.assertIn("erro inesperado: KeyError", janela.status.get())

    def test_sem_arquivo_avisa(self):
        janela = self.janela()
        janela.arquivo.set("")
        janela.pesquisar()
        self.assertFalse(janela.ocupado)
        self.assertIn("Escolha o arquivo", janela.status.get())


if __name__ == "__main__":
    unittest.main()
