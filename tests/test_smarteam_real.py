"""SmarTeam real: leituras por SQL com um banco falso (PNs ficticios). Nada grava."""
import re
import unittest

from ciclopn.ciclo import Ciclo
from ciclopn.config import Config
from ciclopn.erros import ErroSmarTeam
from ciclopn.modelos import LIBERADO, REIDENTIFICACAO, REVISAO, TIPO_2D, TIPO_3D, Documento, PedidoMudanca
from ciclopn.smarteam_real import ConsultaSQL, SmarTeamReal


def doc(classe, oid, tdm, pn, rev, state, arquivo=""):
    return {"CLASS_ID": str(classe), "OBJECT_ID": str(oid), "TDM_ID": tdm, "CN_PART_NUMBER": pn,
            "REVISION": rev, "STATE": str(state), "PHASE": "8", "FILE_NAME": arquivo or "{}_{}.x".format(pn, oid)}


# Peca P-1 (liberada A e B) usada nas montagens M-1 (rev NC usa P-1 B; a rev A, mais recente, tambem)
# e M-2 (so a rev antiga NC usa P-1; a rev A liberada nao usa mais).
DOCUMENTOS = [
    doc(687, 10, "PRT-1", "P-1", "A", 3), doc(687, 11, "PRT-1", "P-1", "B", 3),
    doc(687, 12, "PRT-1", "P-1", "B.000", 1),
    doc(684, 20, "DRW-1", "P-1", "B", 3, "P-1_20_684.CATDrawing"),
    doc(684, 21, "DRW-9", "P-1", "NC.00", 1, "ECNP-1A1_21_684.CATDrawing"),
    doc(684, 22, "DRW-7", "P-1", "C", 3, "OUTRO_22_684.CATDrawing"),   # liberado, nome fora da regra do PN
    doc(688, 30, "PRD-1", "M-1", "NC", 3), doc(688, 31, "PRD-1", "M-1", "A", 3),
    doc(688, 40, "PRD-2", "M-2", "NC", 3), doc(688, 41, "PRD-2", "M-2", "A", 3),
    doc(688, 50, "PRD-3", "M-3", "NC.00", 1),
    doc(258, 60, "DOC-1", "P-1", "B", 3, "P-1_PL_60_258.pdf"),
]
ARVORE = [  # (montagem, classe da montagem, componente)
    (30, 688, 11), (31, 688, 11), (40, 688, 10), (50, 688, 11), (70, 20, 20),
]


class BancoFalso(object):
    """Responde aos SELECTs que o SmarTeamReal faz (formato fixo), como a ConsultaSQL."""

    def __init__(self, ligacao_desenho=(), falhar_ligacao=False, drawing=None):
        self.sql = []
        self.drawing = {30: "SA", 31: "SA"} if drawing is None else drawing   # CN_DRAWING_CODE1 por OBJECT_ID
        self.ligacao_desenho = list(ligacao_desenho)   # (desenho, 3D)
        self.falhar_ligacao = falhar_ligacao

    def select(self, sql, colunas):
        self.sql.append(sql)
        m = re.search(r"WHERE UPPER\(CN_PART_NUMBER\) IN \((.*)\)", sql)
        if m:
            pns = {x.strip().strip("'") for x in m.group(1).split(",")}
            return [d for d in DOCUMENTOS if d["CN_PART_NUMBER"].upper() in pns]
        m = re.search(r"WHERE CN_PART_NUMBER = '(.*)'", sql)
        if m:
            return [d for d in DOCUMENTOS if d["CN_PART_NUMBER"] == m.group(1)]
        m = re.search(r"WHERE SON_OBJECT_ID IN \((.*)\)", sql)
        if m:
            filhos = {int(x) for x in m.group(1).split(",")}
            return [{"PAR_OBJECT_ID": str(p), "CLASS_ID1": str(c)} for p, c, f in ARVORE if f in filhos]
        m = re.search(r"WHERE PAR_OBJECT_ID = (\d+)", sql)
        if m:
            pai = int(m.group(1))
            return [{"SON_OBJECT_ID": str(f), "CLASS_ID2": "687"} for p, c, f in ARVORE if p == pai]
        m = re.search(r"SELECT CN_DRAWING_CODE1 FROM TN_DOCUMENTATION WHERE OBJECT_ID = (\d+)", sql)
        if m:
            return [{"CN_DRAWING_CODE1": self.drawing.get(int(m.group(1)), "")}]
        m = re.search(r"WHERE OBJECT_ID IN \((.*)\)", sql)
        if m:
            ids = {x.strip() for x in m.group(1).split(",")}
            return [{k: d.get(k, "") for k in colunas} for d in DOCUMENTOS if d["OBJECT_ID"] in ids]
        m = re.search(r"FROM TDM_CAT_DNSTR_LNK WHERE OBJECT_ID2 = (\d+)", sql)
        if m:
            if self.falhar_ligacao:
                raise ErroSmarTeam("ORA-00942")
            return [{"OBJECT_ID1": str(d)} for d, t in self.ligacao_desenho if t == int(m.group(1))]
        raise AssertionError("SELECT inesperado: " + sql)


