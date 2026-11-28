"""Linha de comando: os comandos que nao dependem do CATIA."""
import contextlib
import io

from ciclopn.__main__ import main
from ciclopn.catia import falso

from .apoio import BaseTeste


class TesteLinhaDeComando(BaseTeste):
    def rodar(self, *args):
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = main(["--raiz", str(self.tmp)] + list(args))
        return codigo, saida.getvalue()

    def test_cenario_listar_crf_e_ensaio(self):
        self.config.definir("SIM_VAULT", "")   # usa o padrao <raiz>/sim_vault
        pasta = self.tmp / "sim_vault" / "files"
        pasta.mkdir(parents=True)
        falso.criar_peca(pasta / "PN1000_A.CATPart", "PN1000")
        falso.criar_desenho(pasta / "PN1000_A.CATDrawing",
                            [{"nome": "Frente", "link": str(pasta / "PN1000_A.CATPart"), "cotas": 1}])
        codigo, saida = self.rodar("cenario", "--pn", "PN1000")
        self.assertEqual(codigo, 0, saida)
        self.assertIn("2D registrado", saida)
        codigo, saida = self.rodar("listar")
        self.assertIn("2 documento(s)", saida)
        crf = self.tmp / "crf.txt"
        crf.write_text("PN antigo: PN1000\nPN novo: PN2000\nTipo: Reidentificacao\n", encoding="utf-8")
        codigo, saida = self.rodar("crf", str(crf))
        self.assertIn("reidentificacao PN1000 -> PN2000", saida)
        codigo, saida = self.rodar("ciclo", str(crf), "--ensaio")
        self.assertEqual(codigo, 0, saida)
        self.assertIn("ENSAIO OK", saida)

    def test_zerar_exige_confirmacao(self):
        codigo, saida = self.rodar("zerar")
        self.assertEqual(codigo, 1)
        self.assertIn("--confirmar", saida)

    def test_crf_invalido_devolve_erro_e_codigo_1(self):
        crf = self.tmp / "ruim.txt"
        crf.write_text("nada aqui\n", encoding="utf-8")
        codigo, saida = self.rodar("crf", str(crf))
        self.assertEqual(codigo, 1)
        self.assertIn("ERRO", saida)
