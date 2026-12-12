"""Robo das telas do SmarTeam com uma tela falsa montada a partir do espiao de 2026-12-01 (valores ficticios)."""
import unittest
import unittest.mock

from ciclopn.config import Config
from types import SimpleNamespace

from ciclopn.robo_smarteam import janela_de_carga, janela_do_registro, pn_que_ja_existe
from ciclopn.robo_smarteam import (ControleTela, ErroRobo, JanelaTela, Robo, TelaPywinauto, achar_campos, achar_eccns,
                                   escapar_teclas)


def ficha(pn="P-501", projeto=""):
    """Campos do Profile Card na ordem do teste de clique (espiao): listas [ECCN Doc, ECCN Prod Matl, ..., Phase,
    outra]."""
    return [ControleTela("Edit", "TNewMaskEdit", "M1"), ControleTela("Edit", "TNewMaskEdit", ""),
            ControleTela("ComboBox", "SMTLookupCombo", ""), ControleTela("ComboBox", "SMTLookupCombo", ""),
            ControleTela("Edit", "SMTMemo", ""), ControleTela("Edit", "TNewMaskEdit", ""),
            ControleTela("Edit", "TNewMaskEdit", "CATIAV5-6R2017"), ControleTela("Edit", "TNewMaskEdit", projeto),
            ControleTela("Edit", "TNewMaskEdit", "SA"), ControleTela("Edit", "TNewMaskEdit", pn),
            ControleTela("Edit", "TNewMaskEdit", "SUPORTE"),
            ControleTela("ComboBox", "SMTLookupCombo", "Production Release"),
            ControleTela("ComboBox", "SMTLookupCombo", "")]


class TelaFalsa(object):
    def __init__(self, erros=("Error No: 00042\r\nAttribute 'ECCN Prod Matl' is mandatory",), botao_check_in="OK",
                 projeto="", eccn_aceita=True, aviso_catia=False, nome_arquivo="", nome_so_pelo_teclado=False,
                 usuario_fecha_apos=None, botao_aparece_apos=0, splash=0, oks_ignorados=0, caixas_erro=(),
                 gravando=0, janela_check_in=True, caixas_antes=(), recusa_ok=None, caixa_parece_aberta=False,
                 relatorio_no_save_as=False, ficha_componente_atrasa=0, foco_na_ficha=True, esc_fecha=True,
                 pn_na_ficha_componente=None, save_interrompido=0, gravacao_no_check_in=None):
        # (consultas da janela SmarTeam Save, caixas Error) que o menu Check In dispara antes da janela do Check In
        self.gravacao_no_check_in = gravacao_no_check_in
        self.save_no_check_in = None   # texto da caixa "Save" do CATIA no meio da gravacao do check-in (2026-12-11)
        self.save_interrompido = save_interrompido   # consultas ate a janela "SmarTeam Save Interrupted" aparecer (0: nunca)
        # Fichas de componente que o SmarTeam abre depois do OK na caixa "already exists: <componente>" (2026-12-08)
        self.fichas_componente = []
        self.ficha_componente_atrasa = ficha_componente_atrasa   # consultas antes de a ficha do componente aparecer
        self.foco_na_ficha = foco_na_ficha
        self.esc_fecha = esc_fecha
        self.pn_na_ficha_componente = pn_na_ficha_componente     # outro PN escrito na ficha do componente
        self.relatorio_no_save_as = relatorio_no_save_as   # relatorio do SmarTeam no Save As (ainda nao visto)
        self.caixa_parece_aberta = caixa_parece_aberta   # a caixa fechou com o 1o OK, mas ainda parece visivel
        self.caixa_clicada = False
        self.recusa_ok = recusa_ok                     # erro do SmarTeam que aparece depois do 1o OK da ficha
        self.caixas_antes = list(caixas_antes)         # caixas "Error" antes do Profile Card (foto de 2026-12-05)
        self.ficha_vista = False
        self.janela_check_in = janela_check_in         # False: abre dentro do SmarTeam e o robo nao acha (teste 11)
        self.caixas_erro = list(caixas_erro)           # caixas "Error" durante a gravacao (teste de 2026-12-03)
        self.gravando = gravando                       # consultas em que a janela "SmarTeam Save" aparece
        self.descritas = []
        self.oks_ignorados = oks_ignorados             # cliques no OK da ficha que nao fecham (teste 8 real)
        self.ficha_fechada = False
        self.modos = []
        self.botao_aparece_apos = botao_aparece_apos   # consultas ao botao do check-in antes de ele aparecer
        self.splash = splash                           # consultas em que a janela do check-in em andamento aparece
        self.pausas = 0
        self.usuario_fecha_apos = usuario_fecha_apos   # None: usuario nunca fecha a ficha; N: fecha na N-esima consulta
        self.consultas_ficha = 0
        self.nome_so_pelo_teclado = nome_so_pelo_teclado
        self.falhas = []
        self.acoes = []
        self.aviso_catia = aviso_catia
        self.nome_arquivo = ControleTela("Edit", "SMTEdit", nome_arquivo)
        self.erros = list(erros)
        self.botao_check_in = botao_check_in
        self.campos_ficha = ficha(projeto=projeto)
        self.eccn_aceita = eccn_aceita
        self.motivos_lista = []
        self.olhadas = []   # (o que procurou, rapido) de cada esperar
        self.fecha_apos = {}   # janela (titulo) -> consultas a aberta() antes de ela fechar (aviso/erro)
        self.conferidas = []   # aviso/erro que o robo conferiu se fechou depois do OK

    def trazer_para_tela(self, janela):
        self.acoes.append("trazer {} para a tela".format(janela.titulo))
        return "movida"

    def focar(self, controle):
        self.acoes.append("foco em {}".format(controle.valor))

    def menu_catia(self, caminho):
        self.acoes.append("menu " + " > ".join(caminho))
        if caminho[-1] == "Check In" and self.gravacao_no_check_in:
            voltas, caixas = self.gravacao_no_check_in[:2]
            if len(self.gravacao_no_check_in) > 2:
                self.save_interrompido = self.gravacao_no_check_in[2]
            self.gravando += voltas
            self.caixas_erro.extend(caixas)
            self.gravacao_no_check_in = None

    def esperar(self, classe="", titulo="", titulo_comeca="", ident="", segundos=60, obrigatoria=True, rapido=False):
        self.olhadas.append((classe or titulo or titulo_comeca or ident, rapido))
        if titulo_comeca == "Life Cycle and File Operations Report":
            if self.relatorio_no_save_as and any(a.startswith("menu SmarTeam > Save As") for a in self.acoes):
                return JanelaTela("Life Cycle and File Operations Report", "Error No: 99999 teste")
            return None
        if titulo == "SmarTeam Save Interrupted":
            if self.save_interrompido:
                self.save_interrompido -= 1
                if not self.save_interrompido:
                    return JanelaTela("SmarTeam Save Interrupted", "Error during Save operation")
            return None
        if titulo == "Save":
            if self.aviso_catia:
                self.aviso_catia = False
                return JanelaTela("Save")
            if self.save_no_check_in and "menu SmarTeam > Life Cycle > Check In" in self.acoes:
                texto, self.save_no_check_in = self.save_no_check_in, None
                return JanelaTela("Save", texto)
            return None
        if ident == "ErrorForm":
            if self.erros:
                return JanelaTela("SmarTeam", self.erros.pop(0))
            return None
        if titulo == "Error" and not self.ficha_vista:
            if self.caixas_antes:
                return JanelaTela("Error", self.caixas_antes.pop(0))
            return None
        if titulo == "Error":
            if self.caixas_erro:
                return JanelaTela("Error", self.caixas_erro.pop(0))
            return None
        if titulo == "SmarTeam Save":
            if self.gravando:
                self.gravando -= 1
                return JanelaTela("SmarTeam Save")
            return None
        if ident == "FrmSplashMovie":
            if self.splash:
                self.splash -= 1
                return JanelaTela("")
            return None
        if titulo == "Profile Card" and self.fichas_componente:
            if self.ficha_componente_atrasa > 0:
                self.ficha_componente_atrasa -= 1
                return None
            return JanelaTela("Profile Card", "componente:" + self.fichas_componente[0])
        if titulo == "Profile Card" and self.ficha_fechada:
            return None
        if titulo == "Profile Card":
            self.ficha_vista = True
        if titulo_comeca == "Check In" and (self.gravando or self.caixas_erro):
            return None   # o SmarTeam ainda grava (ou parou numa caixa): a janela do Check In nao abriu
        if titulo_comeca == "Check In" and not self.janela_check_in:
            if obrigatoria:
                raise ErroRobo("a janela esperada nao abriu em 60 s (Check In)")
            return None
        return JanelaTela(titulo or titulo_comeca or classe)

    def texto(self, janela, ident):
        return janela.wrapper

    def textos(self, janela):
        return [janela.wrapper]

    def descrever(self, janela):
        self.descritas.append(janela.titulo)
        return ["Edit '' classe=SMTEdit"]

    def clicar(self, janela, nome, por_mensagem=False):
        if janela.titulo == "Error" and self.caixa_clicada:
            raise ErroRobo("botao 'OK' nao encontrado na janela 'Error'")   # teste real de 2026-12-05
        if janela.titulo == "Error":
            self.caixa_clicada = self.caixa_parece_aberta
            pn = pn_que_ja_existe(janela.wrapper)
            if pn and pn not in ("P-501", "P-519") and self.ficha_vista:   # so na gravacao (depois da ficha)
                self.fichas_componente.append(pn)
        self.acoes.append("clicar {} em {}".format(nome, janela.titulo))
        self.modos.append((nome, "mensagem" if por_mensagem else "mouse"))
        if janela.titulo == "Profile Card" and nome == "OK":
            if self.recusa_ok:
                self.erros.append(self.recusa_ok)
                self.recusa_ok = None
            if self.oks_ignorados > 0:
                self.oks_ignorados -= 1
            else:
                self.ficha_fechada = True

    def tem(self, janela, nome):
        if janela.titulo == "Error":
            return nome == "OK" and not self.caixa_clicada
        if janela.titulo == "Save":
            return nome in ("OK", "Cancel")
        if nome == self.botao_check_in and self.botao_aparece_apos > 0:
            self.botao_aparece_apos -= 1
            return False
        return nome == self.botao_check_in

    def pausa(self, segundos):
        self.pausas += 1

    def campos_classe(self, janela, classe):
        return [ControleTela("Edit", "SMTEdit", "HB_CONFIG-1"), self.nome_arquivo]

    def campos(self, janela):
        if str(janela.wrapper or "").startswith("componente:"):
            return ficha(pn=self.pn_na_ficha_componente or janela.wrapper.split(":", 1)[1])
        return self.campos_ficha

    def teclar_na_janela(self, janela, teclas):
        self.acoes.append("tecla {} em {}".format(teclas, janela.wrapper or janela.titulo))
        if not self.foco_na_ficha:
            return False
        if teclas == "{ESC}" and self.esc_fecha and str(janela.wrapper or "").startswith("componente:"):
            self.fichas_componente.remove(janela.wrapper.split(":", 1)[1])
        return True

    def digitar_no_foco(self, janela, texto):
        self.nome_arquivo.valor = texto
        self.acoes.append("teclado {}".format(texto))

    def registrar_falha(self, config, motivo):
        self.falhas.append(motivo)
        return "robo_falha.txt"

    def digitar(self, controle, texto, lista=False):
        if controle is self.nome_arquivo and self.nome_so_pelo_teclado:
            return
        if lista and not self.eccn_aceita:
            self.motivos_lista.append("pelo_windows falhou: EAR99 nao esta na lista")
            return
        controle.valor = texto
        self.acoes.append("digitar {}".format(texto))

    def valor(self, controle):
        return controle.valor

    def aberta(self, janela, segundos=0.5):
        if janela.titulo in ("Save", "SmarTeam"):   # aviso do CATIA e janela de erro do SmarTeam
            restam = self.fecha_apos.get(janela.titulo, 0)
            self.fecha_apos[janela.titulo] = restam - 1
            self.conferidas.append(janela.titulo)
            return restam > 0
        if str(janela.wrapper or "").startswith("componente:"):
            return janela.wrapper.split(":", 1)[1] in self.fichas_componente
        if janela.titulo == "Error":
            return self.caixa_clicada
        if self.ficha_fechada:
            return False
        self.consultas_ficha += 1
        if self.usuario_fecha_apos is not None and self.consultas_ficha >= self.usuario_fecha_apos:
            for c in self.campos_ficha:
                if c.tipo == "ComboBox" and not c.valor:
                    c.valor = "EAR99"                     # o usuario escolheu e clicou OK
            self.acoes.append("usuario fechou a ficha")
            return False
        return True


