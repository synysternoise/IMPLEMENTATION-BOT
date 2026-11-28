import tempfile
import unittest
from pathlib import Path

from ciclopn.config import Config


class TesteConfig(unittest.TestCase):
    def test_le_chaves_ignora_comentarios_e_espacos(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "config.txt").write_text("# comentario\nmodo = simulado\n\nSIM_ADMIN=1\nVAZIO=\nlixo\n",
                                             encoding="utf-8")
            c = Config.carregar(d)
            self.assertEqual(c.modo, "SIMULADO")
            self.assertTrue(c.get_bool("SIM_ADMIN"))
            self.assertEqual(c.get("VAZIO", "padrao"), "")
            self.assertEqual(c.get("NAO_EXISTE", "padrao"), "padrao")

    def test_sem_arquivo_o_padrao_e_simulado(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(Config.carregar(d).modo, "SIMULADO")

    def test_aceita_config_salvo_em_ansi(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "config.txt").write_bytes("CRF_ROTULO_TIPO=Tipo de alteração\n".encode("cp1252"))
            self.assertEqual(Config.carregar(d).get("CRF_ROTULO_TIPO"), "Tipo de alteração")

    def test_definir_so_muda_em_memoria(self):
        c = Config({"A": "1"})
        c.definir("a", "2")
        self.assertEqual(c.get("A"), "2")


if __name__ == "__main__":
    unittest.main()


class TesteConfigExemplo(unittest.TestCase):
    def test_config_exemplo_e_valido_e_bate_com_os_padroes(self):
        from ciclopn.crf import PADROES
        raiz = Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory() as d:
            Path(d, "config.txt").write_bytes((raiz / "config.exemplo.txt").read_bytes())
            c = Config.carregar(d)
            self.assertEqual(c.modo, "SIMULADO")
            for chave, padrao in PADROES.items():
                if c.get(chave):
                    self.assertEqual(c.get(chave), padrao, chave)
            self.assertEqual(c.get("MACRO_BIBLIOTECA"), "")
