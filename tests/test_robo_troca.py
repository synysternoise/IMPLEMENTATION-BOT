"""Robo: troca do componente pelo SmarTeam (Replace Component > SmarTeam), com uma tela falsa (roda sem CATIA).
Caminho tirado do espiao e das fotos do usuario de 2026-12-05. PNs ficticios."""
import unittest

from ciclopn.config import Config
from ciclopn.robo_smarteam import (ControleTela, ErroRobo, JanelaTela, Robo, TrocaRobo, classe_do_arquivo)


class TelaTroca(object):
    """Imita as janelas da troca. linhas: (classe, PN) de cada linha do resultado da busca, na ordem da lista."""

    def __init__(self, file_selection=True, replace_abre=True, usuario_abre_replace_apos=None,
                 buscas=("All Documents",), linhas=(("CATIA Drawing", "P-2"), ("CATIA Part", "P-2")),
                 pn_entra=True, ficha_abre=True, usuario_ok_apos=None, impactos=True, file_selection_atrasada=False):
        self.acoes = []
        self.file_selection_atrasada = file_selection_atrasada   # a File Selection abre por cima logo depois da Browse
        self.file_selection = file_selection
        self.replace_aberto = replace_abre
        self.usuario_abre_replace_apos = usuario_abre_replace_apos   # consultas ate o usuario abrir o Replace
        self.consultas_browse = 0
        self.buscas = list(buscas)          # lista do Search Editor; a selecionada comeca na 1a
        self.busca_sel = 0
        self.busca_aberta = None
        self.linhas = list(linhas)
        self.linha_sel = 0
        self.pn_entra = pn_entra
        self.ficha_abre = ficha_abre
        self.ficha_aberta = False
        self.usuario_ok_apos = usuario_ok_apos   # consultas ate o usuario clicar Ok no Replace a Component
        self.consultas_dialogo = 0
        self.dialogo_aberto = False
        self.impactos = impactos
        self.campo_pn = ControleTela("Edit", "TNewMaskEdit", "", retangulo=(100, 40))
        self.outros = [ControleTela("Edit", "TNewMaskEdit", "", retangulo=(100, 80)),
                       ControleTela("ComboBox", "SMTLookupCombo", "", retangulo=(100, 20))]

    def trazer_catia(self):
        self.acoes.append("catia na frente")

    def pausa(self, segundos):
        pass

    def esperar(self, classe="", titulo="", titulo_comeca="", ident="", segundos=60, obrigatoria=True):
        if titulo == "File Selection":
            if self.file_selection and self.replace_aberto:
                return JanelaTela("File Selection")
            return None
        if titulo == "Browse":
            self.consultas_browse += 1
            if not self.replace_aberto and self.usuario_abre_replace_apos is not None and \
                    self.consultas_browse >= self.usuario_abre_replace_apos:
                self.replace_aberto, self.file_selection = True, False
            pronta = self.replace_aberto and not self.file_selection
            if pronta and self.file_selection_atrasada:
                self.file_selection_atrasada = False
                self.file_selection = True
            return JanelaTela("Browse") if pronta else None
        if classe == "TfrmOpenDialog":
            self.dialogo_aberto = True
            return JanelaTela("Replace a Component")
        if classe == "TfrmSearchEditor":
            return JanelaTela("Search Editor")
        if classe == "TfrmSearchDetails":
            if self.busca_aberta is None:
                return None
            return JanelaTela("Search by Attribute - " + self.busca_aberta)
        if classe == "TfrmObjectAttribute":
            return JanelaTela("Profile Card") if self.ficha_aberta else None
        if titulo == "Impacts On Replace":
            return JanelaTela("Impacts On Replace") if self.impactos and not self.dialogo_aberto else None
        if obrigatoria:
            raise ErroRobo("a janela esperada nao abriu ({})".format(classe or titulo))
        return None

    def fechar_janela(self, janela):
        self.acoes.append("fechar " + janela.titulo)
        if janela.titulo == "File Selection":
            self.file_selection = False

    def tem(self, janela, nome):
        if janela.titulo == "Profile Card":
            return nome == "Cancel"
        return True

    def clicar(self, janela, nome, por_mensagem=False):
        self.acoes.append("clicar {} em {}".format(nome, janela.titulo))
        if nome == "Modify":
            self.busca_aberta = self.buscas[self.busca_sel] if self.busca_sel < len(self.buscas) else None
        elif nome == "Close" and janela.titulo.startswith("Search by Attribute"):
            self.busca_aberta = None
        elif nome == "Run" and janela.titulo.startswith("Search by Attribute"):
            self.busca_aberta = None
        elif nome == "Show Profile Card":
            self.ficha_aberta = self.ficha_abre
        elif nome == "Cancel" and janela.titulo == "Profile Card":
            self.ficha_aberta = False
        elif nome == "Ok" and janela.titulo == "Replace a Component":
            self.dialogo_aberto = False

    def aberta(self, janela, segundos=0.5):
        if janela.titulo.startswith("Search by Attribute"):
            return self.busca_aberta is not None
        if janela.titulo == "Replace a Component":
            self.consultas_dialogo += 1
            if self.usuario_ok_apos is not None and self.consultas_dialogo >= self.usuario_ok_apos:
                self.dialogo_aberto = False
            return self.dialogo_aberto
        if janela.titulo == "Profile Card":
            return self.ficha_aberta
        if janela.titulo == "Search Editor":
            return False   # fecha sozinho depois do Run (espiao)
        return False

    def teclar_no_controle(self, janela, classe, teclas):
        self.acoes.append("teclar {} em {}".format(teclas, janela.titulo))
        if janela.titulo == "Search Editor":
            self.busca_sel = 0 if teclas == "^{HOME}" else self.busca_sel + 1
        elif janela.titulo == "Replace a Component":
            self.linha_sel = 0 if teclas == "^{HOME}" else min(self.linha_sel + 1, len(self.linhas) - 1)
        return True

    def campos(self, janela):
        return [self.outros[1], self.outros[0], self.campo_pn]

    def campos_classe(self, janela, classe):
        if janela.titulo != "Profile Card":
            return []
        cls, pn = self.linhas[self.linha_sel]
        if classe == "SMTComboBox":
            return [ControleTela("ComboBox", "SMTComboBox", cls)]
        if classe == "TNewMaskEdit":
            return [ControleTela("Edit", "TNewMaskEdit", "NC.01"), ControleTela("Edit", "TNewMaskEdit", pn)]
        return []

    def digitar(self, controle, texto, lista=False):
        self.acoes.append("digitar {}".format(texto))
        if self.pn_entra:
            controle.valor = texto

    def valor(self, controle):
        return controle.valor


