"""Preencher a CRF com Description e Drawing Code do SmarTeam (modo ensaio), com SmarTeam falso.

O SmarTeam falso so responde SELECT (como o banco Oracle por NewSimpleQuery) e falha alto em qualquer
chamada que no SmarTeam real abriu janela de erro. PNs ficticios.
"""
import csv
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from ciclopn import preencher_crf as preencher
from ciclopn.config import Config

CABECALHO = ["", "CONFIG", "MODULE", "AFFECTED P/N", "P/N REVISION AFFECTED", "NEW P/N OR REVISION",
             "P/N NEW REVISION", "P/N DWG CODE", "MATERIAL", "", "", "", "", "", "", "", "P/N DESCRIPTION"]


def linha_crf(afetado, rev, novo, rev_nova, dc="", descricao=""):
    return ["", "CFG", "MOD", afetado, rev, novo, rev_nova, dc, "USE", "", "", "", "", "", "", "", descricao]


def grade(linhas, cabecalho=CABECALHO):
    return [["Purpose of Change: teste"]] + [[] for _ in range(6)] + [list(cabecalho)] + [list(l) for l in linhas]


LINHAS = [
    linha_crf("H-1000", "C", "REVISION", "D", dc="", descricao=""),             # 9: revisao, CRF vazia
    linha_crf("H-2000", "NC", "H-2100", "NC", dc="KL", descricao="SUPORTE"),     # 10: reid, CRF ja preenchida
    linha_crf("N/A", "-", "H-3000", "NC"),                                        # 11: criacao: pesquisa o novo
    linha_crf("CF-0001", "A", "REVISION", "B"),                                   # 12: documentacao
    linha_crf("H-4000", "NC", "REVISION", "A"),                                   # 13: nao existe no SmarTeam
]


def doc(classe, objeto, tdm, pn, rev, state, arquivo, descricao, nomenclatura="", dc1=""):
    return {"CLASS_ID": str(classe), "OBJECT_ID": str(objeto), "TDM_ID": tdm, "CN_PART_NUMBER": pn,
            "REVISION": rev, "STATE": str(state), "PHASE": "8", "FILE_NAME": arquivo,
            "TDM_DESCRIPTION": descricao, "CN_NOMENCLATURE": nomenclatura, "CN_DRAWING_CODE1": dc1}


DOCUMENTOS = [
    # H-1000: 3D com B e C liberados e iteracao D.000 em andamento; desenho tambem liberado
    doc(687, 11, "SJ_CATPRT-1", "H-1000", "B", 3, "H-1000_11_687.CATPart", "BRACKET OLD"),
    doc(687, 12, "SJ_CATPRT-1", "H-1000", "C", 3, "H-1000_12_687.CATPart", "BRACKET", "BRKT", dc1="0"),
    doc(687, 13, "SJ_CATPRT-1", "H-1000", "D.000", 1, "H-1000_13_687.CATPart", "BRACKET NOVO"),
    doc(684, 14, "SJ_CATDRW-1", "H-1000", "C", 3, "H-1000_14_684.CATDrawing", "DESENHO BRACKET"),
    # H-2000: so desenho liberado (o de ECN nao conta) e um PDF
    doc(684, 21, "SJ_CATDRW-2", "H-2000", "NC", 3, "ECNH-2000A_21_684.CATDrawing", "ECN"),
    doc(684, 22, "SJ_CATDRW-3", "H-2000", "NC", 3, "H-2000_22_684.CATDrawing", "suporte "),
    doc(258, 23, "SJ_DOC-1", "H-2000", "NC", 3, "H-2000_23_258.pdf", "PDF"),
    # H-3000: so iteracao NC.00 (PN novo, ainda nao liberado)
    doc(688, 31, "SJ_CATPRD-1", "H-3000", "NC.00", 1, "H-3000_31_688.CATProduct", "CONJUNTO"),
    # CF-0001: documentacao liberada
    doc(258, 41, "SJ_DOC-2", "CF-0001", "A", 3, "CF-0001_41_258.pdf", "ACABAMENTO"),
]