def real():
    banco = BancoFalso()
    return SmarTeamReal(Config({}), consulta=banco), banco


class TesteSmarTeamReal(unittest.TestCase):
    def test_pesquisar_3d_liberado_mais_recente(self):
        st, _ = real()
        d = st.pesquisar("P-1", TIPO_3D)
        self.assertEqual((d.id, d.rev, d.estado, d.tipo), (11, "B", LIBERADO, TIPO_3D))

    def test_pn_inexistente_ou_sem_liberado(self):
        st, _ = real()
        with self.assertRaisesRegex(ErroSmarTeam, "nao existe"):
            st.pesquisar("X-9", TIPO_3D)
        with self.assertRaisesRegex(ErroSmarTeam, "nao tem 3D Liberado"):
            st.pesquisar("M-3", TIPO_3D)

    def test_desenho_principal(self):
        st, _ = real()
        d = st.achar_desenho(st.pesquisar("P-1", TIPO_3D))
        self.assertEqual((d.id, d.rev, d.tipo), (20, "B", TIPO_2D))

    def test_desenho_pela_ligacao_com_o_3d(self):
        st = SmarTeamReal(Config({}), consulta=BancoFalso(ligacao_desenho=[(22, 11), (21, 11)]))
        d = st.achar_desenho(st.pesquisar("P-1", TIPO_3D))
        self.assertEqual((d.id, d.rev), (22, "C"))    # 21 esta ligado mas nao liberado

    def test_desenho_sem_ligacao_ou_com_erro_usa_o_pn(self):
        for banco in (BancoFalso(ligacao_desenho=[(22, 99)]), BancoFalso(falhar_ligacao=True)):
            st = SmarTeamReal(Config({}), consulta=banco)
            self.assertEqual(st.achar_desenho(st.pesquisar("P-1", TIPO_3D)).id, 20)

    def test_em_andamento_ignora_historico_e_ecn(self):
        st, _ = real()
        self.assertFalse(st.revisao_em_andamento("P-1", TIPO_3D))   # B.000 e historico de B
        self.assertFalse(st.revisao_em_andamento("P-1", TIPO_2D))   # ECN aberto nao bloqueia
        self.assertTrue(st.revisao_em_andamento("M-3", TIPO_3D))    # PN novo so com NC.00

    def test_existe_pn(self):
        st, _ = real()
        self.assertTrue(st.existe_pn("P-1", TIPO_2D))
        self.assertTrue(st.existe_pn("M-3", TIPO_3D))
        self.assertFalse(st.existe_pn("X-9", TIPO_3D))

    def test_onde_usado_so_revisao_liberada_mais_recente_da_montagem(self):
        st, banco = real()
        montagens = st.onde_usado(st.pesquisar("P-1", TIPO_3D))
        self.assertEqual([(m.pn, m.rev, m.id) for m in montagens], [("M-1", "A", 31)])
        self.assertTrue(any("FROM DOCUMEN_TREE WHERE SON_OBJECT_ID IN (10, 11, 12)" in s for s in banco.sql))

    def test_cache_por_pn(self):
        st, banco = real()
        st.pesquisar("P-1", TIPO_3D)
        st.revisao_em_andamento("P-1", TIPO_2D)
        self.assertEqual(sum("CN_PART_NUMBER = 'P-1'" in s for s in banco.sql), 1)

    def test_o_que_ainda_nao_grava_recusa(self):
        st, _ = real()
        d = Documento(1, "P-1", "B", TIPO_3D, LIBERADO, "x")
        d2 = Documento(20, "P-1", "B", TIPO_2D, LIBERADO, "x.CATDrawing")
        for chamada, texto in ((lambda: st.new_release(d), "nao implementado"),
                               (lambda: st.save_as(d2, "P-2"), "so o 3D"),
                               (lambda: st.check_in(d), "criado por este ciclo"),
                               (lambda: st.descartar(d), "nao foi criado")):
            with self.assertRaisesRegex(ErroSmarTeam, texto):
                chamada()

    def test_ciclo_em_ensaio_com_o_smarteam_real(self):
        st, _ = real()
        ok = Ciclo(Config({}), st, None).executar(PedidoMudanca("P-1", "P-2", REIDENTIFICACAO), ensaio=True)
        self.assertTrue(ok.sucesso, ok.erro)
        bloqueado = Ciclo(Config({}), st, None).executar(PedidoMudanca("P-1", "M-1", REIDENTIFICACAO), ensaio=True)
        self.assertFalse(bloqueado.sucesso)
        self.assertIn("ja existe", bloqueado.erro)
        self.assertTrue(bloqueado.resumo().startswith("ENSAIO PAROU - nada foi alterado"))
        self.assertIn("motivo: PN novo M-1 (3D) ja existe", bloqueado.resumo())
        self.assertTrue(ok.resumo().startswith("ENSAIO OK"))
        revisao = Ciclo(Config({}), st, None).executar(PedidoMudanca("M-3", "M-3", REVISAO), ensaio=True)
        self.assertFalse(revisao.sucesso)

    def test_componentes_e_mais_recente(self):
        st, banco = real()
        montagem = st.pesquisar("M-1", TIPO_3D)
        self.assertEqual([(c.pn, c.rev, c.id) for c in st.componentes(montagem)], [("P-1", "B", 11)])
        self.assertTrue(any("FROM DOCUMEN_TREE WHERE PAR_OBJECT_ID = 31" in s for s in banco.sql))
        self.assertEqual((st.mais_recente("M-3", TIPO_3D).rev, st.mais_recente("M-3", TIPO_3D).id), ("NC.00", 50))
        self.assertEqual(st.mais_recente("P-1", TIPO_3D).rev, "B")   # B liberada vem depois de B.000
        with self.assertRaisesRegex(ErroSmarTeam, "nao existe"):
            st.mais_recente("X-9", TIPO_3D)

    def test_carregar_varios_pns_de_uma_vez(self):
        st, banco = real()
        st.carregar_pns(["p-1", "M-1", "X-9"])
        self.assertEqual(len(banco.sql), 1)
        self.assertIn("UPPER(CN_PART_NUMBER) IN ('M-1', 'P-1', 'X-9')", banco.sql[0])
        st.pesquisar("P-1", TIPO_3D)
        self.assertFalse(st.existe_pn("X-9", TIPO_3D))
        self.assertEqual(len(banco.sql), 1)   # tudo veio do cache

    def test_relatorio_do_pn(self):
        st, _ = real()
        texto = "\n".join(st.relatorio("P-1"))
        self.assertIn("PN P-1: 7 documento(s) no SmarTeam", texto)
        self.assertIn("3D Liberado: rev B (ID 11", texto)
        self.assertIn("2D Liberado: rev B (ID 20", texto)
        self.assertIn("3D em andamento: nada", texto)
        self.assertIn("montagens que usam o PN (revisao liberada mais recente): 1", texto)
        self.assertIn("    M-1 rev A (ID 31)", texto)
        novo = "\n".join(st.relatorio("M-3"))
        self.assertIn("3D: PN M-3 nao tem 3D Liberado no SmarTeam", novo)
        self.assertIn("3D em andamento: rev NC.00 (ID 50)", novo)
        self.assertEqual(st.relatorio("X-9"), ["PN X-9: 0 documento(s) no SmarTeam"])

    def test_consulta_sql_le_o_resultado_e_converte_erro(self):
        class Registros(object):
            RecordCount = 2

            def ValueAsString(self, coluna, linha):
                return "{}{}".format(coluna, linha)

        class Consulta(object):
            def Run(self):
                if "ERRO" in self.SelectStatement:
                    raise RuntimeError("ORA-00942")
                self.QueryResult = Registros()

        class Store(object):
            def NewSimpleQuery(self):
                return Consulta()
        sql = ConsultaSQL(Store())
        self.assertEqual(sql.select("SELECT A FROM T", ["A"]), [{"A": "A0"}, {"A": "A1"}])
        with self.assertRaisesRegex(ErroSmarTeam, "ORA-00942"):
            sql.select("SELECT ERRO", ["A"])



