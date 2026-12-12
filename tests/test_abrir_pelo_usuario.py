"""Montagem aberta pelo SmarTeam (Open For, read-only), como o usuario faz (2026-12-09): no real o ciclo nao copia nada
para o Work nem abre arquivo; espera a montagem ficar na frente no CATIA. Aberta pelo arquivo copiado, a integracao
nao reconhecia os componentes ("part number already exists" e "Save Interrupted" no check-in). PNs ficticios."""
import os
import shutil
import stat
import tempfile
import unittest
from pathlib import Path

from ciclopn.catia import falso
from ciclopn.catia.falso import CatiaFalso
from ciclopn.ciclo import Ciclo
from ciclopn.config import Config
from ciclopn.lote import ERRO, OK, RodarNoCiclo
from ciclopn.modelos import REIDENTIFICACAO, Documento, PedidoMudanca
from ciclopn.smarteam_real import SmarTeamReal
from tests.test_smarteam_real_gravacao import POS, StoreFalso, itens_da_crf


class Tarefa(object):
    def __init__(self, afetado, novo, trocas=None):
        self.pn_afetado, self.pn_novo, self.linhas = afetado, novo, [2]
        self.trocas = trocas or {}
        self.criados_no_lote, self.drawing_code, self.revisao = [], "IN", False


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.work = self.tmp / "Work"
        self.smarteam_work = self.tmp / "SmarTeamWork"   # onde o Open For do SmarTeam poe os arquivos
        self.smarteam_work.mkdir()
        self.config = Config({"SMARTEAM_WORK": str(self.work), "ABRIR_ESPERA": "60", "ABRIR_INTERVALO": "2"},
                             raiz=self.tmp)
        self.store = StoreFalso(self.work)
        self.st = SmarTeamReal(self.config, consulta=self.store.banco)
        self.catia = CatiaFalso()
        self.relogio = [0.0]

    def tearDown(self):
        for raiz, _, arquivos in os.walk(str(self.tmp)):
            for a in arquivos:
                os.chmod(os.path.join(raiz, a), stat.S_IWRITE | stat.S_IREAD)
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def arquivo(self, nome, pn, somente_leitura=True):
        caminho = self.smarteam_work / nome
        falso.criar_montagem(caminho, pn, [
            {"instancia": "P-1.1", "arquivo": str(self.smarteam_work / "P-1.CATPart"), "part_number": "P-1",
             "posicao": POS}])
        if somente_leitura:
            os.chmod(str(caminho), stat.S_IREAD)
        return caminho

    def ciclo(self, usuario=None):
        """usuario: (volta, caminho) -> na volta N da espera o "usuario" abre o arquivo no CATIA."""
        ciclo = Ciclo(self.config, self.st, self.catia, crf_itens=itens_da_crf(), so_3d=True, trocas_pelo_robo=True)
        voltas = [0]

        def dormir(segundos):
            voltas[0] += 1
            self.relogio[0] += segundos
            for volta, caminho in usuario or []:
                if volta == voltas[0]:
                    self.catia.abrir(caminho)

        ciclo.dormir = dormir
        ciclo.relogio = lambda: self.relogio[0]
        return ciclo


