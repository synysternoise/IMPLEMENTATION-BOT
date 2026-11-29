"""Ciclo completo (Fases 3 a 8) de ponta a ponta, com SmarTeam simulado e CATIA falso."""
from pathlib import Path

from ciclopn.catia import falso
from ciclopn.catia.base import posicao_confere
from ciclopn.catia.falso import CatiaFalso
from ciclopn.ciclo import Ciclo
from ciclopn.modelos import REIDENTIFICACAO, REVISAO, PedidoMudanca, Posicao
from ciclopn.smarteam_sim import somente_leitura

from .apoio import POS_A, POS_B, BaseTeste

REID = PedidoMudanca("PN1000", "PN2000", REIDENTIFICACAO)
REV = PedidoMudanca("PN1000", "PN1000", REVISAO)


class FalhaNoCheckInDe(object):
    """Envolve o simulador e faz o check-in de um tipo/PN falhar (ex.: so o do 2D)."""

    def __init__(self, sim, tipo):
        self.sim, self.tipo = sim, tipo

    def __getattr__(self, nome):
        return getattr(self.sim, nome)

    def check_in(self, doc, link3d=None, componentes=None):
        if doc.tipo == self.tipo and not doc.componentes:
            from ciclopn.erros import ErroSmarTeam
            raise ErroSmarTeam("check_in: falha simulada no {}".format(self.tipo))
        return self.sim.check_in(doc, link3d=link3d, componentes=componentes)