class BancoArvore(BancoFalso):
    """Montagem M-1 rev A (ID 31) com tres vinculos: P-1 (ok), um componente de classe 20 e um componente cujo
    registro nao existe mais em TN_DOCUMENTATION (ID 99). Tambem responde SELECT * (select_tudo)."""

    VINCULOS = [{"PAR_OBJECT_ID": "31", "CLASS_ID1": "688", "SON_OBJECT_ID": "11", "CLASS_ID2": "687",
                 "CN_QUANTITY": "1", "TDM_CREATION_DATE": "01/01/2026"},
                {"PAR_OBJECT_ID": "31", "CLASS_ID1": "688", "SON_OBJECT_ID": "70", "CLASS_ID2": "20",
                 "CN_QUANTITY": "", "TDM_CREATION_DATE": ""},
                {"PAR_OBJECT_ID": "31", "CLASS_ID1": "688", "SON_OBJECT_ID": "99", "CLASS_ID2": "687",
                 "CN_QUANTITY": "1", "TDM_CREATION_DATE": ""}]

    def select(self, sql, colunas):
        m = re.search(r"FROM DOCUMEN_TREE WHERE PAR_OBJECT_ID = (\d+)", sql)
        if m:
            self.sql.append(sql)
            return [{k: v[k] for k in colunas} for v in self.VINCULOS if v["PAR_OBJECT_ID"] == m.group(1)]
        return BancoFalso.select(self, sql, colunas)

    def select_tudo(self, sql):
        self.sql.append(sql)
        m = re.search(r"FROM TN_DOCUMENTATION WHERE CN_PART_NUMBER = '(.*)'", sql)
        if m:
            return [dict(d, TDM_UPDATE_USER="fulano", TDM_UPDATE_DATE="05/12/2026", CN_OUTRO="x")
                    for d in DOCUMENTOS if d["CN_PART_NUMBER"] == m.group(1)]
        m = re.search(r"FROM DOCUMEN_TREE WHERE (PAR|SON)_OBJECT_ID = (\d+)", sql)
        if m:
            chave = m.group(1) + "_OBJECT_ID"
            return [dict(v) for v in self.VINCULOS if v[chave] == m.group(2)]
        raise AssertionError("SELECT * inesperado: " + sql)