TABELAS = {
    "TN_DOCUMENTATION": (list(DOCUMENTOS[0].keys()) + ["PAR_REVISION"], DOCUMENTOS),
    "TN_CATIA_PART": (["OBJECT_ID", "CLASS_ID", "CN_DRAWING_CODE"],
                      [{"OBJECT_ID": "11", "CLASS_ID": "687", "CN_DRAWING_CODE": "1"},
                       {"OBJECT_ID": "12", "CLASS_ID": "687", "CN_DRAWING_CODE": "2"}]),
    "TN_CATIA_DRAWING": (["OBJECT_ID", "CLASS_ID", "CN_DRAWING_CODE"],
                         [{"OBJECT_ID": "22", "CLASS_ID": "684", "CN_DRAWING_CODE": "3.0"}]),
    "TN_CATIA_PRODUCT": (["OBJECT_ID", "CLASS_ID", "CN_DRAWING_CODE"], []),
    "TN_DRAWING_CODE": (["OBJECT_ID", "TDM_NAME", "VALUE_ORDER"],
                        [{"OBJECT_ID": "1", "TDM_NAME": "XX", "VALUE_ORDER": "1"},
                         {"OBJECT_ID": "2", "TDM_NAME": "IN", "VALUE_ORDER": "2"},
                         {"OBJECT_ID": "3", "TDM_NAME": "KL", "VALUE_ORDER": "3"}]),
}
CLASSES = {687: "TN_CATIA_PART", 688: "TN_CATIA_PRODUCT", 684: "TN_CATIA_DRAWING", 866: "TN_DRAWING_CODE"}


class Registros(object):
    """ISmRecordList: RecordCount, HeaderCount, HeaderName(i), ValueAsString(coluna, linha)."""

    def __init__(self, cabecalho, linhas):
        self.cabecalho, self.linhas = cabecalho, linhas

    @property
    def RecordCount(self):
        return len(self.linhas)

    @property
    def HeaderCount(self):
        return len(self.cabecalho)

    def HeaderName(self, i):
        return self.cabecalho[i]

    def ValueAsString(self, coluna, linha):
        return self.linhas[linha].get(coluna, "")


SQL = re.compile(r"^SELECT (?P<colunas>.+?) FROM (?P<tabela>\w+)"
                 r"(?: WHERE (?:ROWNUM <= (?P<limite>\d+)|(?P<campo>\w+) IN \((?P<valores>.*)\)))?$")


class Consulta(object):
    def __init__(self, store):
        self.store, self.SelectStatement, self.RunQueryMode = store, "", None

    def Run(self):
        self.store.sql.append(self.SelectStatement)
        if self.store.erro_sql:
            raise RuntimeError(self.store.erro_sql)
        m = SQL.match(self.SelectStatement)
        if not m or m.group("tabela") not in self.store.tabelas:
            raise RuntimeError("ORA-00942: table or view does not exist")
        cabecalho, linhas = self.store.tabelas[m.group("tabela")]
        if m.group("colunas") != "*":
            pedidas = [c.strip() for c in m.group("colunas").split(",")]
            faltam = [c for c in pedidas if c not in cabecalho]
            if faltam:
                raise RuntimeError("ORA-00904: {}: invalid identifier".format(faltam[0]))
            cabecalho = pedidas
        if m.group("limite"):
            linhas = linhas[:int(m.group("limite"))]
        elif m.group("campo"):
            valores = {v.strip().strip("'") for v in m.group("valores").split(",")}
            linhas = [l for l in linhas if l.get(m.group("campo")) in valores]
        self.resultado = Registros(cabecalho, linhas)

    @property
    def QueryResult(self):
        return self.resultado


class Store(object):
    def __init__(self, tabelas=None, erro_sql=None):
        self.tabelas = dict(TABELAS if tabelas is None else tabelas)
        self.sql, self.erro_sql = [], erro_sql

    def NewSimpleQuery(self):
        return Consulta(self)

    def __getattr__(self, nome):   # NewQuery, RetrieveObject..., GetSmLookUp: proibidos aqui
        raise AssertionError("chamada proibida no SmarTeam: {}".format(nome))


