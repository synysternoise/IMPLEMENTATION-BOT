"""Posicao depois do Update do CATIA (usuario, 2026-12-09: "antes voce garantia 0.0000000 de distancia da peca antiga,
agora a peca foi parar longe"). O Replace pelo SmarTeam religa as restricoes de montagem na peca nova e o Update (do
CATIA ou da gravacao do check-in) pode puxar pecas. O ciclo faz o Update antes do check-in e confere de novo; peca que
o Update tira do lugar mesmo devolvida para tudo sem check-in. PNs ficticios, roda sem CATIA."""
import unittest

from ciclopn.catia.com import CatiaCOM
from ciclopn.config import Config
from ciclopn.erros import ErroCicloPN
from ciclopn.modelos import REIDENTIFICACAO, PedidoMudanca
from tests.test_catia_com import AppTroca, Colecao, DocTroca, Prod
from tests.test_abrir_pelo_usuario import Base
from tests import test_posicao_garantida as garantida
from tests.test_posicao_garantida import LONGE, CatiaTroca


def longe():
    return [1.0, 0, 0, 0, 1.0, 0, 0, 0, 1.0, 10.0 + LONGE, 20.0, 30.0]


class UmaVez(CatiaTroca):
    """Update que tira a peca do lugar so uma vez (o solver acerta depois de devolvida)."""

    def __init__(self, mexer=""):
        CatiaTroca.__init__(self)
        self.uma_vez = mexer
        self.updates = 0

    def atualizar(self, documento):
        self.updates += 1
        if self.uma_vez:
            for c in documento.dados["componentes"]:
                if c["instancia"] == self.uma_vez:
                    c["posicao"] = longe()
            self.uma_vez = ""
        return True


