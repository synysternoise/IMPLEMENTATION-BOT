"""Estudo do Save As com um SmarTeam falso (PNs ficticios). So SELECT; nada grava."""
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from ciclopn import estudo_save_as as estudo
from ciclopn.config import Config

DOC = {  # OBJECT_ID -> linha de TN_DOCUMENTATION
    "10": {"CLASS_ID": "687", "OBJECT_ID": "10", "TDM_ID": "PRT-1", "CN_PART_NUMBER": "P-OLD", "REVISION": "C",
           "STATE": "3", "PHASE": "8", "FILE_NAME": "P-OLD_10_687.CATPart", "TDM_DESCRIPTION": "SUPORTE"},
    "11": {"CLASS_ID": "687", "OBJECT_ID": "11", "TDM_ID": "PRT-1", "CN_PART_NUMBER": "P-OLD", "REVISION": "C.000",
           "STATE": "1", "PHASE": "8", "FILE_NAME": "P-OLD_11_687.CATPart", "TDM_DESCRIPTION": "SUPORTE"},
    "20": {"CLASS_ID": "684", "OBJECT_ID": "20", "TDM_ID": "DRW-1", "CN_PART_NUMBER": "P-OLD", "REVISION": "C",
           "STATE": "3", "PHASE": "8", "FILE_NAME": "P-OLD_20_684.CATDrawing", "TDM_DESCRIPTION": "SUPORTE"},
    "30": {"CLASS_ID": "687", "OBJECT_ID": "30", "TDM_ID": "PRT-9", "CN_PART_NUMBER": "P-NEW", "REVISION": "NC.00",
           "STATE": "1", "PHASE": "1", "FILE_NAME": "P-NEW_30_687.CATPart", "TDM_DESCRIPTION": "SUPORTE"},
    "40": {"CLASS_ID": "684", "OBJECT_ID": "40", "TDM_ID": "DRW-9", "CN_PART_NUMBER": "P-NEW", "REVISION": "NC.00",
           "STATE": "1", "PHASE": "1", "FILE_NAME": "P-NEW_40_684.CATDrawing", "TDM_DESCRIPTION": "SUPORTE"},
}
SUB = {"10": {"OBJECT_ID": "10", "CN_DRAWING_CODE": "2"}, "30": {"OBJECT_ID": "30", "CN_DRAWING_CODE": "2",
                                                                 "CN_ORIGEM": "10"}}
HISTORICO = [{"OBJECT_ID": "30", "OPERATION": "Save As"}, {"OBJECT_ID": "30", "OPERATION": "Check In"},
             {"OBJECT_ID": "99", "OPERATION": "outro"}]
LIGACAO = [{"OBJECT_ID1": "40", "CLASS_ID1": "684", "OBJECT_ID2": "30", "CLASS_ID2": "687"}]


class Resultado(object):
    def __init__(self, colunas, linhas):
        self.colunas, self.linhas = colunas, linhas
        self.HeaderCount, self.RecordCount = len(colunas), len(linhas)

    def HeaderName(self, i):
        return self.colunas[i]

    def ValueAsString(self, coluna, i):
        return self.linhas[i].get(coluna, "")


