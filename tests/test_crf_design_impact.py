"""CRF real da empresa: tabela na aba Design Impact, uma linha por PN, sem coluna de tipo.

A disposicao imita o CRF visto em 2026-11-29 (titulo, cabecalho em dois niveis, coluna A vazia,
varias linhas). Os PNs sao ficticios.
"""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ciclopn import crf as modulo_crf
from ciclopn.config import Config
from ciclopn.crf import ErroCRF, estrutura_tabela, ler_crf, ler_itens
from ciclopn.modelos import REIDENTIFICACAO, REVISAO

try:
    import openpyxl
except ImportError:   # pragma: no cover
    openpyxl = None

CABECALHO = [None, "CONFIG\n(Airline)", "MODULE", "AFFECTED P/N", "P/N REVISION\nAFFECTED", "NEW P/N OR REVISION",
             "P/N NEW REVISION", "P/N DWG CODE", "MATERIAL", "WORK IN PROGRESS", "FINISHED PRODUCT", "DELIVERED",
             "MORE INFORMATION", "DISPOSITION", "NOT FOR NEW DESIGN", "INTERCHANGEABILITY", "P/N DESCRIPTION"]


def _linha(afetado, rev_afetada, novo, rev_nova, descricao="PECA TESTE"):
    return [None, "AB1+ CD2+", "MODULO", afetado, rev_afetada, novo, rev_nova, "KL", "REWORK", "USE", "USE", "USE",
            "N/A", "USE UNTIL END OF STOCK", "OLD & NEW", "ONE-WAY", descricao]


LINHAS_PADRAO = [
    _linha("900-11111-401", "NC", "900-11111-403", "NC", "KIT TESTE, RH"),
    _linha("X12345-501", "NC", "X12345-511", "NC", "CONJUNTO TESTE"),
    _linha("N/A", "-", "X12345-511-CFG1", "NC", "CONJUNTO TESTE"),
]