class Meta(object):
    def SmClass(self, classe_id):
        return SimpleNamespace(TableName=CLASSES.get(classe_id, ""))

    def __getattr__(self, nome):   # StatesForClass, SmAllClasses...: proibidos aqui
        raise AssertionError("chamada proibida no MetaInfo: {}".format(nome))


class TesteTabelaCRF(unittest.TestCase):
    def test_pn_pesquisado_e_colunas_da_crf(self):
        tabela = preencher.ler_tabela(grade(LINHAS), Config({}))
        self.assertEqual(tabela.linha_cabecalho, 8)
        self.assertEqual((tabela.coluna_descricao, tabela.coluna_drawing_code), (16, 7))   # Q e H
        self.assertEqual([(l.linha, l.pn, l.origem_pn) for l in tabela.linhas],
                         [(9, "H-1000", "afetado"), (10, "H-2000", "afetado"), (11, "H-3000", "novo"),
                          (12, "CF-0001", "afetado"), (13, "H-4000", "afetado")])
        self.assertEqual((tabela.linhas[1].descricao_crf, tabela.linhas[1].drawing_code_crf), ("SUPORTE", "KL"))
        self.assertIn("documentacao", tabela.linhas[3].fora_do_ciclo)
        self.assertEqual(tabela.linhas[0].fora_do_ciclo, "")

    def test_coluna_do_drawing_code_pela_letra_no_config(self):
        cabecalho = list(CABECALHO)
        cabecalho[7] = "OUTRA COISA"
        tabela = preencher.ler_tabela(grade(LINHAS, cabecalho), Config({}))
        self.assertIsNone(tabela.coluna_drawing_code)
        self.assertIn("H=OUTRA COISA", preencher.cabecalho_com_letras(tabela))
        tabela = preencher.ler_tabela(grade(LINHAS, cabecalho), Config({"CRF_LETRA_DRAWING_CODE": "i"}))
        self.assertEqual(tabela.coluna_drawing_code, 8)


class TesteEscolha(unittest.TestCase):
    def escolher(self, pn):
        registro, fonte = preencher.escolher([d for d in DOCUMENTOS if d["CN_PART_NUMBER"] == pn], pn, "3")
        return (registro or {}).get("OBJECT_ID"), fonte

    def test_3d_liberado_mais_recente_ignora_iteracao_e_desenho(self):
        self.assertEqual(self.escolher("H-1000"), ("12", "3D rev C (classe 687)"))

    def test_sem_3d_usa_o_desenho_principal_nao_o_de_ecn(self):
        self.assertEqual(self.escolher("H-2000"), ("22", "desenho rev NC (classe 684)"))

    def test_sem_3d_nem_desenho_usa_outro_documento_liberado(self):
        self.assertEqual(self.escolher("CF-0001"), ("41", "outro documento rev A (classe 258)"))

    def test_sem_liberado_ou_sem_pn(self):
        self.assertEqual(self.escolher("H-3000"), (None, "sem revisao liberada"))
        self.assertEqual(self.escolher("H-4000"), (None, "PN nao achado"))

    def test_comparar(self):
        self.assertEqual(preencher.comparar("SUPORTE", " suporte "), preencher.IGUAL)
        self.assertEqual(preencher.comparar("SUPORTE", ""), preencher.CRF_VAZIO)
        self.assertEqual(preencher.comparar("SUPORTE", "PLACA"), preencher.DIFERENTE)
        self.assertEqual(preencher.comparar("", "PLACA"), preencher.SEM_DADO)