class TesteRobo(unittest.TestCase):
    def rodar(self, tela, conferir=None, anotacoes=None, config=None, checkin_feito=None):
        anotar = anotacoes.append if anotacoes is not None else (lambda t: None)
        config = config or Config({"ROBO_ESPERA_USUARIO": "3"})
        return Robo(tela, config, anotar=anotar, checkin_feito=checkin_feito).executar("P-501", "P-519", conferir)

    def test_check_in_dentro_do_smarteam_espera_o_usuario_e_confere_no_banco(self):
        tela = TelaFalsa(janela_check_in=False)
        respostas = [False, False, False, True]
        anotacoes = []
        final = self.rodar(tela, conferir=lambda: "P-519 rev NC.00", anotacoes=anotacoes,
                           config=Config({"ROBO_ESPERA_USUARIO": "30"}), checkin_feito=lambda: respostas.pop(0))
        self.assertEqual(final, "P-519 rev NC.00")
        self.assertTrue(any("FALTA VOCE" in a and "dentro do SmarTeam" in a for a in anotacoes), anotacoes)
        self.assertTrue(any("check-in feito" in a for a in anotacoes))
        self.assertEqual(tela.falhas, [])

    def test_check_in_que_o_usuario_nao_faz_vira_parada_e_nao_erro(self):
        tela = TelaFalsa(janela_check_in=False)
        final = self.rodar(tela, conferir=lambda: self.fail("nao confere sem check-in"),
                           config=Config({"ROBO_ESPERA_USUARIO": "9"}), checkin_feito=lambda: False)
        self.assertTrue(final.startswith("parcial - o check-in nao foi feito"), final)

    def test_botao_do_check_in_desconhecido_tambem_espera_o_usuario(self):
        tela = TelaFalsa(botao_check_in="Botao Estranho")
        final = self.rodar(tela, conferir=lambda: "ok", checkin_feito=lambda: True)
        self.assertEqual(final, "ok")

    def test_caminho_feliz(self):
        tela = TelaFalsa()
        final = self.rodar(tela, conferir=lambda: "P-519 rev NC.00")
        self.assertEqual(final, "P-519 rev NC.00")
        self.assertEqual(tela.acoes, [
            "menu SmarTeam > Save As...", "digitar P-519", "clicar Save em TfrmSaveAsDialog",
            "clicar btnOK em SmarTeam", "trazer Profile Card para a tela",
            "digitar P-519", "digitar P-5", "digitar EAR99", "digitar EAR99", "foco em P-519",
            "clicar OK em Profile Card",
            "menu SmarTeam > Life Cycle > Check In", "clicar OK em Check In"])
        self.assertEqual(tela.modos[-2:], [("OK", "mensagem"), ("OK", "mensagem")])   # OK da ficha e do check-in
        self.assertEqual(tela.campos_ficha[3].valor, "EAR99")      # lista logo antes da Phase = ECCN Prod Matl
        self.assertEqual(tela.campos_ficha[2].valor, "EAR99")      # a anterior = ECCN Doc
        self.assertEqual(tela.campos_ficha[12].valor, "")          # lista depois da Phase nao e tocada
        self.assertEqual(tela.campos_ficha[9].valor, "P-519")

    def test_aviso_de_liberado_modificado_sem_vigia_clica_cancel_e_para_sem_save_as(self):
        tela = TelaFalsa(aviso_catia=True)
        with self.assertRaisesRegex(ErroRobo, "cliquei Cancel e parei sem Save As .*sem a vigia"):
            self.rodar(tela)
        self.assertIn("clicar Cancel em Save", tela.acoes)
        self.assertNotIn("clicar OK em Save", tela.acoes)
        self.assertNotIn("clicar Save em TfrmSaveAsDialog", tela.acoes)

    def test_aviso_de_liberado_modificado_com_vigia_clica_ok_e_segue(self):
        # Lote real de 2026-12-08: o aviso veio sem nada alterado pelo ciclo; o usuario sempre clica OK e da certo.
        tela = TelaFalsa(aviso_catia=True)
        vigias = []
        robo = Robo(tela, Config({"ROBO_ESPERA_USUARIO": "3"}), anotar=lambda t: None,
                    vigiar=lambda: vigias.append(1) or "")
        final = robo.executar("P-501", "P-519", lambda: "P-519 rev NC.00")
        self.assertIn("P-519 rev NC.00", final)
        self.assertIn("aviso do CATIA no Save As", final)
        self.assertNotIn("clicar Cancel em Save", tela.acoes)
        self.assertLess(tela.acoes.index("clicar OK em Save"), tela.acoes.index("clicar Save em TfrmSaveAsDialog"))
        self.assertTrue(vigias)   # a arvore do liberado foi conferida depois do Save As

    def test_aviso_com_cancel_configurado_para_mesmo_com_vigia(self):
        tela = TelaFalsa(aviso_catia=True)
        robo = Robo(tela, Config({"ROBO_ESPERA_USUARIO": "3", "ROBO_AVISO_SAVE_AS": "cancel"}),
                    anotar=lambda t: None, vigiar=lambda: "")
        with self.assertRaisesRegex(ErroRobo, "ROBO_AVISO_SAVE_AS=CANCEL"):
            robo.executar("P-501", "P-519", lambda: "P-519 rev NC.00")
        self.assertNotIn("clicar OK em Save", tela.acoes)

    def test_arvore_do_liberado_mudou_depois_do_ok_no_aviso_para(self):
        tela = TelaFalsa(aviso_catia=True)
        robo = Robo(tela, Config({"ROBO_ESPERA_USUARIO": "3"}), anotar=lambda t: None,
                    vigiar=lambda: "arvore do liberado P-501 mudou")
        with self.assertRaisesRegex(ErroRobo, "depois do Save As: arvore do liberado P-501 mudou"):
            robo.executar("P-501", "P-519", lambda: "P-519 rev NC.00")
        self.assertNotIn("menu SmarTeam > Life Cycle > Check In", tela.acoes)

    def test_relatorio_do_smarteam_fora_da_troca_para_sem_clicar_e_fica_aberto(self):
        # Na troca o robo clica Continue (como o usuario). No Save As ainda nao foi visto: para, nao clica nada e a
        # janela fica aberta para o usuario ver (o lote nao segue com ela na tela).
        tela = TelaFalsa(relatorio_no_save_as=True)
        with self.assertRaisesRegex(ErroRobo, "relatorio de operacoes no Save As .*Error No: 99999"):
            self.rodar(tela)
        self.assertFalse(any("Life Cycle" in a for a in tela.acoes), tela.acoes)
        self.assertNotIn("clicar Save em TfrmSaveAsDialog", tela.acoes)
        self.assertIn("Life Cycle and File Operations Report", tela.descritas)

    def test_relatorio_aberto_segura_o_lote(self):
        janelas = {1: ("Life Cycle and File Operations Report", "TfrmReport"), 2: ("Outra coisa", "TForm")}
        win32gui = SimpleNamespace(
            IsWindowVisible=lambda h: True, GetWindowText=lambda h: janelas[h][0], GetClassName=lambda h: janelas[h][1],
            EnumWindows=lambda ver, extra: [ver(h, extra) for h in janelas])
        with unittest.mock.patch.dict("sys.modules", {"win32gui": win32gui}):
            self.assertEqual(TelaPywinauto.janelas_pendentes(object()), ["Life Cycle and File Operations Report"])

    def test_sem_aviso_e_file_name_ja_certo(self):
        tela = TelaFalsa(aviso_catia=False, nome_arquivo="P-519")
        self.rodar(tela)
        self.assertEqual(tela.acoes[:2], ["menu SmarTeam > Save As...", "clicar Save em TfrmSaveAsDialog"])

    def test_file_name_pelo_teclado_quando_o_campo_nao_aceita(self):
        tela = TelaFalsa(nome_so_pelo_teclado=True)
        self.rodar(tela)
        self.assertIn("teclado P-519", tela.acoes)
        self.assertLess(tela.acoes.index("teclado P-519"), tela.acoes.index("clicar Save em TfrmSaveAsDialog"))

    def test_falha_grava_a_tela_e_cita_o_arquivo(self):
        tela = TelaFalsa(erros=("Error No: 00208 Unauthorized operation",))
        with self.assertRaisesRegex(ErroRobo, "robo_falha.txt"):
            self.rodar(tela)
        self.assertEqual(len(tela.falhas), 1)

    def test_project_code_preenchido_nao_e_trocado(self):
        tela = TelaFalsa(projeto="X12")
        self.rodar(tela)
        self.assertNotIn("digitar P-5", tela.acoes)
        self.assertEqual(tela.campos_ficha[7].valor, "X12")

    def test_erro_que_nao_e_campo_obrigatorio_para(self):
        tela = TelaFalsa(erros=("Error No: 00208 Unauthorized operation",))
        with self.assertRaisesRegex(ErroRobo, "00208"):
            self.rodar(tela)
        self.assertNotIn("clicar btnOK em SmarTeam", tela.acoes)

    def test_eccn_que_nao_entrou_para_com_a_ficha_aberta_para_o_usuario(self):
        tela = TelaFalsa(eccn_aceita=False)
        anotacoes = []
        final = self.rodar(tela, anotacoes=anotacoes)
        self.assertTrue(final.startswith("parcial"))
        self.assertIn("escolher EAR99", final)
        self.assertIn("robo_falha.txt", final)                     # 7o teste: a parada grava a tela
        self.assertNotIn("clicar OK em Profile Card", tela.acoes)
        self.assertFalse(any(a.startswith("menu SmarTeam > Life Cycle") for a in tela.acoes))
        self.assertEqual(len(tela.falhas), 1)
        self.assertIn("ficha deixada aberta para o usuario", tela.falhas[0])
        self.assertEqual(tela.campos_ficha[9].valor, "P-519")      # PN continua preenchido
        texto = "\n".join(anotacoes)
        self.assertIn("(2 de 2 que achei)", texto)                 # ECCN Prod Matl e ECCN Doc
        self.assertIn("lista ECCN: pelo_windows falhou: EAR99 nao esta na lista", texto)

    def test_eccn_que_nao_entrou_espera_o_usuario_e_segue_com_o_check_in(self):
        tela = TelaFalsa(eccn_aceita=False, usuario_fecha_apos=3)
        anotacoes = []
        final = self.rodar(tela, conferir=lambda: "P-519 rev NC.00", anotacoes=anotacoes)
        self.assertEqual(final, "P-519 rev NC.00")
        self.assertNotIn("clicar OK em Profile Card", tela.acoes)  # o OK da ficha e do usuario
        self.assertLess(tela.acoes.index("usuario fechou a ficha"),
                        tela.acoes.index("menu SmarTeam > Life Cycle > Check In"))
        self.assertIn("clicar OK em Check In", tela.acoes)
        self.assertEqual(len(tela.falhas), 1)                      # tela gravada uma vez, na hora da espera
        texto = "\n".join(anotacoes)
        self.assertIn("FALTA VOCE: no Profile Card escolha EAR99", texto)
        self.assertIn("seguindo para o check-in", texto)

    def test_espera_do_usuario_tem_tempo_limite(self):
        tela = TelaFalsa(eccn_aceita=False)
        final = self.rodar(tela, config=Config({"ROBO_ESPERA_USUARIO": "2"}))
        self.assertTrue(final.startswith("parcial"))
        self.assertIn("esperei 2 s", final)
        self.assertEqual(tela.consultas_ficha, 4)                  # 2 s / 0,5 s
        self.assertEqual(len(tela.falhas), 1)                      # nao grava a tela de novo na parada

    def test_check_in_sem_botao_conhecido_pede_o_clique(self):
        tela = TelaFalsa(botao_check_in="Executar")
        with self.assertRaisesRegex(ErroRobo, "clique voce"):
            self.rodar(tela)

    def test_eccn_sao_as_listas_antes_da_phase_na_ordem_do_teste_de_clique(self):
        campos = ficha()
        self.assertEqual(achar_eccns(campos), [campos[3], campos[2]])

    def test_sem_phase_reconhecida_usa_a_mesma_ordem(self):
        campos = ficha()
        campos[11].valor = ""                                      # Phase nao lida
        self.assertEqual(achar_eccns(campos), [campos[3], campos[2]])

    def test_phase_nao_reconhecida_aparece_no_terminal_com_as_listas(self):
        tela = TelaFalsa()
        tela.campos_ficha[11].valor = ""
        anotacoes = []
        self.rodar(tela, anotacoes=anotacoes)
        texto = "\n".join(anotacoes)
        self.assertIn("Phase nao reconhecida pelo valor; ECCN pela ordem das listas: 4 lista(s) na ficha", texto)
        self.assertEqual((tela.campos_ficha[3].valor, tela.campos_ficha[2].valor), ("EAR99", "EAR99"))

    def test_check_in_espera_o_botao_aparecer_e_o_fim_do_check_in(self):
        tela = TelaFalsa(botao_aparece_apos=2, splash=3)
        anotacoes = []
        self.rodar(tela, anotacoes=anotacoes)
        self.assertIn("clicar OK em Check In", tela.acoes)
        self.assertIn("check-in em andamento no SmarTeam; esperando terminar", "\n".join(anotacoes))
        # 5 da espera da gravacao (sem janela SmarTeam Save), 2 esperando o botao, 3 ate a janela sumir
        self.assertEqual(tela.pausas, 5 + 2 + 3)

    def test_caixa_e_ficha_com_o_part_number_do_arquivo_passam(self):
        # Lote real de 2026-12-09: a caixa "already exists" antes do Profile Card trouxe o Part Number gravado no
        # arquivo (diferente do PN do SmarTeam); a ficha vem com esse nome e o robo troca pelo PN novo.
        tela = TelaFalsa(caixas_antes=("This part number already exists: P-777",))
        tela.campos_ficha = ficha(pn="P-777")
        anotacoes = []
        final = Robo(tela, Config({"ROBO_ESPERA_USUARIO": "3"}), anotar=anotacoes.append,
                     pn_do_arquivo="P-777").executar("P-501", "P-519", lambda: "P-519 rev NC.00")
        self.assertTrue(final.startswith("P-519 rev NC.00"), final)
        self.assertIn("clicar OK em Error", tela.acoes)
        self.assertIn("o Part Number gravado no arquivo do liberado", "\n".join(anotacoes))
        self.assertIn("P-519", [c.valor for c in tela.campos_ficha])

    def test_caixa_com_pn_que_nao_e_o_afetado_nem_o_do_arquivo_continua_parando(self):
        tela = TelaFalsa(caixas_antes=("This part number already exists: P-888",))
        with self.assertRaisesRegex(ErroRobo, r"esperava o PN afetado P-501 ou o Part Number do arquivo P-777"):
            Robo(tela, Config({"ROBO_ESPERA_USUARIO": "3"}), anotar=lambda t: None,
                 pn_do_arquivo="P-777").executar("P-501", "P-519", lambda: "ok")
        self.assertNotIn("clicar OK em Error", tela.acoes)

    def test_caixa_do_pn_afetado_continua_passando_sem_o_pn_do_arquivo(self):
        tela = TelaFalsa(caixas_antes=("This part number already exists: P-501",))
        final = self.rodar(tela, conferir=lambda: "P-519 rev NC.00")
        self.assertTrue(final.startswith("P-519 rev NC.00"), final)

    def test_check_in_que_comeca_gravando_trata_a_caixa_e_espera_a_janela(self):
        # Lote real de 2026-12-08 (robo_falha.txt): o menu Check In disparou "SmarTeam Save 1/5 - Saving objects" e uma
        # caixa "Error" parou a gravacao; a janela do Check In nao abriu e o robo so olhava o banco ate desistir.
        tela = TelaFalsa(gravacao_no_check_in=(12, ["This part number already exists: P-11"]))
        anotacoes = []
        final = self.rodar(tela, conferir=lambda: "P-519 rev NC.00", anotacoes=anotacoes,
                           checkin_feito=lambda: False)
        self.assertTrue(final.startswith("P-519 rev NC.00"), final)
        texto = "\n".join(anotacoes)
        self.assertIn("o check-in comecou gravando no SmarTeam", texto)
        self.assertNotIn("FALTA VOCE", texto)
        menu = tela.acoes.index("menu SmarTeam > Life Cycle > Check In")
        self.assertLess(menu, tela.acoes.index("clicar OK em Error"))
        self.assertLess(tela.acoes.index("tecla {ESC} em componente:P-11"), tela.acoes.index("clicar OK em Check In"))

    def test_check_in_gravando_com_caixa_de_outro_erro_leva_ok_e_fica_nos_avisos(self):
        tela = TelaFalsa(gravacao_no_check_in=(3, ["Error No: 12345 aviso de teste"]))
        final = self.rodar(tela, conferir=lambda: "P-519 rev NC.00", checkin_feito=lambda: False)
        self.assertIn("Error No: 12345 aviso de teste", final)
        self.assertIn("Error", tela.descritas)   # controles da caixa no log
        self.assertIn("clicar OK em Check In", tela.acoes)

    def test_check_in_gravando_e_save_interrompido_para_sem_clicar(self):
        tela = TelaFalsa(gravacao_no_check_in=(6, [], 4))
        with self.assertRaisesRegex(ErroRobo, r"interrompeu a gravacao \(check-in\)"):
            self.rodar(tela, conferir=lambda: self.fail("nao confere"), checkin_feito=lambda: False)
        self.assertNotIn("clicar OK em Check In", tela.acoes)
        self.assertNotIn("clicar OK em SmarTeam Save Interrupted", tela.acoes)

    def test_esperando_o_usuario_a_caixa_da_gravacao_do_check_in_e_tratada(self):
        tela = TelaFalsa(janela_check_in=False)
        respostas = [False, False, True]

        def feito():
            if tela.acoes[-1] == "menu SmarTeam > Life Cycle > Check In" and not tela.caixas_erro:
                tela.gravando, tela.caixas_erro = 2, ["This part number already exists: P-11"]
            return respostas.pop(0)

        anotacoes = []
        final = self.rodar(tela, conferir=lambda: "P-519 rev NC.00", anotacoes=anotacoes,
                           config=Config({"ROBO_ESPERA_USUARIO": "30"}), checkin_feito=feito)
        self.assertEqual(final.split(" | ")[0], "P-519 rev NC.00")
        self.assertIn("tecla {ESC} em componente:P-11", tela.acoes)

    def test_gravacao_que_volta_depois_do_save_as_e_esperada_antes_do_check_in(self):
        # Lote real de 2026-12-08: "SmarTeam Save" e a caixa "This part number already exists" de um componente na
        # tela enquanto o ciclo mexia no CATIA. O robo espera a gravacao (e fecha a caixa) antes de seguir.
        tela = TelaFalsa()

        def depois():
            tela.gravando, tela.caixas_erro = 2, ["Error No: 12345 aviso de teste"]
            return "documento novo conferido"

        anotacoes = []
        robo = Robo(tela, Config({"ROBO_ESPERA_USUARIO": "3"}), anotar=anotacoes.append, depois_do_save_as=depois)
        final = robo.executar("P-501", "P-519", lambda: "P-519 rev NC.00")
        self.assertIn("Error No: 12345 aviso de teste", final)
        self.assertIn("SmarTeam ainda gravando (antes do check-in)", "\n".join(anotacoes))
        self.assertLess(tela.acoes.index("clicar OK em Error"), tela.acoes.index("menu SmarTeam > Life Cycle > Check In"))

    def test_catia_recusa_com_o_smarteam_gravando_espera_e_tenta_de_novo(self):
        tela = TelaFalsa()
        chamadas = []

        def depois():
            chamadas.append(1)
            if len(chamadas) == 1:
                tela.gravando = 2
                raise RuntimeError("The method PartNumber failed")
            return "documento novo conferido"

        anotacoes = []
        robo = Robo(tela, Config({"ROBO_ESPERA_USUARIO": "3"}), anotar=anotacoes.append, depois_do_save_as=depois)
        self.assertEqual(robo.executar("P-501", "P-519", lambda: "P-519 rev NC.00"), "P-519 rev NC.00")
        self.assertEqual(len(chamadas), 2)
        self.assertIn("o CATIA recusou (The method PartNumber failed) com o SmarTeam gravando", "\n".join(anotacoes))

    def test_catia_recusa_sem_gravacao_na_tela_para_na_hora(self):
        tela = TelaFalsa()
        chamadas = []

        def depois():
            chamadas.append(1)
            raise RuntimeError("The method PartNumber failed")

        robo = Robo(tela, Config({"ROBO_ESPERA_USUARIO": "3"}), anotar=lambda t: None, depois_do_save_as=depois)
        with self.assertRaisesRegex(ErroRobo, "depois do Save As: The method PartNumber failed"):
            robo.executar("P-501", "P-519", lambda: "P-519 rev NC.00")
        self.assertEqual(len(chamadas), 1)

    def test_caixa_de_erro_na_gravacao_e_fechada_e_vira_aviso(self):
        tela = TelaFalsa(gravando=2, caixas_erro=("Error No: 12345 aviso de teste",))
        anotacoes = []
        final = self.rodar(tela, conferir=lambda: "P-519 rev NC.00", anotacoes=anotacoes)
        self.assertEqual(final, "P-519 rev NC.00 | avisos do SmarTeam na gravacao: Error No: 12345 aviso de teste")
        self.assertIn("clicar OK em Error", tela.acoes)
        self.assertLess(tela.acoes.index("clicar OK em Error"), tela.acoes.index("menu SmarTeam > Life Cycle > Check In"))
        self.assertIn("SmarTeam gravando", " ".join(anotacoes))

    def test_componente_que_o_smarteam_quer_recriar_ok_na_caixa_e_esc_na_ficha(self):
        # Lote real de 2026-12-08 (fotos): "This part number already exists: <componente da arvore>" na gravacao; o OK
        # abre o Profile Card do componente (Revision -.000). O usuario aperta Esc e a gravacao segue: o robo faz igual.
        tela = TelaFalsa(gravando=2, caixas_erro=("This part number already exists: P-11",))
        anotacoes = []
        final = self.rodar(tela, conferir=lambda: "P-519 rev NC.00", anotacoes=anotacoes)
        self.assertIn("tecla {ESC} em componente:P-11", tela.acoes)
        self.assertEqual([a for a in tela.acoes if a.startswith("tecla")], ["tecla {ESC} em componente:P-11"])
        self.assertLess(tela.acoes.index("clicar OK em Error"), tela.acoes.index("tecla {ESC} em componente:P-11"))
        self.assertLess(tela.acoes.index("tecla {ESC} em componente:P-11"),
                        tela.acoes.index("menu SmarTeam > Life Cycle > Check In"))
        self.assertIn("Profile Card do componente P-11 fechado com Esc", final)
        self.assertIn("Error", tela.descritas)                  # controles da caixa no log
        self.assertEqual(tela.fichas_componente, [])

    def test_ficha_do_componente_que_abre_atrasada_tambem_leva_esc(self):
        tela = TelaFalsa(gravando=3, caixas_erro=("This part number already exists: P-11",), ficha_componente_atrasa=1)
        anotacoes = []
        self.rodar(tela, conferir=lambda: "P-519 rev NC.00", anotacoes=anotacoes)
        self.assertIn("a ficha do componente P-11 nao abriu em 15 s", "\n".join(anotacoes))
        self.assertIn("tecla {ESC} em componente:P-11", tela.acoes)
        self.assertIn("menu SmarTeam > Life Cycle > Check In", tela.acoes)

    def test_save_interrompido_depois_do_esc_para_sem_clicar(self):
        # Foto de 2026-12-08: depois da ficha do componente veio "SmarTeam Save Interrupted / Error during Save
        # operation". O robo para com a janela aberta (o lote para) e nao segue para o check-in.
        tela = TelaFalsa(gravando=3, caixas_erro=("This part number already exists: P-11",), save_interrompido=2)
        with self.assertRaisesRegex(ErroRobo, r"interrompeu a gravacao \(Save As\): 'Error during Save operation'\. "
                                              "Nao cliquei"):
            self.rodar(tela, conferir=lambda: "P-519 rev NC.00")
        self.assertIn("SmarTeam Save Interrupted", tela.descritas)
        self.assertNotIn("clicar OK em SmarTeam Save Interrupted", tela.acoes)
        self.assertNotIn("menu SmarTeam > Life Cycle > Check In", tela.acoes)

    def test_save_interrompido_no_check_in_para(self):
        tela = TelaFalsa()

        def depois():
            tela.save_interrompido = 1   # aparece na 1a consulta, logo depois do check-in
            return "documento novo conferido"

        robo = Robo(tela, Config({"ROBO_ESPERA_USUARIO": "3"}), anotar=lambda t: None, depois_do_save_as=depois)
        with self.assertRaisesRegex(ErroRobo, r"interrompeu a gravacao \(check-in\)"):
            robo.executar("P-501", "P-519", lambda: "P-519 rev NC.00")
        self.assertIn("menu SmarTeam > Life Cycle > Check In", tela.acoes)

    def test_janela_de_save_interrompido_segura_o_lote(self):
        from ciclopn.robo_smarteam import JANELAS_DO_CICLO
        self.assertIn("SmarTeam Save Interrupted", JANELAS_DO_CICLO)

    def test_dois_componentes_cada_um_com_seu_esc(self):
        tela = TelaFalsa(gravando=2, caixas_erro=("This part number already exists: P-11",
                                                  "This part number already exists: P-12"))
        self.rodar(tela, conferir=lambda: "P-519 rev NC.00")
        self.assertEqual([a for a in tela.acoes if a.startswith("tecla")],
                         ["tecla {ESC} em componente:P-11", "tecla {ESC} em componente:P-12"])

    def test_componente_recriado_antes_do_check_in_tambem_leva_esc(self):
        tela = TelaFalsa()

        def depois():
            tela.gravando, tela.caixas_erro = 2, ["This part number already exists: H-1"]
            return "documento novo conferido"

        robo = Robo(tela, Config({"ROBO_ESPERA_USUARIO": "3"}), anotar=lambda t: None, depois_do_save_as=depois)
        robo.executar("P-501", "P-519", lambda: "P-519 rev NC.00")
        self.assertLess(tela.acoes.index("tecla {ESC} em componente:H-1"),
                        tela.acoes.index("menu SmarTeam > Life Cycle > Check In"))

    def test_config_parar_nao_clica_na_caixa(self):
        tela = TelaFalsa(gravando=2, caixas_erro=("This part number already exists: P-11",))
        config = Config({"ROBO_ESPERA_USUARIO": "3", "ROBO_FICHA_COMPONENTE": "parar"})
        with self.assertRaisesRegex(ErroRobo, "componente P-11.*ROBO_FICHA_COMPONENTE=PARAR: nao cliquei OK"):
            self.rodar(tela, conferir=lambda: "P-519 rev NC.00", config=config)
        self.assertNotIn("clicar OK em Error", tela.acoes)
        self.assertNotIn("menu SmarTeam > Life Cycle > Check In", tela.acoes)

    def test_sem_foco_na_ficha_do_componente_nao_tecla_e_para(self):
        tela = TelaFalsa(gravando=2, caixas_erro=("This part number already exists: P-11",), foco_na_ficha=False)
        with self.assertRaisesRegex(ErroRobo, "o foco do teclado nao ficou nela, nao apertei Esc"):
            self.rodar(tela, conferir=lambda: "P-519 rev NC.00")
        self.assertNotIn("menu SmarTeam > Life Cycle > Check In", tela.acoes)

    def test_esc_que_nao_fecha_a_ficha_para_depois_de_2(self):
        tela = TelaFalsa(gravando=2, caixas_erro=("This part number already exists: P-11",), esc_fecha=False)
        with self.assertRaisesRegex(ErroRobo, "continua aberta depois de 2 Esc"):
            self.rodar(tela, conferir=lambda: "P-519 rev NC.00")
        self.assertEqual(tela.acoes.count("tecla {ESC} em componente:P-11"), 2)
        self.assertNotIn("menu SmarTeam > Life Cycle > Check In", tela.acoes)

    def test_ficha_com_o_pn_da_montagem_nunca_leva_esc(self):
        tela = TelaFalsa(gravando=2, caixas_erro=("This part number already exists: P-11",),
                         pn_na_ficha_componente="P-519")
        with self.assertRaisesRegex(ErroRobo, "tem o PN da montagem: P-519"):
            self.rodar(tela, conferir=lambda: "P-519 rev NC.00")
        self.assertFalse(any(a.startswith("tecla") for a in tela.acoes))
        self.assertNotIn("menu SmarTeam > Life Cycle > Check In", tela.acoes)

    def test_caixa_de_ja_existe_com_o_pn_da_propria_montagem_continua_com_ok(self):
        for pn in ("P-501", "p-519"):
            with self.subTest(pn=pn):
                tela = TelaFalsa(gravando=2, caixas_erro=("This part number already exists: {}.".format(pn),))
                self.rodar(tela, conferir=lambda: "P-519 rev NC.00")
                self.assertIn("clicar OK em Error", tela.acoes)
                self.assertIn("menu SmarTeam > Life Cycle > Check In", tela.acoes)

    def test_pn_que_ja_existe(self):
        from ciclopn.robo_smarteam import pn_que_ja_existe
        self.assertEqual(pn_que_ja_existe("Error: This part number already exists: h-1."), "H-1")
        self.assertEqual(pn_que_ja_existe("Error No: 12345 outra coisa"), "")

    def test_configuration_manager_vai_para_o_log_antes_do_save(self):
        tela = TelaFalsa()
        self.rodar(tela)
        self.assertEqual(tela.descritas, ["TfrmSaveAsDialog"])

    def test_ok_que_nao_fecha_a_ficha_e_clicado_de_novo(self):
        tela = TelaFalsa(oks_ignorados=1)
        self.rodar(tela)
        self.assertEqual(tela.acoes.count("clicar OK em Profile Card"), 2)
        self.assertIn("menu SmarTeam > Life Cycle > Check In", tela.acoes)

    def test_ok_alterna_clique_pelo_windows_e_de_mouse(self):
        tela = TelaFalsa(oks_ignorados=2)
        self.rodar(tela)
        oks = [m for n, m in tela.modos if n == "OK"][0:3]
        self.assertEqual(oks, ["mensagem", "mouse", "mensagem"])

    def test_ok_que_nunca_fecha_espera_o_usuario(self):
        tela = TelaFalsa(oks_ignorados=99, usuario_fecha_apos=4)
        self.rodar(tela)
        self.assertEqual(tela.acoes.count("clicar OK em Profile Card"), 3)
        self.assertIn("usuario fechou a ficha", tela.acoes)
        self.assertIn("menu SmarTeam > Life Cycle > Check In", tela.acoes)

    def test_achar_campos_exige_um_part_number(self):
        campos = [c for c in ficha() if c.valor != "P-501"]
        with self.assertRaisesRegex(ErroRobo, "0 campo"):
            achar_campos(campos, "P-501", "P-519")

    def test_escapar_teclas(self):
        self.assertEqual(escapar_teclas("A-1+(2)"), "A-1{+}{(}2{)}")


