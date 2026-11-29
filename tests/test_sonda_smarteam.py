"""Sonda do SmarTeam (Fase 0, passo 2) com objetos falsos: so leitura, cada erro aparece e a sonda segue."""
import os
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
    return SimpleNamespace(Name=nome, ReferencedClassId=referencia)


CLASSE_DOC = SimpleNamespace(Name="CATIA Part", ClassId=10, ExternalName="Peca CATIA", ClassType=2,
                             TableName="TDM_DOC", SuperClassId=5, RevisionManaged=True, FileManaged=True,
                             Attributes=Colecao([atributo("PART_NUMBER"), atributo("REVISION"),
                                                 atributo("STATE", referencia=99), atributo("VAZIO")]))
CLASSE_LOOKUP = SimpleNamespace(Name="States", ClassId=99, ExternalName="Estados", ClassType=5)


class Objeto(object):
    def __init__(self, pn, rev, object_id, pais=()):
        self.ClassId, self.ObjectId, self.SmClass = 10, object_id, CLASSE_DOC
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
    """So acha quando a pasta vem com a barra no fim (testa a segunda tentativa)."""

    def __init__(self, achados):
        self.achados, self.FileName, self.Directory, self.ResultObjects = achados, "", "", None

    def Execute(self):
        self.ResultObjects = Colecao(self.achados if self.Directory.endswith("\\") else [])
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
    def __init__(self, achados):
        self.achados, self.sql = achados, []

    def NewSearchObjectsByReferencedFile(self):
        return Busca(self.achados)

    def GetSmLookUp(self, classe, item):
        return SimpleNamespace(DisplayName="Released" if (classe, item) == (99, 3) else "?")

    def NewQueryDefinition(self):
        return object()

    def NewQuery(self):
        raise RuntimeError("consulta nao suportada aqui")

    def NewSimpleQuery(self):
        return SimpleQuery(self)

    def ObjectsFromData(self, registros, desconectar):
        return Colecao(self.achados)


META = SimpleNamespace(SmAllClasses=Colecao([CLASSE_DOC, CLASSE_LOOKUP]),
                       StatesForClass=lambda classe: Colecao([SimpleNamespace(Id=3, Name="Released")]))
SESSAO = SimpleNamespace(NewSmStrings=lambda: object())


class TesteSonda(unittest.TestCase):
    def test_itens_base_zero_ou_um(self):
        self.assertEqual(sonda.itens(Colecao(["a", "b"])), ["a", "b"])
        self.assertEqual(sonda.itens(Colecao(["a", "b"], base=1)), ["a", "b"])
        self.assertEqual(sonda.itens(Colecao(["a", "b", "c"]), limite=2), ["a", "b"])
        self.assertEqual(sonda.itens(object()), [])

    def test_classes_sem_lookups(self):
        linhas = []
        sonda.listar_classes(META, linhas.append)
        self.assertEqual(linhas[0], "Classes do banco: 2")
        self.assertIn("classe 10 | CATIA Part | externo Peca CATIA | subclasse | tabela TDM_DOC", linhas[1])
        self.assertNotIn("States", "\n".join(linhas[1:-1]))
        self.assertIn("1 lookup", linhas[-1])

    def test_arquivo_completo(self):
        assembly = Objeto("A-9", "B", 50)
        peca = Objeto("H-1", "A", 7, pais=[assembly])
        store = Store([peca])
        linhas = []
        achou = sonda.sondar_arquivo(SESSAO, store, META, Path("C:\\Work\\H-1.CATPart"), linhas.append)
        texto = "\n".join(linhas)
        self.assertTrue(achou)
        self.assertIn("pasta [C:\\Work]): Execute devolveu True | 0 objeto(s)", texto)
        self.assertIn("pasta [C:\\Work\\]): Execute devolveu True | 1 objeto(s)", texto)
        self.assertIn("objeto CATIA Part (10) | id 7 | H-1 | A", texto)
        self.assertIn("STATE = 3 (Released)", texto)
        self.assertNotIn("VAZIO", texto)
        self.assertIn("atributo(s) com o PN H-1: PART_NUMBER", texto)
        self.assertIn("revisoes: 2", texto)
        self.assertIn("onde e usado (pais): 1", texto)
        self.assertIn("CATIA Part (10) | id 50 | A-9 | B", texto)
        self.assertIn("RetrieveChildren falhou: sem filhos para peca", texto)
        self.assertIn("consulta NewQuery PART_NUMBER=H-1 falhou: consulta nao suportada aqui", texto)
        self.assertEqual(store.sql, ["SELECT * FROM TDM_DOC WHERE PART_NUMBER = 'H-1'"])

    def test_arquivo_sem_objeto(self):
        linhas = []
        achou = sonda.sondar_arquivo(SESSAO, Store([]), META, Path("C:\\Work\\X.CATPart"), linhas.append)
        self.assertFalse(achou)
        self.assertIn("  nenhum objeto do SmarTeam referencia este arquivo", linhas)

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