class _ComCRF(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp(prefix="ciclopn_preencher_"))
        self.crf = self.pasta / "crf_teste.csv"
        with open(str(self.crf), "w", encoding="utf-8", newline="") as f:
            csv.writer(f, delimiter=";").writerows(grade(LINHAS))
        self.original = self.crf.read_bytes()
        self.config = Config({"PREENCHER_LOTE": "2"}, raiz=self.pasta)

    def tearDown(self):
        shutil.rmtree(str(self.pasta), ignore_errors=True)

    def rodar(self, store=None, config=None):
        store = Store() if store is None else store
        linhas = []
        codigo = preencher.executar(config or self.config, self.crf, linhas.append, conexao=(store, Meta()))
        return codigo, "\n".join(linhas), store

    def planilha(self):
        arquivos = list((self.pasta / "preencher_crf").glob("crf_teste_ensaio_*.csv"))
        self.assertEqual(len(arquivos), 1)
        with open(str(arquivos[0]), encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f, delimiter=";"))

class TesteEnsaio(_ComCRF):
    def test_mostra_e_grava_o_que_preencheria_sem_alterar_a_crf(self):
        codigo, texto, store = self.rodar()
        self.assertEqual(codigo, 0, texto)
        self.assertEqual(self.crf.read_bytes(), self.original)
        self.assertIn("Drawing Code vai na coluna H", texto)
        self.assertIn("linha 9: H-1000 | 3D rev C (classe 687) | Description: BRACKET [CRF vazia] | "
                      "Drawing Code: IN [CRF vazia]", texto)
        self.assertIn("linha 10: H-2000 | desenho rev NC (classe 684) | Description: suporte [igual] | "
                      "Drawing Code: KL [igual]", texto)
        self.assertIn("linha 11: H-3000 | sem revisao liberada", texto)
        self.assertIn("linha 12: CF-0001 | outro documento rev A (classe 258) | Description: ACABAMENTO", texto)
        self.assertIn("fora do ciclo", texto)
        self.assertIn("linha 13: H-4000 | PN nao achado", texto)
        self.assertIn("ENSAIO", texto)
        planilha = self.planilha()
        self.assertEqual([l["Linha CRF"] for l in planilha], ["9", "10", "11", "12", "13"])
        primeira = planilha[0]
        self.assertEqual((primeira["Description SmarTeam"], primeira["Drawing Code SmarTeam"], primeira["Codigo DC"],
                          primeira["Nomenclature SmarTeam"], primeira["CN_DRAWING_CODE1"]),
                         ("BRACKET", "IN", "2", "BRKT", "0"))

    def test_so_select_em_lotes_e_coluna_conferida_antes(self):
        _, _, store = self.rodar()
        self.assertTrue(all(s.startswith("SELECT ") for s in store.sql))
        pesquisas = [s for s in store.sql if "CN_PART_NUMBER IN" in s]
        self.assertEqual(len(pesquisas), 3)   # 5 PNs, lote de 2
        self.assertEqual(store.sql[0], "SELECT * FROM TN_DOCUMENTATION WHERE ROWNUM <= 1")
        self.assertIn("SELECT OBJECT_ID, CN_DRAWING_CODE FROM TN_CATIA_PART WHERE OBJECT_ID IN (12)", store.sql)
        self.assertNotIn("PAR_REVISION", pesquisas[0])   # so as colunas que usa

    def test_subclasse_sem_a_coluna_fica_sem_drawing_code(self):
        tabelas = dict(TABELAS)
        tabelas["TN_CATIA_PART"] = (["OBJECT_ID", "OUTRA"], [])
        codigo, texto, _ = self.rodar(Store(tabelas))
        self.assertEqual(codigo, 0, texto)
        self.assertIn("TN_CATIA_PART sem OBJECT_ID ou CN_DRAWING_CODE: colunas OBJECT_ID, OUTRA", texto)
        self.assertIn("linha 9: H-1000 | 3D rev C (classe 687) | Description: BRACKET [CRF vazia] | "
                      "Drawing Code: - [sem dado no SmarTeam]", texto)

    def test_chave_que_nao_acha_nada_avisa(self):
        tabelas = dict(TABELAS)
        tabelas["TN_CATIA_PART"] = (["OBJECT_ID", "CN_DRAWING_CODE"], [])
        _, texto, _ = self.rodar(Store(tabelas))
        self.assertIn("OBJECT_ID pode nao ser a chave de TN_CATIA_PART", texto)

    def test_para_de_consultar_depois_de_poucas_falhas_de_sql(self):
        store = Store(erro_sql="ORA-01031: insufficient privileges")
        codigo, texto, _ = self.rodar(store)
        self.assertEqual(codigo, 1)
        self.assertEqual(len(store.sql), 1)   # sem colunas de TN_DOCUMENTATION, nao pesquisa
        self.assertIn("pesquisa cancelada", texto)
        tabelas = dict(TABELAS)
        tabelas["TN_DOCUMENTATION"] = (TABELAS["TN_DOCUMENTATION"][0], DOCUMENTOS)
        store = Store(tabelas)
        original_run = Consulta.Run

        def falha_na_pesquisa(consulta):
            if "IN (" in consulta.SelectStatement:
                consulta.store.sql.append(consulta.SelectStatement)
                raise RuntimeError("ORA-00933")
            original_run(consulta)
        Consulta.Run = falha_na_pesquisa
        try:
            codigo, texto, _ = self.rodar(store, Config({"PREENCHER_LOTE": "1"}, raiz=self.pasta))
        finally:
            Consulta.Run = original_run
        self.assertEqual(codigo, 1)
        self.assertEqual(len([s for s in store.sql if "IN (" in s]), 3)   # 5 lotes, para na terceira falha
        self.assertIn("nao pesquisado", texto)

    def test_crf_sem_coluna_de_drawing_code_mostra_o_cabecalho(self):
        cabecalho = list(CABECALHO)
        cabecalho[7] = "MATERIAL CODE"
        with open(str(self.crf), "w", encoding="utf-8", newline="") as f:
            csv.writer(f, delimiter=";").writerows(grade(LINHAS, cabecalho))
        codigo, texto, _ = self.rodar()
        self.assertEqual(codigo, 0, texto)
        self.assertIn("A CRF NAO tem coluna de Drawing Code", texto)
        self.assertIn("D=AFFECTED P/N", texto)
        self.assertEqual(self.planilha()[0]["Drawing Code"], "")

    def test_pn_com_caractere_estranho_nao_vai_para_o_sql(self):
        linhas = LINHAS + [linha_crf("H-5000';DROP", "NC", "REVISION", "A")]
        with open(str(self.crf), "w", encoding="utf-8", newline="") as f:
            csv.writer(f, delimiter=";").writerows(grade(linhas))
        config = Config({"PREENCHER_LOTE": "2", "CRF_PN_REGEX": r"^.{1,60}$"}, raiz=self.pasta)
        codigo, texto, store = self.rodar(config=config)
        self.assertEqual(codigo, 1)
        self.assertFalse(any("DROP" in s for s in store.sql))
        self.assertIn("nao pesquisado", texto)


