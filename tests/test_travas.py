"""Travas depois do incidente de 2026-12-05 (um Save As de teste tirou um componente da arvore de uma montagem
LIBERADA): troca por arquivo proibida no SmarTeam real, Save As/Profile Card/check-in com o usuario e foto da arvore
do liberado antes e depois de cada montagem. PNs ficticios, roda sem CATIA."""
import shutil
import tempfile
import unittest
from pathlib import Path

from ciclopn.catia.falso import CatiaFalso
from ciclopn.ciclo import Ciclo
from ciclopn.config import Config
from ciclopn.lote import ERRO, OK, RodarNoCiclo
from ciclopn.modelos import REIDENTIFICACAO, PedidoMudanca
from ciclopn.robo_smarteam import Robo
from ciclopn.smarteam_real import SmarTeamReal
from tests.test_smarteam_real_gravacao import StoreFalso, itens_da_crf


class TesteTrocaPorArquivoProibidaNoReal(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.work = self.tmp / "Work"
        self.config = Config({"SMARTEAM_WORK": str(self.work), "ABRIR_LIBERADO": "ARQUIVO"}, raiz=self.tmp)
        self.store = StoreFalso(self.work)
        self.st = SmarTeamReal(self.config, consulta=self.store.banco)

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_montagem_com_troca_por_arquivo_para_sem_gravar(self):
        self.assertTrue(self.st.producao)
        r = Ciclo(self.config, self.st, CatiaFalso(), crf_itens=itens_da_crf(), so_3d=True).executar(
            PedidoMudanca("M-1", "M-2", REIDENTIFICACAO))
        self.assertFalse(r.sucesso)
        self.assertIn("troca de componente por arquivo proibida no SmarTeam real", r.erro)
        self.assertEqual(self.store.inseridos, [])
        self.assertEqual(self.store.check_ins, [])

    def test_preparar_no_real_nao_altera_o_liberado_e_deixa_a_troca_para_depois_do_save_as(self):
        catia = CatiaFalso()
        r = Ciclo(self.config, self.st, catia, crf_itens=itens_da_crf(), so_3d=True).executar(
            PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        aberto = catia.abertos[0]
        self.assertEqual(aberto.dados["part_number"], "M-1")
        self.assertEqual([c["part_number"] for c in aberto.dados["componentes"]], ["P-1", "S-1"])
        self.assertIn("depois do Save As, troque P-1 por P-2 pelo SmarTeam (Replace Component)", r.acoes_manuais)


class RoboRegistra(Robo):
    """Robo com as telas trocadas por registro: so a ordem dos passos e as travas."""

    def __init__(self, ordem, **kw):
        Robo.__init__(self, None, Config({}), anotar=lambda t: None, **kw)
        self.ordem = ordem

    def save_as(self, pn_novo):
        self.ordem.append("save_as")

    def tratar_erros(self, aceitar_obrigatorio):
        pass

    def ate_o_profile_card(self, pn_antigo):
        pass

    def profile_card(self, pn_antigo, pn_novo):
        self.ordem.append("profile_card")

    def esperar_gravacao(self):
        pass

    def _gravando(self):
        return False

    def _save_interrompido(self, momento):
        pass

    def trocar_componentes(self, trocas):
        self.ordem.append("trocas")

    def check_in(self):
        self.ordem.append("check_in")

    def _relatorio_de_operacoes(self, momento, continuar):
        self.ordem.append("relatorio " + momento)
        return False


class TesteOrdemDoRobo(unittest.TestCase):
    def test_save_as_antes_de_qualquer_mudanca_e_liberado_vigiado(self):
        ordem = []
        robo = RoboRegistra(ordem, depois_do_save_as=lambda: ordem.append("pn_eccn") or "PN e ECCN no novo",
                            vigiar=lambda: ordem.append("vigiar") or "")
        final = robo._executar("P-501", "P-519", lambda: ordem.append("conferir") or "ok", [])
        self.assertEqual(final, "ok")
        self.assertEqual(ordem, ["save_as", "profile_card", "vigiar", "pn_eccn", "trocas", "check_in",
                                 "relatorio no check-in", "vigiar", "conferir"])

    def test_liberado_que_mudou_no_save_as_para_antes_de_trocar(self):
        from ciclopn.robo_smarteam import ErroRobo
        ordem = []
        robo = RoboRegistra(ordem, depois_do_save_as=lambda: ordem.append("pn_eccn") or "",
                            vigiar=lambda: "ATENCAO: a arvore do LIBERADO P-501 mudou")
        with self.assertRaisesRegex(ErroRobo, "depois do Save As: ATENCAO"):
            robo._executar("P-501", "P-519", None, [])
        self.assertEqual(ordem, ["save_as", "profile_card"])

    def test_documento_novo_nao_conferido_para_sem_trocar(self):
        from ciclopn.robo_smarteam import ErroRobo
        ordem = []

        def falha():
            raise RuntimeError("o documento ativo continua somente leitura")
        robo = RoboRegistra(ordem, depois_do_save_as=falha)
        with self.assertRaisesRegex(ErroRobo, "somente leitura .parei sem trocar nada."):
            robo._executar("P-501", "P-519", None, [])
        self.assertNotIn("trocas", ordem)
        self.assertNotIn("check_in", ordem)


class SmarTeamFoto(object):
    def __init__(self, fotos):
        self.fotos = list(fotos)

    def arvore_do_liberado(self, pn):
        return self.fotos.pop(0)


class RodarSemCiclo(RodarNoCiclo):
    def _rodar(self, tarefa):
        return OK, "feito", True


class Tarefa(object):
    pn_afetado = "M-1"


class TesteFotoDoLiberado(unittest.TestCase):
    def rodar(self, fotos):
        st = SmarTeamFoto(fotos)
        return RodarSemCiclo(Config({}), real=True, ensaio=False, anotar=lambda t: None,
                             criar_smarteam=lambda: st)(Tarefa())

    def test_liberado_igual_segue(self):
        foto = (31, [("11", "687"), ("12", "687")])
        self.assertEqual(self.rodar([foto, foto]), (OK, "feito", True))

    def test_liberado_que_mudou_e_erro_e_para_o_lote(self):
        status, texto, continuar = self.rodar([(31, [("11", "687"), ("12", "687")]), (31, [("11", "687")])])
        self.assertEqual(status, ERRO)
        self.assertFalse(continuar)
        self.assertIn("ATENCAO: a arvore do LIBERADO M-1 mudou", texto)
        self.assertIn("antes: ID 31 com 2 vinculo(s); depois: ID 31 com 1 vinculo(s)", texto)


if __name__ == "__main__":
    unittest.main()
