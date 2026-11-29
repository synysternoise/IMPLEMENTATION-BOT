"""Ordem de implementacao da CRF (pecas primeiro) com o SmarTeam simulado e PNs ficticios."""
import csv

from ciclopn import ordem_crf
from ciclopn.crf import ItemCRF
from ciclopn.modelos import REIDENTIFICACAO, REVISAO, PedidoMudanca

from .apoio import BaseTeste


def item(linha, antigo, novo, tipo=REIDENTIFICACAO):
    return ItemCRF(linha, antigo, "A", novo, "A", "", pedido=PedidoMudanca(antigo, novo, tipo))


class TesteOrdemCrf(BaseTeste):
    def setUp(self):
        super().setUp()
        # PN1000 (peca) dentro de M500, M500 dentro de T900 (topo); P300 solta
        self.doc3d, _, self.docm = self.cenario_completo()
        topo = self.arquivo_ficticio("T900_A.CATProduct")
        self.sim.registrar(topo, "T900", "A", "3D", "Liberado", componentes=[self.docm.id])
        self.sim.registrar(self.arquivo_ficticio("P300_A.CATPart"), "P300", "A", "3D", "Liberado")
        self.itens = [item(9, "T900", "T901"), item(10, "M500", "M600"), item(11, "PN1000", "PN2000"),
                      item(12, "X-9", "X-10"), item(13, "P300", "P300", REVISAO),
                      ItemCRF(14, "-", "-", "NOVO", "NC", "", motivo="sem PN afetado")]

    def test_niveis_de_baixo_para_cima(self):
        ordem = ordem_crf.ordenar(self.itens, self.sim)
        self.assertEqual([(l.linha, l.nivel, l.depende_de) for l in ordem],
                         [(11, 1, []), (13, 1, []), (10, 2, [11]), (9, 3, [10]), (12, None, [])])
        self.assertIn("sem nivel", ordem[-1].observacao)

    def test_relatorio_e_planilha(self):
        ordem = ordem_crf.ordenar(self.itens, self.sim)
        texto = "\n".join(ordem_crf.relatorio(ordem))
        self.assertIn("Nivel 1 - pecas primarias / sem componente na CRF (2 linha(s)):", texto)
        self.assertIn("  linha 11: PN1000 -> PN2000", texto)
        self.assertIn("  linha 13: revisao de P300", texto)
        self.assertIn("Nivel 3 - montagens (depois do nivel 2) (1 linha(s)):", texto)
        self.assertIn("  linha 9: T900 -> T901 | depois das linhas 10", texto)
        self.assertIn("Sem nivel (1 linha(s)) - confira a mao:", texto)
        arquivo = ordem_crf.gravar_csv(ordem, self.tmp / "ordem.csv")
        with open(str(arquivo), encoding="utf-8-sig") as f:
            linhas = list(csv.reader(f, delimiter=";"))
        self.assertEqual(linhas[0][:4], ["ordem", "nivel", "linha", "PN afetado"])
        self.assertEqual(linhas[3][:7], ["3", "2", "10", "M500", "M600", "reidentificacao", "11"])
        self.assertEqual(linhas[5][1], "?")

    def test_executar_grava_a_planilha_na_raiz(self):
        import unittest.mock
        with unittest.mock.patch("ciclopn.crf.ler_itens", return_value=self.itens):
            self.assertEqual(ordem_crf.executar(self.config, "CRF_TESTE.xlsx", smarteam=self.sim), 0)
        gravados = list((self.config.raiz / "ordem_crf").glob("CRF_TESTE_ordem_*.csv"))
        self.assertEqual(len(gravados), 1)