class TesteCaixaAntesDoProfileCard(unittest.TestCase):
    """Foto de 2026-12-05: no Save As vem a caixa "Error" com "This part number already exists: <PN afetado>"; e
    normal e o OK abre o Profile Card."""

    def rodar(self, tela, conferir=None):
        return Robo(tela, Config({"ROBO_ESPERA_USUARIO": "3", "ROBO_ESPERA_SEGUNDOS": "0"}),
                    anotar=lambda t: None).executar("P-501", "P-519", conferir)

    def test_caixa_com_o_pn_afetado_recebe_ok_e_o_profile_card_segue(self):
        tela = TelaFalsa(caixas_antes=("This part number already exists: P-501",))
        final = self.rodar(tela, conferir=lambda: "P-519 rev NC.00")
        self.assertEqual(final, "P-519 rev NC.00")
        self.assertLess(tela.acoes.index("clicar OK em Error"), tela.acoes.index("trazer Profile Card para a tela"))
        self.assertEqual(tela.modos[tela.acoes.index("clicar OK em Error")], ("OK", "mensagem"))

    def test_ok_que_fecha_a_caixa_nao_vira_erro_no_segundo_clique(self):
        # Teste real de 2026-12-05: o 1o OK fechou a caixa e abriu o Profile Card; o robo foi dar o 2o clique, nao
        # achou o botao e parou com erro.
        tela = TelaFalsa(caixas_antes=("This part number already exists: P-501",), caixa_parece_aberta=True)
        final = self.rodar(tela, conferir=lambda: "P-519 rev NC.00")
        self.assertEqual(final, "P-519 rev NC.00")
        self.assertEqual(tela.acoes.count("clicar OK em Error"), 1)
        self.assertIn("trazer Profile Card para a tela", tela.acoes)

    def test_caixa_com_outro_pn_para_sem_clicar(self):
        for texto in ("This part number already exists: P-519", "This part number already exists: P-5011",
                      "Unauthorized operation"):
            tela = TelaFalsa(caixas_antes=(texto,))
            with self.assertRaisesRegex(ErroRobo, "nao e a esperada"):
                self.rodar(tela)
            self.assertNotIn("clicar OK em Error", tela.acoes)
            self.assertNotIn("trazer Profile Card para a tela", tela.acoes)


