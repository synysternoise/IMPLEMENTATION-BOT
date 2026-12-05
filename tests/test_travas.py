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
        self.config = Config({"SMARTEAM_WORK": str(self.work)}, raiz=self.tmp)
        self.store = StoreFalso(self.work)
        self.st = SmarTeamReal(self.config, consulta=self.store.banco)

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_montagem_com_troca_por_arquivo_para_sem_gravar(self):
        self.assertTrue(self.st.producao)
        for preparar in (False, True):
            r = Ciclo(self.config, self.st, CatiaFalso(), crf_itens=itens_da_crf(), so_3d=True).executar(
                PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=preparar)
            self.assertFalse(r.sucesso)
            self.assertIn("troca de componente por arquivo proibida no SmarTeam real", r.erro)
        self.assertEqual(self.store.inseridos, [])
        self.assertEqual(self.store.check_ins, [])


class TelaParada(object):
    """Tela onde o robo nao deve clicar nada: so pausa (espera o usuario)."""

    def __init__(self):
        self.pausas = 0

    def pausa(self, segundos):
        self.pausas += 1

    def __getattr__(self, nome):
        raise AssertionError("o robo nao devia usar a tela: " + nome)


class TesteSaveAsComOUsuario(unittest.TestCase):
    def test_robo_nao_faz_save_as_espera_o_check_in_no_banco_e_confere(self):
        respostas = [False, False, True]
        textos = []
        tela = TelaParada()
        final = Robo(tela, Config({}), anotar=textos.append, checkin_feito=lambda: respostas.pop(0)).executar(
            "P-501", "P-519", lambda: "P-519 conferido")
        self.assertEqual(final, "P-519 conferido")
        self.assertEqual(tela.pausas, 2)
        falta = [t for t in textos if "FALTA VOCE" in t][0]
        self.assertIn("SmarTeam > Save As (File Name P-519)", falta)
        self.assertIn("Project Code", falta)
        self.assertIn("ECCN EAR99 nas duas listas", falta)

    def test_sem_check_in_no_tempo_vira_parcial(self):
        final = Robo(TelaParada(), Config({"ROBO_ESPERA_GRAVACAO": "10"}), anotar=lambda t: None,
                     checkin_feito=lambda: False).executar("P-501", "P-519", lambda: "nao chega aqui")
        self.assertTrue(final.startswith("parcial - "))
        self.assertIn("P-519 nao ficou Checked In", final)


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