class TesteAbrirPeloUsuario(Base):
    def test_espera_o_usuario_abrir_e_usa_a_montagem_dele_sem_copiar_nada(self):
        caminho = self.arquivo("M-1.CATProduct", "M-1")
        with self.assertLogs("ciclopn", level="WARNING") as logs:
            r = self.ciclo(usuario=[(3, caminho)]).executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertTrue(any("FALTA VOCE: no SmarTeam, abra M-1" in l and "Open For > read-only" in l
                            for l in logs.output))
        self.assertEqual(self.store.copias, [])                       # nada copiado do vault
        self.assertFalse(self.work.exists())                          # nada no Work pelo ciclo
        self.assertEqual(self.catia.abertos[0].caminho, caminho)      # a do usuario, sem abrir outra
        self.assertEqual(len(self.catia.abertos), 1)
        self.assertIs(r.documento_aberto, self.catia.abertos[0])
        self.assertEqual(r.pn_no_arquivo, "M-1")
        self.assertEqual(self.catia.abertos[0].dados["part_number"], "M-1")   # nada alterado antes do Save As
        self.assertIn("M-1 aberta pelo SmarTeam em 6 s", " | ".join(r.passos))
        self.assertEqual([(t.de, t.para) for t in r.trocas_robo], [("P-1", "P-2")])

    def test_depois_do_save_as_compara_com_o_arquivo_que_o_usuario_abriu(self):
        caminho = self.arquivo("M-1.CATProduct", "M-1")
        vistos = []
        self.catia.documento_novo_ativo = lambda pn, liberado: vistos.append((pn, Path(str(liberado)))) or \
            self.catia.abertos[0]
        r = self.ciclo(usuario=[(1, caminho)]).executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        r.depois_do_save_as()
        self.assertEqual(vistos, [("M-2", caminho)])

    def test_outro_documento_na_frente_nao_serve_e_continua_esperando(self):
        outro = self.arquivo("X-9.CATProduct", "X-9")
        certo = self.arquivo("M-1.CATProduct", "M-1")
        r = self.ciclo(usuario=[(1, outro), (4, certo)]).executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO),
                                                                  preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertIs(r.documento_aberto, self.catia.abertos[-1])
        self.assertEqual(r.documento_aberto.caminho, certo)

    def test_reconhece_pelo_part_number_com_outro_nome_de_arquivo(self):
        caminho = self.arquivo("M-1_ref.CATProduct", "M-1")
        r = self.ciclo(usuario=[(1, caminho)]).executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)

    def test_reconhece_pelo_nome_do_arquivo_com_outro_part_number(self):
        caminho = self.arquivo("M-1.CATProduct", "M-1-ANTIGO")
        r = self.ciclo(usuario=[(1, caminho)]).executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertEqual(r.pn_no_arquivo, "M-1-ANTIGO")

    def test_aberta_para_edicao_para_sem_mexer(self):
        caminho = self.arquivo("M-1.CATProduct", "M-1", somente_leitura=False)
        r = self.ciclo(usuario=[(1, caminho)]).executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertFalse(r.sucesso)
        self.assertIn("NAO somente leitura", r.erro)
        self.assertFalse(r.parar_lote)
        self.assertEqual(self.store.copias, [])

    def test_ninguem_abriu_no_tempo_para_e_pede_para_parar_o_lote(self):
        r = self.ciclo().executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertFalse(r.sucesso)
        self.assertIn("nao foi aberta pelo SmarTeam em 60 s", r.erro)
        self.assertTrue(r.parar_lote)
        self.assertEqual((self.store.copias, self.catia.abertos), ([], []))

    def test_arquivo_ainda_e_o_jeito_antigo(self):
        self.config = Config({"SMARTEAM_WORK": str(self.work), "ABRIR_LIBERADO": "ARQUIVO"}, raiz=self.tmp)
        self.st = SmarTeamReal(self.config, consulta=self.store.banco)
        r = self.ciclo().executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertIn("M-1.CATProduct", self.store.copias)

    def test_simulador_continua_abrindo_pelo_arquivo(self):
        self.st.producao = False
        ciclo = self.ciclo()
        self.assertFalse(ciclo._abrir_pelo_usuario())


class CatiaWindows(object):
    """So o que _liberado_na_frente usa, com caminho do Windows."""
    def __init__(self, caminho, pn, somente_leitura=True):
        self.doc = object()
        self.caminho, self.pn, self.ro = caminho, pn, somente_leitura

    def ativo(self):
        return self.doc

    def caminho_do_documento(self, doc):
        return self.caminho

    def part_number(self, doc):
        return self.pn

    def somente_leitura(self, doc):
        return self.ro


class TesteReconhecer(unittest.TestCase):
    def setUp(self):
        self.doc = Documento(id=30, pn="M-1", rev="A", tipo="3D", estado="Liberado", arquivo="M-1_30_688.CATProduct")

    def achar(self, catia, nomes=("m-1.catproduct",)):
        ciclo = Ciclo(Config({}), None, catia)
        return ciclo._liberado_na_frente(self.doc, set(nomes), ".catproduct")

    def test_caminho_do_windows_pelo_nome(self):
        catia = CatiaWindows(r"C:\Users\u\SmarTeam\Work\M-1.CATProduct", "OUTRO")
        self.assertIs(self.achar(catia), catia.doc)

    def test_nome_de_referencia_do_smarteam(self):
        catia = CatiaWindows(r"C:\Users\u\SmarTeam\Work\M1_REF.CATProduct", "OUTRO")
        self.assertIs(self.achar(catia, ("m-1.catproduct", "m1_ref.catproduct")), catia.doc)

    def test_extensao_diferente_nao_serve(self):
        self.assertIsNone(self.achar(CatiaWindows(r"C:\Work\M-1.CATPart", "M-1")))

    def test_sem_documento_aberto(self):
        catia = CatiaWindows("", "")
        catia.ativo = lambda: None
        self.assertIsNone(self.achar(catia))


