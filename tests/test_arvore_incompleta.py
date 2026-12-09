"""Liberado com a arvore incompleta no SmarTeam (usuario, 2026-12-09: o admin nao corrige a montagem liberada que perdeu
um componente na DOCUMEN_TREE). Com a montagem aberta pelo SmarTeam, a troca de componente que so o arquivo do CATIA
tem e conferida no arquivo, antes de qualquer mudanca, e a conferencia final aceita o que so o arquivo tinha.
PNs ficticios."""
import unittest

from ciclopn.catia import falso
from ciclopn.ciclo import Ciclo
from ciclopn.config import Config
from ciclopn.erros import ErroSmarTeam
from ciclopn.lote import OK, RodarNoCiclo
from ciclopn.modelos import REIDENTIFICACAO, PedidoMudanca
from ciclopn.smarteam_real import SmarTeamReal
from tests.test_abrir_pelo_usuario import Base, Tarefa
from tests.test_smarteam_real_gravacao import POS, documento


class ArvoreIncompleta(Base):
    """Q-1 existe no SmarTeam (liberado) e esta no arquivo de M-1, mas a DOCUMEN_TREE de M-1 nao tem o vinculo."""

    def setUp(self):
        super().setUp()
        self.store.banco.tabelas["TN_DOCUMENTATION"].append(
            documento(687, 13, "SJ_CATPRT-000000013", "Q-1", "A", 3, ".CATPart"))

    def arquivo_com(self, pns, nome="M-1.CATProduct"):
        import os
        import stat
        caminho = self.smarteam_work / nome
        falso.criar_montagem(caminho, "M-1", [
            {"instancia": "{}.1".format(pn), "arquivo": str(self.smarteam_work / "{}.CATPart".format(pn)),
             "part_number": pn, "posicao": POS} for pn in pns])
        os.chmod(str(caminho), stat.S_IREAD)
        return caminho

    def ciclo_com(self, trocas, usuario=None, config=None):
        if config is not None:
            self.config = config
            self.st = SmarTeamReal(self.config, consulta=self.store.banco)
        ciclo = Ciclo(self.config, self.st, self.catia, crf_itens=None, so_3d=True, trocas_manuais=trocas,
                      trocas_pelo_robo=True)
        modelo = self.ciclo(usuario)   # mesma espera simulada da Base (o "usuario" abre na volta N)
        ciclo.dormir, ciclo.relogio = modelo.dormir, modelo.relogio
        return ciclo


class TesteTrocaSoNoArquivo(ArvoreIncompleta):
    def test_troca_de_componente_que_o_banco_nao_tem_segue_pelo_arquivo(self):
        caminho = self.arquivo_com(["P-1", "Q-1", "S-1"])
        r = self.ciclo_com({"Q-1": "P-2"}, usuario=[(1, caminho)]).executar(
            PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertEqual([(t.de, t.para) for t in r.trocas_robo], [("Q-1", "P-2")])
        self.assertTrue(any("Q-1 nao esta na arvore de M-1 no SmarTeam" in a for a in r.avisos), r.avisos)
        self.assertTrue(any("so no arquivo: Q-1" in a for a in r.avisos), r.avisos)
        self.assertEqual(sorted(r.componentes_esperados), ["P-1", "P-2", "S-1"])
        self.assertEqual(r.componentes_permitidos, [])            # Q-1 sai na troca: nao pode ficar na nova
        self.assertEqual(self.catia.abertos[0].dados["part_number"], "M-1")   # nada mudado antes do Save As

    def test_componente_que_nao_esta_nem_no_arquivo_para_antes_de_mudar_qualquer_coisa(self):
        caminho = self.arquivo_com(["P-1", "S-1"])
        r = self.ciclo_com({"Q-1": "P-2"}, usuario=[(1, caminho)]).executar(
            PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertFalse(r.sucesso)
        self.assertIn("Q-1 nao e componente direto de M-1 nem na arvore do SmarTeam nem no arquivo", r.erro)
        self.assertEqual(falso.ler(caminho)["part_number"], "M-1")   # nada gravado
        self.assertIsNone(r.depois_do_save_as)                       # o robo nao recebe o que fazer

    def test_leitura_do_arquivo_que_falha_para_so_quando_uma_troca_depende_dela(self):
        caminho = self.arquivo_com(["P-1", "Q-1", "S-1"])

        def falha(documento):
            raise RuntimeError("COM caiu")

        self.catia.componentes_diretos = falha
        r = self.ciclo_com({"Q-1": "P-2"}, usuario=[(1, caminho)]).executar(
            PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertFalse(r.sucesso)
        self.assertIn("nao consegui ler os componentes do arquivo no CATIA (RuntimeError: COM caiu)", r.erro)

        self.catia.abertos = []
        r = self.ciclo_com({"P-1": "P-2"}, usuario=[(1, caminho)]).executar(
            PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertIn("arvore do SmarTeam nao comparada", " | ".join(r.passos))

    def test_componente_so_do_arquivo_sem_troca_passa_na_conferencia_final(self):
        caminho = self.arquivo_com(["P-1", "Q-1", "S-1"])
        r = self.ciclo_com({"P-1": "P-2"}, usuario=[(1, caminho)]).executar(
            PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertEqual(r.componentes_permitidos, ["Q-1"])
        self.assertEqual(sorted(r.componentes_esperados), ["P-2", "S-1"])

    def test_arvore_igual_nao_avisa(self):
        caminho = self.arquivo_com(["P-1", "S-1"])
        r = self.ciclo_com({"P-1": "P-2"}, usuario=[(1, caminho)]).executar(
            PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertEqual(r.avisos, [])
        self.assertEqual(r.componentes_permitidos, [])


class TesteEnsaio(ArvoreIncompleta):
    def test_ensaio_aceita_com_atencao_quando_a_montagem_e_aberta_pelo_smarteam(self):
        r = self.ciclo_com({"Q-1": "P-2"}).executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), ensaio=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertTrue(any("arvore do liberado incompleta" in a for a in r.avisos), r.avisos)

    def test_ensaio_continua_conferindo_que_os_pns_existem(self):
        r = self.ciclo_com({"Q-9": "P-2"}).executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), ensaio=True)
        self.assertFalse(r.sucesso)
        self.assertIn("Q-9 nao e componente direto de M-1 (componentes no banco: P-1", r.erro)   # erro de digitacao
        r = self.ciclo_com({"Q-1": "Q-NOVO"}).executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), ensaio=True)
        self.assertFalse(r.sucesso)
        self.assertIn("Q-NOVO nao existe", r.erro)

    def test_abrindo_pelo_arquivo_continua_parando(self):
        config = Config({"SMARTEAM_WORK": str(self.work), "ABRIR_LIBERADO": "ARQUIVO"}, raiz=self.tmp)
        r = self.ciclo_com({"Q-1": "P-2"}, config=config).executar(
            PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), ensaio=True)
        self.assertFalse(r.sucesso)
        self.assertIn("Q-1 nao e componente direto de M-1", r.erro)


