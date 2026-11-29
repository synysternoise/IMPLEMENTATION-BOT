"""Sonda do SmarTeam (Fase 0, passo 2) com objetos falsos: so leitura, cada erro aparece e a sonda segue."""
import os
import tempfile
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace

from ciclopn import sonda_smarteam as sonda


class Colecao(object):
    def __init__(self, itens, base=0):
        self.itens, self.base = list(itens), base

    @property
    def Count(self):
        return len(self.itens)

    def Item(self, i):
        if not self.base <= i < self.base + len(self.itens):
            raise IndexError(i)
        return self.itens[i - self.base]


def atributo(nome, referencia=0):
    return SimpleNamespace(Name=nome, ExternalName=None, ReferencedClassId=referencia)


CLASSE_DOC = SimpleNamespace(Name="CATIA Part", ClassId=687, ExternalName="Peca CATIA", ClassType=2,
                             TableName="TN_CATIA_PART", SuperClassId=5, RevisionManaged=True, FileManaged=True,
                             PrimaryIdentifier="PART_NUMBER",
                             Attributes=Colecao([atributo("PART_NUMBER"), atributo("REVISION"),
                                                 atributo("STATE", referencia=99), atributo("VAZIO")]))
CLASSE_LOOKUP = SimpleNamespace(Name="States", ClassId=99, ExternalName="Estados", ClassType=5)
CLASSE_FLUXO = SimpleNamespace(Name="Flow Node", ClassId=274, ExternalName="Flow Node", ClassType=1)


class Objeto(object):
    def __init__(self, pn, rev, object_id, pais=()):
        self.ClassId, self.ObjectId, self.SmClass = 687, object_id, CLASSE_DOC
        self.valores = {"PART_NUMBER": pn, "REVISION": rev, "STATE": 3, "VAZIO": " "}
        self.pais = list(pais)

    def Value(self, nome):
        return self.valores[nome]

    def PrimaryAttributesAsString(self, separador):
        return separador.join([self.valores["PART_NUMBER"], self.valores["REVISION"]])

    def AddAllAttributes(self):
        return None

    def RetrieveAttributes(self):
        return None

    def RetrieveLockStatus(self):
        return SimpleNamespace(IsLocked=False, LockedBy="", LockOperation=0, LockDate=None)

    def RetrievePrimaryIdentity(self):
        return "H-1"

    def RetrieveAllRevisions(self, atributos):
        return Colecao([Objeto("H-1", "NC", 1), self])

    def RetrieveLastRevisionObject(self, filtro):
        return self

    def RetrieveParents(self, definicao):
        return Colecao(self.pais)

    def RetrieveChildren(self, definicao):
        raise RuntimeError("sem filhos para peca")

    def RetrieveRelations(self, definicao):
        return Colecao([])

    def RetrieveDependencies(self, definicao):
        return Colecao([])

    def RetrieveReverseDependencies(self, definicao):
        return Colecao([])


class Busca(object):
    """So acha quando a classe e informada (testa a segunda tentativa)."""

    def __init__(self, achados):
        self.achados, self.FileName, self.Directory, self.ResultObjects, self.Classes = achados, "", "", None, None

    def Execute(self):
        self.ResultObjects = Colecao(self.achados if self.Classes is not None else [])
        return True


class SimpleQuery(object):
    def __init__(self, store):
        self.store, self.SelectStatement = store, ""

    def Run(self):
        self.store.sql.append(self.SelectStatement)

    @property
    def QueryResult(self):
        return "registros"


class Store(object):
    def __init__(self, achados, por_arquivo=True):
        self.achados, self.sql, self.por_arquivo = achados, [], por_arquivo

    def NewSearchObjectsByReferencedFile(self):
        return Busca(self.achados if self.por_arquivo else [])

    def RetrieveObjectByPrimaryIdentity(self, classe, identidade):
        raise RuntimeError("identidade invalida")

    def GetSmLookUp(self, classe, item):
        return SimpleNamespace(DisplayName="Released" if (classe, item) == (99, 3) else "?")

    def NewQueryDefinition(self):
        return object()

    def NewQuery(self):
        raise RuntimeError("consulta nao suportada aqui")

    def NewSimpleQuery(self):
        return SimpleQuery(self)

    def ObjectsFromData(self, registros, desconectar):
        sql = self.sql[-1] if self.sql else ""
        return Colecao(self.achados if "TN_CATIA_PART WHERE PART_NUMBER" in sql else [])


