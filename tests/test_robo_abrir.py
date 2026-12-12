"""Robo abre o liberado pelo SmarTeam (pedido de 2026-12-11, espiao da abertura): Find Object -> busca -> resultado ->
linha do PN Released -> botao direito > File Operation > Open For > read-only -> Copy File -> OK. PNs ficticios."""
import unittest

from ciclopn.config import Config
from ciclopn.lote import robo_abre
from ciclopn.robo_smarteam import ControleTela, ErroRobo, JanelaTela, Robo


def painel(pn, rev="NC", estado="Released", catia="CATIAV5R27"):
    """Ficha ao lado da lista de resultado (valores como no espiao de 2026-12-11)."""
    return [ControleTela("Edit", "TNewMaskEdit", "M1"), ControleTela("Edit", "TNewMaskEdit", catia),
            ControleTela("Edit", "TNewMaskEdit", pn), ControleTela("Edit", "TNewMaskEdit", "PAINEL"),
            ControleTela("Edit", "TNewMaskEdit", rev), ControleTela("ComboBox", "SMTLookupCombo", estado)]


def painel_2d(pn, rev="NC"):
    """Ficha do desenho do mesmo PN: outra classe, outros campos (aqui um campo de folha a mais)."""
    return painel(pn, rev) + [ControleTela("Edit", "TNewMaskEdit", "1")]


class Memoria(object):
    def __init__(self):
        self.dados = {}

    def ler(self, chave):
        return self.dados.get(chave)

    def gravar(self, chave, valor):
        self.dados[chave] = valor


class TelaAbrir(object):
    """linhas: [(classe da Copy File, painel)] na ordem da lista de resultado."""

    def __init__(self, linhas, foco=True, find_object=True, menu_ok=True):
        self.linhas, self.linha, self.foco, self.find_object, self.menu_ok = linhas, 0, foco, find_object, menu_ok
        self.acoes, self.janelas, self.copia_aberta = [], ["h1"], None

    def esperar(self, classe="", titulo="", titulo_comeca="", ident="", segundos=60, obrigatoria=True, rapido=False):
        if classe == "TSmarTeamMainForm":
            return JanelaTela("ENOVIA SmarTeam")
        if titulo_comeca == "Copy File":
            return JanelaTela("Copy File: " + self.copia_aberta) if self.copia_aberta else None
        if ident == "FrmSplashMovie":
            return None
        if obrigatoria:
            raise ErroRobo("janela {} nao abriu".format(classe or titulo or titulo_comeca or ident))
        return None

    def trazer_para_frente(self, janela):
        self.acoes.append("frente " + janela.titulo)

    def nome_que_comeca(self, janela, prefixo):
        return "tbarbtnFindObject_97" if self.find_object and prefixo == "tbarbtnFindObject" else ""

    def resultados(self, principal):
        return list(self.janelas)

    def janela_de_resultado(self, h):
        return JanelaTela("Documents", h)

    def campos(self, janela):
        return self.linhas[self.linha][1]

    def teclar_no_controle(self, janela, classe, teclas):
        self.acoes.append("tecla {} em {}".format(teclas, classe))
        if not self.foco:
            return False
        if teclas == "{DOWN}":
            self.linha = min(self.linha + 1, len(self.linhas) - 1)
        return True

    def menu_aberto(self, caminho):
        self.acoes.append("menu " + " > ".join(caminho))
        if not self.menu_ok:
            raise ErroRobo("menu do botao direito: item 'File Operation' nao encontrado")
        self.copia_aberta = self.linhas[self.linha][0]

    def tem(self, janela, nome):
        return nome in ("OK", "Cancel")

    def habilitado(self, janela, nome):
        return True

    def titulo_atual(self, janela):
        return janela.titulo

    def clicar(self, janela, nome, por_mensagem=False):
        self.acoes.append("clicar {} em {}".format(nome, janela.titulo))
        if nome == "tbarbtnFindObject_97":
            self.janelas.append("h2")   # a busca abre uma janela nova de resultado
        if janela.titulo.startswith("Copy File") and nome in ("OK", "Cancel"):
            self.copia_aberta = None

    def aberta(self, janela, segundos=0.5):
        return janela.titulo.startswith("Copy File") and self.copia_aberta is not None

    def pausa(self, segundos):
        pass


