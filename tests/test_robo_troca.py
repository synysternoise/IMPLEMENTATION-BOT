"""Robo: troca do componente pelo SmarTeam (Replace Component > SmarTeam), com uma tela falsa (roda sem CATIA).
Caminho tirado do espiao e das fotos do usuario de 2026-12-05. PNs ficticios."""
import tempfile
import unittest

from ciclopn.config import Config
from ciclopn.robo_smarteam import (ControleTela, ErroRobo, JanelaTela, Robo, TrocaRobo, classe_do_arquivo)


class MemoriaFalsa(object):
    def __init__(self, dados=None):
        self.dados = dict(dados or {})

    def ler(self, chave):
        return self.dados.get(chave)

    def gravar(self, chave, valor):
        self.dados[chave] = valor


class TelaTroca(object):
    """Imita as janelas da troca. linhas: (classe, PN) de cada linha do resultado da busca, na ordem da lista."""

    def __init__(self, file_selection=True, replace_abre=True, usuario_abre_replace_apos=None,
                 buscas=("All Documents",), linhas=(("CATIA Drawing", "P-2"), ("CATIA Part", "P-2")),
                 pn_entra=True, ficha_abre=True, usuario_ok_apos=None, impactos=True, file_selection_atrasada=False,
                 selecao="inicial", modify_desabilitado=False, titulo_atrasado=False, classe_dialogo="CATIA Part",
                 ok_habilitado=True, ok_ao_teclar=True, leituras_ate_titulo=1, titulo_completo=None,
                 relatorios=0, relatorios_depois=0, relatorio_com_continue=True, classe_segue_linha=False,
                 linha_inicial=0):
        self.acoes = []
        # Class name do Replace a Component = classe da linha selecionada (lote real de 2026-12-10: 1a linha = desenho)
        self.classe_segue_linha = classe_segue_linha
        # Relatorio do SmarTeam no Copy File do componente que entra (foto de 2026-12-05, Warning 00373): quantos
        # aparecem antes do Impacts On Replace e quantos logo depois dele
        self.relatorios, self.relatorios_depois = relatorios, relatorios_depois
        self.relatorio_com_continue = relatorio_com_continue
        self.impactos_clicado = False
        # Lista do resultado: "inicial" = a busca ja deixa a 1a linha selecionada; "ao_descer" = Show Profile Card so
        # habilita depois de uma seta para baixo; "nunca" = nunca habilita (2026-12-05: desabilitado depois de Ctrl+Home)
        self.selecao = selecao
        self.linha_selecionada = selecao == "inicial"
        self.modify_desabilitado = modify_desabilitado   # nenhuma busca selecionada no Search Editor ate uma seta
        self.titulo_atrasado = titulo_atrasado   # a janela da busca aparece com o titulo incompleto
        self.leituras_ate_titulo = leituras_ate_titulo   # quantas leituras do titulo ate o SmarTeam completar
        self.titulo_completo = titulo_completo   # titulo completo diferente do padrao (espacos, maiusculas)
        self.leituras_titulo = 0
        self.classe_dialogo = classe_dialogo   # "Class name" do Replace a Component (foto de 2026-12-05: CATIA Part)
        self.ok_habilitado = ok_habilitado     # Ok do Replace a Component (linha selecionada)
        self.ok_ao_teclar = ok_ao_teclar       # seta na lista seleciona a linha e habilita o Ok
        self.file_selection_atrasada = file_selection_atrasada   # a File Selection abre por cima logo depois da Browse
        self.file_selection = file_selection
        self.replace_aberto = replace_abre
        self.usuario_abre_replace_apos = usuario_abre_replace_apos   # consultas ate o usuario abrir o Replace
        self.consultas_browse = 0
        self.buscas = list(buscas)          # lista do Search Editor; a selecionada comeca na 1a
        self.busca_sel = 0
        self.busca_aberta = None
        self.linhas = list(linhas)
        self.linha_sel = linha_inicial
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

    def esperar(self, classe="", titulo="", titulo_comeca="", ident="", segundos=60, obrigatoria=True, rapido=False):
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
            if self.titulo_atrasado:
                return JanelaTela("Search by Attribute")
            return JanelaTela("Search by Attribute - " + self.busca_aberta)
        if classe == "TfrmObjectAttribute":
            return JanelaTela("Profile Card") if self.ficha_aberta else None
        if titulo_comeca == "Life Cycle and File Operations Report":
            if self.dialogo_aberto:
                return None
            if self.relatorios or (self.impactos_clicado and self.relatorios_depois):
                return JanelaTela("Life Cycle and File Operations Report")
            return None
        if titulo == "Impacts On Replace":
            if self.relatorios or self.impactos_clicado:
                return None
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
        if janela.titulo == "Life Cycle and File Operations Report":
            return nome != "Continue" or self.relatorio_com_continue
        return True

    def textos(self, janela):
        return ["Warning No: 00373 File 'N-1.CATPart' of object 'N-1 STDCATPART'"]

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
        elif nome == "OK" and janela.titulo == "Impacts On Replace":
            self.impactos_clicado = True
        elif nome == "Continue" and janela.titulo == "Life Cycle and File Operations Report":
            if self.relatorios:
                self.relatorios -= 1
            else:
                self.relatorios_depois -= 1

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
            if teclas == "{UP}":
                self.busca_sel = max(0, self.busca_sel - 1)
            elif teclas.startswith("{UP"):
                self.busca_sel = 0
            elif teclas == "{DOWN}":
                self.busca_sel += 1
            self.modify_desabilitado = False
        elif janela.titulo == "Replace a Component":
            if teclas == "{UP}":
                self.linha_sel = max(0, self.linha_sel - 1)
            elif teclas.startswith("{UP"):
                self.linha_sel = 0
            elif teclas == "{DOWN}":
                self.linha_sel = min(self.linha_sel + 1, len(self.linhas) - 1)
                if self.selecao == "ao_descer":
                    self.linha_selecionada = True
            if self.ok_ao_teclar:
                self.ok_habilitado = True
        return True

    def habilitado(self, janela, nome):
        if nome == "Modify":
            return not self.modify_desabilitado
        if nome == "Show Profile Card":
            return self.linha_selecionada
        if nome == "Ok" and janela.titulo == "Replace a Component":
            return self.ok_habilitado
        return True

    def combos(self, janela):
        if janela.titulo == "Replace a Component":
            if self.classe_segue_linha:
                return [ControleTela("ComboBox", "TComboBox", self.linhas[self.linha_sel][0])]
            return [ControleTela("ComboBox", "TComboBox", self.classe_dialogo)]
        return []

    def titulo_atual(self, janela):
        if janela.titulo == "Search by Attribute" and self.busca_aberta is not None:
            self.leituras_titulo += 1
            if self.leituras_titulo >= self.leituras_ate_titulo:
                janela.titulo = self.titulo_completo or "Search by Attribute - " + self.busca_aberta
        return janela.titulo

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
        # Raiz propria por teste: a memoria do robo (linha da busca lembrada) de um teste nao vale para o outro
        self._raiz = tempfile.TemporaryDirectory()
        self.addCleanup(self._raiz.cleanup)
        self.config = Config({"ROBO_ESPERA_SEGUNDOS": "5", "ROBO_ESPERA_USUARIO": "6", "ROBO_ESPERA_REPLACE": "3"},
                             raiz=self._raiz.name)
        self.feitos = []

    def troca(self, classe="CATIA Part", documentos=1):
        return TrocaRobo("P-1", "P-2", classe, lambda: self.feitos.append("iniciar"),
                         lambda: self.feitos.append("conferir") or "inst.1 agora P-2", documentos=documentos)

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
        # Class name CATIA Part, 1 documento no banco, linha ja selecionada: Ok direto, sem Show Profile Card (que abre
        # a ficha numa janela do SmarTeam) e sem teclar na lista
        self.assertNotIn("clicar Show Profile Card em Replace a Component", a)
        self.assertFalse(any(x.startswith("teclar") and x.endswith("Replace a Component") for x in a))
        self.assertFalse(any("^{HOME}" in x for x in a))   # Ctrl+Home tira a selecao (teste real de 2026-12-05)
        self.assertFalse(any("FALTA VOCE" in t for t in textos))
        self.assertEqual(tela.campo_pn.valor, "P-2")   # o campo de cima e o Part Number
        self.assertTrue(any("troca conferida no CATIA: inst.1 agora P-2" in t for t in textos))

    def test_relatorio_do_smarteam_na_troca_clica_continue_e_segue_sem_o_usuario(self):
        # Foto de 2026-12-05: "Life Cycle and File Operations Report" (Warning 00373 de peca de norma) no Copy File do
        # componente que entra; o usuario clica Continue. Aparece com frequencia nas trocas: o robo faz igual.
        tela = TelaTroca(relatorios=2, relatorios_depois=1)
        robo = Robo(tela, self.config, anotar=lambda t: None)
        textos = []
        robo.anotar = textos.append
        robo.trocar_componentes([self.troca()])
        a = tela.acoes
        self.assertEqual(a.count("clicar Continue em Life Cycle and File Operations Report"), 3)
        primeiro_continue = a.index("clicar Continue em Life Cycle and File Operations Report")
        self.assertLess(a.index("clicar Ok em Replace a Component"), primeiro_continue)
        self.assertLess(primeiro_continue, a.index("clicar OK em Impacts On Replace"))
        self.assertEqual((tela.relatorios, tela.relatorios_depois), (0, 0))
        self.assertEqual(self.feitos, ["iniciar", "conferir"])
        self.assertFalse(any("FALTA VOCE" in t for t in textos))
        self.assertTrue(any("Warning No: 00373" in t and "clicando Continue" in t for t in textos), textos)
        self.assertEqual(len(robo.avisos), 3)

    def test_relatorio_sem_continue_para_sem_clicar(self):
        tela = TelaTroca(relatorios=1, relatorio_com_continue=False)
        with self.assertRaisesRegex(ErroRobo, "sem o botao Continue"):
            self.rodar(tela)
        self.assertNotIn("clicar Cancel em Life Cycle and File Operations Report", tela.acoes)
        self.assertEqual(self.feitos, ["iniciar"])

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
        self.assertEqual(tela.acoes.count("clicar Modify em Search Editor"), 4)   # 1a, topo, Down, Down
        self.assertIn("clicar Close em Search by Attribute - All CATIA Documents", tela.acoes)
        self.assertIn("clicar Run em Search by Attribute - All Documents", tela.acoes)

    def test_busca_achada_fica_lembrada_e_na_proxima_vai_direto(self):
        # Lote real de 2026-12-08 (foto): abria as buscas uma por uma ate a All Documents (linha 4 da lista).
        buscas = ("All CATIA Documents", "Reporting Tools - Smarteam", "Parts Lists", "All Documents")
        memoria = MemoriaFalsa()
        tela = TelaTroca(buscas=buscas)
        Robo(tela, self.config, anotar=lambda t: None, memoria=memoria).trocar_componentes([self.troca()])
        self.assertEqual(memoria.dados, {"linha da busca ALL DOCUMENTS": 3})
        self.assertEqual(tela.acoes.count("clicar Modify em Search Editor"), 5)   # 1a selecionada, topo, 3 abaixo

        tela = TelaTroca(buscas=buscas)
        textos = []
        Robo(tela, self.config, anotar=textos.append, memoria=memoria).trocar_componentes([self.troca()])
        self.assertEqual(tela.acoes.count("clicar Modify em Search Editor"), 1)
        self.assertNotIn("clicar Close em Search by Attribute - All CATIA Documents", tela.acoes)
        self.assertIn("clicar Run em Search by Attribute - All Documents", tela.acoes)
        self.assertTrue(any("'All Documents' direto na linha 4 (lembrada)" in t for t in textos))

    def test_linha_lembrada_que_mudou_procura_de_novo_e_corrige(self):
        memoria = MemoriaFalsa({"linha da busca ALL DOCUMENTS": 3})
        tela = TelaTroca(buscas=("All CATIA Documents", "All Documents", "Parts Lists", "Workflow"))
        textos = []
        Robo(tela, self.config, anotar=textos.append, memoria=memoria).trocar_componentes([self.troca()])
        self.assertIn("clicar Run em Search by Attribute - All Documents", tela.acoes)
        self.assertEqual(memoria.dados, {"linha da busca ALL DOCUMENTS": 1})
        self.assertTrue(any("a linha lembrada (4) nao e mais 'All Documents'" in t for t in textos))
        self.assertFalse(any("FALTA VOCE" in t for t in textos))

    def test_ok_desabilitado_seleciona_a_1a_linha_pelo_teclado_e_confere(self):
        tela = TelaTroca(ok_habilitado=False)
        textos = self.rodar(tela)
        a = tela.acoes
        self.assertLess(a.index("teclar {UP 25} em Replace a Component"), a.index("clicar Ok em Replace a Component"))
        self.assertFalse(any("FALTA VOCE" in t for t in textos))

    def test_ok_que_nunca_habilita_nao_e_clicado_e_pede_ao_usuario(self):
        tela = TelaTroca(ok_habilitado=False, ok_ao_teclar=False, usuario_ok_apos=3)
        textos = self.rodar(tela)
        self.assertNotIn("clicar Ok em Replace a Component", tela.acoes)
        self.assertTrue(any("Ok desabilitado" in t for t in textos))
        self.assertTrue(any("FALTA VOCE: na janela Replace a Component" in t for t in textos))
        self.assertEqual(self.feitos, ["iniciar", "conferir"])

    def test_class_name_de_outra_classe_nao_escolhe_sozinho(self):
        tela = TelaTroca(classe_dialogo="CATIA Drawing", usuario_ok_apos=3)
        textos = self.rodar(tela)
        self.assertNotIn("clicar Ok em Replace a Component", tela.acoes)
        self.assertTrue(any("o Class name da janela nao e CATIA Part (listas lidas: 'CATIA Drawing')" in t
                            for t in textos))
        self.assertEqual(self.feitos, ["iniciar", "conferir"])

    def test_primeira_linha_e_o_desenho_desce_ate_o_part_e_clica_ok(self):
        # Lote real de 2026-12-10: "Class name: CATIA Drawing" (desenho do mesmo PN na 1a linha); o usuario clicou no Part
        tela = TelaTroca(classe_segue_linha=True)
        textos = self.rodar(tela)
        a = tela.acoes
        self.assertIn("teclar {DOWN} em Replace a Component", a)
        self.assertIn("clicar Ok em Replace a Component", a)
        self.assertLess(a.index("teclar {DOWN} em Replace a Component"), a.index("clicar Ok em Replace a Component"))
        self.assertEqual(tela.linhas[tela.linha_sel][0], "CATIA Part")
        # nao volta para a 1a linha depois de descer
        self.assertFalse([x for x in a if x.startswith("teclar {UP")])
        self.assertTrue(any("desci 1 linha(s) ate CATIA Part" in t for t in textos))
        self.assertFalse(any("FALTA VOCE" in t for t in textos))
        self.assertEqual(self.feitos, ["iniciar", "conferir"])

    def test_part_mais_abaixo_desce_varias_linhas(self):
        linhas = (("CATIA Drawing", "P-2"), ("CATIA Drawing", "P-2"), ("Document", "P-2"), ("CATIA Part", "P-2"))
        tela = TelaTroca(classe_segue_linha=True, linhas=linhas)
        textos = self.rodar(tela)
        self.assertIn("clicar Ok em Replace a Component", tela.acoes)
        self.assertEqual(tela.linha_sel, 3)
        self.assertTrue(any("desci 3 linha(s) ate CATIA Part" in t for t in textos))

    def test_sem_linha_da_classe_nao_clica_ok_e_pede_ao_usuario(self):
        linhas = (("CATIA Drawing", "P-2"), ("Document", "P-2"))
        tela = TelaTroca(classe_segue_linha=True, linhas=linhas, usuario_ok_apos=3)
        textos = self.rodar(tela)
        self.assertNotIn("clicar Ok em Replace a Component", tela.acoes)
        self.assertTrue(any("o Class name nao chegou em CATIA Part" in t for t in textos))
        self.assertTrue(any("FALTA VOCE: na janela Replace a Component" in t for t in textos))

    def test_mais_de_um_documento_nao_desce_procurando(self):
        tela = TelaTroca(classe_segue_linha=True, usuario_ok_apos=3)
        self.rodar(tela, self.troca(documentos=2))
        self.assertNotIn("teclar {DOWN} em Replace a Component", tela.acoes)
        self.assertNotIn("clicar Ok em Replace a Component", tela.acoes)

    def test_mais_de_um_documento_da_classe_no_banco_nao_escolhe_sozinho(self):
        tela = TelaTroca(usuario_ok_apos=3)
        textos = self.rodar(tela, self.troca(documentos=2))
        self.assertNotIn("clicar Ok em Replace a Component", tela.acoes)
        self.assertTrue(any("o banco tem 2 documentos CATIA Part com o PN P-2" in t for t in textos))

    def test_sem_contagem_do_banco_nao_escolhe_sozinho(self):
        tela = TelaTroca(usuario_ok_apos=3)
        textos = self.rodar(tela, self.troca(documentos=None))
        self.assertNotIn("clicar Ok em Replace a Component", tela.acoes)
        self.assertTrue(any("o banco nao informou" in t for t in textos))

    def test_titulo_da_busca_que_chega_depois_da_janela_nao_fecha_a_busca_certa(self):
        # Teste real de 2026-12-05: a 1a busca aberta foi fechada como "outra" e o robo foi para a lista
        tela = TelaTroca(titulo_atrasado=True)
        textos = self.rodar(tela)
        a = tela.acoes
        self.assertEqual(a.count("clicar Modify em Search Editor"), 1)
        self.assertFalse(any(x.startswith("clicar Close em Search by Attribute") for x in a))
        self.assertIn("clicar Run em Search by Attribute - All Documents", a)
        self.assertTrue(any("busca aberta: 'Search by Attribute - All Documents'" in t for t in textos))

    def test_titulo_que_demora_varios_segundos_espera_o_titulo_completo(self):
        # 2o teste real de 2026-12-05: a busca certa foi fechada 2 vezes mesmo relendo o titulo por 3 s
        tela = TelaTroca(titulo_atrasado=True, leituras_ate_titulo=8)
        self.rodar(tela)
        self.assertEqual(tela.acoes.count("clicar Modify em Search Editor"), 1)
        self.assertIn("clicar Run em Search by Attribute - All Documents", tela.acoes)

    def test_titulo_com_espacos_e_maiusculas_diferentes_e_a_busca_certa(self):
        tela = TelaTroca(titulo_atrasado=True, titulo_completo="Search by Attribute -  ALL DOCUMENTS ")
        self.rodar(tela)
        self.assertEqual(tela.acoes.count("clicar Modify em Search Editor"), 1)
        self.assertFalse(any(x.startswith("clicar Close em Search by Attribute") for x in tela.acoes))

    def test_modify_desabilitado_escolhe_a_busca_pelo_teclado_antes_de_clicar(self):
        tela = TelaTroca(modify_desabilitado=True)
        textos = self.rodar(tela)
        a = tela.acoes
        self.assertTrue(any("Modify desabilitado" in t for t in textos))
        self.assertLess(a.index("teclar {UP 25} em Search Editor"), a.index("clicar Modify em Search Editor"))
        self.assertIn("clicar Run em Search by Attribute - All Documents", a)

    def test_replace_que_nao_abre_pede_ao_usuario_e_segue(self):
        tela = TelaTroca(replace_abre=False, usuario_abre_replace_apos=5)
        textos = self.rodar(tela)
        self.assertTrue(any("FALTA VOCE: o Replace Component nao abriu" in t for t in textos))
        self.assertEqual(self.feitos, ["iniciar", "conferir"])

    def test_replace_que_ninguem_abre_e_parada_manual(self):
        from ciclopn.robo_smarteam import ParadaManual
        with self.assertRaises(ParadaManual):
            self.rodar(TelaTroca(replace_abre=False))

    def test_classe_desconhecida_nao_escolhe_sozinho(self):
        tela = TelaTroca(usuario_ok_apos=2)
        self.rodar(tela, self.troca(classe=""))
        self.assertNotIn("clicar Show Profile Card em Replace a Component", tela.acoes)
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