class _BaseCRF(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.pasta = Path(self._dir.name)
        self.config = Config({})

    def tearDown(self):
        import logging
        logger = logging.getLogger("ciclopn")   # a linha de comando abre um log na pasta temporaria
        for h in list(logger.handlers):
            if not isinstance(h, logging.NullHandler):
                logger.removeHandler(h)
                h.close()
        self._dir.cleanup()

    def crf(self, linhas=None):
        livro = openpyxl.Workbook()
        livro.active.title = "General Info & Effectivity"
        livro.active["A1"], livro.active["B1"] = "AFFECTED P/N", "ISCA-ABA-ERRADA"
        for nome in ("Root Cause", "Pre-Post Condition", "EO Definitions"):
            livro.create_sheet(nome)
        aba = livro.create_sheet("Design Impact")
        aba["B1"] = "Purpose of Change: teste"
        aba["B6"] = "DESIGN IMPACT"
        aba["I7"], aba["N7"] = "MATERIAL / PARTS DISPOSITION", "PASA (EO)"
        for j, valor in enumerate(CABECALHO, start=1):
            aba.cell(row=8, column=j, value=valor)
        for i, linha in enumerate(LINHAS_PADRAO if linhas is None else linhas, start=9):
            for j, valor in enumerate(linha, start=1):
                aba.cell(row=i, column=j, value=valor)
        livro.create_sheet("Impacted Documents")
        caminho = self.pasta / "SJ_CRProcess-000001_CRF.xlsx"
        livro.save(caminho)
        return caminho


@unittest.skipIf(openpyxl is None, "openpyxl nao instalado")
class TesteDesignImpact(_BaseCRF):
    def test_le_todas_as_linhas_com_o_numero_da_linha_do_excel(self):
        itens = ler_itens(self.crf(), self.config)
        self.assertEqual([it.linha for it in itens], [9, 10, 11])
        self.assertEqual((itens[0].pn_afetado, itens[0].rev_afetada, itens[0].pn_novo, itens[0].rev_nova),
                         ("900-11111-401", "NC", "900-11111-403", "NC"))
        self.assertEqual(itens[0].pedido.tipo, REIDENTIFICACAO)
        self.assertEqual(itens[1].pedido.pn_novo, "X12345-511")
        self.assertIsNone(itens[2].pedido)
        self.assertIn("criacao", itens[2].motivo)

    def test_varios_pns_exigem_escolher_a_linha(self):
        with self.assertRaisesRegex(ErroCRF, r"2 PNs para o ciclo \(linhas 9, 10\).*--linha"):
            ler_crf(self.crf(), self.config)

    def test_linha_escolhida(self):
        pedido = ler_crf(self.crf(), self.config, linha=10)
        self.assertEqual((pedido.pn_antigo, pedido.pn_novo, pedido.tipo), ("X12345-501", "X12345-511", REIDENTIFICACAO))

    def test_linha_fora_do_ciclo_ou_inexistente_e_recusada(self):
        caminho = self.crf()
        with self.assertRaisesRegex(ErroCRF, "linha 11 esta fora do ciclo"):
            ler_crf(caminho, self.config, linha=11)
        with self.assertRaisesRegex(ErroCRF, "linha 99 nao tem PN"):
            ler_crf(caminho, self.config, linha=99)

    def test_uma_linha_valida_nao_precisa_escolher(self):
        pedido = ler_crf(self.crf([_linha("A-1", "NC", "A-2", "NC"), _linha("N/A", "-", "B-9", "NC")]), self.config)
        self.assertEqual(pedido.descricao(), "reidentificacao A-1 -> A-2")

    def test_tipo_sai_da_linha(self):
        casos = [
            (_linha("A-1", "B", "A-1", "C"), REVISAO),        # mesmo PN
            (_linha("A-1", "B", "C", ""), REVISAO),           # coluna de PN novo com uma revisao
            (_linha("A-1", "B", "", "C"), REVISAO),           # so a revisao nova
            (_linha("A-1", "NC", "A-7", "NC"), REIDENTIFICACAO),
            (_linha("A-1", "C", "REVISION", "D"), REVISAO),    # como vem no CRF real
            (_linha("A-1", "-", "Revision", "-"), REVISAO),
        ]
        for linha, tipo in casos:
            with self.subTest(linha=linha[3:7]):
                pedido = ler_crf(self.crf([linha]), self.config)
                self.assertEqual(pedido.tipo, tipo)
                if tipo == REVISAO:
                    self.assertEqual(pedido.pn_novo, "A-1")

    def test_casos_ambiguos_ficam_fora_do_ciclo_com_motivo(self):
        casos = [
            (_linha("A-1", "NC", "NC", "NC"), "confirmar o que significa"),
            (_linha("A-1", "NC", "", "NC"), "sem PN novo nem revisao nova"),
            (_linha("A-1", "NC", "A 2/B", "NC"), "PN novo invalido"),
        ]
        for linha, motivo in casos:
            with self.subTest(linha=linha[3:7]):
                item = ler_itens(self.crf([linha]), self.config)[0]
                self.assertIsNone(item.pedido)
                self.assertIn(motivo, item.motivo)

    def test_documentacao_fica_fora_do_ciclo(self):
        linhas = [_linha("CF-900-1-01", "-", "CF-900-1-03", "-"), _linha("CDR900-1-01-22", "-", "REVISION", "-"),
                  _linha("E55-0001", "-", "REVISION", "-"), _linha("CDPA001", "NC", "REVISION", "A"),
                  _linha("900-1-01", "NC", "900-1-03", "NC")]
        itens = ler_itens(self.crf(linhas), self.config)
        self.assertEqual([it.pedido is None for it in itens], [True, True, True, True, False])
        self.assertIn("documentacao (prefixo CF-)", itens[0].motivo)
        self.assertIn("documentacao (prefixo CDPA)", itens[3].motivo)
        config = Config({"CRF_IGNORAR_PREFIXOS": ""})   # vazio = nao ignora nada
        self.assertTrue(all(it.pedido for it in ler_itens(self.crf(linhas), config)))

    def test_linhas_em_branco_no_meio_sao_puladas(self):
        linhas = [_linha("A-1", "NC", "A-2", "NC"), [None] * 17, _linha("C-1", "NC", "C-2", "NC")]
        self.assertEqual([it.linha for it in ler_itens(self.crf(linhas), self.config)], [9, 11])

    def test_estrutura_mostra_linha_e_colunas_do_cabecalho(self):
        texto = "\n".join(estrutura_tabela(self.crf(), self.config))
        self.assertIn("cabecalho na linha 8", texto)
        self.assertIn("pn_afetado   coluna D = [AFFECTED P/N]", texto)
        self.assertIn("rev_afetada  coluna E = [P/N REVISION AFFECTED]", texto)
        self.assertIn("pn_novo      coluna F", texto)
        self.assertIn("descricao    coluna Q", texto)

    def test_cabecalhos_configuraveis(self):
        config = Config({"CRF_COL_PN_AFETADO": "PN ATINGIDO", "CRF_COL_PN_NOVO": "PN RESULTANTE"})
        livro = openpyxl.Workbook()
        aba = livro.active
        aba.title = "Design Impact"
        aba.append(["PN atingido", "PN resultante"])
        aba.append(["K-1", "K-2"])
        caminho = self.pasta / "crf.xlsx"
        livro.save(caminho)
        self.assertEqual(ler_crf(caminho, config).pn_novo, "K-2")

    def test_linha_em_crf_sem_tabela_e_recusada(self):
        caminho = self.pasta / "crf.txt"
        caminho.write_text("PN antigo: A1\nPN novo: A2\nTipo: Reidentificacao\n", encoding="utf-8")
        with self.assertRaisesRegex(ErroCRF, "--linha so vale"):
            ler_crf(caminho, self.config, linha=9)


class TesteExcelProtegido(unittest.TestCase):
    """Arquivo que o openpyxl nao abre (ex.: rotulo de sensibilidade que criptografa): le pelo Excel."""

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.caminho = Path(self._dir.name) / "protegido.xlsx"
        self.caminho.write_bytes(b"isto nao e um zip de Excel")

    def tearDown(self):
        self._dir.cleanup()

    def test_usa_o_excel_quando_o_openpyxl_nao_abre(self):
        grade = [[]] * 7 + [["", "", "", "AFFECTED P/N", "P/N REVISION AFFECTED", "NEW P/N OR REVISION"],
                            ["", "", "", "A-1", "NC", "A-2"]]
        with mock.patch.object(modulo_crf, "_grade_excel_com", return_value=grade) as com:
            pedido = ler_crf(self.caminho, Config({}))
        com.assert_called_once_with(self.caminho, "Design Impact")
        self.assertEqual((pedido.pn_antigo, pedido.pn_novo), ("A-1", "A-2"))

    def test_xlsb_vai_direto_pelo_excel(self):
        # O CRF da empresa e .xlsb (Excel binario), que o openpyxl nao abre
        xlsb = self.caminho.with_suffix(".xlsb")
        xlsb.write_bytes(b"binario do Excel")
        grade = [["AFFECTED P/N", "NEW P/N OR REVISION"], ["A-1", "A-2"]]
        with mock.patch.object(modulo_crf, "_grade_excel_com", return_value=grade) as com:
            pedido = ler_crf(xlsb, Config({}))
        com.assert_called_once_with(xlsb, "Design Impact")
        self.assertEqual(pedido.pn_novo, "A-2")

    def test_xlsb_com_erro_do_excel_vira_errocrf(self):
        xlsb = self.caminho.with_suffix(".xlsb")
        xlsb.write_bytes(b"binario do Excel")
        with mock.patch.object(modulo_crf, "_grade_excel_com", side_effect=RuntimeError("Excel ocupado")):
            with self.assertRaisesRegex(ErroCRF, "nao consegui ler protegido.xlsb pelo Excel: Excel ocupado"):
                ler_crf(xlsb, Config({}))

    def test_se_os_dois_falharem_mostra_os_dois_erros(self):
        with mock.patch.object(modulo_crf, "_grade_excel_com", side_effect=RuntimeError("Excel recusou")):
            with self.assertRaises(ErroCRF) as ctx:
                ler_crf(self.caminho, Config({}))
        self.assertIn("openpyxl:", str(ctx.exception))
        self.assertIn("Excel recusou", str(ctx.exception))


@unittest.skipIf(openpyxl is None, "openpyxl nao instalado")
class TesteLinhaDeComandoDesignImpact(_BaseCRF):
    def rodar(self, *args):
        from ciclopn.__main__ import main
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            codigo = main(["--raiz", str(self.pasta)] + list(args))
        return codigo, saida.getvalue()

    def test_crf_lista_as_linhas_e_pede_a_escolha(self):
        caminho = str(self.crf())
        codigo, saida = self.rodar("crf", caminho, "--detalhe")
        self.assertEqual(codigo, 0, saida)
        self.assertIn("cabecalho na linha 8", saida)
        self.assertIn("linha 9: 900-11111-401 (NC) -> 900-11111-403 (NC) | reidentificacao", saida)
        self.assertIn("linha 11: - (-) -> X12345-511-CFG1 (NC) | FORA DO CICLO", saida)
        self.assertIn("Resumo: 2 reidentificacao(oes), 0 revisao(oes), 1 fora do ciclo", saida)
        self.assertIn("2 linha(s) entram no ciclo", saida)
        codigo, saida = self.rodar("crf", caminho, "--linha", "10")
        self.assertIn("Pedido: reidentificacao X12345-501 -> X12345-511", saida)

    def test_ciclo_sem_linha_num_crf_com_varios_pns_para_com_erro(self):
        codigo, saida = self.rodar("ciclo", str(self.crf()), "--ensaio")
        self.assertEqual(codigo, 1)
        self.assertIn("escolha um com --linha", saida)


if __name__ == "__main__":
    unittest.main()