class TesteUpdate(Base):
    montagem = garantida.TesteNoCiclo.montagem
    preparar = garantida.TesteNoCiclo.preparar

    def trocar(self, r):
        troca = r.trocas_robo[0]
        troca.iniciar()
        return troca

    def test_update_conferido_logo_depois_do_save_as(self):
        r, _ = self.preparar()
        self.assertIn("Update do CATIA conferido logo depois do Save As: nenhuma peca saiu do lugar",
                      r.depois_do_save_as())

    def test_restricao_que_puxa_a_peca_trocada_para_sem_check_in_e_deixa_no_lugar(self):
        r, doc = self.preparar()
        troca = self.trocar(r)
        doc.dados["restricoes"] = {"P-1.1": longe()}   # o Replace religou a restricao na peca nova
        with self.assertRaises(ErroCicloPN) as erro:
            troca.conferir()
        texto = str(erro.exception)
        self.assertIn("troca P-1 -> P-2: o Update do CATIA tira P-1.1 (P-2, diferenca 5000.000) do lugar de novo", texto)
        self.assertIn("Restricao de P-1.1", texto)
        self.assertIn("parei sem check-in", texto)
        self.assertEqual(doc.dados["componentes"][0]["posicao"][9], 10.0)   # na tela, no lugar da antiga

    def test_restricao_que_puxa_outra_peca_tambem_para(self):
        r, doc = self.preparar()
        troca = self.trocar(r)
        doc.dados["restricoes"] = {"S-1.1": longe()}
        with self.assertRaisesRegex(ErroCicloPN, r"tira S-1.1 \(S-1, diferenca 5000.000\) do lugar de novo"):
            troca.conferir()
        self.assertEqual(doc.dados["componentes"][1]["posicao"][9], 10.0)

    def test_update_que_tira_uma_vez_e_aceita_a_volta_fica_com_atencao(self):
        self.catia = UmaVez()
        r = self.ciclo(usuario=[(1, self.montagem())]).executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO),
                                                                 preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        r.depois_do_save_as()
        troca = self.trocar(r)
        self.catia.uma_vez = "S-1.1"
        texto = troca.conferir()
        self.assertIn("ATENCAO: o Update tirou do lugar e voltou ao devolver: S-1.1 (S-1)", texto)
        self.assertIn("posicao conferida depois do Update do CATIA", texto)
        self.assertEqual(r.posicoes("antes do check-in"), "posicao antes do check-in: 2 peca(s) no lugar")

    def test_antes_do_check_in_o_update_tambem_e_conferido(self):
        r, doc = self.preparar()
        troca = self.trocar(r)
        troca.conferir()
        doc.dados["restricoes"] = {"S-1.1": longe()}
        with self.assertRaisesRegex(ErroCicloPN, "posicao antes do check-in: o Update do CATIA tira S-1.1"):
            r.posicoes("antes do check-in")
        self.assertEqual(doc.dados["componentes"][1]["posicao"][9], 10.0)

    def test_depois_do_check_in_so_le(self):
        self.catia = UmaVez()
        r = self.ciclo(usuario=[(1, self.montagem())]).executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO),
                                                                 preparar=True)
        r.depois_do_save_as()
        antes = self.catia.updates
        r.posicoes("depois do check-in")
        self.assertEqual(self.catia.updates, antes)

    def test_liberado_desatualizado_volta_ao_lugar_e_segue_sem_update(self):
        self.catia = UmaVez("S-1.1")   # o primeiro Update (logo depois do Save As) ja move
        r = self.ciclo(usuario=[(1, self.montagem())]).executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO),
                                                                 preparar=True)
        texto = r.depois_do_save_as()
        self.assertIn("ATENCAO: o liberado nao estava atualizado: o Update do CATIA moveu 1 peca(s)", texto)
        doc = self.catia.abertos[-1]
        self.assertEqual(doc.dados["componentes"][1]["posicao"][9], 10.0)   # a do liberado
        updates = self.catia.updates
        troca = self.trocar(r)
        self.assertNotIn("Update", troca.conferir())
        r.posicoes("antes do check-in")
        self.assertEqual(self.catia.updates, updates)   # nesta montagem, sem Update

    def test_update_que_falha_nao_para_e_fica_no_log(self):
        r, doc = self.preparar_com_falha()
        self.assertIn("ATENCAO: o Update da montagem no CATIA falhou logo depois do Save As", r.depois_do_save_as())
        troca = self.trocar(r)
        self.assertIn("agora P-2", troca.conferir())

    def preparar_com_falha(self):
        self.catia = CatiaTroca()
        self.catia.falhar_em = "atualizar"
        r = self.ciclo(usuario=[(1, self.montagem())]).executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO),
                                                                 preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        return r, self.catia.abertos[-1]

    def test_posicao_update_nao_desliga(self):
        self.config = Config({"SMARTEAM_WORK": str(self.work), "ABRIR_ESPERA": "60", "ABRIR_INTERVALO": "2",
                              "POSICAO_UPDATE": "NAO"}, raiz=self.tmp)
        self.catia = UmaVez()
        r = self.ciclo(usuario=[(1, self.montagem())]).executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO),
                                                                 preparar=True)
        self.assertIn("sem Update do CATIA (POSICAO_UPDATE=NAO)", r.depois_do_save_as())
        self.assertEqual(self.catia.updates, 0)


class Restricao(object):
    def __init__(self, nome, *elementos):
        self.Name, self.elementos = nome, elementos

    def GetConstraintElement(self, i):
        if i > len(self.elementos):
            raise IndexError(i)
        return type("Ref", (), {"DisplayName": self.elementos[i - 1]})()


class TesteCOM(unittest.TestCase):
    def test_update_e_restricoes_da_instancia(self):
        raiz = Prod("M-1", "M-1")
        atualizados = []
        raiz.Update = lambda: atualizados.append(True)
        raiz.Connections = lambda tipo: Colecao([
            Restricao("Coincidence.3", "M-1/P-1.1/!Plano", "M-1/S-1.1/!Eixo"),
            Restricao("Fix.1", "M-1/X-9.1/!X-9")])
        catia = CatiaCOM(app=AppTroca())
        doc = DocTroca(raiz)
        self.assertTrue(catia.atualizar(doc))
        self.assertEqual(atualizados, [True])
        self.assertEqual(catia.restricoes_com(doc, ["S-1.1"]),
                         ["Coincidence.3 (M-1/P-1.1/!Plano / M-1/S-1.1/!Eixo)"])

    def test_restricoes_que_nao_leem_nao_atrapalham(self):
        raiz = Prod("M-1", "M-1")

        def falha(tipo):
            raise RuntimeError("sem restricoes")

        raiz.Connections = falha
        self.assertEqual(CatiaCOM(app=AppTroca()).restricoes_com(DocTroca(raiz), ["P-1.1"]), [])


if __name__ == "__main__":
    unittest.main()