class TesteDrawingCode(unittest.TestCase):
    """Teste real de 2026-12-05: o Save As travou no Drawing Code vazio do Profile Card. O campo e o logo depois do
    Project Code (espiao: "CATIAV5...", Project Code, "SA"); o valor vem da coluna DRAWING CODE da planilha."""

    def rodar(self, tela, drawing_code="", afetado=None, anotacoes=None, conferir=None):
        anotar = anotacoes.append if anotacoes is not None else (lambda t: None)
        return Robo(tela, Config({"ROBO_ESPERA_USUARIO": "3"}), anotar=anotar, drawing_code=drawing_code,
                    drawing_code_afetado=afetado).executar("P-501", "P-519", conferir)

    def test_achar_campos_pega_o_drawing_code_logo_depois_do_project_code(self):
        campos = ficha()
        self.assertIs(achar_campos(campos, "P-501", "P-519")["drawing"], campos[8])

    def test_valor_da_planilha_entra_no_lugar_do_copiado_do_afetado(self):
        tela = TelaFalsa()
        anotacoes = []
        self.rodar(tela, drawing_code="IN", afetado="SA", anotacoes=anotacoes)
        self.assertEqual(tela.campos_ficha[8].valor, "IN")
        self.assertIn("clicar OK em Profile Card", tela.acoes)
        self.assertLess(tela.acoes.index("digitar IN"), tela.acoes.index("clicar OK em Profile Card"))
        self.assertIn("Drawing Code: IN (planilha), era SA", "\n".join(anotacoes))

    def test_drawing_code_vazio_na_ficha_recebe_o_da_planilha(self):
        tela = TelaFalsa()
        tela.campos_ficha[8].valor = ""
        final = self.rodar(tela, drawing_code="SA", afetado="", conferir=lambda: "P-519 rev NC.00")
        self.assertEqual(final, "P-519 rev NC.00")
        self.assertEqual(tela.campos_ficha[8].valor, "SA")

    def test_planilha_vazia_mantem_o_do_afetado(self):
        tela = TelaFalsa()
        self.rodar(tela)
        self.assertEqual(tela.campos_ficha[8].valor, "SA")
        self.assertNotIn("digitar SA", tela.acoes)

    def test_vazio_na_ficha_e_na_planilha_deixa_a_ficha_para_o_usuario(self):
        tela = TelaFalsa()
        tela.campos_ficha[8].valor = ""
        anotacoes = []
        final = self.rodar(tela, anotacoes=anotacoes)
        self.assertTrue(final.startswith("parcial"), final)
        self.assertIn("escrever o Drawing Code", final)
        self.assertNotIn("clicar OK em Profile Card", tela.acoes)
        self.assertIn("FALTA VOCE: no Profile Card escreva o Drawing Code", "\n".join(anotacoes))

    def test_campo_com_valor_diferente_do_afetado_nao_e_tocado(self):
        tela = TelaFalsa()
        tela.campos_ficha[8].valor = "XYZ"
        final = self.rodar(tela, drawing_code="IN", afetado="SA")
        self.assertTrue(final.startswith("parcial"), final)
        self.assertEqual(tela.campos_ficha[8].valor, "XYZ")
        self.assertNotIn("digitar IN", tela.acoes)

    def test_ok_recusado_pelo_smarteam_fecha_a_mensagem_e_espera_o_usuario(self):
        tela = TelaFalsa(recusa_ok="Error No: 00042\r\nAttribute 'Drawing Code' is mandatory",
                         oks_ignorados=1, usuario_fecha_apos=4)
        anotacoes = []
        final = self.rodar(tela, anotacoes=anotacoes, conferir=lambda: "P-519 rev NC.00")
        self.assertEqual(final, "P-519 rev NC.00")
        self.assertEqual(tela.acoes.count("clicar OK em Profile Card"), 1)   # sem novo OK por cima da recusa
        self.assertEqual(tela.acoes.count("clicar btnOK em SmarTeam"), 2)
        texto = "\n".join(anotacoes)
        self.assertIn("o SmarTeam recusou o OK do Profile Card: Error No: 00042 Attribute 'Drawing Code'", texto)
        self.assertIn("FALTA VOCE: preencha no Profile Card o campo que o SmarTeam pediu", texto)
        self.assertIn("menu SmarTeam > Life Cycle > Check In", tela.acoes)
        self.assertIn("Profile Card recusado", tela.falhas[0])

    def test_ok_recusado_sem_ninguem_vira_parada(self):
        tela = TelaFalsa(recusa_ok="Error No: 00042\r\nAttribute 'Drawing Code' is mandatory", oks_ignorados=99)
        final = self.rodar(tela)
        self.assertTrue(final.startswith("parcial - o SmarTeam recusou o Profile Card"), final)
        self.assertFalse(any(a.startswith("menu SmarTeam > Life Cycle") for a in tela.acoes))