class Celula(object):
    def __init__(self, livro, chave):
        self.livro, self.chave = livro, chave

    @property
    def Value(self):
        return self.livro.celulas.get(self.chave)

    @Value.setter
    def Value(self, valor):
        if self.livro.somente_leitura:
            raise RuntimeError("somente leitura")
        self.livro.escritas.append(valor)
        self.livro.celulas[self.chave] = valor[1:] if valor.startswith("'") else valor   # Excel guarda sem o '


class Aba(object):
    def __init__(self, livro, nome):
        self.livro, self.Name = livro, nome

    def Cells(self, linha, coluna):
        return Celula(self.livro, (linha, coluna))


class Livro(object):
    def __init__(self, excel, caminho, somente_leitura):
        self.excel, self.caminho, self.somente_leitura = excel, caminho, somente_leitura
        self.celulas = dict(excel.disco.get(caminho, {}))
        self.escritas = excel.escritas
        abas = [Aba(self, "General Info"), Aba(self, "design impact")]
        self.Worksheets = SimpleNamespace(Count=len(abas), Item=lambda i: abas[i - 1])

    def Save(self):
        if not self.excel.save_nao_grava:
            self.excel.disco[self.caminho] = dict(self.celulas)

    def Close(self, salvar):
        self.excel.fechados += 1


