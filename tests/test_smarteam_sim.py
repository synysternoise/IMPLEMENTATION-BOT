"""Regras do simulador do SmarTeam (Fase 1)."""
import unittest

from ciclopn.erros import ErroSmarTeam
from ciclopn.smarteam import criar_smarteam
from ciclopn.smarteam_real import SmarTeamReal
from ciclopn.smarteam_sim import proxima_rev, somente_leitura

from .apoio import BaseTeste


class TesteSimulador(BaseTeste):
    def setUp(self):
        super().setUp()
        self.a3d = self.sim.registrar(self.arquivo_ficticio("peca.CATPart"), "T-100", "A", "3D", "Liberado")
        self.a2d = self.sim.registrar(self.arquivo_ficticio("desenho.CATDrawing"), "T-100", "A", "2D", "Liberado",
                                      link3d=self.a3d.id)

    # pesquisa
    def test_pesquisar_acha_a_revisao_liberada(self):
        self.assertEqual(self.sim.pesquisar("T-100", "3D").rev, "A")

    def test_pesquisar_ignora_maiusculas(self):
        self.assertEqual(self.sim.pesquisar("t-100", "3D").id, self.a3d.id)

    def test_pesquisar_pn_inexistente_e_recusado(self):
        with self.assertRaisesRegex(ErroSmarTeam, "nao existe"):
            self.sim.pesquisar("NAO-EXISTE", "3D")

    def test_achar_desenho_ligado_ao_3d(self):
        self.assertEqual(self.sim.achar_desenho(self.a3d).id, self.a2d.id)

    def test_liberado_fica_somente_leitura(self):
        self.assertTrue(somente_leitura(self.sim.caminho(self.a3d)))

    # Liberado nao se edita
    def test_check_in_em_liberado_e_recusado(self):
        with self.assertRaisesRegex(ErroSmarTeam, "check-in so de Novo"):
            self.sim.check_in(self.a3d)

    def test_descartar_liberado_nunca(self):
        with self.assertRaisesRegex(ErroSmarTeam, "nunca e descartado"):
            self.sim.descartar(self.a3d)

    # New Release
    def test_new_release_gera_rev_b_editavel(self):
        b = self.sim.new_release(self.a3d)
        self.assertEqual((b.rev, b.estado), ("B", "Novo"))
        self.assertFalse(somente_leitura(self.sim.caminho(b)))
        self.assertEqual(self.sim.estado(self.a3d.id), "Liberado")   # o original nao muda

    def test_revisao_inicial_nc_vira_a_e_conta_como_mais_antiga(self):
        nc = self.sim.registrar(self.arquivo_ficticio("nc.CATPart"), "T-200", "NC", "3D", "Liberado")
        a = self.sim.check_in(self.sim.new_release(nc))
        self.assertEqual(a.rev, "A")
        self.sim.liberar(a)
        self.assertEqual(self.sim.pesquisar("T-200", "3D").rev, "A")   # A e mais nova que NC
        self.assertEqual(self.sim.estado(nc.id), "Obsoleto")

    def test_save_as_com_revisao_inicial_nc(self):
        self.config.definir("SIM_REV_INICIAL", "NC")
        self.assertEqual(self.sim.save_as(self.a3d, "T-300").rev, "NC")

    def test_segundo_new_release_com_revisao_em_andamento_e_recusado(self):
        self.sim.new_release(self.a3d)
        self.assertTrue(self.sim.revisao_em_andamento("T-100", "3D"))
        with self.assertRaisesRegex(ErroSmarTeam, "revisao em andamento"):
            self.sim.new_release(self.a3d)

    def test_new_release_de_revisao_antiga_e_recusado(self):
        b = self.sim.check_in(self.sim.new_release(self.a3d))
        self.sim.liberar(b)
        with self.assertRaisesRegex(ErroSmarTeam, "so e permitido a partir de Liberado"):
            self.sim.new_release(self.a3d)   # rev A agora esta Obsoleta

    # check-in
    def test_check_in_deixa_somente_leitura(self):
        b = self.sim.check_in(self.sim.new_release(self.a3d))
        self.assertEqual(b.estado, "Checked-in")
        self.assertTrue(somente_leitura(self.sim.caminho(b)))

    def test_descartar_checked_in_sem_admin_e_recusado(self):
        b = self.sim.check_in(self.sim.new_release(self.a3d))
        with self.assertRaisesRegex(ErroSmarTeam, "exige o admin"):
            self.sim.descartar(b)

    def test_descartar_checked_in_com_admin(self):
        b = self.sim.check_in(self.sim.new_release(self.a3d))
        self.config.definir("SIM_ADMIN", "1")
        self.sim.descartar(b)
        self.assertEqual(self.sim.estado(b.id), "")

    def test_desenho_sem_link_e_recusado_no_check_in(self):
        solto = self.sim.registrar(self.arquivo_ficticio("solto.CATDrawing"), "T-900", "A", "2D", "Novo")
        with self.assertRaisesRegex(ErroSmarTeam, "sem link"):
            self.sim.check_in(solto)

    def test_check_in_com_link_para_id_inexistente_e_recusado(self):
        b2d = self.sim.new_release(self.a2d)
        with self.assertRaisesRegex(ErroSmarTeam, "nao existe"):
            self.sim.check_in(b2d, link3d=999)

    # Save As
    def test_save_as_cria_pn_novo_na_rev_inicial(self):
        x = self.sim.save_as(self.a3d, "T-200")
        self.assertEqual((x.pn, x.rev, x.estado), ("T-200", "A", "Novo"))
        self.assertFalse(somente_leitura(self.sim.caminho(x)))

    def test_save_as_para_pn_existente_e_recusado(self):
        self.sim.save_as(self.a3d, "T-200")
        with self.assertRaisesRegex(ErroSmarTeam, "ja existe"):
            self.sim.save_as(self.a3d, "T-200")

    def test_save_as_com_pn_invalido_e_recusado(self):
        with self.assertRaisesRegex(ErroSmarTeam, "PN invalido"):
            self.sim.save_as(self.a3d, "T 300;X")

    def test_save_as_do_2d_com_mesmo_pn_do_3d_novo_e_permitido(self):
        self.sim.save_as(self.a3d, "T-200")
        self.assertEqual(self.sim.save_as(self.a2d, "T-200").tipo, "2D")

    def test_descartar_novo_apaga_registro_e_arquivo(self):
        x = self.sim.save_as(self.a3d, "T-200")
        caminho = self.sim.caminho(x)
        self.sim.descartar(x)
        self.assertFalse(caminho.exists())
        self.assertFalse(self.sim.existe_pn("T-200", "3D"))

    # desenho e links
    def test_new_release_do_2d_continua_no_3d_antigo_ate_o_check_in(self):
        b3d = self.sim.check_in(self.sim.new_release(self.a3d))
        b2d = self.sim.new_release(self.a2d)
        self.assertEqual(b2d.link3d, self.a3d.id)
        self.assertEqual(self.sim.check_in(b2d, link3d=b3d.id).link3d, b3d.id)

    # montagens
    def test_onde_usado_acha_a_montagem_mais_recente(self):
        m = self.sim.registrar(self.arquivo_ficticio("m.CATProduct"), "M-1", "A", "3D", "Liberado",
                               componentes=[self.a3d.id])
        self.assertEqual([d.id for d in self.sim.onde_usado(self.a3d)], [m.id])
        mb = self.sim.check_in(self.sim.new_release(m))
        self.sim.liberar(mb)
        self.assertEqual([d.id for d in self.sim.onde_usado(self.a3d)], [mb.id])

    def test_check_in_atualiza_componentes(self):
        m = self.sim.registrar(self.arquivo_ficticio("m.CATProduct"), "M-1", "A", "3D", "Liberado",
                               componentes=[self.a3d.id])
        x = self.sim.save_as(self.a3d, "T-200")
        mb = self.sim.check_in(self.sim.new_release(m), componentes=[x.id])
        self.assertEqual(mb.componentes, [x.id])

    # falha forcada e liberacao
    def test_falha_forcada(self):
        self.config.definir("SIM_FALHAR_EM", "save_as")
        with self.assertRaisesRegex(ErroSmarTeam, "falha forcada"):
            self.sim.save_as(self.a3d, "T-400")

    def test_liberar_torna_a_anterior_obsoleta(self):
        b = self.sim.check_in(self.sim.new_release(self.a3d))
        self.sim.liberar(b)
        self.assertEqual(self.sim.pesquisar("T-100", "3D").rev, "B")
        self.assertEqual(self.sim.estado(self.a3d.id), "Obsoleto")

    def test_catalogo_sobrevive_a_recarga(self):
        self.sim.save_as(self.a3d, "T-200")
        from ciclopn.smarteam_sim import SmarTeamSimulado
        outro = SmarTeamSimulado(self.config)
        self.assertTrue(outro.existe_pn("T-200", "3D"))

    def test_zerar_so_apaga_pasta_sim_vault(self):
        self.config.definir("SIM_VAULT", str(self.tmp / "outra_pasta"))
        from ciclopn.smarteam_sim import SmarTeamSimulado
        with self.assertRaisesRegex(ErroSmarTeam, "por seguranca"):
            SmarTeamSimulado(self.config).zerar()