class ElementoFalso(object):
    def __init__(self, handle, tipo, valor="", filhos=(), retangulo=(0, 0, 10, 10), pai=None):
        self.element_info = SimpleNamespace(handle=handle, control_type=tipo)
        self.valor, self.filhos, self.pai = valor, list(filhos), pai
        self.r = SimpleNamespace(left=retangulo[0], top=retangulo[1], right=retangulo[2], bottom=retangulo[3])
        self.cliques = 0

    def children(self):
        return self.filhos

    def parent(self):
        return self.pai

    def rectangle(self):
        return self.r

    def get_value(self):
        return self.valor

    def select(self, texto):
        raise RuntimeError("An event was unable to invoke any of the subscribers")

    def click_input(self):
        self.cliques += 1


class TesteListaComoOUsuario(unittest.TestCase):
    """Escolha da ECCN como no teste de clique: foco no Edit 1001 da lista, escreve, sem Tab. So tecla com o foco
    conferido nesse campo."""

    def montar(self, foco_depois_do_set_focus, foco_depois_do_clique, campo_visivel=True, coberto=False):
        quadro = ElementoFalso(1, "Pane", retangulo=(0, 0, 500, 500))
        retangulo = (100, 100, 200, 120) if campo_visivel else (100, 600, 200, 620)
        campo = ElementoFalso(1001, "Edit", retangulo=retangulo)
        combo = ElementoFalso(201658, "ComboBox", filhos=[campo, ElementoFalso(7, "Button")], pai=quadro)
        tela = TelaPywinauto.__new__(TelaPywinauto)
        tela.motivos_lista = []
        tela.teclado = []
        estado = {"foco": 99}

        def set_focus():
            estado["foco"] = foco_depois_do_set_focus

        def click_input():
            campo.cliques += 1
            estado["foco"] = foco_depois_do_clique

        def teclar(teclas):
            tela.teclado.append(teclas)
            if estado["foco"] == 1001:
                combo.valor = "EAR99"

        campo.set_focus, campo.click_input = set_focus, click_input
        tela._foco_handle = lambda: estado["foco"]
        tela._teclar = teclar
        tela._janela_no_ponto = lambda x, y: 999 if coberto else 1001   # 999: outra janela por cima do campo
        tela._raiz = lambda h: h if h == 999 else (1 if h else 0)
        tela._titulo = lambda h: "File Selection" if h == 999 else "Profile Card"
        return tela, ControleTela("ComboBox", "SMTLookupCombo", "", combo), campo, combo

    def test_escreve_no_campo_da_lista_com_o_foco_conferido(self):
        tela, controle, campo, combo = self.montar(foco_depois_do_set_focus=1001, foco_depois_do_clique=1001)
        with unittest.mock.patch("ciclopn.robo_smarteam.time.sleep"):
            tela.escolher_na_lista(controle, "EAR99")
        self.assertEqual(combo.valor, "EAR99")
        self.assertEqual(tela.teclado, ["{END}+{HOME}{BACKSPACE}EAR99"])   # sem Tab, sem Esc
        self.assertEqual(campo.cliques, 0)                                  # set_focus bastou: nada de mouse

    def test_clica_no_campo_se_o_set_focus_nao_pegar(self):
        tela, controle, campo, combo = self.montar(foco_depois_do_set_focus=99, foco_depois_do_clique=1001)
        with unittest.mock.patch("ciclopn.robo_smarteam.time.sleep"):
            tela.escolher_na_lista(controle, "EAR99")
        self.assertEqual(campo.cliques, 1)
        self.assertEqual(combo.valor, "EAR99")

    def test_sem_o_foco_no_campo_nao_tecla_nada(self):
        tela, controle, campo, combo = self.montar(foco_depois_do_set_focus=99, foco_depois_do_clique=70610)
        with unittest.mock.patch("ciclopn.robo_smarteam.time.sleep"):
            tela.escolher_na_lista(controle, "EAR99")
        self.assertEqual(tela.teclado, [])                                  # 6o teste: tecla no campo errado
        self.assertEqual(combo.valor, "")
        self.assertIn("como_o_usuario falhou: o foco nao ficou no campo da lista: nao teclei nada", tela.motivos_lista)

    def test_campo_coberto_por_outra_janela_nao_e_clicado(self):
        tela, controle, campo, combo = self.montar(foco_depois_do_set_focus=99, foco_depois_do_clique=1001,
                                                   coberto=True)
        with unittest.mock.patch("ciclopn.robo_smarteam.time.sleep"):
            tela.escolher_na_lista(controle, "EAR99")
        self.assertEqual(campo.cliques, 0)
        self.assertEqual(tela.teclado, [])
        self.assertTrue(any("nao cliquei em campo da lista: no lugar dele na tela esta a janela 'File Selection'" in m
                            for m in tela.motivos_lista), tela.motivos_lista)

    def test_campo_fora_da_area_visivel_nao_e_clicado(self):
        tela, controle, campo, combo = self.montar(foco_depois_do_set_focus=99, foco_depois_do_clique=1001,
                                                   campo_visivel=False)
        with unittest.mock.patch("ciclopn.robo_smarteam.time.sleep"):
            tela.escolher_na_lista(controle, "EAR99")
        self.assertEqual(campo.cliques, 0)
        self.assertEqual(tela.teclado, [])
        self.assertIn("campo da lista fora da area visivel da ficha: nao cliquei", tela.motivos_lista)