class TesteCicloReidentificacao(BaseTeste):
    def setUp(self):
        super().setUp()
        self.doc3d, self.doc2d, self.docm = self.cenario_completo()
        self.catia = CatiaFalso()

    def rodar(self, pedido=REID, catia=None, st=None, ensaio=False):
        return Ciclo(self.config, st or self.sim, catia or self.catia).executar(pedido, ensaio=ensaio)

    def test_caminho_feliz_completo(self):
        r = self.rodar()
        self.assertTrue(r.sucesso, r.erro)
        # 3D novo: PN novo, Part Number trocado dentro do arquivo, check-in feito
        self.assertEqual((r.novo3d.pn, r.novo3d.rev, r.novo3d.estado), ("PN2000", "A", "Checked-in"))
        self.assertEqual(falso.ler(self.sim.caminho(r.novo3d))["part_number"], "PN2000")
        self.assertTrue(somente_leitura(self.sim.caminho(r.novo3d)))
        # A CRF manda: a montagem M500 usa o PN, mas nao esta na CRF -> nao foi tocada, so aviso
        self.assertEqual([(m.pn, m.rev) for m in r.montagens_fora_da_crf], [("M500", "A")])
        self.assertTrue(any("NAO estao na CRF" in p for p in r.passos))
        self.assertIn("AVISO: 1 montagem(ns) fora da CRF", r.resumo())
        self.assertEqual(sorted(d.rev for d in self.sim.listar() if d.pn == "M500"), ["A"])
        comps = falso.ler(self.sim.caminho(self.docm))["componentes"]
        self.assertEqual([c["part_number"] for c in comps], ["PN1000", "PN1000", "PARAFUSO"])
        # 2D novo: PN novo, todas as vistas no 3D novo, link no catalogo
        self.assertEqual((r.novo2d.pn, r.novo2d.estado, r.novo2d.link3d), ("PN2000", "Checked-in", r.novo3d.id))
        vistas = falso.ler(self.sim.caminho(r.novo2d))["vistas"]
        self.assertTrue(all(Path(v["link"]) == self.sim.caminho(r.novo3d) for v in vistas))
        # Originais Liberados intocados
        self.assertEqual(self.sim.estado(self.doc3d.id), "Liberado")
        self.assertEqual(falso.ler(self.sim.caminho(self.doc3d))["part_number"], "PN1000")
        self.assertEqual(self.catia.abertos, [])

    def test_ensaio_nao_altera_nada(self):
        antes = len(self.sim.listar())
        r = self.rodar(ensaio=True)
        self.assertTrue(r.sucesso)
        self.assertEqual(len(self.sim.listar()), antes)

    def test_pn_novo_que_ja_existe_para_antes_de_criar_qualquer_coisa(self):
        self.sim.registrar(self.arquivo_ficticio("x.CATPart"), "PN2000", "A", "3D", "Liberado")
        antes = len(self.sim.listar())
        r = self.rodar()
        self.assertFalse(r.sucesso)
        self.assertIn("ja existe", r.erro)
        self.assertEqual(len(self.sim.listar()), antes)

    def test_revisao_em_andamento_bloqueia(self):
        self.sim.new_release(self.doc3d)
        r = self.rodar()
        self.assertFalse(r.sucesso)
        self.assertIn("revisao em andamento", r.erro)

    def test_cotas_perdidas_param_e_desfazem_tudo(self):
        r = self.rodar(catia=CatiaFalso(perder_cotas=True))
        self.assertFalse(r.sucesso)
        self.assertIn("cotas", r.erro)
        self._nada_sobrou()

    def test_save_que_nao_grava_o_part_number_e_pego_e_desfaz_tudo(self):
        # Defeito real do R20: Save() nao grava a troca de Part Number e nao da erro
        catia = CatiaFalso(salvar_sem_gravar=True)
        r = self.rodar(catia=catia)
        self.assertFalse(r.sucesso)
        self.assertIn("Part Number PN1000 (esperado PN2000)", r.erro)
        self._nada_sobrou()
        self.assertEqual(catia.abertos, [], "documento ficou aberto no CATIA")

    def test_macro_existente_e_chamada_com_o_desenho_aberto(self):
        self.config.definir("MACRO_BIBLIOTECA", r"C:\Macros")
        self.config.definir("MACRO_PROGRAMA", "Carimbo.CATScript")
        r = self.rodar()
        self.assertTrue(r.sucesso, r.erro)
        self.assertEqual(self.catia.macros_executadas[0]["programa"], "Carimbo.CATScript")

    def test_falha_na_macro_desfaz_tudo(self):
        self.config.definir("MACRO_BIBLIOTECA", r"C:\Macros")
        r = self.rodar(catia=CatiaFalso(falhar_macro=True))
        self.assertFalse(r.sucesso)
        self._nada_sobrou()

    def test_rollback_em_cada_etapa_do_smarteam(self):
        for operacao in ("pesquisar", "achar_desenho", "onde_usado", "save_as"):
            with self.subTest(operacao=operacao):
                self.config.definir("SIM_FALHAR_EM", operacao)
                r = self.rodar()
                self.assertFalse(r.sucesso)
                self.assertIn("falha forcada", r.erro)
                self.config.definir("SIM_FALHAR_EM", "")
                self._nada_sobrou()

    def test_rollback_em_cada_etapa_do_catia(self):
        for metodo in ("abrir", "definir_part_number", "salvar", "religar_desenho"):
            with self.subTest(metodo=metodo):
                catia = CatiaFalso(falhar_em=metodo)
                r = self.rodar(catia=catia)
                self.assertFalse(r.sucesso)
                self._nada_sobrou()
                self.assertEqual(catia.abertos, [], "documento ficou aberto no CATIA")

    def test_falha_no_primeiro_check_in_nao_deixa_nada(self):
        self.config.definir("SIM_FALHAR_EM", "check_in")
        r = self.rodar()
        self.assertFalse(r.sucesso)
        self.assertEqual(r.acoes_manuais, [])
        self._nada_sobrou()

    def test_falha_no_check_in_do_2d_vira_acao_manual_para_o_que_ja_subiu(self):
        r = self.rodar(st=FalhaNoCheckInDe(self.sim, "2D"))
        self.assertFalse(r.sucesso)
        self.assertTrue(any("3D PN2000" in a for a in r.acoes_manuais), r.acoes_manuais)
        # o 2D novo, que nao subiu, foi descartado
        self.assertFalse(self.sim.existe_pn("PN2000", "2D"))

    def test_sem_desenho_bloqueia_por_padrao_e_segue_se_configurado(self):
        self.config.definir("SIM_ADMIN", "1")
        self.sim.descartar  # noqa: B018 (so para deixar claro que o 2D vai sumir abaixo)
        caminho = self.sim.caminho(self.doc2d)
        # tira o 2D do catalogo para simular PN sem desenho
        docs = [d for d in self.sim.listar() if d.id != self.doc2d.id]
        self.sim._salvar(max(d.id for d in docs) + 10, docs)
        caminho.chmod(0o666)
        caminho.unlink()
        self.config.definir("SIM_ADMIN", "0")
        r = self.rodar()
        self.assertFalse(r.sucesso)
        self.config.definir("CICLO_EXIGE_DESENHO", "0")
        r = self.rodar()
        self.assertTrue(r.sucesso, r.erro)
        self.assertIsNone(r.novo2d)

    def _nada_sobrou(self):
        """Depois de um rollback: nenhum documento novo e os originais Liberados."""
        docs = self.sim.listar()
        self.assertEqual([d.descricao() for d in docs if d.estado != "Liberado"], [])
        self.assertFalse(self.sim.existe_pn("PN2000", "3D"))
        self.assertEqual(self.sim.estado(self.doc3d.id), "Liberado")
        nomes = sorted(p.name for p in self.sim.pasta_arquivos.iterdir())
        self.assertEqual(nomes, ["M500_A.CATProduct", "PN1000_A.CATDrawing", "PN1000_A.CATPart"])


