"""verificar.py: conferencia da copia dos arquivos e leitura do CRF (roda sem CATIA)."""
import contextlib
import io
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import verificar

try:
    import openpyxl
except ImportError:   # pragma: no cover
    openpyxl = None


class TesteManifesto(unittest.TestCase):
    def test_manifesto_bate_com_os_arquivos_do_repositorio(self):
        # Falha se um arquivo do passo mudou e o MANIFESTO nao foi gerado de novo (--manifesto)
        self.assertEqual(verificar.conferir_arquivos(), [])

    def test_assinatura_ignora_o_que_o_editor_muda_ao_salvar(self):
        original = b"linha 1\nlinha 2\n"
        self.assertEqual(verificar.assinatura(original), verificar.assinatura(b"\xef\xbb\xbflinha 1  \r\nlinha 2\r\n\r\n"))
        self.assertNotEqual(verificar.assinatura(original), verificar.assinatura(b"linha 1\nlinha 3\n"))


class TesteCopia(unittest.TestCase):
    """Simula a pasta do PC da empresa, com arquivos faltando, fora do lugar ou colados errado."""

    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp(prefix="ciclopn_copia_"))
        for relativo in verificar.MANIFESTO:
            destino = self.pasta / relativo
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(Path(verificar.AQUI) / relativo, destino)

    def tearDown(self):
        shutil.rmtree(self.pasta, ignore_errors=True)

    def conferir(self):
        with mock.patch.object(verificar, "AQUI", str(self.pasta)):
            return verificar.conferir_arquivos()

    def test_copia_certa_mesmo_com_fim_de_linha_do_windows(self):
        arquivo = self.pasta / "ciclopn" / "erros.py"
        arquivo.write_bytes(arquivo.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(self.conferir(), [])

    def test_arquivo_faltando_mostra_o_link_para_colar(self):
        (self.pasta / "ciclopn" / "crf.py").unlink()
        problemas = self.conferir()
        self.assertEqual(len(problemas), 1)
        self.assertIn("ciclopn\\crf.py: nao existe", problemas[0])
        self.assertIn(verificar.GITHUB + "ciclopn/crf.py", problemas[0])

    def test_arquivo_na_pasta_errada(self):
        (self.pasta / "ciclopn" / "catia" / "base.py").rename(self.pasta / "ciclopn" / "base.py")
        self.assertIn("esta em ciclopn\\base.py", self.conferir()[0])

    def test_colado_pela_metade_ou_alterado(self):
        arquivo = self.pasta / "ciclopn" / "config.py"
        linhas = arquivo.read_text(encoding="utf-8").splitlines()
        arquivo.write_text("\n".join(linhas[:-5]) + "\n", encoding="utf-8")
        self.assertIn("linhas e devia ter", self.conferir()[0])
        linhas[0] = linhas[0] + " x"
        arquivo.write_text("\n".join(linhas) + "\n", encoding="utf-8")
        self.assertIn("conteudo esta diferente", self.conferir()[0])

    def test_codificacao_errada(self):
        (self.pasta / "ciclopn" / "log.py").write_bytes("# ação\n".encode("cp1252"))
        self.assertIn("codificacao errada", self.conferir()[0])


class TesteCRF(unittest.TestCase):
    def setUp(self):
        self.raiz = Path(tempfile.mkdtemp(prefix="ciclopn_verif_"))
        self.crf = self.raiz / "crf"
        verificar._saida.clear()

    def tearDown(self):
        shutil.rmtree(self.raiz, ignore_errors=True)
        verificar._saida.clear()

    def rodar(self, funcao):
        with mock.patch.object(verificar, "PASTA_CRF", str(self.crf)), \
                mock.patch.object(verificar, "RAIZ", str(self.raiz)), \
                mock.patch.dict(os.environ, {"CICLOPN_RAIZ": str(self.raiz)}), \
                contextlib.redirect_stdout(io.StringIO()):
            resultado = funcao()
        return resultado, "\n".join(verificar._saida)

    def test_sem_pasta_ou_sem_excel_avisa_o_que_fazer(self):
        certo, texto = self.rodar(verificar.ler_crfs)
        self.assertFalse(certo)
        self.assertIn("nao existe. Crie", texto)
        self.crf.mkdir()
        (self.crf / "~$aberto.xlsx").write_text("arquivo temporario do Excel", encoding="utf-8")
        certo, texto = self.rodar(verificar.ler_crfs)
        self.assertIn("Nenhum Excel", texto)

    def test_crf_xlsb_da_empresa_e_procurado(self):
        self.assertIn(".xlsb", verificar.EXTENSOES_CRF)

    @unittest.skipIf(openpyxl is None, "openpyxl nao instalado")
    def test_le_o_crf_da_pasta(self):
        self.crf.mkdir()
        livro = openpyxl.Workbook()
        aba = livro.active
        aba.title = "Design Impact"
        aba.append(["AFFECTED P/N", "P/N REVISION AFFECTED", "NEW P/N OR REVISION", "P/N NEW REVISION"])
        aba.append(["A-1", "NC", "A-2", "NC"])
        livro.save(self.crf / "crf_teste.xlsx")
        certo, texto = self.rodar(verificar.ler_crfs)
        self.assertTrue(certo, texto)
        self.assertIn("[OK]    CRF crf_teste.xlsx", texto)
        self.assertIn("cabecalho na linha 1", texto)
        self.assertIn("Pedido: reidentificacao A-1 -> A-2", texto)

    def test_tira_so_a_lista_linha_a_linha_do_crf(self):
        texto = "cabecalho na linha 8 do Excel\n  linha 9: X -> Y\n  linha 10: Z\nResumo: 1 reidentificacao(oes)"
        self.assertEqual(verificar.sem_linhas_do_crf(texto),
                         "cabecalho na linha 8 do Excel\nResumo: 1 reidentificacao(oes)")

    def test_preencher_crf_roda_para_cada_crf_e_mostra_so_o_resumo(self):
        self.crf.mkdir()
        (self.crf / "crf_teste.xlsb").write_bytes(b"")
        (self.crf / "~$crf_teste.xlsb").write_bytes(b"")
        log = ("12:00:00 | INFO  | PREENCHER | CRF: cabecalho na linha 8, 2 linha(s) com PN\n"
               "12:00:01 | INFO  | PREENCHER | linha 9: H-1000 | 3D rev C | Description: X [igual]\n"
               "12:00:02 | INFO  | PREENCHER | Resumo: 1 linha(s)")
        with mock.patch.object(verificar, "rodar", return_value=(0, log)) as rodar:
            certo, texto = self.rodar(verificar.preencher_crfs)
        self.assertTrue(certo, texto)
        self.assertEqual(rodar.call_count, 1)
        self.assertEqual(rodar.call_args[0][0][3:5], ["preencher-crf", str(self.crf / "crf_teste.xlsb")])
        self.assertIn("ensaio, a CRF nao foi alterada", texto)
        self.assertIn("Resumo: 1 linha(s)", texto)
        self.assertNotIn("H-1000", texto)

    def test_relatorio_gravado_com_o_que_apareceu_na_tela(self):
        def passo():
            verificar.ok("teste do relatorio")
            verificar.gravar_relatorio()
        self.rodar(passo)
        self.assertIn("[OK]    teste do relatorio", (self.raiz / "relatorio_pc.txt").read_text(encoding="utf-8"))

    def test_diagnostico_nao_abre_o_catia_sozinho(self):
        with mock.patch.object(verificar, "catia_aberto", return_value=False), \
                mock.patch.object(verificar, "rodar") as rodar:
            certo, texto = self.rodar(verificar.diagnostico)
        self.assertFalse(certo)
        rodar.assert_not_called()
        self.assertIn("CATIA fechado", texto)


class TesteSaida(unittest.TestCase):
    def test_recuado_tira_a_hora_do_log_e_a_linha_de_inicio(self):
        texto = "12:00:00 | INFO  | INICIO | comando: x\n12:00:01 | INFO  | DIAG | CATIA: V5 R32\nPedido: y"
        self.assertEqual(verificar.recuado(texto), "        DIAG | CATIA: V5 R32\n        Pedido: y")


if __name__ == "__main__":
    unittest.main()