class TesteCliqueConferido(unittest.TestCase):
    """2026-12-05: o clique de mouse no botao SmarTeam da Browse caiu na pasta START_UP da File Selection, que estava
    por cima. Clique de mouse so com a janela do proprio controle no ponto; nada em janela bloqueada."""

    def montar(self, no_ponto=10, habilitada=True):
        janela = ElementoFalso(10, "Window")
        botao = ElementoFalso(0, "Button", retangulo=(100, 100, 140, 120), pai=janela)
        tela = TelaPywinauto.__new__(TelaPywinauto)
        tela._por_nome = lambda j, nome: botao
        tela._janela_no_ponto = lambda x, y: no_ponto
        tela._raiz = lambda h: h
        tela._habilitada = lambda h: habilitada
        tela._janela_ativa = lambda: 20
        tela._titulo = lambda h: {10: "Browse", 20: "File Selection"}.get(h, "?")
        return tela, JanelaTela("Browse", janela), botao

    def test_clique_de_mouse_com_a_propria_janela_no_ponto(self):
        tela, janela, botao = self.montar()
        with unittest.mock.patch("ciclopn.robo_smarteam.time.sleep"):
            tela.clicar(janela, "SmarTeamDocSelector")
        self.assertEqual(botao.cliques, 1)

    def test_janela_por_cima_do_botao_nao_recebe_o_clique(self):
        tela, janela, botao = self.montar(no_ponto=20)
        with unittest.mock.patch("ciclopn.robo_smarteam.time.sleep"):
            with self.assertRaisesRegex(ErroRobo, "no lugar dele na tela esta a janela 'File Selection'"):
                tela.clicar(janela, "SmarTeamDocSelector", por_mensagem=True)   # sem handle: cairia no mouse
        self.assertEqual(botao.cliques, 0)

    def test_janela_bloqueada_por_outra_nao_e_clicada(self):
        from ciclopn.robo_smarteam import JanelaBloqueada
        tela, janela, botao = self.montar(habilitada=False)
        with self.assertRaisesRegex(JanelaBloqueada, "bloqueada por outra janela aberta na frente .File Selection."):
            tela.clicar(janela, "SmarTeamDocSelector")
        self.assertEqual(botao.cliques, 0)


if __name__ == "__main__":
    unittest.main()


class TesteMemoriaRobo(unittest.TestCase):
    def test_grava_le_e_ignora_arquivo_ruim(self):
        import tempfile
        from pathlib import Path
        from ciclopn.robo_smarteam import MemoriaRobo
        with tempfile.TemporaryDirectory() as pasta:
            config = Config({}, raiz=pasta)
            MemoriaRobo(config).gravar("linha da busca ALL DOCUMENTS", 3)
            self.assertEqual(MemoriaRobo(config).ler("linha da busca ALL DOCUMENTS"), 3)
            (Path(pasta) / "robo_memoria.json").write_text("{quebrado", encoding="utf-8")
            self.assertIsNone(MemoriaRobo(config).ler("linha da busca ALL DOCUMENTS"))

    def test_sem_a_pasta_raiz_nao_grava_nada(self):
        import tempfile
        from pathlib import Path
        from ciclopn.robo_smarteam import MemoriaRobo
        with tempfile.TemporaryDirectory() as pasta:
            raiz = Path(pasta) / "nao_existe"
            memoria = MemoriaRobo(Config({}, raiz=raiz))
            memoria.gravar("x", 1)
            self.assertEqual(memoria.ler("x"), 1)
            self.assertFalse(raiz.exists())


class RelogioFalso:
    """Relogio para medir a espera sem esperar: sleep avanca o tempo; cada olhada custa 'custo' segundos."""

    def __init__(self, custo):
        self.agora = 1000.0
        self.custo = custo
        self.pausas = []

    def monotonic(self):
        return self.agora

    def sleep(self, segundos):
        self.pausas.append(segundos)
        self.agora += segundos


class TesteEsperaSemPausaMorta(unittest.TestCase):
    """Pedido do usuario (2026-12-08): reagir mais rapido sem mudar nenhuma decisao. A espera da janela olha as
    mesmas vezes que antes e da o mesmo resultado; so deixa de dormir 0,5 s depois da ultima olhada."""

    def montar(self, custo, achar_na_olhada=None):
        relogio = RelogioFalso(custo)
        tela = TelaPywinauto.__new__(TelaPywinauto)
        olhadas = []

        def pelo_windows(classe, titulo, titulo_comeca):
            olhadas.append(relogio.agora)
            relogio.agora += custo
            if achar_na_olhada is not None and len(olhadas) == achar_na_olhada:
                return "achada"
            return None

        tela._pelo_windows = pelo_windows
        tela.desktop = SimpleNamespace(windows=lambda visible_only=True: [])
        return tela, relogio, olhadas

    @staticmethod
    def olhadas_do_jeito_antigo(segundos, custo):
        """O laco de antes (olha, dorme 0,5 s, enquanto o tempo nao acabou), para comparar."""
        agora, fim, olhadas = 1000.0, 1000.0 + segundos, 0
        while agora < fim:
            olhadas += 1
            agora += custo + 0.5
        return olhadas

    def test_mesmas_olhadas_que_antes_e_sem_pausa_depois_da_ultima(self):
        for segundos in (0.1, 0.3, 0.5, 1, 1.2, 3, 5, 8, 15, 20, 60):
            for custo in (0.0, 0.01, 0.05, 0.3, 0.7):
                with self.subTest(segundos=segundos, custo=custo):
                    tela, relogio, olhadas = self.montar(custo)
                    with unittest.mock.patch("ciclopn.robo_smarteam.time", relogio):
                        self.assertIsNone(tela.esperar(classe="X", segundos=segundos, obrigatoria=False))
                    self.assertEqual(len(olhadas), self.olhadas_do_jeito_antigo(segundos, custo))
                    # toda pausa que sobrou e seguida de mais uma olhada: nenhuma espera morta no fim
                    self.assertEqual(len(relogio.pausas), len(olhadas) - 1)

    def test_espera_curta_de_janela_opcional_nao_dorme(self):
        tela, relogio, olhadas = self.montar(0.02)
        with unittest.mock.patch("ciclopn.robo_smarteam.time", relogio):
            tela.esperar(classe="X", segundos=0.3, obrigatoria=False)
        self.assertEqual((len(olhadas), relogio.pausas), (1, []))   # antes: 1 olhada e 0,5 s parado

    def test_janela_achada_volta_na_hora(self):
        tela, relogio, olhadas = self.montar(0.02, achar_na_olhada=3)
        with unittest.mock.patch("ciclopn.robo_smarteam.time", relogio):
            self.assertEqual(tela.esperar(classe="X", segundos=60), "achada")
        self.assertEqual((len(olhadas), len(relogio.pausas)), (3, 2))

    def test_janela_obrigatoria_que_nao_abre_continua_parando(self):
        tela, relogio, olhadas = self.montar(0.02)
        with unittest.mock.patch("ciclopn.robo_smarteam.time", relogio):
            with self.assertRaisesRegex(ErroRobo, r"a janela esperada nao abriu em 20 s \(Check In\)"):
                tela.esperar(titulo="Check In", segundos=20)
        self.assertEqual(len(olhadas), self.olhadas_do_jeito_antigo(20, 0.02))