class TesteCicloRevisao(BaseTeste):
    def setUp(self):
        super().setUp()
        self.doc3d, self.doc2d, self.docm = self.cenario_completo()

    def test_revisao_gera_rev_b_do_3d_e_do_2d(self):
        r = Ciclo(self.config, self.sim, CatiaFalso()).executar(REV)
        self.assertTrue(r.sucesso, r.erro)
        self.assertEqual((r.novo3d.pn, r.novo3d.rev), ("PN1000", "B"))
        self.assertEqual((r.novo2d.rev, r.novo2d.link3d), ("B", r.novo3d.id))
        vistas = falso.ler(self.sim.caminho(r.novo2d))["vistas"]
        self.assertTrue(all(Path(v["link"]) == self.sim.caminho(r.novo3d) for v in vistas))
        # Part Number nao muda na revisao
        self.assertEqual(falso.ler(self.sim.caminho(r.novo3d))["part_number"], "PN1000")
        # A montagem que usa o PN nao esta na CRF: so aviso
        self.assertEqual([(m.pn, m.rev) for m in r.montagens_fora_da_crf], [("M500", "A")])

    def test_falha_no_new_release_nao_deixa_nada(self):
        self.config.definir("SIM_FALHAR_EM", "new_release")
        r = Ciclo(self.config, self.sim, CatiaFalso()).executar(REV)
        self.assertFalse(r.sucesso)
        self.assertIn("falha forcada", r.erro)
        self.assertEqual(sorted(d.rev for d in self.sim.listar() if d.pn == "PN1000"), ["A", "A"])

    def test_revisao_da_peca_e_da_montagem_na_mesma_crf(self):
        from ciclopn.crf import ItemCRF
        self.config.definir("CICLO_EXIGE_DESENHO", "0")
        rev_m = PedidoMudanca("M500", "M500", REVISAO)
        itens = [ItemCRF(9, "PN1000", "A", "REVISION", "B", "", pedido=REV),
                 ItemCRF(10, "M500", "A", "REVISION", "B", "", pedido=rev_m)]
        catia = CatiaFalso()
        antes = Ciclo(self.config, self.sim, catia, crf_itens=itens).executar(rev_m)
        self.assertFalse(antes.sucesso)
        self.assertIn("rode antes a linha 9", antes.erro)
        r1 = Ciclo(self.config, self.sim, catia, crf_itens=itens).executar(REV)
        self.assertTrue(r1.sucesso, r1.erro)
        r2 = Ciclo(self.config, self.sim, catia, crf_itens=itens).executar(rev_m)
        self.assertTrue(r2.sucesso, r2.erro)
        self.assertEqual((r2.novo3d.pn, r2.novo3d.rev), ("M500", "B"))
        self.assertEqual(r2.novo3d.componentes, [r1.novo3d.id])
        comps = falso.ler(self.sim.caminho(r2.novo3d))["componentes"]
        self.assertEqual(Path(comps[0]["arquivo"]), self.sim.caminho(r1.novo3d))
        self.assertEqual(comps[1]["posicao"], POS_B)


class TestePosicao(BaseTeste):
    def test_tolerancia(self):
        a = Posicao(list(POS_A))
        b = Posicao([v + 0.0005 for v in POS_A])
        c = Posicao([v + 0.01 for v in POS_A])
        self.assertTrue(posicao_confere(a, b, 0.001))
        self.assertFalse(posicao_confere(a, c, 0.001))


class TesteEnsaioSemCatia(BaseTeste):
    def test_ensaio_roda_sem_catia_e_execucao_real_exige_catia(self):
        self.cenario_completo()
        self.assertTrue(Ciclo(self.config, self.sim, None).executar(REID, ensaio=True).sucesso)
        r = Ciclo(self.config, self.sim, None).executar(REID)
        self.assertFalse(r.sucesso)
        self.assertIn("CATIA nao conectado", r.erro)
        self.assertFalse(self.sim.existe_pn("PN2000", "3D"))