def _classe(classe_id):
    if classe_id == 687:
        return CLASSE_DOC
    raise RuntimeError("classe {} nao existe aqui".format(classe_id))


META = SimpleNamespace(SmAllClasses=Colecao([CLASSE_DOC, CLASSE_LOOKUP, CLASSE_FLUXO]), SmClass=_classe,
                       NewSmClasses=lambda: SimpleNamespace(Add=lambda i: None),
                       StatesForClass=lambda classe: Colecao([SimpleNamespace(Id=3, Name="Released")]))
SESSAO = SimpleNamespace(NewSmStrings=lambda: object())
PECA = Path("C:\\Work\\H-1.CATPart")


class TesteSonda(unittest.TestCase):
    def test_itens_base_zero_ou_um(self):
        self.assertEqual(sonda.itens(Colecao(["a", "b"])), ["a", "b"])
        self.assertEqual(sonda.itens(Colecao(["a", "b"], base=1)), ["a", "b"])
        self.assertEqual(sonda.itens(Colecao(["a", "b", "c"]), limite=2), ["a", "b"])
        self.assertEqual(sonda.itens(object()), [])

    def test_classes_do_catia_no_relatorio_e_todas_no_arquivo(self):
        linhas = []
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "classes.txt"
            sonda.listar_classes(META, linhas.append, arquivo)
            todas = arquivo.read_text(encoding="utf-8")
        self.assertIn("Flow Node", todas)
        texto = "\n".join(linhas)
        self.assertIn("Classes do banco: 3", texto)
        self.assertIn("classe 687 | CATIA Part | externo Peca CATIA | subclasse | tabela TN_CATIA_PART", texto)
        self.assertNotIn("Flow Node", texto)
        self.assertIn("atributos de CATIA Part (687), identificador primario 'PART_NUMBER': PART_NUMBER [None]", texto)
        self.assertIn("STATE [None] ->99", texto)

    def test_acha_pelo_arquivo_com_a_classe(self):
        assembly = Objeto("A-9", "B", 50)
        peca = Objeto("H-1", "A", 7, pais=[assembly])
        linhas = []
        achou = sonda.sondar_arquivo(SESSAO, Store([peca]), META, PECA, linhas.append)
        texto = "\n".join(linhas)
        self.assertTrue(achou)
        self.assertIn("busca pelo arquivo H-1.CATPart: 0 objeto(s)", texto)
        self.assertIn("busca pelo arquivo H-1.CATPart na classe 687: 1 objeto(s)", texto)
        self.assertIn("objeto CATIA Part (687) | id 7 | H-1 | A", texto)
        self.assertIn("STATE = 3 (Released)", texto)
        self.assertNotIn("VAZIO", texto)
        self.assertIn("atributo(s) que contem o PN H-1: PART_NUMBER", texto)
        self.assertIn("revisoes: 2", texto)
        self.assertIn("onde e usado (pais): 1", texto)
        self.assertIn("CATIA Part (687) | id 50 | A-9 | B", texto)
        self.assertIn("RetrieveChildren falhou: sem filhos para peca", texto)

    def test_acha_pelo_select_quando_a_busca_por_arquivo_falha(self):
        store = Store([Objeto("H-1", "A", 7)], por_arquivo=False)
        linhas = []
        achou = sonda.sondar_arquivo(SESSAO, store, META, PECA, linhas.append)
        texto = "\n".join(linhas)
        self.assertTrue(achou)
        self.assertIn("RetrieveObjectByPrimaryIdentity(687, H-1) falhou: identidade invalida", texto)
        self.assertIn("SELECT [SELECT * FROM TN_CATIA_PART WHERE PART_NUMBER LIKE '%H-1%']: 1 objeto(s)", texto)
        self.assertEqual(store.sql, ["SELECT * FROM TN_CATIA_PART WHERE PART_NUMBER LIKE '%H-1%'"])

    def test_arquivo_sem_objeto(self):
        linhas = []
        achou = sonda.sondar_arquivo(SESSAO, Store([], por_arquivo=False), META, Path("C:\\Work\\X.CATPart"),
                                     linhas.append)
        texto = "\n".join(linhas)
        self.assertFalse(achou)
        self.assertIn("NAO achei o objeto do PN X de nenhuma forma", texto)
        self.assertIn("SELECT * FROM TN_DOCUMENTATION WHERE PART_NUMBER", texto)
        self.assertNotIn("NewQuery", texto)   # abre janela de erro no SmarTeam real (Error 02201)

    def test_nome_do_arquivo_e_o_primeiro_candidato(self):
        classe = SimpleNamespace(Attributes=Colecao([
            SimpleNamespace(Name="TDM_ID", ExternalName="ID"),
            SimpleNamespace(Name="CN_PART_NUMBER", ExternalName="Part Number"),
            SimpleNamespace(Name="DESCRIPTION", ExternalName="Description"),
            SimpleNamespace(Name="FILE_NAME", ExternalName="File Name"),
            SimpleNamespace(Name="CN_PN", ExternalName="P/N")]))
        self.assertEqual(sonda.atributos_candidatos(classe), ["FILE_NAME", "CN_PART_NUMBER", "CN_PN"])

    def test_depois_do_primeiro_select_com_erro_nao_tenta_outro(self):
        class StoreSqlRuim(Store):
            def NewSimpleQuery(self):
                store = self

                class Ruim(SimpleQuery):
                    def Run(self):
                        store.sql.append(self.SelectStatement)
                        raise RuntimeError("coluna invalida")
                return Ruim(self)
        store = StoreSqlRuim([], por_arquivo=False)
        estado, linhas = {}, []
        sonda.sondar_arquivo(SESSAO, store, META, PECA, linhas.append, estado)
        sonda.sondar_arquivo(SESSAO, store, META, Path("C:\\Work\\H-2.CATPart"), linhas.append, estado)
        self.assertEqual(len(store.sql), 1)
        self.assertTrue(estado["sql_falhou"])
        self.assertIn("SELECT pulado", "\n".join(linhas))

    def test_componentes_de_operacao_so_le_os_nomes(self):
        def sem_biblioteca():
            raise RuntimeError("sem biblioteca de tipos")
        info = SimpleNamespace(GetTypeAttr=lambda: SimpleNamespace(cFuncs=1, cVars=0),
                               GetFuncDesc=lambda i: SimpleNamespace(memid=0, invkind=1),
                               GetNames=lambda m: ("CheckIn", "Objects"),
                               GetDocumentation=lambda m: ("ISmIntegration",),
                               GetContainingTypeLib=sem_biblioteca)
        integracao = SimpleNamespace(_oleobj_=SimpleNamespace(GetTypeInfo=lambda: info))
        app = SimpleNamespace(GetIntegrationTools=lambda sessao: integracao)
        linhas = []
        with unittest.mock.patch("win32com.client.Dispatch", side_effect=RuntimeError("classe nao registrada")):
            sonda.componentes_de_operacao(app, SESSAO, linhas.append)
        texto = "\n".join(linhas)
        self.assertIn("GetIntegrationTools [ISmIntegration] (1): CheckIn(Objects) [metodo]", texto)
        self.assertIn("SmartMassLifeCycleOperation.SmLifeCycleManager falhou: classe nao registrada", texto)

    def test_exemplos_sao_os_abertos_do_work(self):
        work = "C:\\Users\\teste\\SmarTeam\\Work"
        nomes = ["C:\\Program Files\\B32\\startup\\Amostra.CATPart", work + "\\D-1.CATDrawing",
                 work + "\\P-1.CATPart", work + "\\P-2.CATPart", work + "\\M-1.CATProduct"]
        docs = SimpleNamespace(Count=len(nomes), Item=lambda i: SimpleNamespace(FullName=nomes[i - 1]))
        linhas = []
        with unittest.mock.patch.dict(os.environ, {"USERPROFILE": "C:\\Users\\teste"}), \
                unittest.mock.patch("ciclopn.catia.com.conectar_catia", return_value=SimpleNamespace(Documents=docs)):
            escolhidos = sonda.arquivos_de_exemplo(linhas.append)
        self.assertEqual(escolhidos, [work + "\\P-1.CATPart", work + "\\M-1.CATProduct", work + "\\D-1.CATDrawing"])


if __name__ == "__main__":
    unittest.main()