class TesteRevisao(unittest.TestCase):
    def test_esquema_de_letras_e_numeros(self):
        self.assertEqual(proxima_rev("NC"), "A")     # NC = revisao inicial
        self.assertEqual(proxima_rev("nc"), "A")
        self.assertEqual(proxima_rev("A"), "B")
        self.assertEqual(proxima_rev("H"), "J")      # pula I
        self.assertEqual(proxima_rev("N"), "P")      # pula O
        self.assertEqual(proxima_rev("AB"), "AC")
        self.assertEqual(proxima_rev("01"), "02")
        self.assertEqual(proxima_rev("09"), "10")
        self.assertEqual(proxima_rev("Z"), "")       # esgotou
        self.assertEqual(proxima_rev("", inicial="01"), "01")


class TesteFachada(BaseTeste):
    def test_modo_real_ainda_recusa_revisao_com_mensagem_clara(self):
        self.config.definir("MODO", "REAL")
        st = criar_smarteam(self.config)
        self.assertIsInstance(st, SmarTeamReal)
        with self.assertRaisesRegex(ErroSmarTeam, "ainda nao implementado"):
            st.new_release(None)

    def test_sem_simulador_no_pc_da_empresa_explica_o_que_fazer(self):
        import unittest.mock
        from ciclopn.erros import ErroCicloPN
        with unittest.mock.patch.dict("sys.modules", {"ciclopn.smarteam_sim": None}):
            with self.assertRaisesRegex(ErroCicloPN, "--ensaio --real"):
                criar_smarteam(self.config)

    def test_modo_invalido(self):
        self.config.definir("MODO", "OUTRO")
        with self.assertRaises(Exception):
            criar_smarteam(self.config)


if __name__ == "__main__":
    unittest.main()
