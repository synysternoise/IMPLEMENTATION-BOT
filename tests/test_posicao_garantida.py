"""Posicao garantida no real (usuario, 2026-12-09: "posicionou a outra peca longe; antes voce garantia posicao").
Foto da posicao de todas as pecas diretas logo depois do Save As; depois de cada troca a trocada fica no lugar da que
saiu e as outras voltam se sairam; antes do check-in o que saiu volta; depois do check-in o que saiu e erro.
Project Code pela planilha. PNs ficticios, roda sem CATIA."""
import os
import shutil
import stat
import tempfile
import unittest

from openpyxl import Workbook

from ciclopn.catia import falso
from ciclopn.catia.base import ErroCatia
from ciclopn.catia.com import CatiaCOM
from ciclopn.catia.falso import CatiaFalso
from ciclopn.config import Config
from ciclopn.erros import ErroCicloPN
from ciclopn.lote import CABECALHO, Planilha
from ciclopn.modelos import REIDENTIFICACAO, PedidoMudanca, Posicao, ResultadoSubstituicao
from ciclopn.robo_smarteam import ErroRobo, Robo
from tests.test_abrir_pelo_usuario import Base
from tests.test_catia_com import AppTroca, DocTroca, Prod
from tests.test_robo_smarteam import TelaFalsa

LONGE = 5000.0


class CatiaTroca(CatiaFalso):
    """CATIA falso com o Replace pelo SmarTeam; mexer: instancia que o Replace tira do lugar (o que o usuario viu)."""

    def __init__(self, mexer=""):
        CatiaFalso.__init__(self)
        self.mexer = mexer

    def documento_novo_ativo(self, pn_novo, arquivo_liberado):
        return self.abertos[-1]

    def preparar_troca_pelo_smarteam(self, montagem, pn_antigo):
        return [(c["instancia"], Posicao(list(c["posicao"]))) for c in montagem.dados["componentes"]
                if c["part_number"] == pn_antigo]

    def conferir_troca(self, montagem, pn_antigo, pn_novo, antes, tolerancia, previas=None):
        saida = []
        for c in montagem.dados["componentes"]:
            if c["part_number"] == pn_antigo:
                c["part_number"] = pn_novo
                p = Posicao(list(c["posicao"]))
                saida.append(ResultadoSubstituicao(c["instancia"], "M", p, p))
            elif c["instancia"] == self.mexer:
                c["posicao"][9] += LONGE
        return saida


def mover(doc, instancia):
    for c in doc.dados["componentes"]:
        if c["instancia"] == instancia:
            c["posicao"][9] += LONGE


class TesteNoCiclo(Base):
    def montagem(self):
        caminho = self.smarteam_work / "M-1.CATProduct"
        pos = [1.0, 0, 0, 0, 1.0, 0, 0, 0, 1.0, 10.0, 20.0, 30.0]
        falso.criar_montagem(caminho, "M-1", [
            {"instancia": "P-1.1", "arquivo": "P-1.CATPart", "part_number": "P-1", "posicao": list(pos)},
            {"instancia": "S-1.1", "arquivo": "S-1.CATPart", "part_number": "S-1", "posicao": list(pos)}])
        os.chmod(str(caminho), stat.S_IREAD)
        return caminho

    def preparar(self, mexer=""):
        self.catia = CatiaTroca(mexer)
        r = self.ciclo(usuario=[(1, self.montagem())]).executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO),
                                                                 preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertIn("posicao de 2 peca(s) da montagem guardada", r.depois_do_save_as())
        return r, self.catia.abertos[-1]

    def test_outra_peca_que_o_replace_tirou_do_lugar_volta(self):
        r, doc = self.preparar(mexer="S-1.1")
        troca = r.trocas_robo[0]
        troca.iniciar()
        texto = troca.conferir()
        self.assertIn("ATENCAO: S-1.1 (S-1) tinha saido da posicao (diferenca 5000.000): devolvida ao lugar", texto)
        self.assertEqual(doc.dados["componentes"][1]["posicao"][9], 10.0)
        self.assertEqual(r.posicoes("antes do check-in"), "posicao antes do check-in: 2 peca(s) no lugar")

    def test_antes_do_check_in_devolve_e_depois_do_check_in_e_erro(self):
        r, doc = self.preparar()
        troca = r.trocas_robo[0]
        troca.iniciar()
        troca.conferir()
        mover(doc, "P-1.1")
        self.assertIn("ATENCAO: P-1.1 (P-2) tinha saido da posicao", r.posicoes("antes do check-in"))
        self.assertEqual(doc.dados["componentes"][0]["posicao"][9], 10.0)
        mover(doc, "S-1.1")
        with self.assertRaisesRegex(ErroCicloPN, r"S-1.1 \(S-1\) saiu da posicao .*corrija a posicao a mao"):
            r.posicoes("depois do check-in")

    def test_catia_que_nao_responde_para_antes_e_avisa_depois_do_check_in(self):
        r, doc = self.preparar()

        def falha(*a, **k):
            raise ErroCatia("nao consegui ler a posicao de P-1.1: RPC")

        self.catia.conferir_posicoes = falha
        with self.assertRaisesRegex(ErroCicloPN, "nao conferida .*parei"):
            r.posicoes("antes do check-in")
        texto = r.posicoes("depois do check-in")
        self.assertIn("ATENCAO: posicao depois do check-in nao conferida", texto)
        self.assertIn("confira no CATIA", texto)

    def test_sem_a_foto_do_save_as_nao_confere_e_para(self):
        self.catia = CatiaTroca()
        r = self.ciclo(usuario=[(1, self.montagem())]).executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO),
                                                                 preparar=True)
        with self.assertRaisesRegex(ErroCicloPN, "sem a foto das posicoes"):
            r.posicoes("antes do check-in")