class TesteJanelaDoRegistro(unittest.TestCase):
    def test_so_janelas_do_ciclo_entram_no_robo_falha(self):
        self.assertTrue(janela_do_registro("Error", "#32770"))
        self.assertTrue(janela_do_registro("SmarTeam Save", "#32770"))
        self.assertTrue(janela_do_registro("Check In: CATIA Product", "TMDIChildForm"))
        self.assertTrue(janela_do_registro("ENOVIA SmarTeam - [Projects: ]", "TSmarTeamMainForm"))
        self.assertTrue(janela_do_registro("CATIA V5 - [P-519 NC.00]", "CATDlgDocument"))
        self.assertTrue(janela_do_registro("Replace a Component", "TfrmOpenDialog"))
        self.assertTrue(janela_do_registro("Search by Attribute - All Documents", "TfrmSearchDetails"))
        # Lote real de 2026-12-08: o Teams (classe com "T") entrou no arquivo com as conversas
        self.assertFalse(janela_do_registro("Chat | Grupo | Microsoft Teams", "TeamsWebView"))
        self.assertFalse(janela_do_registro("Ciclo de PN - lote", "TkTopLevel"))
        self.assertFalse(janela_do_registro("Email - Fulano - Outlook", "Outlook Host"))
        self.assertFalse(janela_do_registro("SmartBox ", "TfrmSmartFlowInbox"))
        self.assertFalse(janela_do_registro("", "Qt6120QWindowIcon"))

    def test_navegador_com_smarteam_no_titulo_nao_entra(self):
        # Teste real de 2026-12-11: o Edge com a pagina do robo_smarteam.py no GitHub entrou no arquivo inteiro
        titulo = "IMPLEMENTATION-BOT/ciclopn/robo_smarteam.py at main - Work - Microsoft Edge"
        self.assertFalse(janela_do_registro(titulo, "Chrome_WidgetWin_1"))
        self.assertFalse(janela_do_registro(titulo, "QualquerClasse", "msedge.exe"))
        self.assertFalse(janela_do_registro("Error", "#32770", "outlook.exe"))
        # programa desconhecido: so titulo/classe exatos do ciclo, nao o "smarteam" no meio do titulo
        self.assertFalse(janela_do_registro("notas smarteam", "Janela", "outro.exe"))
        self.assertTrue(janela_do_registro("Error", "#32770", "outro.exe"))
        # CATIA e SmarTeam continuam entrando
        self.assertTrue(janela_do_registro("ENOVIA SmarTeam", "TSmarTeamMainForm", "smarteam.exe"))
        self.assertTrue(janela_do_registro("Configuration Manager", "TfrmSaveAsDialog", "cnext.exe"))
        self.assertTrue(janela_do_registro("Janela do SmarTeam", "X", "cnext.exe"))

    def test_janelas_de_carga(self):
        self.assertTrue(janela_de_carga("Loading in progress"))
        self.assertTrue(janela_de_carga("Copy File: CATIA Product"))
        self.assertFalse(janela_de_carga("CATIA V5 - [P-501.CATProduct]"))
        self.assertFalse(janela_de_carga("Configuration Manager"))


SAVE_DO_CHECK_IN = ("Some links or properties of the following read only document(s) are modified: P-11 "
                    "STDCATPART-000001 NC P-12 CATPRT-000002 A there will be no risk/impact of going on with the save "
                    "operation,(but potential Check out on the fly later) . Do you want to continue?")


class TesteSaveNoCheckIn(unittest.TestCase):
    """Teste real de 2026-12-11 (foto): no check-in, com a "SmarTeam Save" na tela, o CATIA perguntou se continua com
    componentes somente leitura modificados; a gravacao parou ali e o usuario clicou OK a mao."""

    def rodar(self, tela, vigiar=lambda: ""):
        anotacoes = []
        robo = Robo(tela, Config({"ROBO_ESPERA_USUARIO": "3"}), anotar=anotacoes.append, vigiar=vigiar)
        return robo.executar("P-501", "P-519", lambda: "P-519 rev NC.00"), anotacoes

    def test_ok_na_caixa_e_segue_com_o_check_in(self):
        tela = TelaFalsa(gravacao_no_check_in=(3, []))
        tela.save_no_check_in = SAVE_DO_CHECK_IN
        final, anotacoes = self.rodar(tela)
        self.assertTrue(final.startswith("P-519 rev NC.00"), final)
        self.assertIn("caixa Save do CATIA na gravacao do check-in", final)
        a = tela.acoes
        self.assertLess(a.index("clicar OK em Save"), a.index("clicar OK em Check In"))
        self.assertIn("Save", tela.descritas)   # controles da caixa no log

    def test_caixa_que_lista_a_montagem_para_sem_clicar(self):
        tela = TelaFalsa(gravacao_no_check_in=(3, []))
        tela.save_no_check_in = SAVE_DO_CHECK_IN.replace("P-12 CATPRT", "P-501 CATPRD")
        with self.assertRaisesRegex(ErroRobo, r"a lista tem o PN da montagem \(P-501\).*Nao cliquei"):
            self.rodar(tela)
        self.assertNotIn("clicar OK em Save", tela.acoes)

    def test_sem_vigia_do_liberado_para_sem_clicar(self):
        tela = TelaFalsa(gravacao_no_check_in=(3, []))
        tela.save_no_check_in = SAVE_DO_CHECK_IN
        with self.assertRaisesRegex(ErroRobo, "sem a vigia"):
            self.rodar(tela, vigiar=None)
        self.assertNotIn("clicar OK em Save", tela.acoes)

    def test_texto_desconhecido_para_sem_clicar(self):
        tela = TelaFalsa(gravacao_no_check_in=(3, []))
        tela.save_no_check_in = "Do you want to save the changes?"
        with self.assertRaisesRegex(ErroRobo, "texto que nao reconheco"):
            self.rodar(tela)
        self.assertNotIn("clicar OK em Save", tela.acoes)


class TesteEsperaCarregar(unittest.TestCase):
    """Teste real de 2026-12-11: o robo abriu o menu SmarTeam com o CATIA ainda em "Loading in progress" (montagem
    aberta pelo SmarTeam) e o "Save As..." nao estava no menu."""

    def test_menu_so_depois_de_o_catia_terminar_de_carregar(self):
        tela = TelaFalsa()
        cargas = [["Copy File: CATIA Product"], ["Loading in progress"], ["Loading in progress"], []]
        momentos = []

        def carregando():
            momentos.append(len([a for a in tela.acoes if a.startswith("menu")]))
            return cargas.pop(0)

        tela.carregando = carregando
        anotacoes = []
        final = Robo(tela, Config({"ROBO_ESPERA_USUARIO": "3", "ROBO_FOLGA_CARREGAR": "0"}),
                     anotar=anotacoes.append).executar("P-501", "P-519", lambda: "ok")
        self.assertEqual(final, "ok")
        self.assertEqual(momentos[:4], [0, 0, 0, 0])            # nenhum menu enquanto carregava
        self.assertEqual(tela.acoes[0], "menu SmarTeam > Save As...")
        self.assertTrue(any("esperando o CATIA/SmarTeam terminar antes do Save As" in a and "Loading in progress" in a
                            for a in anotacoes), anotacoes)
        self.assertTrue(any("livres depois de" in a for a in anotacoes), anotacoes)

    def test_carga_que_nao_acaba_para_sem_abrir_menu(self):
        tela = TelaFalsa()
        tela.carregando = lambda: ["Loading in progress"]
        with self.assertRaisesRegex(ErroRobo, "nao terminou de carregar .*antes do Save As .*nada foi gravado"):
            Robo(tela, Config({"ROBO_ESPERA_CARREGAR": "0"}), anotar=lambda t: None).executar("P-501", "P-519")
        self.assertFalse(any(a.startswith("menu") for a in tela.acoes), tela.acoes)


class TesteMenuDoCatia(unittest.TestCase):
    """TelaPywinauto.menu_catia: espera o item, tenta de novo se o menu nao abriu, diz o que o menu tinha."""

    def montar(self, itens_por_vez, abertos):
        tela = TelaPywinauto.__new__(TelaPywinauto)
        tela.espera_menu = 0
        tela.cliques = []
        tela._catia = lambda: SimpleNamespace(set_focus=lambda: None)
        respostas = list(itens_por_vez)

        def achar(fonte, nome, aberto, com_catia=True):
            if not aberto:
                return "barra:" + nome
            return respostas.pop(0) if respostas else None

        tela._achar_item = achar
        tela._itens_abertos = lambda com_catia=True: list(abertos[0])
        tela._clique_de_mouse = lambda item, nome: tela.cliques.append(item)
        return tela

    def test_item_que_falta_diz_os_itens_do_menu_e_fecha_o_menu(self):
        abertos = [["Save", "Life Cycle", "Open"]]
        tela = self.montar([None], abertos)
        with unittest.mock.patch("ciclopn.robo_smarteam.time.sleep"):
            with self.assertRaisesRegex(ErroRobo, r"'Save As\.\.\.' nao encontrado .*itens no menu aberto: Save, "
                                                  r"Life Cycle, Open"):
                tela.menu_catia(["SmarTeam", "Save As..."])
        self.assertEqual(tela.cliques, ["barra:SmarTeam", "barra:SmarTeam"])   # abriu e fechou (sem Esc)

    def test_menu_que_nao_abriu_e_clicado_de_novo(self):
        abertos = [[]]
        tela = self.montar([None, "item:Save As"], abertos)
        with unittest.mock.patch("ciclopn.robo_smarteam.time.sleep"):
            tela.menu_catia(["SmarTeam", "Save As..."])
        self.assertEqual(tela.cliques, ["barra:SmarTeam", "barra:SmarTeam", "item:Save As"])

    def test_menu_que_nunca_abre_para_dizendo_que_nao_abriu(self):
        tela = self.montar([None, None], [[]])
        with unittest.mock.patch("ciclopn.robo_smarteam.time.sleep"):
            with self.assertRaisesRegex(ErroRobo, "nenhum menu aberto"):
                tela.menu_catia(["SmarTeam", "Save As..."])


class TesteTeclarNaJanela(unittest.TestCase):
    """Esc na ficha do componente (2026-12-08): so com o foco do teclado conferido dentro dela."""

    def montar(self, foco):
        tela = TelaPywinauto.__new__(TelaPywinauto)
        tela.teclado = []
        tela._foco_handle = lambda: foco
        tela._handle_de = lambda el: 50
        tela._raiz = lambda h: 50 if h in (50, 51) else h
        tela._titulo = lambda h: {77: "CATIA V5"}.get(h, "?")
        tela._teclar = tela.teclado.append
        janela = JanelaTela("Profile Card", SimpleNamespace(set_focus=lambda: None))
        return tela, janela

    def test_tecla_com_o_foco_num_campo_da_ficha(self):
        tela, janela = self.montar(foco=51)
        with unittest.mock.patch("ciclopn.robo_smarteam.time.sleep"):
            self.assertTrue(tela.teclar_na_janela(janela, "{ESC}"))
        self.assertEqual(tela.teclado, ["{ESC}"])

    def test_foco_em_outra_janela_nao_tecla(self):
        tela, janela = self.montar(foco=77)
        with unittest.mock.patch("ciclopn.robo_smarteam.time.sleep"):
            self.assertFalse(tela.teclar_na_janela(janela, "{ESC}"))
        self.assertEqual(tela.teclado, [])