class TesteConferenciaFinal(ArvoreIncompleta):
    def setUp(self):
        super().setUp()
        banco = self.store.banco.tabelas
        banco["TN_DOCUMENTATION"].append(documento(688, 40, "SJ_CATPRD-000000040", "M-2", "NC.00", 1, ".CATProduct"))
        for oid, filho, classe in (("701", "11", "687"), ("702", "13", "687")):
            banco["DOCUMEN_TREE"].append({"OBJECT_ID": oid, "CLASS_ID": "8", "PAR_OBJECT_ID": "40",
                                          "CLASS_ID1": "688", "SON_OBJECT_ID": filho, "CLASS_ID2": classe})

    def test_permitido_nao_e_sobra_e_aparece_como_atencao(self):
        with self.assertRaisesRegex(ErroSmarTeam, "sobram: Q-1"):
            self.st.conferir_novo("M-2", ["P-2"])
        texto = self.st.conferir_novo("M-2", ["P-2"], permitidos=["q-1"])
        self.assertIn("componentes conferidos: P-2 rev NC.00, Q-1 rev A", texto)
        self.assertIn("ATENCAO: Q-1 so no arquivo do liberado", texto)

    def test_permitido_nao_cobre_o_que_falta(self):
        with self.assertRaisesRegex(ErroSmarTeam, "faltam: S-1"):
            self.st.conferir_novo("M-2", ["P-2", "S-1"], permitidos=["Q-1", "S-1"])

    def test_permitido_que_nao_veio_nao_e_erro(self):
        texto = self.st.conferir_novo("M-2", ["P-2", "Q-1"], permitidos=["X-5"])
        self.assertNotIn("ATENCAO", texto)


class TesteLote(ArvoreIncompleta):
    def test_lote_passa_os_permitidos_para_a_conferencia_e_poe_o_aviso_na_observacao(self):
        caminho = self.arquivo_com(["P-1", "Q-1", "S-1"])
        self.catia.abrir(caminho)
        conferencias = []
        original = self.st.conferir_novo
        self.st.conferir_novo = lambda pn, esperados=None, permitidos=None: conferencias.append(
            (pn, sorted(esperados), list(permitidos or []))) or "conferido"
        rodar = RodarNoCiclo(self.config, real=True, ensaio=False, anotar=lambda t: None, catia=self.catia,
                             criar_smarteam=lambda: self.st, pendentes=lambda: [],
                             robo=lambda a, n, conferir, trocas=None: conferir())
        rodar.drawing_code = lambda smarteam, tarefa: ("IN", "", "")
        status, texto, seguir = rodar._rodar(Tarefa("M-1", "M-2", {"P-1": "P-2"}))
        self.assertEqual((status, seguir), (OK, True), texto)
        self.assertEqual(conferencias, [("M-2", ["P-2", "S-1"], ["Q-1"])])
        self.assertIn("so no arquivo: Q-1", texto)
        self.assertIsNotNone(original)


if __name__ == "__main__":
    unittest.main()