class TesteTrocaPeloSmarTeam(unittest.TestCase):
    def setUp(self):
        self.config = Config({"ROBO_ESPERA_SEGUNDOS": "5", "ROBO_ESPERA_USUARIO": "6", "ROBO_ESPERA_REPLACE": "3"})
        self.feitos = []

    def troca(self, classe="CATIA Part"):
        return TrocaRobo("P-1", "P-2", classe, lambda: self.feitos.append("iniciar"),
                         lambda: self.feitos.append("conferir") or "inst.1 agora P-2")

    def rodar(self, tela, troca=None):
        textos = []
        robo = Robo(tela, self.config, anotar=textos.append)
        robo.trocar_componentes([troca or self.troca()])
        return textos

    def test_caminho_do_usuario_ate_impacts_e_confere_no_catia(self):
        tela = TelaTroca()
        textos = self.rodar(tela)
        self.assertEqual(self.feitos, ["iniciar", "conferir"])
        a = tela.acoes
        ordem = ["fechar File Selection", "clicar SmarTeamDocSelector em Browse", "clicar Find Object em Replace a Component",
                 "clicar Modify em Search Editor", "digitar P-2", "clicar Run em Search by Attribute - All Documents",
                 "clicar Ok em Replace a Component", "clicar OK em Impacts On Replace"]
        posicoes = [a.index(x) for x in ordem]
        self.assertEqual(posicoes, sorted(posicoes), a)
        # 1a linha e o desenho: leu, fechou a ficha e desceu; a 2a (CATIA Part) foi a escolhida
        self.assertEqual(a.count("clicar Show Profile Card em Replace a Component"), 2)
        self.assertIn("teclar {DOWN} em Replace a Component", a)
        self.assertEqual(tela.campo_pn.valor, "P-2")   # o campo de cima e o Part Number
        self.assertTrue(any("troca conferida no CATIA: inst.1 agora P-2" in t for t in textos))

    def test_file_selection_que_abre_por_cima_da_browse_e_fechada_antes_do_clique_no_smarteam(self):
        # 2026-12-05: a Browse apareceu, a File Selection abriu por cima dela e o clique no SmarTeam caiu na File
        # Selection (pasta START_UP). Agora a Browse so e usada com a File Selection fechada.
        tela = TelaTroca(file_selection=False, file_selection_atrasada=True)
        self.rodar(tela)
        a = tela.acoes
        self.assertIn("fechar File Selection", a)
        self.assertEqual(a.count("clicar SmarTeamDocSelector em Browse"), 1)
        self.assertLess(a.index("fechar File Selection"), a.index("clicar SmarTeamDocSelector em Browse"))

    def test_busca_selecionada_errada_desce_na_lista_ate_all_documents(self):
        tela = TelaTroca(buscas=("All CATIA Documents", "Parts Lists", "All Documents"))
        self.rodar(tela)
        self.assertEqual(tela.acoes.count("clicar Modify em Search Editor"), 4)   # 1a, Home, Down, Down
        self.assertIn("clicar Close em Search by Attribute - All CATIA Documents", tela.acoes)
        self.assertIn("clicar Run em Search by Attribute - All Documents", tela.acoes)

    def test_replace_que_nao_abre_pede_ao_usuario_e_segue(self):
        tela = TelaTroca(replace_abre=False, usuario_abre_replace_apos=5)
        textos = self.rodar(tela)
        self.assertTrue(any("FALTA VOCE: o Replace Component nao abriu" in t for t in textos))
        self.assertEqual(self.feitos, ["iniciar", "conferir"])

    def test_replace_que_ninguem_abre_e_parada_manual(self):
        from ciclopn.robo_smarteam import ParadaManual
        with self.assertRaises(ParadaManual):
            self.rodar(TelaTroca(replace_abre=False))

    def test_ficha_que_nao_abre_deixa_o_usuario_escolher_a_linha(self):
        tela = TelaTroca(ficha_abre=False, usuario_ok_apos=3)
        textos = self.rodar(tela)
        self.assertTrue(any("FALTA VOCE: na janela Replace a Component clique na linha CATIA Part P-2" in t
                            for t in textos))
        self.assertNotIn("clicar Ok em Replace a Component", tela.acoes)
        self.assertEqual(self.feitos, ["iniciar", "conferir"])

    def test_classe_desconhecida_nao_escolhe_sozinho(self):
        tela = TelaTroca(usuario_ok_apos=2)
        self.rodar(tela, self.troca(classe=""))
        self.assertNotIn("clicar Show Profile Card em Replace a Component", tela.acoes)
        self.assertNotIn("clicar Ok em Replace a Component", tela.acoes)

    def test_sem_linha_do_part_nao_clica_ok(self):
        tela = TelaTroca(linhas=(("CATIA Drawing", "P-2"),), usuario_ok_apos=4)
        self.rodar(tela)
        self.assertNotIn("clicar Ok em Replace a Component", tela.acoes)

    def test_pn_que_nao_entra_no_campo_nao_roda_a_busca(self):
        tela = TelaTroca(pn_entra=False)
        with self.assertRaises(ErroRobo) as ctx:
            self.rodar(tela)
        self.assertIn("nao cliquei Run", str(ctx.exception))
        self.assertFalse(any(x.startswith("clicar Run") for x in tela.acoes))

    def test_falha_ao_iniciar_no_catia_vira_erro_do_robo(self):
        def falha():
            raise RuntimeError("selecao vazia")
        with self.assertRaises(ErroRobo) as ctx:
            self.rodar(TelaTroca(), TrocaRobo("P-1", "P-2", "CATIA Part", falha, lambda: ""))
        self.assertIn("selecao vazia", str(ctx.exception))


class TesteClasseDoArquivo(unittest.TestCase):
    def test_pela_extensao(self):
        self.assertEqual(classe_do_arquivo("P-2_123_687.CATPart"), "CATIA Part")
        self.assertEqual(classe_do_arquivo("M-2.catproduct"), "CATIA Product")
        self.assertEqual(classe_do_arquivo("D-2.CATDrawing"), "")


if __name__ == "__main__":
    unittest.main()