class Excel(object):
    """Excel falso: o que o Save grava fica em `disco` (por caminho); Close(False) descarta o resto."""

    def __init__(self, save_nao_grava=False):
        self.disco, self.escritas, self.abertos, self.fechados = {}, [], [], 0
        self.save_nao_grava, self.saiu = save_nao_grava, False
        self.Workbooks = SimpleNamespace(Open=self._abrir)

    def _abrir(self, caminho, atualizar_vinculos, somente_leitura):
        self.abertos.append((caminho, somente_leitura, self.DisplayAlerts))
        return Livro(self, caminho, somente_leitura)

    def Quit(self):
        self.saiu = True


class TesteCopiaPreenchida(_ComCRF):
    def resultado(self):
        return preencher.ensaiar(self.config, self.crf, None, conexao=(Store(), Meta()))

    def test_valores_so_nas_celulas_vazias_e_com_dado(self):
        resultado = self.resultado()
        self.assertEqual(preencher.valores_a_gravar(resultado),
                         [(9, 16, "BRACKET"), (9, 7, "IN"), (12, 16, "ACABAMENTO")])
        self.assertEqual(preencher.valores_a_gravar(resultado, fora_do_ciclo=False), [(9, 16, "BRACKET"), (9, 7, "IN")])
        resultado.linhas[1].descricao, resultado.linhas[1].situacao_descricao = "SUPORTE NOVO", preencher.DIFERENTE
        self.assertNotIn((10, 16, "SUPORTE NOVO"), preencher.valores_a_gravar(resultado))
        self.assertIn((10, 16, "SUPORTE NOVO"), preencher.valores_a_gravar(resultado, sobrescrever=True))

    def test_grava_so_a_copia_e_confere(self):
        resultado = self.resultado()
        excel = Excel()
        valores = preencher.valores_a_gravar(resultado) + [(13, 7, "0012")]
        copia = preencher.gravar_copia(self.config, resultado, valores, None, abrir_excel=lambda: excel)
        self.assertEqual(self.crf.read_bytes(), self.original)
        self.assertEqual(copia.parent, self.pasta / "preencher_crf")
        self.assertTrue(copia.name.startswith("crf_teste_preenchida_") and copia.suffix == ".csv")
        self.assertTrue(copia.exists())
        self.assertNotIn(str(self.crf), [c for c, _, _ in excel.abertos])   # o original nunca e aberto
        self.assertEqual([(ro, alertas) for _, ro, alertas in excel.abertos], [(False, False), (True, False)])
        self.assertEqual(excel.disco[str(copia)], {(9, 17): "BRACKET", (9, 8): "IN", (12, 17): "ACABAMENTO",
                                                   (13, 8): "0012"})
        self.assertIn("'0012", excel.escritas)   # numero entra como texto
        self.assertTrue(excel.saiu)

    def test_save_que_nao_grava_e_pego_e_a_copia_some(self):
        resultado = self.resultado()
        excel = Excel(save_nao_grava=True)
        with self.assertRaisesRegex(preencher.ErroCicloPN, r"nao ficou com 3 celula\(s\), ex\.: Q9"):
            preencher.gravar_copia(self.config, resultado, preencher.valores_a_gravar(resultado), None,
                                   abrir_excel=lambda: excel)
        self.assertEqual(list((self.pasta / "preencher_crf").glob("*_preenchida_*")), [])
        self.assertTrue(excel.saiu)

    def test_erro_do_excel_vira_erro_claro_e_nada_para_gravar_e_recusado(self):
        resultado = self.resultado()

        def excel_quebrado():
            raise RuntimeError("Excel nao abriu")
        with self.assertRaisesRegex(preencher.ErroCicloPN, "Excel nao abriu"):
            preencher.gravar_copia(self.config, resultado, [(9, 16, "X")], None, abrir_excel=excel_quebrado)
        self.assertEqual(list((self.pasta / "preencher_crf").glob("*_preenchida_*")), [])
        with self.assertRaisesRegex(preencher.ErroCicloPN, "nada para preencher"):
            preencher.gravar_copia(self.config, resultado, [], None, abrir_excel=lambda: Excel())


if __name__ == "__main__":
    unittest.main()
