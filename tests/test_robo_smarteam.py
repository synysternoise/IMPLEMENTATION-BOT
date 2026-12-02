"""Robo das telas do SmarTeam com uma tela falsa montada a partir do espiao de 2026-12-01 (valores ficticios)."""
import unittest

from ciclopn.config import Config
from ciclopn.robo_smarteam import ControleTela, ErroRobo, JanelaTela, Robo, achar_campos, escapar_teclas


def ficha(pn="P-501", projeto=""):
    """Campos do Profile Card na ordem da tela, como o espiao viu."""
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
                 projeto="", eccn_aceita=True, aviso_catia=True, nome_arquivo="", nome_so_pelo_teclado=False,
                 usuario_fecha_apos=None):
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

    def menu_catia(self, caminho):
        self.acoes.append("menu " + " > ".join(caminho))

    def esperar(self, classe="", titulo="", titulo_comeca="", ident="", segundos=60, obrigatoria=True):
        if titulo == "Save":
            if self.aviso_catia:
                self.aviso_catia = False
                return JanelaTela("Save")
            return None
        if ident == "ErrorForm":
            if self.erros:
                return JanelaTela("SmarTeam", self.erros.pop(0))
            return None
        return JanelaTela(titulo or titulo_comeca or classe)

    def texto(self, janela, ident):
        return janela.wrapper

    def clicar(self, janela, nome):
        self.acoes.append("clicar {} em {}".format(nome, janela.titulo))

    def tem(self, janela, nome):
        if janela.titulo == "Save":
            return nome == "OK"
        return nome == self.botao_check_in

    def campos_classe(self, janela, classe):
        return [ControleTela("Edit", "SMTEdit", "HB_CONFIG-1"), self.nome_arquivo]

    def campos(self, janela):
        return self.campos_ficha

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
        self.consultas_ficha += 1
        if self.usuario_fecha_apos is not None and self.consultas_ficha >= self.usuario_fecha_apos:
            for c in self.campos_ficha:
                if c.tipo == "ComboBox" and not c.valor:
                    c.valor = "EAR99"                     # o usuario escolheu e clicou OK
            self.acoes.append("usuario fechou a ficha")
            return False
        return True


class TesteRobo(unittest.TestCase):
    def rodar(self, tela, conferir=None, anotacoes=None, config=None):
        anotar = anotacoes.append if anotacoes is not None else (lambda t: None)
        return Robo(tela, config or Config({"ROBO_ESPERA_USUARIO": "3"}), anotar=anotar).executar("P-501", "P-519",
                                                                                                    conferir)

    def test_caminho_feliz(self):
        tela = TelaFalsa()
        final = self.rodar(tela, conferir=lambda: "P-519 rev NC.00")
        self.assertEqual(final, "P-519 rev NC.00")
        self.assertEqual(tela.acoes, [
            "menu SmarTeam > Save As...", "clicar OK em Save", "digitar P-519", "clicar Save em TfrmSaveAsDialog",
            "clicar btnOK em SmarTeam",
            "digitar P-519", "digitar P-5", "digitar EAR99", "clicar OK em Profile Card",
            "menu SmarTeam > Life Cycle > Check In", "clicar OK em Check In"])
        self.assertEqual(tela.campos_ficha[3].valor, "EAR99")      # 2a lista = ECCN
        self.assertEqual(tela.campos_ficha[9].valor, "P-519")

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
        self.assertIn("so achei 1 ECCN", texto)                    # sem posicao: diz por que achou so 1
        self.assertIn("4 lista(s) na ficha", texto)
        self.assertIn("'Production Release'", texto)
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

    def test_duas_eccn_abaixo_da_phase(self):
        tela = TelaFalsa()
        campos = tela.campos_ficha
        posicoes = {2: (400, 200), 3: (100, 560), 11: (100, 500), 12: (100, 530)}   # State, ECCN Doc, Phase, ECCN Prod
        for c in campos:
            c.retangulo = (10, 10)
        for i, r in posicoes.items():
            campos[i].retangulo = r
        self.rodar(tela)
        self.assertEqual((campos[12].valor, campos[3].valor), ("EAR99", "EAR99"))
        self.assertEqual(campos[2].valor, "")                       # State nao e tocada
        self.assertEqual(tela.acoes.count("digitar EAR99"), 2)

    def test_achar_campos_exige_um_part_number(self):
        campos = [c for c in ficha() if c.valor != "P-501"]
        with self.assertRaisesRegex(ErroRobo, "0 campo"):
            achar_campos(campos, "P-501", "P-519")

    def test_escapar_teclas(self):
        self.assertEqual(escapar_teclas("A-1+(2)"), "A-1{+}{(}2{)}")


if __name__ == "__main__":
    unittest.main()