class Store(object):
    def __init__(self, falhar=()):
        self.sql, self.falhar = [], falhar

    def NewSimpleQuery(self):
        store = self

        class Consulta(object):
            SelectStatement = ""
            RunQueryMode = 0

            def Run(self):
                store.sql.append(self.SelectStatement)
                if any(f in self.SelectStatement for f in store.falhar):
                    raise RuntimeError("ORA-00942: table or view does not exist")
                self.QueryResult = store.responder(self.SelectStatement)
        return Consulta()

    def responder(self, sql):
        m = re.search(r"FROM TN_DOCUMENTATION WHERE UPPER\(CN_PART_NUMBER\) IN \((.*)\)", sql)
        if m:
            pns = {x.strip().strip("'") for x in m.group(1).split(",")}
            return Resultado(list(DOC["10"]), [d for d in DOC.values() if d["CN_PART_NUMBER"] in pns])
        m = re.search(r"FROM TN_DOCUMENTATION WHERE CN_PART_NUMBER = '(.*)'", sql)
        if m:
            linhas = [d for d in DOC.values() if d["CN_PART_NUMBER"] == m.group(1)]
            return Resultado(list(DOC["10"]), linhas)
        m = re.search(r"SELECT \* FROM (\w+) WHERE OBJECT_ID IN \((\d+), (\d+)\)", sql)
        if m:
            fonte = DOC if m.group(1) == "TN_DOCUMENTATION" else SUB
            linhas = [fonte[i] for i in m.group(2, 3) if i in fonte]
            colunas = sorted({c for l in linhas for c in l})
            return Resultado(colunas, linhas)
        if "FROM ALL_TABLES WHERE" in sql and "SCRIPT" in sql:
            return Resultado(["TABLE_NAME"], [{"TABLE_NAME": "TDM_SCRIPTS"}])
        if "FROM ALL_TABLES" in sql:
            return Resultado(["OWNER"], [{"OWNER": "SMARTEAM"}])
        if "FROM ALL_TAB_COLUMNS" in sql and "TABLE_NAME LIKE '%OPER%'" in sql:
            assert "OWNER = 'SMARTEAM'" in sql
            return Resultado(["TABLE_NAME", "COLUMN_NAME"], [
                {"TABLE_NAME": "TDM_HISTORY", "COLUMN_NAME": "OBJECT_ID"},
                {"TABLE_NAME": "TDM_HISTORY", "COLUMN_NAME": "OPERATION"},
                {"TABLE_NAME": "TDM_OPERATIONS", "COLUMN_NAME": "NAME"},
                {"TABLE_NAME": "TDM_CONFLICT_LOG", "COLUMN_NAME": "CONFLICT_DATA"}])
        if "FROM ALL_TABLES WHERE" in sql and "SCRIPT" in sql:
            return Resultado(["TABLE_NAME"], [{"TABLE_NAME": "TDM_SCRIPTS"}])
        if "FROM ALL_TAB_COLUMNS" in sql:
            assert "OWNER = 'SMARTEAM'" in sql
            return Resultado(["TABLE_NAME", "COLUMN_NAME"], [
                {"TABLE_NAME": "TDM_CAT_REF_LNK", "COLUMN_NAME": "OBJECT_ID1"},
                {"TABLE_NAME": "TDM_CAT_REF_LNK", "COLUMN_NAME": "OBJECT_ID2"},
                {"TABLE_NAME": "SO_UMA", "COLUMN_NAME": "OBJECT_ID1"}])
        m = re.search(r"FROM TDM_HISTORY WHERE OBJECT_ID IN \(([\d, ]+)\)", sql)
        if m:
            ids = {x.strip() for x in m.group(1).split(",")}
            linhas = [l for l in HISTORICO if l["OBJECT_ID"] in ids]
            return Resultado(["OBJECT_ID", "OPERATION"], linhas)
        if "FROM TDM_OPERATIONS WHERE ROWNUM <= 300" in sql:
            return Resultado(["NAME"], [{"NAME": "Check In"}, {"NAME": "Save As"}])
        if "FROM TDM_CAT_REF_LNK" in sql:
            return Resultado(list(LIGACAO[0]), LIGACAO)
        raise AssertionError("SQL inesperado: " + sql)


class Meta(object):
    def SmClass(self, classe):
        return SimpleNamespace(TableName={687: "TN_CATIA_PART", 684: "TN_CATIA_DRAWING"}[classe])


API = """Biblioteca SmApplic (3 tipos)
interface ISmObject - objeto do SmarTeam
    Value(Name) [propriedade]
    CopyFileFromVault(Path) [metodo] - copia o arquivo
interface ISmQuery - consulta
    Run [metodo]
interface ISmMisc - outros
    CheckInObject(Obj) [metodo] - sobe
    Refresh [metodo]
enum SmLifeCycleOperation
    lcoCheckIn=1
    lcoCheckOut=2
"""


