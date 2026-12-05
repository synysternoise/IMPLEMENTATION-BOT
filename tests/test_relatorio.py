"""Relatorio JSON de cada montagem do lote (pedido do usuario, 2026-12-05). PNs ficticios."""
import json
import shutil
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

from ciclopn.config import Config
from ciclopn.lote import ERRO, OK, Planilha, RodarNoCiclo, Tarefa, criar_modelo, executar_lote
from ciclopn import relatorio

from .test_smarteam_real import real


class TesteMontar(unittest.TestCase):
    def tarefa(self):
        return Tarefa("M-1", "M-2", [2, 3], {"P-1": "P-2"}, nivel=1, drawing_code="PL")

    def test_campos_do_passo_do_3d(self):
        etapas = ["    3D liberado M-1 rev NC aberto", "  robo: Save As: Configuration Manager",
                  "  robo: Save As: Configuration Manager", "  robo: FALTA VOCE: clique Ok", ""]
        dados = {"revisao_liberada": "NC", "revisao_nova": "NC.00", "id_smarteam": 123, "estado": "Checked-in",
                 "drawing_code": "PL", "eccn": "EAR99", "componentes_no_smarteam": ["P-2 rev NC.00"],
                 "arvore_do_liberado": "igual antes e depois (ID 9, 2 vinculo(s))"}
        r = relatorio.montar(self.tarefa(), OK, "M-2 rev NC.00 no SmarTeam", etapas, dados,
                             agora=datetime(2026, 12, 5, 18, 36, 40))
        self.assertEqual(r["data"], "2026-12-05T18:36:40")
        self.assertEqual((r["pn_afetado"], r["revisao_liberada"], r["novo_pn"], r["revisao_nova"]),
                         ("M-1", "NC", "M-2", "NC.00"))
        self.assertEqual(r["trocas"], [{"de": "P-1", "para": "P-2"}])
        self.assertEqual(r["etapas"], ["3D liberado M-1 rev NC aberto", "Save As: Configuration Manager",
                                       "FALTA VOCE: clique Ok"])   # sem recuo, sem "robo:", sem repeticao
        self.assertEqual(r["acoes_manuais"], ["FALTA VOCE: clique Ok"])
        self.assertTrue(r["sucesso"])
        self.assertEqual(r["erro"], "")
        self.assertEqual(r["observacao"], "M-2 rev NC.00 no SmarTeam")

    def test_erro_vai_no_campo_erro(self):
        r = relatorio.montar(self.tarefa(), ERRO, "PN novo M-2 ja existe", [])
        self.assertFalse(r["sucesso"])
        self.assertEqual(r["erro"], "PN novo M-2 ja existe")
        self.assertEqual(r["drawing_code"], "PL")   # sem dados: o da planilha

    def test_nome_do_arquivo(self):
        self.assertEqual(relatorio.nome_do_arquivo(self.tarefa()), "resultado_M-2.json")
        self.assertEqual(relatorio.nome_do_arquivo(Tarefa("M-1", "", [7])), "resultado_linha7.json")
        self.assertEqual(relatorio.nome_do_arquivo(Tarefa("M-1", "A/B C", [7])), "resultado_A_B_C.json")


class TesteNoLote(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.arquivo = criar_modelo(self.tmp / "lote.xlsx")
        livro = load_workbook(str(self.arquivo))
        for linha in [(1, "M-1", "M-2", "P-1", "P-2"), (1, "M-3", "M-4")]:
            livro["LOTE"].append(list(linha))
        livro.save(str(self.arquivo))
        self.pasta = self.tmp / relatorio.PASTA

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_um_json_por_montagem_com_as_etapas_dela(self):
        registro = relatorio.Registro(lambda t: None)

        class Rodar(object):
            def __call__(self, tarefa):
                registro("  robo: Save As de " + tarefa.pn_afetado)
                if tarefa.pn_afetado == "M-3":
                    return ERRO, "PN novo M-4 ja existe", True
                return OK, "M-2 rev NC.00 no SmarTeam", True

            def dados_do_relatorio(self, tarefa, status):
                return {"revisao_nova": "NC.00"} if status == OK else {}

        executar_lote(Planilha(self.arquivo), Rodar(), anotar=registro, relatorios=self.pasta)
        ok = json.loads((self.pasta / "resultado_M-2.json").read_text(encoding="utf-8"))
        erro = json.loads((self.pasta / "resultado_M-4.json").read_text(encoding="utf-8"))
        self.assertEqual(ok["etapas"], ["Save As de M-1"])           # so as linhas desta montagem
        self.assertEqual(ok["revisao_nova"], "NC.00")
        self.assertEqual(ok["trocas"], [{"de": "P-1", "para": "P-2"}])
        self.assertEqual(erro["etapas"], ["Save As de M-3"])
        self.assertEqual((erro["status"], erro["erro"]), (ERRO, "PN novo M-4 ja existe"))
        self.assertTrue(any("relatorio: " in t and "resultado_M-2.json" in t for t in registro.linhas))

        # Rodando de novo: a que ja esta OK nao roda e o relatorio dela nao e substituido
        antes = (self.pasta / "resultado_M-2.json").read_text(encoding="utf-8")
        executar_lote(Planilha(self.arquivo), Rodar(), anotar=registro, relatorios=self.pasta)
        self.assertEqual((self.pasta / "resultado_M-2.json").read_text(encoding="utf-8"), antes)

    def test_falha_na_leitura_dos_dados_nao_para_o_lote(self):
        def rodar(tarefa):
            return OK, "ok", True

        rodar.dados_do_relatorio = lambda tarefa, status: 1 / 0
        contagem = executar_lote(Planilha(self.arquivo), rodar, anotar=lambda t: None, relatorios=self.pasta)
        self.assertEqual(contagem, {OK: 2})
        dados = json.loads((self.pasta / "resultado_M-2.json").read_text(encoding="utf-8"))
        self.assertIn("ZeroDivisionError", dados["leitura_do_smarteam"])

    def test_sem_pasta_nao_grava_relatorio(self):
        executar_lote(Planilha(self.arquivo), lambda t: (OK, "ok", True), anotar=lambda t: None)
        self.assertFalse(self.pasta.exists())


class TesteDadosDoBanco(unittest.TestCase):
    def test_revisoes_e_componentes_lidos_do_banco(self):
        st, _ = real()
        rodar = RodarNoCiclo(Config({}), real=True, ensaio=False, anotar=lambda t: None, criar_smarteam=lambda: st)
        dados = rodar.dados_do_relatorio(Tarefa("M-1", "M-3", [2]), OK)
        self.assertTrue(dados["revisao_liberada"])
        self.assertEqual(dados["revisao_nova"], "NC.00")
        self.assertIn("id_smarteam", dados)
        self.assertIsInstance(dados["componentes_no_smarteam"], list)
        self.assertNotIn("leitura_do_smarteam", dados)

    def test_erro_nao_le_o_novo_e_falha_de_leitura_vai_no_relatorio(self):
        st, _ = real()
        rodar = RodarNoCiclo(Config({}), real=True, ensaio=False, anotar=lambda t: None, criar_smarteam=lambda: st)
        self.assertNotIn("revisao_nova", rodar.dados_do_relatorio(Tarefa("M-1", "M-3", [2]), ERRO))
        dados = rodar.dados_do_relatorio(Tarefa("X-9", "M-3", [2]), OK)
        self.assertIn("nao li", dados["leitura_do_smarteam"])


if __name__ == "__main__":
    unittest.main()