class TesteCOM(unittest.TestCase):
    def setUp(self):
        self.app = AppTroca()
        self.catia = CatiaCOM(app=self.app)

    def prod(self, nome, pn, x):
        p = Prod(nome, pn, pos=[1, 0, 0, 0, 1, 0, 0, 0, 1, x, 0, 0])
        p.Position = type("Pos", (), {"SetComponents": lambda s, v: setattr(p, "pos", list(v))})()
        return p

    def test_instancia_do_pn_novo_que_ja_existia_nao_e_tomada_nem_movida(self):
        velho, ja = self.prod("inst.1", "P-1", 5), self.prod("inst.9", "P-2", 100)
        raiz = Prod("M-1", "M-1", filhos=[ja, velho])
        doc = DocTroca(raiz)
        todas = self.catia.posicoes_diretas(doc)
        antes = self.catia.preparar_troca_pelo_smarteam(doc, "P-1")
        novo = self.prod("inst.3", "P-2", 0)   # o Replace deu outro nome e outra posicao
        raiz.Products.itens[1] = novo
        feitas = self.catia.conferir_troca(doc, "P-1", "P-2", antes, 0.001, previas=[n for n, _, _ in todas])
        self.assertEqual((feitas[0].instancia, feitas[0].restaurada), ("inst.3", True))
        self.assertEqual((novo.pos[9], ja.pos[9]), (5, 100))

    def test_conferir_posicoes_devolve_ou_da_erro(self):
        a, b = self.prod("a.1", "A", 1), self.prod("b.1", "B", 2)
        doc = DocTroca(Prod("M", "M", filhos=[a, b]))
        foto = self.catia.posicoes_diretas(doc)
        self.assertEqual(self.catia.conferir_posicoes(doc, foto, 0.001, restaurar=False), [])
        b.pos[9] = 900
        with self.assertRaisesRegex(ErroCatia, r"b.1 \(B\) saiu da posicao \(diferenca 898.000\)"):
            self.catia.conferir_posicoes(doc, foto, 0.001, restaurar=False)
        textos = self.catia.conferir_posicoes(doc, foto, 0.001, restaurar=True)
        self.assertEqual(len(textos), 1)
        self.assertEqual(b.pos[9], 2)

    def test_instancia_que_sumiu_e_erro(self):
        a = self.prod("a.1", "A", 1)
        doc = DocTroca(Prod("M", "M", filhos=[a]))
        foto = self.catia.posicoes_diretas(doc)
        doc.Product.Products.itens.pop()
        with self.assertRaisesRegex(ErroCatia, "nao esta mais na montagem"):
            self.catia.conferir_posicoes(doc, foto, 0.001, restaurar=True)


