"""DESCRIPTION OF CHANGE da CRF ("Replace X by Y", foto do usuario de 2026-12-01) e a troca na montagem. PNs ficticios."""
import shutil
import tempfile
import unittest
from pathlib import Path

from ciclopn.catia.falso import CatiaFalso
from ciclopn.ciclo import Ciclo
from ciclopn.config import Config
from ciclopn.crf import _itens_da_grade, trocas_da_mudanca
from ciclopn.modelos import REIDENTIFICACAO, PedidoMudanca
from ciclopn.smarteam_real import SmarTeamReal

from .test_smarteam_real_gravacao import POS, StoreFalso

CABECALHO = ["", "AFFECTED P/N", "P/N REVISION AFFECTED", "NEW P/N OR REVISION", "P/N NEW REVISION",
             "P/N DESCRIPTION", "DESCRIPTION OF CHANGE", "3"]


class TesteDescricaoDaMudanca(unittest.TestCase):
    def test_replace_x_by_y(self):
        self.assertEqual(trocas_da_mudanca("Replace H0001-23 by H0001-21"), {"H0001-23": "H0001-21"})
        self.assertEqual(trocas_da_mudanca("replace A-1 with B-2.\nReplace C-3 by D-4"), {"A-1": "B-2", "C-3": "D-4"})
        self.assertEqual(trocas_da_mudanca("Update notes"), {})
        self.assertEqual(trocas_da_mudanca(""), {})

    def test_leitor_da_crf_le_a_coluna(self):
        grade = [CABECALHO,
                 ["", "M-1", "A", "M-2", "NC", "CONJUNTO", "Replace P-1 by P-2", "2"],
                 ["", "Q-1", "A", "Q-2", "NC", "PECA", "", "1"]]
        itens = _itens_da_grade(grade, Config({}), "crf")
        self.assertEqual([(i.pn_afetado, i.trocas) for i in itens], [("M-1", {"P-1": "P-2"}), ("Q-1", {})])
        self.assertIn("troca: P-1 por P-2", itens[0].resumo())


class TesteCicloComDescricao(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.work = self.tmp / "Work"
        self.config = Config({"SMARTEAM_WORK": str(self.work), "ABRIR_LIBERADO": "ARQUIVO"}, raiz=self.tmp)
        self.st = SmarTeamReal(self.config, consulta=StoreFalso(self.work).banco)
        self.st.producao = False   # logica da troca por arquivo; no real ela e proibida (TesteTravas)

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_troca_da_description_of_change_sem_linha_do_componente(self):
        grade = [CABECALHO, ["", "M-1", "A", "M-2", "NC", "CONJUNTO", "Replace P-1 by P-2", "2"]]
        itens = _itens_da_grade(grade, Config({}), "crf")
        catia = CatiaFalso()
        r = Ciclo(self.config, self.st, catia, crf_itens=itens, so_3d=True).executar(
            PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertEqual([(c["part_number"], c["posicao"]) for c in catia.abertos[0].dados["componentes"]],
                         [("P-2", POS), ("S-1", POS)])
        self.assertTrue(any("DESCRIPTION OF CHANGE, linha 2" in p for p in r.passos))

    def test_componente_que_nao_esta_na_montagem_para_com_a_origem(self):
        grade = [CABECALHO, ["", "M-1", "A", "M-2", "NC", "CONJUNTO", "Replace P-9 by P-2", "2"]]
        r = Ciclo(self.config, self.st, CatiaFalso(), crf_itens=_itens_da_grade(grade, Config({}), "crf"),
                  so_3d=True).executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertFalse(r.sucesso)
        self.assertIn("DESCRIPTION OF CHANGE", r.erro)
        self.assertIn("P-9 nao e componente direto de M-1", r.erro)

    def test_preparar_le_o_part_number_gravado_no_arquivo(self):
        r = Ciclo(self.config, self.st, CatiaFalso(), crf_itens=None, so_3d=True).executar(
            PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertEqual(r.pn_no_arquivo, "M-1")
        self.assertFalse(any("Part Number gravado no arquivo" in p for p in r.passos))

    def test_part_number_do_arquivo_diferente_do_smarteam_fica_no_log(self):
        # Lote real de 2026-12-09: a caixa antes do Profile Card trouxe um Part Number diferente do PN do SmarTeam.
        class CatiaOutroPN(CatiaFalso):
            def part_number(self, documento):
                return "M-1-ANTIGO"

        r = Ciclo(self.config, self.st, CatiaOutroPN(), crf_itens=None, so_3d=True).executar(
            PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertEqual(r.pn_no_arquivo, "M-1-ANTIGO")
        self.assertTrue(any("Part Number gravado no arquivo de M-1 e M-1-ANTIGO" in p for p in r.passos), r.passos)


if __name__ == "__main__":
    unittest.main()
