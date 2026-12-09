"""Espiao de telas com uma tela falsa: registra janela nova, menu aberto, foco e campo que mudou."""
import shutil
import tempfile
import unittest
from pathlib import Path

from ciclopn.config import Config
from ciclopn.espiao import CLASSE_MENU, Controle, Espiao, Janela, executar


def dialogo(pn=""):
    return Janela(10, "Save As", "#32770", [Controle("Window", "Save As"),
                                            Controle("Edit", "Part Number", "1001", valor=pn, nivel=1),
                                            Controle("Button", "OK", "1", nivel=1)])


class TelaFalsa(object):
    def __init__(self, quadros):
        self.quadros = list(quadros)   # (janela da frente, janelas novas, foco)
        self.atual = (None, [], "")

    def avancar(self):
        if self.quadros:
            self.atual = self.quadros.pop(0)

    def janela_da_frente(self):
        return self.atual[0]

    def janelas_novas(self):
        return self.atual[1]

    def foco(self):
        return self.atual[2]


class TesteEspiao(unittest.TestCase):
    def test_registra_janela_menu_foco_e_campo(self):
        menu = Janela(20, "", CLASSE_MENU, [Controle("MenuItem", "Save As...")])
        tela = TelaFalsa([(None, [menu], "MenuItem 'SmarTeam'"),
                          (dialogo(), [], "Edit 'Part Number'"),
                          (dialogo("X-2"), [], "Edit 'Part Number'"),
                          (dialogo("X-2"), [], "Button 'OK'")])
        linhas = []
        e = Espiao(tela, linhas.append)
        for _ in range(4):
            tela.avancar()
            e.passo()
        texto = "\n".join(linhas)
        self.assertIn("MENU ABERTO", texto)
        self.assertIn("'Save As...'", texto)
        self.assertIn("JANELA NA FRENTE: 'Save As'", texto)
        self.assertIn("valor=''", texto)
        self.assertIn("-> 'X-2'", texto)
        self.assertEqual(texto.count("FOCO: Edit 'Part Number'"), 1)
        self.assertIn("FOCO: Button 'OK'", texto)

    def test_executar_grava_o_arquivo_e_para_no_tempo(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            tela = TelaFalsa([(dialogo(), [], "")])
            tempo = [0.0]

            def dormir(s):
                tela.avancar()
                tempo[0] += 30

            arquivo = executar(Config({}, raiz=tmp), minutos=1, fonte=tela, relogio=lambda: tempo[0], dormir=dormir)
            texto = arquivo.read_text(encoding="utf-8")
            self.assertIn("Espiao de telas", texto)
            self.assertIn("fim", texto)
        finally:
            shutil.rmtree(str(tmp), ignore_errors=True)



class TesteFiltroDeProcessos(unittest.TestCase):
    """Espiao da abertura (2026-12-09): so janelas do SmarTeam e do CATIA; nada de Teams, Outlook, navegador."""

    def fonte(self, processos):
        from ciclopn.espiao import FonteTela
        fonte = FonteTela.__new__(FonteTela)   # sem pywinauto: so a regra do filtro
        fonte.processos = {p.lower() for p in processos} if processos else None
        fonte._nomes = {1: "smarteam.exe", 2: "cnext.exe", 3: "ms-teams.exe", 4: ""}
        return fonte

    def info(self, pid):
        class Info(object):
            process_id = pid
        return Info()

    def test_so_smarteam_e_catia(self):
        from ciclopn.espiao import PROCESSOS_DO_CICLO
        fonte = self.fonte(PROCESSOS_DO_CICLO)
        self.assertEqual([fonte._permitida(self.info(p)) for p in (1, 2, 3, 4)], [True, True, False, False])

    def test_sem_filtro_comando_espiar_continua_vendo_tudo(self):
        fonte = self.fonte(None)
        self.assertTrue(fonte._permitida(self.info(3)))

    def test_processo_ilegivel_fica_de_fora(self):
        from ciclopn.espiao import PROCESSOS_DO_CICLO
        fonte = self.fonte(PROCESSOS_DO_CICLO)
        self.assertFalse(fonte._permitida(object()))


if __name__ == "__main__":
    unittest.main()