class TesteArvoreNoBanco(unittest.TestCase):
    def test_vinculo_que_nao_vira_componente_nao_some_em_silencio(self):
        st = SmarTeamReal(Config({}), consulta=BancoArvore())
        montagem = st.pesquisar("M-1", TIPO_3D)
        with self.assertLogs("ciclopn.smarteam_real", level="WARNING") as logs:
            comps = st.componentes(montagem)
        self.assertEqual([c.pn for c in comps], ["P-1"])
        self.assertEqual(st.vinculos_ignorados(montagem), [
            "componente ID 70 classe 20 (nao e CATIA Part/Product)",
            "componente ID 99 sem registro em TN_DOCUMENTATION"])
        self.assertEqual(len(logs.output), 2)

    def test_troca_de_componente_que_nao_aparece_mostra_os_vinculos_ignorados(self):
        st = SmarTeamReal(Config({}), consulta=BancoArvore())
        r = Ciclo(Config({}), st, None, so_3d=True, trocas_manuais={"P-9": "P-1"}).executar(
            PedidoMudanca("M-1", "M-9", REIDENTIFICACAO), ensaio=True)
        self.assertFalse(r.sucesso)
        self.assertIn("P-9 nao e componente direto de M-1 (componentes no banco: P-1)", r.erro)
        self.assertIn("componente ID 99 sem registro em TN_DOCUMENTATION", r.erro)
        self.assertIn("python -m ciclopn arvore-pn M-1 P-9", r.erro)

    def test_arvore_no_banco_mostra_todos_os_vinculos_com_o_outro_lado(self):
        banco = BancoArvore()
        st = SmarTeamReal(Config({}), consulta=banco)
        texto = "\n".join(st.arvore_no_banco("M-1", ["M-1", "P-1"]))
        self.assertIn("PN M-1: 2 documento(s) em TN_DOCUMENTATION", texto)
        self.assertIn("ID 31 classe 688 rev A STATE 3", texto)
        self.assertIn("TDM_UPDATE_DATE=05/12/2026, TDM_UPDATE_USER=fulano", texto)
        self.assertNotIn("CN_OUTRO", texto)
        self.assertIn("componentes na DOCUMEN_TREE: 3", texto)
        self.assertIn("ID 11 classe 687: P-1 rev B STATE 3 | CLASS_ID1=688, CN_QUANTITY=1, PAR_OBJECT_ID=31, "
                      "TDM_CREATION_DATE=01/01/2026", texto)
        self.assertIn("ID 99 classe 687: SEM REGISTRO em TN_DOCUMENTATION", texto)
        self.assertIn("ID 70 classe 20: SEM REGISTRO", texto)
        peca = "\n".join(st.arvore_no_banco("P-1", ["M-1", "P-1"]))
        self.assertIn("usado em 1 montagem(ns) na DOCUMEN_TREE; entre os PNs pedidos:", peca)
        self.assertIn("ID 31 classe 688: M-1 rev A STATE 3", peca)
        self.assertTrue(all(s.upper().startswith("SELECT") for s in banco.sql))   # so leitura