class TesteProcuraRapida(unittest.TestCase):
    """Log real de 2026-12-08: menu Save As -> Configuration Manager 10-16 s e OK da caixa -> Profile Card 12-18 s.
    No trecho Save As -> Profile Card a janela procurada por titulo/classe vai so pelo Windows (EnumWindows), sem a
    varredura da automacao (UIA) a cada olhada. Nenhuma decisao muda: mesmas janelas, mesmos cliques, mesma ordem."""

    def rodar(self, tela, config=None, vigiar=None):
        config = config or Config({"ROBO_ESPERA_USUARIO": "3"})
        return Robo(tela, config, anotar=lambda t: None, vigiar=vigiar).executar("P-501", "P-519",
                                                                                 lambda: "P-519 rev NC.00")

    def test_mesmos_cliques_com_e_sem_procura_rapida(self):
        cenarios = [dict(), dict(caixas_antes=["Error: This part number already exists: P-501"]),
                    dict(aviso_catia=True), dict(projeto="H24")]
        for kw in cenarios:
            with self.subTest(**{k: str(v) for k, v in kw.items()}):
                rapida, antiga = TelaFalsa(**kw), TelaFalsa(**kw)
                vigiar = (lambda: "") if kw.get("aviso_catia") else None
                self.assertEqual(self.rodar(rapida, vigiar=vigiar), self.rodar(
                    antiga, Config({"ROBO_ESPERA_USUARIO": "3", "ROBO_PROCURA_RAPIDA": "NAO"}), vigiar=vigiar))
                self.assertEqual(rapida.acoes, antiga.acoes)
                self.assertTrue(any(r for _, r in rapida.olhadas))
                self.assertFalse(any(r for _, r in antiga.olhadas))

    def test_so_o_trecho_save_as_ate_a_ficha_usa_a_procura_rapida(self):
        tela = TelaFalsa(gravando=2, splash=1)
        self.rodar(tela)
        rapidas = {o for o, r in tela.olhadas if r}
        self.assertEqual(rapidas, {"Life Cycle and File Operations Report", "Save", "TfrmSaveAsDialog", "Error",
                                   "Profile Card"})
        # a janela de erro (pelo id) nunca vai pela procura rapida: so a automacao a acha
        self.assertFalse(any(r for o, r in tela.olhadas if o in ("ErrorForm", "FrmSplashMovie")))
        # gravacao, check-in e o resto continuam do jeito antigo (o tempo deles nao muda nesta entrega)
        ultima_ficha = max(i for i, (o, r) in enumerate(tela.olhadas) if o == "Profile Card" and r)
        self.assertFalse(any(r for _, r in tela.olhadas[ultima_ficha + 1:]))

    def test_janela_de_erro_espera_fechar_depois_do_ok(self):
        tela = TelaFalsa()
        tela.fecha_apos["SmarTeam"] = 2   # a janela de erro ainda aparece aberta nas 2 primeiras conferencias
        self.rodar(tela)
        self.assertEqual(tela.conferidas, ["SmarTeam"] * 3)
        self.assertEqual(tela.acoes.count("clicar btnOK em SmarTeam"), 1)

    def test_aviso_do_save_as_espera_fechar_antes_de_olhar_de_novo(self):
        tela = TelaFalsa(aviso_catia=True)
        tela.fecha_apos["Save"] = 1
        self.rodar(tela, vigiar=lambda: "")
        self.assertEqual(tela.conferidas.count("Save"), 2)
        self.assertEqual(tela.acoes.count("clicar OK em Save"), 1)

    def test_configuration_manager_que_nao_abre_espera_o_mesmo_que_antes(self):
        class SemSaveAs(TelaFalsa):
            def esperar(self, classe="", **kw):
                if classe == "TfrmSaveAsDialog":
                    self.olhadas.append((classe, kw.get("rapido", False)))
                    return None
                return TelaFalsa.esperar(self, classe=classe, **kw)

        for config, voltas in ((Config({}), 120), (Config({"ROBO_ESPERA_SAVE_AS": "100"}), 50),
                               (Config({"ROBO_PROCURA_RAPIDA": "NAO"}), 30)):
            tela = SemSaveAs()
            with self.assertRaisesRegex(ErroRobo, "Configuration Manager .* nao abriu"):
                Robo(tela, config, anotar=lambda t: None).save_as("P-519")
            self.assertEqual(sum(1 for o, _ in tela.olhadas if o == "TfrmSaveAsDialog"), voltas)


class TesteVarreduraDaAutomacao(unittest.TestCase):
    """TelaPywinauto.esperar(rapido=True): o Windows (EnumWindows) olha toda vez; a varredura da automacao so a
    cada intervalo_uia s para a mesma procura. Procura pelo id (ident) e rapido=False varrem sempre."""

    def montar(self, achar_pela_automacao=True):
        relogio = RelogioFalso(0.0)
        tela = TelaPywinauto.__new__(TelaPywinauto)
        varreduras = []
        janela = SimpleNamespace(element_info=SimpleNamespace(name="Save", class_name="#32770", automation_id="X"),
                                 children=lambda: [])

        def janelas(visible_only=True):
            varreduras.append(relogio.agora)
            return [janela] if achar_pela_automacao else []

        tela._pelo_windows = lambda classe, titulo, titulo_comeca: None
        tela.desktop = SimpleNamespace(windows=janelas)
        return tela, relogio, varreduras

    def test_sem_rapido_varre_toda_olhada_como_antes(self):
        tela, relogio, varreduras = self.montar()
        with unittest.mock.patch("ciclopn.robo_smarteam.time", relogio):
            with self.assertLogs("ciclopn.robo", "WARNING"):
                self.assertIsNotNone(tela.esperar(titulo="Save", segundos=0.3, obrigatoria=False))
        self.assertEqual(len(varreduras), 1)

    def test_rapido_varre_so_a_cada_intervalo(self):
        tela, relogio, varreduras = self.montar(achar_pela_automacao=False)
        tela.intervalo_uia = 15.0
        with unittest.mock.patch("ciclopn.robo_smarteam.time", relogio):
            for _ in range(10):   # 10 olhadas curtas, uma a cada 2 s
                tela.esperar(titulo="Save", segundos=0.3, obrigatoria=False, rapido=True)
                relogio.agora += 2
        self.assertEqual(varreduras, [1016.0])   # 1a olhada marca o relogio; varre de novo so 15 s depois

    def test_rapido_ainda_acha_pela_automacao_e_avisa_no_log(self):
        tela, relogio, varreduras = self.montar()
        tela.intervalo_uia = 15.0
        with unittest.mock.patch("ciclopn.robo_smarteam.time", relogio):
            self.assertIsNone(tela.esperar(titulo="Save", segundos=0.3, obrigatoria=False, rapido=True))
            relogio.agora += 15
            with self.assertLogs("ciclopn.robo", "WARNING") as registro:
                self.assertIsNotNone(tela.esperar(titulo="Save", segundos=0.3, obrigatoria=False, rapido=True))
        self.assertIn("achada so pela automacao", registro.output[0])

    def test_intervalo_zero_e_procura_pelo_id_varrem_sempre(self):
        tela, relogio, varreduras = self.montar(achar_pela_automacao=False)
        tela.intervalo_uia = 0
        with unittest.mock.patch("ciclopn.robo_smarteam.time", relogio):
            tela.esperar(titulo="Save", segundos=0.3, obrigatoria=False, rapido=True)
            tela.intervalo_uia = 15.0
            tela.esperar(ident="ErrorForm", segundos=0.3, obrigatoria=False, rapido=True)
            tela.esperar(ident="ErrorForm", segundos=0.3, obrigatoria=False, rapido=True)
        self.assertEqual(len(varreduras), 3)

    def test_janela_achada_pelo_windows_volta_igual_com_ou_sem_rapido(self):
        for rapido in (False, True):
            tela, relogio, varreduras = self.montar()
            tela._pelo_windows = lambda classe, titulo, titulo_comeca: "pelo windows"
            with unittest.mock.patch("ciclopn.robo_smarteam.time", relogio):
                self.assertEqual(tela.esperar(titulo="Save", segundos=1, obrigatoria=False, rapido=rapido),
                                 "pelo windows")
            self.assertEqual(varreduras, [])


class TesteTemposNoLog(unittest.TestCase):
    """Pedido do usuario (2026-12-08): acompanhar os tempos. O robo grava "ROBO | tempo: ..." de cada etapa e o
    resumo das procuras de janela; nada disso muda o que o robo faz."""

    def test_cada_etapa_e_o_robo_inteiro_no_log(self):
        tela = TelaFalsa()
        with self.assertLogs("ciclopn.robo", "INFO") as registro:
            Robo(tela, Config({"ROBO_ESPERA_USUARIO": "3"}), anotar=lambda t: None).executar(
                "P-501", "P-519", lambda: "ok")
        texto = "\n".join(registro.output)
        for etapa in ("Save As (menu ate clicar Save)", "Save ate o Profile Card", "Profile Card (preencher e OK)",
                      "gravacao do Save As", "troca(s) de componente", "check-in (menu ate o fim)",
                      "conferencia final no banco", "robo inteiro", "menu Check In"):
            self.assertIn("tempo: " + etapa, texto)

    def test_etapa_que_para_tambem_mede(self):
        tela = TelaFalsa(aviso_catia=True)   # sem vigia: Cancel e para no Save As
        with self.assertLogs("ciclopn.robo", "INFO") as registro:
            with self.assertRaises(ErroRobo):
                Robo(tela, Config({"ROBO_ESPERA_USUARIO": "3"}), anotar=lambda t: None).executar("P-501", "P-519")
        texto = "\n".join(registro.output)
        self.assertIn("tempo: Save As (menu ate clicar Save)", texto)
        self.assertIn("(parou nesta etapa)", texto)
        self.assertIn("tempo: robo inteiro", texto)

    def test_resumo_das_procuras_de_janela(self):
        relogio = RelogioFalso(0.0)
        tela = TelaPywinauto.__new__(TelaPywinauto)
        tela.desktop = SimpleNamespace(windows=lambda visible_only=True: [])

        def pelo_windows(classe, titulo, titulo_comeca):
            relogio.agora += 2.0   # cada olhada leva 2 s
            return "achada" if titulo == "Profile Card" else None

        tela._pelo_windows = pelo_windows
        with unittest.mock.patch("ciclopn.robo_smarteam.time", relogio):
            tela.esperar(titulo="Error", segundos=0.3, obrigatoria=False)
            tela.esperar(titulo="Error", segundos=0.3, obrigatoria=False)
            tela.esperar(titulo="Profile Card", segundos=1)
        linhas = tela.resumo_olhadas()
        self.assertTrue(linhas[0].startswith("Error: 2 procura(s), 4.0 s no total, a mais lenta 2.0 s, achada 0"))
        self.assertIn("Profile Card: 1 procura(s), 2.0 s no total", linhas[1])
        self.assertEqual(tela.resumo_olhadas(), [])   # zera depois do resumo