class TesteAbrirLiberado(unittest.TestCase):
    def robo(self, tela, memoria=None):
        robo = Robo(tela, Config({"ROBO_ESPERA_SEGUNDOS": "3", "ROBO_LINHAS_MAX": "4"}), anotar=self.textos.append,
                    memoria=memoria if memoria is not None else Memoria())
        robo._buscar_no_editor = lambda pn: tela.acoes.append("busca " + pn)   # a busca ja tem os testes da troca
        return robo

    def setUp(self):
        self.textos = []

    def test_desenho_na_1a_linha_cancel_e_abre_o_product_da_2a(self):
        tela = TelaAbrir([("CATIA Drawing", painel_2d("M-1")), ("CATIA Product", painel("M-1"))])
        self.robo(tela).abrir_liberado("M-1", "NC", "CATIA Product")
        a = tela.acoes
        self.assertEqual(a[:3], ["frente ENOVIA SmarTeam", "clicar tbarbtnFindObject_97 em ENOVIA SmarTeam",
                                 "busca M-1"])
        self.assertIn("clicar Cancel em Copy File: CATIA Drawing", a)
        self.assertNotIn("clicar OK em Copy File: CATIA Drawing", a)
        self.assertEqual(a[-1], "clicar OK em Copy File: CATIA Product")
        self.assertEqual(a.count("menu File Operation > Open For > read"), 2)
        self.assertTrue(any("aberto pelo SmarTeam (linha 2" in t for t in self.textos), self.textos)

    def test_2d_e_3d_do_mesmo_pn_a_2a_vez_reconhece_o_desenho_sem_abrir(self):
        # Usuario (2026-12-11): na busca pelo PN pode vir o 3D e o desenho. A 1a vez a Copy File diz qual e qual; da 2a
        # em diante o formato da ficha ja diz, sem abrir a Copy File do desenho.
        memoria = Memoria()
        linhas = [("CATIA Drawing", painel_2d("M-1")), ("CATIA Product", painel("M-1"))]
        self.robo(TelaAbrir(linhas), memoria).abrir_liberado("M-1", "NC", "CATIA Product")
        linhas = [("CATIA Drawing", painel_2d("M-7", "B")), ("CATIA Product", painel("M-7", "B"))]
        tela = TelaAbrir(linhas)
        self.robo(tela, memoria).abrir_liberado("M-7", "B", "CATIA Product")
        self.assertEqual(tela.acoes.count("menu File Operation > Open For > read"), 1)
        self.assertNotIn("clicar Cancel em Copy File: CATIA Drawing", tela.acoes)
        self.assertEqual(tela.acoes[-1], "clicar OK em Copy File: CATIA Product")
        self.assertTrue(any("ficha de CATIA Drawing (formato conhecido)" in t for t in self.textos), self.textos)

    def test_formato_visto_com_duas_classes_volta_a_conferir_pela_copy_file(self):
        memoria = Memoria()
        self.robo(TelaAbrir([("CATIA Drawing", painel("M-1")), ("CATIA Product", painel("M-1"))]), memoria)             .abrir_liberado("M-1", "NC", "CATIA Product")
        tela = TelaAbrir([("CATIA Drawing", painel("M-1")), ("CATIA Product", painel("M-1"))])
        self.robo(tela, memoria).abrir_liberado("M-1", "NC", "CATIA Product")
        self.assertIn("clicar Cancel em Copy File: CATIA Drawing", tela.acoes)   # ambiguo: nao pula pela memoria
        self.assertEqual(tela.acoes[-1], "clicar OK em Copy File: CATIA Product")

    def test_linha_de_outra_revisao_ou_nao_liberada_nao_abre(self):
        tela = TelaAbrir([("CATIA Product", painel("M-1", rev="NC.03", estado="Checked In")),
                          ("CATIA Product", painel("M-1", catia="")),
                          ("CATIA Product", painel("M-1"))])
        self.robo(tela).abrir_liberado("M-1", "NC", "CATIA Product")
        self.assertEqual(tela.acoes.count("menu File Operation > Open For > read"), 1)
        self.assertEqual(tela.acoes.count("tecla {DOWN} em TTDMGrid"), 2)
        self.assertEqual(tela.acoes[-1], "clicar OK em Copy File: CATIA Product")

    def test_nenhuma_linha_certa_para_sem_abrir(self):
        tela = TelaAbrir([("CATIA Product", painel("M-9"))])
        with self.assertRaisesRegex(ErroRobo, "nenhuma linha do resultado e M-1 rev NC CATIA Product Released"):
            self.robo(tela).abrir_liberado("M-1", "NC", "CATIA Product")
        self.assertFalse(any(a.startswith("menu") for a in tela.acoes))

    def test_sem_foco_na_lista_nao_tecla_o_botao_direito(self):
        tela = TelaAbrir([("CATIA Product", painel("M-1"))], foco=False)
        with self.assertRaisesRegex(ErroRobo, "o foco nao ficou na lista"):
            self.robo(tela).abrir_liberado("M-1", "NC", "CATIA Product")
        self.assertFalse(any(a.startswith("menu") for a in tela.acoes))

    def test_sem_find_object_para_antes_de_clicar(self):
        tela = TelaAbrir([("CATIA Product", painel("M-1"))], find_object=False)
        with self.assertRaisesRegex(ErroRobo, "Find Object"):
            self.robo(tela).abrir_liberado("M-1", "NC", "CATIA Product")
        self.assertEqual(tela.acoes, ["frente ENOVIA SmarTeam"])

    def test_menu_sem_o_item_para(self):
        tela = TelaAbrir([("CATIA Product", painel("M-1"))], menu_ok=False)
        with self.assertRaisesRegex(ErroRobo, "File Operation"):
            self.robo(tela).abrir_liberado("M-1", "NC", "CATIA Product")

    def test_config(self):
        self.assertTrue(robo_abre(Config({})))
        self.assertTrue(robo_abre(Config({"ABRIR_LIBERADO": "robo"})))
        self.assertFalse(robo_abre(Config({"ABRIR_LIBERADO": "USUARIO"})))
        self.assertFalse(robo_abre(Config({"ABRIR_LIBERADO": "ARQUIVO"})))