class TesteLote(Base):
    def test_ninguem_abriu_para_o_lote_sem_chamar_o_robo(self):
        self.config = Config({"SMARTEAM_WORK": str(self.work), "ABRIR_ESPERA": "0"}, raiz=self.tmp)
        st = SmarTeamReal(self.config, consulta=self.store.banco)
        rodar = RodarNoCiclo(self.config, real=True, ensaio=False, anotar=lambda t: None, catia=self.catia,
                             criar_smarteam=lambda: st, robo=lambda *a, **k: self.fail("o robo nao pode rodar"),
                             pendentes=lambda: [])
        rodar.drawing_code = lambda smarteam, tarefa: ("IN", "", "")
        status, texto, seguir = rodar._rodar(Tarefa("M-1", "M-2", {"P-1": "P-2"}))
        self.assertEqual((status, seguir), (ERRO, False))
        self.assertIn("nao foi aberta pelo SmarTeam", texto)
        self.assertEqual(self.store.copias, [])

    def test_aberta_pelo_usuario_segue_para_o_robo(self):
        caminho = self.arquivo("M-1.CATProduct", "M-1")
        self.catia.abrir(caminho)   # o usuario abriu antes de o lote pedir: ja esta na frente
        chamadas = []
        rodar = RodarNoCiclo(self.config, real=True, ensaio=False, anotar=lambda t: None, catia=self.catia,
                             criar_smarteam=lambda: self.st, robo=lambda a, n, conferir, trocas=None:
                             chamadas.append((a, n)) or "M-2 rev NC.00", pendentes=lambda: [])
        rodar.drawing_code = lambda smarteam, tarefa: ("IN", "", "")
        status, texto, seguir = rodar._rodar(Tarefa("M-1", "M-2", {"P-1": "P-2"}))
        self.assertEqual((status, seguir), (OK, True), texto)
        self.assertEqual(chamadas, [("M-1", "M-2")])
        self.assertEqual(self.store.copias, [])
        self.assertEqual(self.catia.abertos, [])   # fechada depois do OK


if __name__ == "__main__":
    unittest.main()


class TesteAbrirPeloRobo(Base):
    """Pedido do usuario (2026-12-11): o robo abre o liberado pelo SmarTeam sozinho. Se ele nao conseguir, o ciclo pede
    ao usuario e espera, como antes."""

    def test_robo_abre_e_o_ciclo_segue_sem_pedir_ao_usuario(self):
        caminho = self.arquivo("M-1.CATProduct", "M-1")
        ciclo = self.ciclo()
        pedidos = []
        ciclo.abrir_pelo_robo = lambda doc: pedidos.append((doc.pn, doc.rev)) or self.catia.abrir(caminho)
        with self.assertLogs("ciclopn", level="INFO") as logs:
            r = ciclo.executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertEqual([p for p, _ in pedidos], ["M-1"])
        self.assertFalse(any("FALTA VOCE" in l for l in logs.output), logs.output)
        self.assertIn("abrindo M-1", " | ".join(r.passos))
        self.assertIs(r.documento_aberto, self.catia.abertos[0])

    def test_robo_que_falha_passa_para_o_usuario(self):
        caminho = self.arquivo("M-1.CATProduct", "M-1")
        ciclo = self.ciclo(usuario=[(2, caminho)])

        def falha(doc):
            raise RuntimeError("botao Find Object nao encontrado")

        ciclo.abrir_pelo_robo = falha
        with self.assertLogs("ciclopn", level="WARNING") as logs:
            r = ciclo.executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertIn("o robo nao abriu M-1 pelo SmarTeam (botao Find Object nao encontrado); fica com voce",
                      " | ".join(r.passos))
        self.assertTrue(any("FALTA VOCE: no SmarTeam, abra M-1" in l for l in logs.output))