class TestEstudoSaveAs(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.raiz = Path(self.pasta.name)
        self.config = Config({}, self.raiz)

    def tearDown(self):
        self.pasta.cleanup()

    def rodar(self, store, **extra):
        pns = {} if "itens" in extra else {"pn_antigo": "P-OLD", "pn_novo": "P-NEW"}
        extra.setdefault("raizes_script", [])
        arquivo = estudo.executar(self.config, store=store, meta=Meta(), **dict(pns, **extra))
        return arquivo.read_text(encoding="utf-8")

    def test_profile_card_mostra_o_que_muda_no_3d_e_no_2d(self):
        (self.raiz / "smarteam_api.txt").write_text(API, encoding="utf-8")
        texto = self.rodar(Store())
        self.assertIn("Profile Card 3D: antigo id 10 rev C -> novo id 30 rev NC.00", texto)
        self.assertIn("Profile Card 2D: antigo id 20 rev C -> novo id 40 rev NC.00", texto)
        self.assertIn("MUDA  CN_PART_NUMBER | antigo: P-OLD | novo: P-NEW", texto)
        self.assertIn("igual TDM_DESCRIPTION | SUPORTE", texto)
        self.assertIn("tabela TN_CATIA_PART", texto)
        self.assertIn("MUDA  CN_ORIGEM | antigo: (vazio) | novo: 10  <- aponta para o ANTIGO", texto)
        # liberado antigo e C (id 10), nao a iteracao C.000 (id 11)
        self.assertNotIn("id 11 rev", texto.split("##### 1.")[1].split("=== Profile Card 3D")[1].split("\n")[0])

    def test_ligacoes_so_em_tabelas_com_as_duas_colunas(self):
        store = Store()
        texto = self.rodar(store)
        self.assertIn("TDM_CAT_REF_LNK: 1 linha(s)", texto)
        self.assertIn("OBJECT_ID1=40 | CLASS_ID1=684 | OBJECT_ID2=30", texto)
        self.assertFalse(any("FROM SO_UMA" in s for s in store.sql))
        self.assertTrue(all(s.lstrip().upper().startswith("SELECT") for s in store.sql))

    def test_api_traz_so_o_assunto(self):
        (self.raiz / "smarteam_api.txt").write_text(API, encoding="utf-8")
        texto = self.rodar(Store(), api_completa=True)
        self.assertIn("CopyFileFromVault(Path) [metodo] - copia o arquivo", texto)
        self.assertIn("Value(Name) [propriedade]", texto)        # ISmObject vem inteiro
        self.assertIn("CheckInObject(Obj) [metodo] - sobe", texto)
        self.assertNotIn("Refresh", texto)
        self.assertNotIn("interface ISmQuery", texto)
        self.assertIn("lcoCheckOut=2", texto)                     # enum do ciclo de vida inteiro
        self.assertIn("smarteam_api_operacoes.txt: nao existe", texto)

    def test_api_sem_completa_traz_so_operacoes_e_sequencias(self):
        (self.raiz / "smarteam_api.txt").write_text(API + "interface ISmMetaInfo\n    SmOperations [propriedade]\n"
                                                    "    SmClass(Id) [propriedade]\n", encoding="utf-8")
        texto = self.rodar(Store())
        self.assertIn("lcoCheckOut=2", texto)              # enum SmLifeCycleOperation inteiro
        self.assertIn("SmOperations [propriedade]", texto)
        self.assertNotIn("SmClass(Id)", texto)
        self.assertNotIn("CopyFileFromVault", texto)       # ja visto na rodada anterior

    def test_historico_do_par_e_lista_de_operacoes(self):
        texto = self.rodar(Store())
        self.assertIn("TDM_HISTORY: 2 linha(s) do antigo/novo", texto)
        self.assertIn("OBJECT_ID=30 | OPERATION=Save As", texto)
        self.assertNotIn("OPERATION=outro", texto)
        self.assertIn("TDM_OPERATIONS: 2 linha(s)", texto)

    def test_crf_acha_a_linha_ja_feita_a_mao(self):
        from ciclopn.crf import ItemCRF
        from ciclopn.modelos import REIDENTIFICACAO, REVISAO, PedidoMudanca
        itens = [
            ItemCRF(9, "P-X", "A", "P-Y", "NC", "", PedidoMudanca("P-X", "P-Y", REIDENTIFICACAO)),   # nada existe
            ItemCRF(10, "P-OLD", "C", "P-OLD", "D", "", PedidoMudanca("P-OLD", "P-OLD", REVISAO)),
            ItemCRF(11, "P-OLD", "C", "P-NEW", "NC", "", PedidoMudanca("P-OLD", "P-NEW", REIDENTIFICACAO)),
            ItemCRF(12, "N/A", "", "P-Z", "NC", "", None, "criacao"),
        ]
        texto = self.rodar(Store(), itens=itens)
        self.assertIn("CRF: 1 linha(s) de reidentificacao ja feitas a mao", texto)
        self.assertIn("linha 11: P-OLD -> P-NEW", texto)
        self.assertIn("Profile Card 3D: antigo id 10 rev C -> novo id 30 rev NC.00", texto)

    def test_crf_sem_linha_feita_nao_estuda_par(self):
        from ciclopn.crf import ItemCRF
        from ciclopn.modelos import REIDENTIFICACAO, PedidoMudanca
        itens = [ItemCRF(9, "P-X", "A", "P-Y", "NC", "", PedidoMudanca("P-X", "P-Y", REIDENTIFICACAO))]
        texto = self.rodar(Store(), itens=itens)
        self.assertIn("Nenhuma: passe o par a mao", texto)
        self.assertNotIn("##### 1.", texto)
        self.assertIn("##### 4.", texto)

    def test_sql_que_falha_aparece_e_o_resto_segue(self):
        texto = self.rodar(Store(falhar=("ALL_TAB_COLUMNS",)))
        self.assertIn("ORA-00942", texto)
        self.assertIn("Profile Card 3D", texto)
        self.assertIn("##### 3. API", texto)

    def test_para_de_tentar_depois_de_muitas_falhas(self):
        store = Store(falhar=("SELECT *", "ALL_TA"))
        texto = self.rodar(store)
        falhas = [s for s in store.sql if "SELECT *" in s or "ALL_TA" in s]
        self.assertEqual(len(falhas), estudo.MAX_FALHAS_SQL)
        self.assertEqual(len(store.sql), 2 + estudo.MAX_FALHAS_SQL)   # as 2 pesquisas por PN + as falhas
        self.assertNotIn("SELECT * FROM TDM_", texto)

    def test_scripts_da_empresa(self):
        smarteam = self.raiz / "SmarTeam"
        (smarteam / "Bin").mkdir(parents=True)
        pasta_scripts = self.raiz / "scripts_rede"
        (pasta_scripts / "sub").mkdir(parents=True)
        (smarteam / "Bin" / "SMTEAM32.INI").write_text(
            "[Paths]\nScriptPath={}\nOutro=x\n".format(pasta_scripts), encoding="latin-1")
        (pasta_scripts / "sub" / "CheckInDocument.ebs").write_text(
            "Sub Main\n  Dim x\n  Set lc = Engine.CreateObject(\"SmartMassLifeCycleOperation.SmLifeCycleManager\")\n"
            "  lc.LifeCycleOperation.Init 6, opcoes\nEnd Sub\n", encoding="latin-1")
        (pasta_scripts / "nada.vbs").write_text("MsgBox 1\n", encoding="latin-1")
        (pasta_scripts / "leia.txt").write_text("check in\n", encoding="latin-1")
        linhas = []
        estudo.scripts_da_empresa([smarteam], linhas.append)
        texto = "\n".join(linhas)
        self.assertIn("ScriptPath=", texto)
        self.assertIn("Scripts achados: 2", texto)                 # .ebs e .vbs; o .txt fica de fora
        self.assertIn("CheckInDocument.ebs (5 linha(s)", texto)
        self.assertIn("lc.LifeCycleOperation.Init 6, opcoes", texto)
        self.assertNotIn("--- script {}".format(pasta_scripts / "nada.vbs"), texto)

    def test_sem_par_so_operacoes_e_scripts(self):
        store = Store()
        arquivo = estudo.executar(self.config, store=store, meta=Meta(), raizes_script=[])
        texto = arquivo.read_text(encoding="utf-8")
        self.assertNotIn("##### 1.", texto)
        self.assertIn("TDM_OPERATIONS", texto)
        self.assertIn("##### 5. Scripts", texto)
        self.assertTrue(any("FROM TDM_OPERATIONS WHERE ROWNUM <= {}".format(estudo.MAX_LINHAS_INTEIRA) in q
                            for q in store.sql))
        self.assertFalse(any("CONFLICT" in q for q in store.sql if "SELECT * FROM" in q))

    def test_filtros(self):
        self.assertTrue(estudo.progid_interessa("SmarTeam.Application"))
        self.assertTrue(estudo.progid_interessa("SmartMassLifeCycleOperation.SmLifeCycleManager"))
        self.assertFalse(estudo.progid_interessa("Excel.Application"))
        self.assertTrue(estudo.tem_assunto("PerformLCOperation"))
        self.assertFalse(estudo.tem_assunto("Calculate"))


if __name__ == "__main__":
    unittest.main()
