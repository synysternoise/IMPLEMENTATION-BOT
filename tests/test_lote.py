"""Lote pela planilha modelo (pedido do usuario em 2026-12-03) e janela. PNs ficticios."""
import shutil
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

from ciclopn.catia.falso import CatiaFalso
from ciclopn.config import Config
from ciclopn.erros import ErroCicloPN, ErroSmarTeam
from ciclopn.janela import ENSAIO, REAL, montar_comando, python_de_console
from ciclopn.lote import (CABECALHO, ERRO, OK, PARCIAL, Planilha, RodarNoCiclo, Tarefa, achar_colunas,
                          criar_modelo, executar_lote)
from ciclopn.smarteam_real import SmarTeamReal

from .test_smarteam_real import BancoFalso, real
from .test_smarteam_real_gravacao import StoreFalso


class BasePlanilha(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.arquivo = criar_modelo(self.tmp / "lote.xlsx")

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def preencher(self, linhas):
        livro = load_workbook(str(self.arquivo))
        for linha in linhas:
            livro["LOTE"].append(list(linha))
        livro.save(str(self.arquivo))

    def ler(self, linha, coluna):
        return load_workbook(str(self.arquivo))["LOTE"].cell(row=linha, column=coluna)


class TesteModeloEPlanilha(BasePlanilha):
    def test_modelo_tem_cabecalho_e_instrucoes_e_nao_sobrescreve(self):
        livro = load_workbook(str(self.arquivo))
        self.assertEqual([c.value for c in livro["LOTE"][1]], list(CABECALHO))
        self.assertIn("COMO PREENCHER", livro.sheetnames)
        with self.assertRaisesRegex(ErroCicloPN, "ja existe"):
            criar_modelo(self.arquivo)

    def test_colunas_pelo_nome_em_qualquer_ordem(self):
        colunas = achar_colunas(["Status", "Trocar para (PN depois)", "PN Novo", "pn afetado", "Trocar de (PN antes)"])
        self.assertEqual(colunas, {"status": 1, "para": 2, "novo": 3, "afetado": 4, "de": 5})

    def test_trocas_da_mesma_montagem_viram_uma_tarefa(self):
        self.preencher([
            (1, "M-1", "M-2", "P-1", "P-2"),
            (1, "M-1", "M-2", "S-1", "S-2"),
            (None, None, None, "T-1", "T-2"),     # continua a montagem de cima
            (1, "M-3", "M-4", None, None),        # so reidentifica
            (None, None, None, None, None),       # linha vazia: ignorada
            (1, "M-5", None, None, None),         # falta PN novo
            (1, "M-6", "M-7", "P-1", None),       # troca incompleta
        ])
        tarefas = Planilha(self.arquivo).tarefas()
        self.assertEqual([(t.pn_afetado, t.pn_novo, t.linhas) for t in tarefas],
                         [("M-1", "M-2", [2, 3, 4]), ("M-3", "M-4", [5]), ("M-5", "", [7]), ("M-6", "M-7", [8])])
        self.assertEqual(dict(tarefas[0].trocas), {"P-1": "P-2", "S-1": "S-2", "T-1": "T-2"})
        self.assertEqual(tarefas[0].erro, "")
        self.assertEqual(dict(tarefas[1].trocas), {})
        self.assertIn("falta PN NOVO", tarefas[2].erro)
        self.assertIn("troca incompleta", tarefas[3].erro)

    def test_drawing_code_na_ultima_coluna_vale_para_a_montagem(self):
        self.preencher([
            (1, "M-1", "M-2", "P-1", "P-2", None, None, None, "SA"),
            (1, "M-1", "M-2", "S-1", "S-2"),
            (1, "M-3", "M-4", None, None, None, None, None, "IN"),
            (1, "M-3", "M-4", "P-1", "P-2", None, None, None, "KL"),
        ])
        tarefas = Planilha(self.arquivo).tarefas()
        self.assertEqual((tarefas[0].drawing_code, tarefas[0].erro), ("SA", ""))
        self.assertIn("DRAWING CODE KL diferente de IN da mesma montagem", tarefas[1].erro)

    def test_planilha_antiga_ganha_a_coluna_drawing_code_no_fim(self):
        from openpyxl import Workbook
        antiga = self.tmp / "antiga.xlsx"
        livro = Workbook()
        livro.active.title = "LOTE"
        livro.active.append(list(CABECALHO[:-1]))
        livro.active.append([1, "M-1", "M-2"])
        livro.save(str(antiga))
        Planilha(antiga).gravar()
        self.assertEqual(load_workbook(str(antiga))["LOTE"].cell(row=1, column=9).value, "DRAWING CODE")

    def test_planilha_que_nao_e_do_lote_para_com_explicacao(self):
        outra = self.tmp / "outra.xlsx"
        from openpyxl import Workbook
        livro = Workbook()
        livro.active.append(["A", "B"])
        livro.save(str(outra))
        with self.assertRaisesRegex(ErroCicloPN, "cabecalho do lote"):
            Planilha(outra)
        with self.assertRaisesRegex(ErroCicloPN, "xlsx"):
            Planilha(self.tmp / "crf.xlsb")


class TesteExecucaoDoLote(BasePlanilha):
    def test_erro_pula_para_a_proxima_e_fica_marcado_na_planilha(self):
        self.preencher([(1, "M-1", "M-2", "P-1", "P-2"), (1, "M-3", "M-4"), (1, "M-5", None), (1, "M-7", "M-8")])
        rodadas = []

        def rodar(tarefa):
            rodadas.append(tarefa.pn_afetado)
            if tarefa.pn_afetado == "M-3":
                raise ErroCicloPN("PN novo M-4 (3D) ja existe no SmarTeam")
            return OK, "{} rev NC.00 no SmarTeam".format(tarefa.pn_novo), True

        saida = []
        contagem = executar_lote(Planilha(self.arquivo), rodar, anotar=saida.append)
        self.assertEqual(rodadas, ["M-1", "M-3", "M-7"])        # M-5 nem roda (preenchimento)
        self.assertEqual(contagem, {OK: 2, ERRO: 2})
        self.assertEqual(self.ler(2, 6).value, OK)
        self.assertEqual(self.ler(3, 6).value, ERRO)
        self.assertEqual(self.ler(3, 7).value, "PN novo M-4 (3D) ja existe no SmarTeam")
        self.assertEqual(self.ler(3, 1).fill.fgColor.rgb[-6:], "FFC7CE")   # linha pintada de vermelho
        self.assertEqual(self.ler(2, 1).fill.fgColor.rgb[-6:], "C6EFCE")   # verde
        self.assertIn("preenchimento: falta PN NOVO", self.ler(4, 7).value)
        self.assertTrue(self.ler(5, 8).value)                              # data
        self.assertIn("Lote terminado", saida[-1])

        # Rodando de novo: o que ja esta OK nao roda; o resto roda
        rodadas.clear()
        contagem = executar_lote(Planilha(self.arquivo), rodar, anotar=saida.append)
        self.assertEqual(rodadas, ["M-3"])
        self.assertEqual(contagem["pulada"], 2)

    def test_parada_com_janela_aberta_interrompe_o_lote(self):
        self.preencher([(1, "M-1", "M-2"), (1, "M-3", "M-4")])
        rodadas = []

        def rodar(tarefa):
            rodadas.append(tarefa.pn_afetado)
            return PARCIAL, "Profile Card aberto: falta voce", False

        contagem = executar_lote(Planilha(self.arquivo), rodar, anotar=lambda t: None)
        self.assertEqual(rodadas, ["M-1"])
        self.assertEqual(contagem, {PARCIAL: 1, "parado": 1})
        self.assertEqual(self.ler(2, 6).value, PARCIAL)
        self.assertIsNone(self.ler(3, 6).value)

    def test_planilha_aberta_no_excel_grava_em_outro_arquivo(self):
        planilha = Planilha(self.arquivo)
        original = planilha.livro.save
        chamadas = []

        def salvar(caminho):
            chamadas.append(caminho)
            if caminho == str(self.arquivo):
                raise PermissionError("aberto no Excel")
            original(caminho)

        planilha.livro.save = salvar
        planilha.gravar()
        self.assertEqual(planilha.salvar_em.name, "lote_resultado.xlsx")
        self.assertTrue(planilha.salvar_em.exists())


class TesteNivel(BasePlanilha):
    def test_roda_nivel_1_depois_2_e_3_na_ordem_da_planilha_dentro_do_nivel(self):
        self.preencher([
            (3, "M-50", "M-60", "M-30", "M-40"),
            (1, "M-1", "M-2", "P-1", "P-2"),
            (2, "M-30", "M-40", "M-1", "M-2"),
            (1, "M-5", "M-6"),
            ("2", "M-70", "M-80", "M-5", "M-6"),
        ])
        rodadas = []
        saida = []
        executar_lote(Planilha(self.arquivo), lambda t: rodadas.append(t.pn_afetado) or (OK, "ok", True),
                      anotar=saida.append)
        self.assertEqual(rodadas, ["M-1", "M-5", "M-30", "M-70", "M-50"])
        self.assertIn("--- NIVEL 1 ---", saida)
        self.assertIn("--- NIVEL 3 ---", saida)

    def test_erro_embaixo_impede_a_montagem_de_cima_que_depende_dela(self):
        self.preencher([
            (1, "M-1", "M-2"),
            (1, "M-5", "M-6"),
            (2, "M-30", "M-40", "M-1", "M-2"),      # depende de M-2 (deu erro)
            (2, "M-70", "M-80", "M-5", "M-6"),      # depende de M-6 (OK)
            (3, "M-50", "M-60", "M-30", "M-40"),    # depende de M-40 (nao rodou)
        ])
        rodadas = []

        def rodar(tarefa):
            rodadas.append(tarefa.pn_afetado)
            if tarefa.pn_afetado == "M-1":
                return ERRO, "PN novo M-2 (3D) ja existe", True
            return OK, "ok", True

        contagem = executar_lote(Planilha(self.arquivo), rodar, anotar=lambda t: None)
        self.assertEqual(rodadas, ["M-1", "M-5", "M-70"])
        self.assertEqual(contagem, {OK: 2, ERRO: 3})
        self.assertIn("depende de M-2 (montagem da linha 2: ERRO)", self.ler(4, 7).value)
        self.assertIn("depende de M-40 (montagem da linha 4: ERRO)", self.ler(6, 7).value)

    def test_dependencia_ja_ok_de_rodada_anterior_libera_a_de_cima(self):
        self.preencher([(1, "M-1", "M-2", None, None, OK), (2, "M-30", "M-40", "M-1", "M-2")])
        rodadas = []
        executar_lote(Planilha(self.arquivo), lambda t: rodadas.append(t.pn_afetado) or (OK, "ok", True),
                      anotar=lambda t: None)
        self.assertEqual(rodadas, ["M-30"])

    def test_nivel_conferido_no_preenchimento(self):
        self.preencher([
            (2, "M-1", "M-2"),
            (2, "M-30", "M-40", "M-1", "M-2"),   # recebe M-2 do mesmo nivel: errado
            (None, "M-5", "M-6"),                # falta nivel
            ("x", "M-7", "M-8"),                 # nivel invalido
            (1, "M-9", "M-10", "P-1", "P-2"),
            (2, None, None, "S-1", "S-2"),       # continuacao com nivel diferente
        ])
        tarefas = {t.pn_afetado: t for t in Planilha(self.arquivo).tarefas()}
        self.assertEqual(tarefas["M-1"].erro, "")
        self.assertIn("NIVEL 2 errado: recebe M-2, criado pela montagem da linha 2 (nivel 2)", tarefas["M-30"].erro)
        self.assertEqual(tarefas["M-30"].criados_no_lote, {"M-2": 2})
        self.assertIn("falta NIVEL na linha 4", tarefas["M-5"].erro)
        self.assertIn("NIVEL invalido na linha 5", tarefas["M-7"].erro)
        self.assertIn("NIVEL 2 diferente do NIVEL 1", tarefas["M-9"].erro)

    def test_revision_no_pn_novo_nao_roda_e_segura_a_montagem_de_cima(self):
        # Usuario, 2026-12-09 (foto da planilha): revisao (New Release) vem com REVISION no PN NOVO, como na CRF.
        self.preencher([
            (1, "P-10", "P-11"),
            (2, "M-20", "REVISION", "P-30", "P-31"),   # revisao de M-20 (troca dentro dela)
            (3, "M-40", "M-41", "M-20", "M-20"),       # de cima: troca M-20 (revisado)
            (3, "M-50", "M-51", "P-10", "P-11"),       # de cima, sem relacao com a revisao
            (2, "M-60", "Revisao"),
        ])
        tarefas = {t.pn_afetado: t for t in Planilha(self.arquivo).tarefas()}
        self.assertTrue(tarefas["M-20"].revisao)
        self.assertTrue(tarefas["M-60"].revisao)
        self.assertFalse(tarefas["M-50"].revisao)
        self.assertEqual(tarefas["M-20"].pn_resultante, "M-20")
        rodadas = []
        contagem = executar_lote(Planilha(self.arquivo), lambda t: rodadas.append(t.pn_afetado) or (OK, "ok", True),
                                 anotar=lambda t: None)
        self.assertEqual(rodadas, ["P-10", "M-50"])   # REVISION nunca chega ao ciclo
        self.assertEqual(contagem, {OK: 2, ERRO: 3})
        self.assertIn("o lote ainda nao faz revisao", self.ler(3, 7).value)
        self.assertEqual(self.ler(3, 6).value, ERRO)
        self.assertIn("o lote ainda nao faz revisao", self.ler(6, 7).value)

    def test_montagem_de_cima_que_recebe_o_pn_revisado_depende_da_revisao(self):
        self.preencher([(1, "M-20", "REVISION"), (2, "M-40", "M-41", "M-20", "M-21")])
        rodadas = []
        executar_lote(Planilha(self.arquivo), lambda t: rodadas.append(t.pn_afetado) or (OK, "ok", True),
                      anotar=lambda t: None)
        self.assertEqual(rodadas, [])
        self.assertIn("depende de M-20 (montagem da linha 2: ERRO)", self.ler(3, 7).value)

    def test_rodar_no_ciclo_nunca_reidentifica_para_a_palavra_revision(self):
        rodar = RodarNoCiclo(Config({}), real=True, ensaio=False, anotar=lambda t: None)
        rodar.smarteam = lambda: self.fail("nao abre o SmarTeam")
        status, texto, seguir = rodar._rodar(Tarefa("M-20", "REVISION", [2]))
        self.assertEqual((status, seguir), (ERRO, True))
        self.assertIn("revisao (New Release) de M-20", texto)

    def test_relatorio_da_revisao_tem_nome_proprio(self):
        from ciclopn.relatorio import nome_do_arquivo
        self.assertEqual(nome_do_arquivo(Tarefa("M-20", "REVISION", [2], revisao=True)), "resultado_M-20_REVISION.json")
        self.assertEqual(nome_do_arquivo(Tarefa("M-20", "M-21", [2])), "resultado_M-21.json")

    def test_planilha_sem_coluna_nivel_roda_na_ordem_das_linhas(self):
        from openpyxl import Workbook
        antiga = self.tmp / "antiga.xlsx"
        livro = Workbook()
        livro.active.append(["PN AFETADO", "PN NOVO", "TROCAR DE", "TROCAR PARA"])
        livro.active.append(["M-30", "M-40", "M-1", "M-2"])
        livro.active.append(["M-1", "M-2"])
        livro.save(str(antiga))
        livro.active.append(["M-5", "M-6"])
        livro.save(str(antiga))
        rodadas = []
        executar_lote(Planilha(antiga), lambda t: rodadas.append(t.pn_afetado) or (OK, "ok", True),
                      anotar=lambda t: None)
        self.assertEqual(rodadas, ["M-1", "M-5"])   # na ordem das linhas; M-30 veio antes de quem cria M-2
        aba = load_workbook(str(antiga)).active
        self.assertIn("depende de M-2 (montagem da linha 3: nao rodou)", aba.cell(row=2, column=6).value)


class TesteRodarNoCiclo(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.work = self.tmp / "Work"
        self.config = Config({"SMARTEAM_WORK": str(self.work), "ABRIR_LIBERADO": "ARQUIVO"}, raiz=self.tmp)

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def rodador(self, robo, pendentes=lambda: [], catia=None):
        banco = StoreFalso(self.work).banco
        return RodarNoCiclo(self.config, real=True, ensaio=False, anotar=lambda t: None, catia=catia or CatiaFalso(),
                            criar_smarteam=lambda: SmarTeamReal(self.config, consulta=banco), robo=robo,
                            pendentes=pendentes)

    def test_real_prepara_chama_o_robo_com_os_componentes_esperados_e_fecha_a_montagem(self):
        chamadas = []
        catia = CatiaFalso()
        rodar = self.rodador(lambda a, n, conferir, trocas=None: chamadas.append(
            (a, n, [(t.de, t.para) for t in trocas])) or "M-2 rev NC.00", catia=catia)
        status, texto, seguir = rodar(Tarefa("M-1", "M-2", [2], {"P-1": "P-2"}))
        self.assertEqual((status, seguir), (OK, True), texto)
        self.assertEqual(chamadas, [("M-1", "M-2", [("P-1", "P-2")])])   # a troca vai para o robo (pelo SmarTeam)
        self.assertTrue(texto.startswith("M-2 rev NC.00"))
        self.assertEqual(catia.abertos, [])                 # montagem fechada no CATIA depois do OK

    def test_troca_que_nao_e_componente_vira_erro_e_segue(self):
        rodar = self.rodador(lambda a, n, conferir, trocas=None: self.fail("o robo nao pode rodar"))
        status, texto, seguir = rodar(Tarefa("M-1", "M-2", [2], {"P-9": "P-2"}))
        self.assertEqual((status, seguir), (ERRO, True))
        self.assertIn("P-9 nao e componente direto de M-1", texto)

    def test_janela_aberta_antes_de_comecar_para_o_lote(self):
        rodar = self.rodador(lambda a, n, conferir, trocas=None: "", pendentes=lambda: ["Profile Card"])
        status, texto, seguir = rodar(Tarefa("M-1", "M-2", [2]))
        self.assertEqual((status, seguir), (ERRO, False))
        self.assertIn("Profile Card", texto)

    def test_falha_do_robo_com_janela_aberta_para_o_lote(self):
        estado = {"abertas": []}

        def robo(a, n, conferir, trocas=None):
            estado["abertas"] = ["Error"]
            raise ErroCicloPN("o SmarTeam mostrou erro")

        rodar = self.rodador(robo, pendentes=lambda: estado["abertas"])
        status, texto, seguir = rodar(Tarefa("M-1", "M-2", [2]))
        self.assertEqual((status, seguir), (ERRO, False))
        self.assertIn("lote parado: janela aberta", texto)

    def test_erro_do_robo_sem_janela_fecha_o_liberado_e_anota_os_modificados(self):
        # Lote real de 2026-12-05: o CATIA avisou no Save As que o liberado estava modificado na sessao (Cancel). A
        # montagem que da erro nao pode ficar carregada sujando a sessao da proxima.
        class CatiaSessao(CatiaFalso):
            leitura = True

            def modificados_na_arvore(self, documento):
                return ["C:\\Work\\M-1.CATProduct", "C:\\Work\\P-1.CATPart"]

            def somente_leitura(self, documento):
                return self.leitura

        def robo(a, n, conferir, trocas=None):
            raise ErroCicloPN("o CATIA avisou que o documento liberado esta modificado na sessao: cliquei Cancel")

        catia = CatiaSessao()
        status, texto, seguir = self.rodador(robo, catia=catia)(Tarefa("M-1", "M-2", [2]))
        self.assertEqual((status, seguir), (ERRO, True))
        self.assertIn("modificados na sessao do CATIA: M-1.CATProduct, P-1.CATPart", texto)
        self.assertEqual(catia.abertos, [])                 # liberado fechado sem salvar
        catia = CatiaSessao()
        catia.leitura = False                               # documento novo (gravavel): fica aberto
        status, texto, seguir = self.rodador(robo, catia=catia)(Tarefa("M-1", "M-2", [2]))
        self.assertEqual((status, seguir), (ERRO, True))
        self.assertEqual(len(catia.abertos), 1)

    def test_real_passa_o_drawing_code_da_planilha_e_o_do_afetado_ao_robo(self):
        recebido = {}

        class Rodar(RodarNoCiclo):
            def robo(self_, a, n, conferir, checkin_feito=None, trocas=None, depois_do_save_as=None, vigiar=None,
                     drawing_code="", drawing_code_afetado=None, pn_do_arquivo="", posicoes=None, project_code=""):
                recebido.update(planilha=drawing_code, afetado=drawing_code_afetado, arquivo=pn_do_arquivo,
                                projeto=project_code)
                return "M-2 rev NC.00"

        banco = StoreFalso(self.work).banco
        rodar = Rodar(self.config, real=True, ensaio=False, anotar=lambda t: None, catia=CatiaFalso(),
                      criar_smarteam=lambda: SmarTeamReal(self.config, consulta=banco), pendentes=lambda: [])
        status, texto, _ = rodar(Tarefa("M-1", "M-2", [2], drawing_code="SA", project_code="K77"))
        self.assertEqual(status, OK, texto)
        # o Part Number gravado no arquivo aberto vai junto (caixa e ficha do Save As trazem esse nome, 2026-12-09)
        self.assertEqual(recebido, {"planilha": "SA", "afetado": "IN", "arquivo": "M-1", "projeto": "K77"})
        self.assertIn("Project Code K77 (planilha)", texto)
        self.assertIn("Drawing Code SA (planilha; o afetado tem IN)", texto)

    def test_real_sem_drawing_code_no_afetado_e_na_planilha_nem_comeca(self):
        st = SmarTeamReal(self.config, consulta=BancoFalso(drawing={}))
        rodar = RodarNoCiclo(self.config, real=True, ensaio=False, anotar=lambda t: None, catia=CatiaFalso(),
                             criar_smarteam=lambda: st, robo=lambda *a, **k: self.fail("o robo nao pode rodar"),
                             pendentes=lambda: [])
        status, texto, seguir = rodar(Tarefa("M-1", "M-2", [2]))
        self.assertEqual((status, seguir), (ERRO, True))
        self.assertIn("nao comecei: Drawing Code vazio em M-1 no SmarTeam e na planilha", texto)

    def test_ensaio_mostra_qual_drawing_code_vai_ser_usado(self):
        st = SmarTeamReal(Config({}), consulta=BancoFalso(drawing={}))
        rodar = RodarNoCiclo(Config({}), real=True, ensaio=True, anotar=lambda t: None, criar_smarteam=lambda: st,
                             robo=lambda *a: self.fail("ensaio nao chama o robo"), pendentes=lambda: [])
        status, texto, _ = rodar(Tarefa("M-1", "M-9", [2]))
        self.assertEqual(status, "ENSAIO ERRO")
        self.assertIn("preencha a coluna DRAWING CODE", texto)
        status, texto, _ = rodar(Tarefa("M-1", "M-9", [2], drawing_code="SA"))
        self.assertEqual(status, "ENSAIO OK", texto)
        self.assertIn("Drawing Code SA (planilha; o afetado nao tem)", texto)
        st2, _ = real()
        rodar2 = RodarNoCiclo(Config({}), real=True, ensaio=True, anotar=lambda t: None, criar_smarteam=lambda: st2,
                              robo=lambda *a: self.fail("ensaio nao chama o robo"), pendentes=lambda: [])
        status, texto, _ = rodar2(Tarefa("M-1", "M-9", [2]))
        self.assertEqual(status, "ENSAIO OK", texto)
        self.assertIn("Drawing Code SA (do afetado)", texto)

    def test_ensaio_no_smarteam_real_so_le(self):
        st, _ = real()
        rodar = RodarNoCiclo(Config({}), real=True, ensaio=True, anotar=lambda t: None, criar_smarteam=lambda: st,
                             robo=lambda *a: self.fail("ensaio nao chama o robo"), pendentes=lambda: [])
        self.assertEqual(rodar(Tarefa("M-1", "M-9", [2]))[0], "ENSAIO OK")
        self.assertEqual(rodar(Tarefa("M-1", "M-3", [3]))[0], "ENSAIO ERRO")   # M-3 ja existe

    def test_ensaio_aceita_troca_para_pn_que_o_nivel_de_baixo_vai_criar(self):
        st, _ = real()
        rodar = RodarNoCiclo(Config({}), real=True, ensaio=True, anotar=lambda t: None, criar_smarteam=lambda: st,
                             robo=lambda *a: self.fail("ensaio nao chama o robo"), pendentes=lambda: [])
        sem_lote = rodar(Tarefa("M-1", "M-9", [2], {"P-1": "Q-NOVO"}))
        self.assertEqual(sem_lote[0], "ENSAIO ERRO")
        self.assertIn("Q-NOVO nao existe", sem_lote[1])
        status, texto, _ = rodar(Tarefa("M-1", "M-9", [3], {"P-1": "Q-NOVO"}, criados_no_lote={"Q-NOVO": 2}))
        self.assertEqual(status, "ENSAIO OK", texto)
        self.assertIn("Q-NOVO ainda nao existe", texto)
        errado = rodar(Tarefa("M-1", "M-9", [3], {"P-7": "Q-NOVO"}, criados_no_lote={"Q-NOVO": 2}))
        self.assertEqual(errado[0], "ENSAIO ERRO")   # componente que sai continua conferido
        self.assertIn("P-7 nao e componente direto", errado[1])


class TesteConferencia(unittest.TestCase):
    def test_componentes_da_montagem_nova_conferem(self):
        st, _ = real()
        self.assertIn("componentes conferidos: P-1 rev B", st.conferir_novo("M-1", ["P-1"]))
        with self.assertRaisesRegex(ErroSmarTeam, "faltam: P-2; sobram: P-1"):
            st.conferir_novo("M-1", ["P-2"])
        with self.assertRaisesRegex(ErroSmarTeam, "nao apareceu"):
            st.conferir_novo("X-9", [])

    def test_check_in_feito_pelo_state_do_3d_mais_recente(self):
        st, _ = real()
        self.assertTrue(st.check_in_feito("M-3"))     # NC.00 com STATE 1 (Checked In)
        self.assertFalse(st.check_in_feito("M-1"))    # mais recente Liberado (STATE 3), nao e check-in novo
        self.assertFalse(st.check_in_feito("X-9"))    # nao existe


class TesteJanela(unittest.TestCase):
    def test_comando_do_lote_pelo_modo(self):
        self.assertEqual(montar_comando("C:\\l.xlsx", ENSAIO, python="py", raiz="C:\\CicloPN"),
                         ["py", "-u", "-m", "ciclopn", "--raiz", "C:\\CicloPN", "lote", "C:\\l.xlsx", "--real",
                          "--ensaio"])
        self.assertEqual(montar_comando("l.xlsx", REAL, refazer=True, python="py"),
                         ["py", "-u", "-m", "ciclopn", "lote", "l.xlsx", "--real", "--refazer"])
        with self.assertRaises(ValueError):
            montar_comando("l.xlsx", "outro", python="py")

    def test_python_de_console(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "python.exe").write_text("")
            self.assertEqual(python_de_console(str(tmp / "pythonw.exe")), str(tmp / "python.exe"))
            self.assertEqual(python_de_console("C:\\x\\python.exe"), "C:\\x\\python.exe")
        finally:
            shutil.rmtree(str(tmp), ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