class TesteDocumentosDaClasse(unittest.TestCase):
    """O ciclo conta no banco os documentos da classe do componente (TDM_ID distintos): o robo so escolhe com 1."""

    def contar(self, st, classe="CATIA Part"):
        from types import SimpleNamespace
        from ciclopn.ciclo import Ciclo
        return Ciclo._documentos_da_classe(SimpleNamespace(st=st), "P-2", classe)

    def test_conta_tdm_id_distintos_da_classe(self):
        from types import SimpleNamespace as L
        linhas = [L(classe=687, tdm_id="SJ_CATPRT-1"), L(classe=687, tdm_id="SJ_CATPRT-1"),   # 2 iteracoes, 1 doc
                  L(classe=684, tdm_id="SJ_CATDRW-1"), L(classe=258, tdm_id="DOC-1")]
        st = L(linhas_do_pn=lambda pn: linhas)
        self.assertEqual(self.contar(st), 1)
        self.assertEqual(self.contar(st, "CATIA Product"), 0)
        self.assertIsNone(self.contar(st, ""))

    def test_simulado_ou_leitura_que_falha_nao_informa(self):
        from types import SimpleNamespace as L

        def falha(pn):
            raise RuntimeError("banco fora")
        self.assertIsNone(self.contar(L()))
        self.assertIsNone(self.contar(L(linhas_do_pn=falha)))


class TesteClasseDoArquivo(unittest.TestCase):
    def test_pela_extensao(self):
        self.assertEqual(classe_do_arquivo("P-2_123_687.CATPart"), "CATIA Part")
        self.assertEqual(classe_do_arquivo("M-2.catproduct"), "CATIA Product")
        self.assertEqual(classe_do_arquivo("D-2.CATDrawing"), "")


if __name__ == "__main__":
    unittest.main()
