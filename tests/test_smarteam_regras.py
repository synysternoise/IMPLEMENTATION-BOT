"""Regras sobre as linhas da pesquisa por PN no SmarTeam da empresa (PNs ficticios)."""
import unittest

from ciclopn import smarteam_regras as r
from ciclopn.modelos import CHECKED_IN, LIBERADO, TIPO_2D, TIPO_3D


def linha(classe, oid, tdm, rev, state, arquivo=""):
    return r.LinhaDocumento.de_registro({"CLASS_ID": str(classe), "OBJECT_ID": str(oid), "TDM_ID": tdm,
                                         "CN_PART_NUMBER": "P-1", "REVISION": rev, "STATE": str(state),
                                         "PHASE": "8", "FILE_NAME": arquivo})


# Como na sonda real: peca com NC, A, B, C liberadas e a iteracao C.000 (historico de C);
# desenho principal e desenhos de ECN; PDF (classe 258) que nao entra.
PECA = [linha(687, 10, "PRT-1", "NC", 3), linha(687, 11, "PRT-1", "A", 3), linha(687, 12, "PRT-1", "B", 3),
        linha(687, 13, "PRT-1", "C", 3), linha(687, 14, "PRT-1", "C.000", 1),
        linha(684, 20, "DRW-1", "B", 3, "P-1_20_684.CATDrawing"),
        linha(684, 21, "DRW-1", "C", 3, "P-1_21_684.CATDrawing"),
        linha(684, 22, "DRW-1", "C.000", 1, "P-1_22_684.CATDrawing"),
        linha(684, 30, "DRW-2", "NC", 3, "ECNP-1A1_30_684.CATDrawing"),
        linha(684, 31, "DRW-2", "NC.02", 1, "ECNP-1A1_31_684.CATDrawing"),
        linha(258, 40, "DOC-1", "C", 3, "P-1_PL_40_258.pdf")]


class TesteRegras(unittest.TestCase):
    def test_linha_do_registro(self):
        l = PECA[4]
        self.assertEqual((l.classe, l.id, l.tipo, l.iteracao, l.revisao_base), (687, 14, TIPO_3D, True, "C"))
        self.assertIsNone(PECA[-1].tipo)
        self.assertEqual(r.LinhaDocumento.de_registro({"CLASS_ID": "687.0", "OBJECT_ID": "5"}).id, 5)

    def test_ordem_das_revisoes(self):
        revs = ["B", "AA", "NC", "Z", "A", "C"]
        self.assertEqual(sorted(revs, key=r.chave_revisao), ["NC", "A", "B", "C", "Z", "AA"])

    def test_liberado_mais_recente_ignora_iteracao(self):
        atual = r.liberado_mais_recente(PECA, TIPO_3D)
        self.assertEqual((atual.rev, atual.id), ("C", 13))
        self.assertEqual(r.estado(atual), LIBERADO)
        self.assertEqual(r.estado(PECA[4]), CHECKED_IN)

    def test_iteracao_de_revisao_ja_liberada_nao_e_andamento(self):
        self.assertEqual(r.em_andamento(PECA, TIPO_3D), [])

    def test_revisao_nova_em_andamento(self):
        linhas = PECA + [linha(687, 15, "PRT-1", "D.000", 1)]
        self.assertEqual([l.rev for l in r.em_andamento(linhas, TIPO_3D)], ["D.000"])

    def test_pn_novo_so_com_iteracao(self):
        novo = [linha(688, 50, "PRD-9", "NC.00", 1)]
        self.assertIsNone(r.liberado_mais_recente(novo, TIPO_3D))
        self.assertEqual([l.rev for l in r.em_andamento(novo, TIPO_3D)], ["NC.00"])

    def test_desenho_principal_e_o_que_comeca_com_o_pn(self):
        desenho = r.desenho_principal(PECA, "P-1")
        self.assertEqual((desenho.rev, desenho.id, desenho.tdm_id), ("C", 21, "DRW-1"))

    def test_iteracoes_antes_da_letra_liberada_sao_historico(self):
        # dados reais: desenho de ECN com NC.00 e NC.01 (STATE 1) e a rev A liberada
        ecn = [linha(684, 60, "DRW-4", "NC.00", 1, "ECNP-1B1_60_684.CATDrawing"),
               linha(684, 61, "DRW-4", "NC.01", 1, "ECNP-1B1_61_684.CATDrawing"),
               linha(684, 62, "DRW-4", "A", 3, "ECNP-1B1_62_684.CATDrawing")]
        self.assertEqual(r.em_andamento(ecn, TIPO_2D), [])

    def test_desenho_principal_em_andamento_e_ecn_nao_bloqueia(self):
        self.assertEqual(r.em_andamento(PECA, TIPO_2D, pn="P-1"), [])
        com_ecn_aberto = PECA + [linha(684, 32, "DRW-3", "NC.00", 1, "ECNP-1B1_32_684.CATDrawing")]
        self.assertEqual([l.tdm_id for l in r.em_andamento(com_ecn_aberto, TIPO_2D)], ["DRW-3"])
        self.assertEqual(r.em_andamento(com_ecn_aberto, TIPO_2D, pn="P-1"), [])
        nova_rev = PECA + [linha(684, 23, "DRW-1", "D.000", 1, "P-1_23_684.CATDrawing")]
        self.assertEqual([l.rev for l in r.em_andamento(nova_rev, TIPO_2D, pn="P-1")], ["D.000"])

    def test_mais_recente_inclui_iteracoes(self):
        self.assertEqual(r.mais_recente(PECA, TIPO_3D).rev, "C")          # C liberada depois de C.000
        com_d = PECA + [linha(687, 15, "PRT-1", "D.000", 1), linha(687, 16, "PRT-1", "D.001", 1)]
        self.assertEqual(r.mais_recente(com_d, TIPO_3D).rev, "D.001")
        novo = [linha(688, 50, "PRD-9", "NC.00", 1), linha(688, 51, "PRD-9", "NC.02", 1)]
        self.assertEqual(r.mais_recente(novo, TIPO_3D).rev, "NC.02")
        self.assertIsNone(r.mais_recente([], TIPO_3D))

    def test_state_liberado_configuravel(self):
        linhas = [linha(687, 1, "X", "A", 7)]
        self.assertIsNone(r.liberado_mais_recente(linhas, TIPO_3D))
        self.assertEqual(r.liberado_mais_recente(linhas, TIPO_3D, state_liberado="7").id, 1)

    def test_resumo(self):
        texto = "\n".join(r.resumo(PECA, "P-1"))
        self.assertIn("3D liberado mais recente: rev C (id 13, PRT-1, )", texto)
        self.assertIn("2D liberado mais recente: rev C (id 21, DRW-1, P-1_21_684.CATDrawing) | em andamento: nada", texto)
        self.assertIn("outros desenhos do PN (ECN etc.): DRW-2", texto)


if __name__ == "__main__":
    unittest.main()