class TesteNoRobo(unittest.TestCase):
    def rodar(self, tela, posicoes, project_code=""):
        return Robo(tela, Config({"ROBO_ESPERA_USUARIO": "3"}), anotar=lambda t: None, posicoes=posicoes,
                    project_code=project_code).executar("P-501", "P-519", lambda: "P-519 rev NC.00")

    def test_confere_antes_e_depois_do_check_in(self):
        tela, momentos = TelaFalsa(), []

        def posicoes(momento):
            momentos.append((momento, "menu SmarTeam > Life Cycle > Check In" in tela.acoes))
            return "posicao {}: 3 peca(s) no lugar".format(momento)

        final = self.rodar(tela, posicoes)
        self.assertEqual(momentos, [("antes do check-in", False), ("depois do check-in", True)])
        self.assertEqual(final, "P-519 rev NC.00 | posicao depois do check-in: 3 peca(s) no lugar")

    def test_peca_fora_do_lugar_antes_do_check_in_para_sem_check_in(self):
        tela = TelaFalsa()

        def posicoes(momento):
            raise ErroCicloPN("posicao {}: S-1.1 saiu da posicao e nao voltou".format(momento))

        with self.assertRaisesRegex(ErroRobo, "parei sem check-in"):
            self.rodar(tela, posicoes)
        self.assertNotIn("menu SmarTeam > Life Cycle > Check In", tela.acoes)

    def test_peca_fora_do_lugar_depois_do_check_in_e_erro(self):
        tela = TelaFalsa()

        def posicoes(momento):
            if momento == "depois do check-in":
                raise ErroCicloPN("posicao depois do check-in: S-1.1 saiu da posicao")
            return "ok"

        with self.assertRaisesRegex(ErroRobo, "depois do check-in: posicao depois do check-in: S-1.1"):
            self.rodar(tela, posicoes)

    def test_project_code_da_planilha_troca_o_da_ficha(self):
        tela = TelaFalsa(projeto="X12")
        self.rodar(tela, None, project_code="K77")
        self.assertIn("digitar K77", tela.acoes)
        self.assertEqual(tela.campos_ficha[7].valor, "K77")

    def test_project_code_da_planilha_no_campo_vazio(self):
        tela = TelaFalsa()
        self.rodar(tela, None, project_code="K77")
        self.assertEqual(tela.campos_ficha[7].valor, "K77")
        self.assertNotIn("digitar P-5", tela.acoes)

    def test_sem_planilha_continua_as_3_letras(self):
        tela = TelaFalsa()
        self.rodar(tela, None)
        self.assertEqual(tela.campos_ficha[7].valor, "P-5")


class TestePlanilha(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def planilha(self, cabecalho, linhas):
        livro = Workbook()
        aba = livro.active
        aba.title = "LOTE"
        aba.append(list(cabecalho))
        for l in linhas:
            aba.append(list(l))
        caminho = os.path.join(self.tmp, "lote.xlsx")
        livro.save(caminho)
        return Planilha(caminho)

    def test_coluna_project_code(self):
        self.assertEqual(CABECALHO[-1], "PROJECT CODE")
        linha = [1, "M-1", "M-2", "P-1", "P-2", "", "", "", "SA", "K77"]
        tarefa = self.planilha(CABECALHO, [linha]).tarefas()[0]
        self.assertEqual((tarefa.drawing_code, tarefa.project_code), ("SA", "K77"))

    def test_planilha_antiga_ganha_a_coluna(self):
        antigo = CABECALHO[:-1]
        p = self.planilha(antigo, [[1, "M-1", "M-2", "", "", "", "", "", "SA"]])
        self.assertIn("projeto", p.colunas)
        self.assertEqual(p.tarefas()[0].project_code, "")

    def test_dois_project_code_na_mesma_montagem_e_erro(self):
        p = self.planilha(CABECALHO, [[1, "M-1", "M-2", "P-1", "P-2", "", "", "", "", "K77"],
                                      [1, "M-1", "M-2", "S-1", "S-2", "", "", "", "", "K78"]])
        self.assertIn("PROJECT CODE K78 diferente de K77", p.tarefas()[0].erro)


if __name__ == "__main__":
    unittest.main()