class BancoHistorico(BancoFalso):
    """Duas tabelas de historico com OBJECT_ID (uma falha ao ler) e a TDM_CONFLICT_LOG, que e ignorada."""

    def select(self, sql, colunas):
        if "FROM ALL_TAB_COLUMNS" in sql:
            self.sql.append(sql)
            return [{"TABLE_NAME": t} for t in ("TDM_HISTORY", "TDM_CONFLICT_LOG", "TDM_AUDIT_X", "TDM_HISTORY")]
        return BancoFalso.select(self, sql, colunas)

    def select_tudo(self, sql):
        self.sql.append(sql)
        if "FROM TDM_AUDIT_X" in sql:
            raise ErroSmarTeam("ORA-00942")
        if "FROM TDM_HISTORY WHERE OBJECT_ID IN (30, 31)" in sql:
            return [{"OBJECT_ID": "31", "OPERATION": "UPDATE", "USER_NAME": "fulano", "VAZIO": ""}]
        raise AssertionError("SELECT * inesperado: " + sql)


class TesteHistoricoELogs(unittest.TestCase):
    def test_historico_le_as_tabelas_com_object_id_e_segue_se_uma_falha(self):
        banco = BancoHistorico()
        st = SmarTeamReal(Config({}), consulta=banco)
        texto = "\n".join(st.historico_no_banco([l.id for l in st.linhas_do_pn("M-1")]))
        self.assertIn("(tabelas com HIST/AUDIT/LOG e OBJECT_ID): TDM_AUDIT_X, TDM_HISTORY", texto)
        self.assertIn("TDM_AUDIT_X: nao li (ORA-00942)", texto)
        self.assertIn("TDM_HISTORY: 1 linha(s)", texto)
        self.assertIn("OBJECT_ID=31 | OPERATION=UPDATE | USER_NAME=fulano", texto)
        self.assertNotIn("CONFLICT_LOG:", texto)
        self.assertTrue(all(s.upper().startswith("SELECT") for s in banco.sql))   # so leitura

    def test_resumo_dos_logs_do_dia(self):
        import shutil
        import tempfile
        from datetime import datetime
        from pathlib import Path
        from ciclopn.log import resumo_dos_logs
        pasta = Path(tempfile.mkdtemp(prefix="ciclopn_logs_"))
        try:
            (pasta / "CicloPN_20261205_101500.log").write_text(
                "10:15:00 | INFO  | INICIO | lote\n10:15:02 | INFO  | so lendo\n"
                "10:15:09 | INFO  | SMARTEAM REAL | etapa: RetrieveObject(688, 31) e CopyFileFromVault(M-1.CATProduct)\n"
                "10:16:00 | INFO  | ROBO | Save As: clicando Save\n10:17:30 | INFO  | fim\n", encoding="utf-8")
            (pasta / "CicloPN_20261204_090000.log").write_text("09:00:00 | INFO  | INICIO | outro dia\n",
                                                              encoding="utf-8")
            texto = "\n".join(resumo_dos_logs(pasta, datetime(2026, 12, 5)))
        finally:
            shutil.rmtree(str(pasta), ignore_errors=True)
        self.assertIn("execucoes do ciclo em 05/12/2026", texto)
        self.assertIn(": 1", texto.splitlines()[0])
        self.assertIn("CicloPN_20261205_101500.log (ate 10:17:30, 5 linha(s)):", texto)
        self.assertIn("10:15:09 | INFO  | SMARTEAM REAL | etapa: RetrieveObject(688, 31) e CopyFileFromVault", texto)
        self.assertIn("ROBO | Save As: clicando Save", texto)
        self.assertNotIn("so lendo", texto)
        self.assertNotIn("outro dia", texto)


if __name__ == "__main__":
    unittest.main()