class TesteMontagemNaMesmaCrf(BaseTeste):
    """Peca e montagem dela na mesma CRF (usuario, 2026-11-29): a montagem antiga nao ganha revisao;
    a linha da montagem troca a peca na montagem nova. A linha da peca roda antes."""

    def setUp(self):
        super().setUp()
        from ciclopn.crf import ItemCRF
        self.doc3d, self.doc2d, self.docm = self.cenario_completo()
        self.config.definir("CICLO_EXIGE_DESENHO", "0")   # a montagem do cenario nao tem desenho
        self.catia = CatiaFalso()
        self.peca = PedidoMudanca("PN1000", "PN2000", REIDENTIFICACAO)
        self.montagem = PedidoMudanca("M500", "M600", REIDENTIFICACAO)
        self.itens = [ItemCRF(9, "PN1000", "A", "PN2000", "A", "peca", pedido=self.peca),
                      ItemCRF(10, "M500", "A", "M600", "A", "montagem", pedido=self.montagem),
                      ItemCRF(11, "-", "-", "X1", "NC", "criacao", motivo="sem PN afetado")]

    def rodar(self, pedido, ensaio=False):
        return Ciclo(self.config, self.sim, self.catia, crf_itens=self.itens).executar(pedido, ensaio=ensaio)

    def test_linha_da_montagem_antes_da_peca_para_e_diz_qual_rodar(self):
        r = self.rodar(self.montagem)
        self.assertFalse(r.sucesso)
        self.assertIn("rode antes a linha 9", r.erro)
        self.assertEqual([d.pn for d in self.sim.listar() if d.pn == "M600"], [])

    def test_peca_depois_montagem(self):
        r1 = self.rodar(self.peca)
        self.assertTrue(r1.sucesso, r1.erro)
        self.assertEqual(r1.montagens_fora_da_crf, [])
        self.assertTrue(any("montagem M500 esta na CRF (linha 10)" in p for p in r1.passos))
        self.assertEqual(sorted(d.rev for d in self.sim.listar() if d.pn == "M500"), ["A"])   # sem rev B

        ensaio = self.rodar(self.montagem, ensaio=True)
        self.assertTrue(ensaio.sucesso, ensaio.erro)
        self.assertTrue(any("componente PN1000 sera trocado por PN2000 rev A" in p for p in ensaio.passos))

        r2 = self.rodar(self.montagem)
        self.assertTrue(r2.sucesso, r2.erro)
        self.assertEqual((r2.novo3d.pn, r2.novo3d.estado), ("M600", "Checked-in"))
        self.assertEqual(r2.novo3d.componentes, [r1.novo3d.id])
        comps = falso.ler(self.sim.caminho(r2.novo3d))["componentes"]
        self.assertEqual([c["part_number"] for c in comps], ["PN2000", "PN2000", "PARAFUSO"])
        self.assertEqual([c["posicao"] for c in comps[:2]], [POS_A, POS_B])
        self.assertEqual(Path(comps[0]["arquivo"]), self.sim.caminho(r1.novo3d))
        # a montagem antiga, Liberada, ficou como estava
        antigos = falso.ler(self.sim.caminho(self.docm))["componentes"]
        self.assertEqual([c["part_number"] for c in antigos], ["PN1000", "PN1000", "PARAFUSO"])
        self.assertEqual(self.catia.abertos, [])

    def test_sem_crf_a_montagem_so_vira_aviso(self):
        r = Ciclo(self.config, self.sim, self.catia).executar(self.peca)
        self.assertTrue(r.sucesso, r.erro)
        self.assertEqual([(m.pn, m.rev) for m in r.montagens_fora_da_crf], [("M500", "A")])
        self.assertEqual(sorted(d.rev for d in self.sim.listar() if d.pn == "M500"), ["A"])

    def test_posicao_perdida_na_troca_e_restaurada(self):
        self.assertTrue(self.rodar(self.peca).sucesso)
        self.catia = CatiaFalso(perder_posicao=True)
        r = self.rodar(self.montagem)
        self.assertTrue(r.sucesso, r.erro)
        comps = falso.ler(self.sim.caminho(r.novo3d))["componentes"]
        self.assertEqual(comps[0]["posicao"], POS_A)
        self.assertTrue(any("restaurada" in p for p in r.passos))

    def test_falha_na_troca_desfaz_a_montagem_nova(self):
        self.assertTrue(self.rodar(self.peca).sucesso)
        self.catia = CatiaFalso(falhar_em="substituir_componente")
        r = self.rodar(self.montagem)
        self.assertFalse(r.sucesso)
        self.assertFalse(self.sim.existe_pn("M600", "3D"))
        self.assertEqual(self.catia.abertos, [])

    def test_peca_dentro_de_submontagem_para_com_mensagem_clara(self):
        self.assertTrue(self.rodar(self.peca).sucesso)
        caminho_m = self.sim.caminho(self.docm)
        caminho_m.chmod(0o666)
        falso.criar_montagem(caminho_m, "M500", [
            {"instancia": "SUB.1", "arquivo": "sub", "part_number": "SUB", "posicao": POS_A,
             "componentes": [{"instancia": "PN1000.1", "part_number": "PN1000", "posicao": POS_A}]}])
        caminho_m.chmod(0o444)
        r = self.rodar(self.montagem)
        self.assertFalse(r.sucesso)
        self.assertIn("submontagem", r.erro)
        self.assertFalse(self.sim.existe_pn("M600", "3D"))
