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


CLASSE_PECA = SimpleNamespace(Name="CATIA Part", ClassId=687, ExternalName="Peca CATIA", ClassType=2,
                              TableName="TN_CATIA_PART", SuperClassId=5, RevisionManaged=True, FileManaged=True,
                              Attributes=Colecao([atributo("CN_PART_NUMBER"), atributo("REVISION"),
                                                  atributo("STATE", referencia=99), atributo("VAZIO")]))
CLASSE_LOOKUP = SimpleNamespace(Name="States", ClassId=99, ExternalName="Estados", ClassType=5)
class ClasseQueAbreJanela(object):
    """Imita classe de lookup do SmarTeam real: ler Attributes abre janela de erro (ORA-00904)."""
    Name, ClassId, ExternalName, ClassType = "Flow Node", 274, "Flow Node", 1
    leituras = 0

    @property
    def Attributes(self):
        ClasseQueAbreJanela.leituras += 1
        raise RuntimeError("ORA-00904: VALUE_ORDER: invalid identifier")


CLASSE_FLUXO = ClasseQueAbreJanela()


class Objeto(object):
    def __init__(self, pn, rev, object_id, pais=()):
        self.ClassId, self.ObjectId, self.SmClass = 687, object_id, CLASSE_PECA
        self.valores = {"CN_PART_NUMBER": pn, "REVISION": rev, "STATE": 3, "VAZIO": " "}
        self.pais = list(pais)

    def Value(self, nome):
        return self.valores[nome]

    def PrimaryAttributesAsString(self, separador):
        return separador.join([self.valores["CN_PART_NUMBER"], self.valores["REVISION"]])

    def AddAllAttributes(self):
        return None

    def RetrieveAttributes(self):
        return None

    def RetrieveLockStatus(self):
        return SimpleNamespace(IsLocked=False, LockedBy="", LockOperation=0, LockDate=None)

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


class Registros(object):
    """Imita a lista de registros do SmarTeam: RecordCount e Value(coluna, linha); sem ValueAsString."""

    def __init__(self, linhas):
        self.linhas = linhas

    @property
    def RecordCount(self):
        return len(self.linhas)

    def Value(self, coluna, linha):
        return self.linhas[linha][coluna]


class SimpleQuery(object):
    def __init__(self, store):
        self.store, self.SelectStatement = store, ""

    def Run(self):
        self.store.modo = getattr(self, "RunQueryMode", None)
        self.store.sql.append(self.SelectStatement)
        if self.store.erro_sql:
            raise RuntimeError(self.store.erro_sql)

    @property
    def QueryResult(self):
        return Registros(self.store.linhas)


class Store(object):
    def __init__(self, objetos, erro_sql=None):
        self.objetos = {o.ObjectId: o for o in objetos}
        self.linhas = [{"CLASS_ID": o.ClassId, "OBJECT_ID": o.ObjectId, "TDM_ID": "SJ_CATPRT-1",
                        "CN_PART_NUMBER": o.valores["CN_PART_NUMBER"], "REVISION": o.valores["REVISION"],
                        "STATE": 3, "PHASE": 1, "FILE_NAME": "x.CATPart"} for o in objetos]
        self.sql, self.erro_sql = [], erro_sql

    def NewSimpleQuery(self):
        return SimpleQuery(self)

    def RetrieveObject(self, classe, objeto):
        return self.objetos[objeto]

    def ObjectsFromData(self, registros, desconectar):
        return Colecao([])

    lookups = 0

    def GetSmLookUp(self, classe, item):
        Store.lookups += 1   # no SmarTeam real cada chamada abriu janela de erro (ORA-00904)
        raise RuntimeError("ORA-00904: VALUE_ORDER: invalid identifier")

    def NewQueryDefinition(self):
        return object()


META = SimpleNamespace(SmAllClasses=Colecao([CLASSE_PECA, CLASSE_LOOKUP, CLASSE_FLUXO]),
                       SmIntegrations=Colecao([SimpleNamespace(Name="CATIA V5"), SimpleNamespace(Name="SolidWorks")]),
                       StatesForClass=lambda classe: (_ for _ in ()).throw(AssertionError("abre janela")))
SESSAO = SimpleNamespace(NewSmStrings=lambda: object())
PECA = Path("C:\\Work\\H-1.CATPart")


def objeto_com_tipo(nome_tipo, *metodos):
    funcoes = [((m, "Objects"), 1) for m in metodos]
    info = SimpleNamespace(GetTypeAttr=lambda: SimpleNamespace(cFuncs=len(funcoes), cVars=0),
                           GetFuncDesc=lambda i: SimpleNamespace(memid=i, invkind=1),
                           GetNames=lambda m: funcoes[m][0], GetDocumentation=lambda m: (nome_tipo,),
                           GetContainingTypeLib=lambda: (_ for _ in ()).throw(RuntimeError("sem biblioteca")))
    return SimpleNamespace(_oleobj_=SimpleNamespace(GetTypeInfo=lambda: info))


class TesteSonda(unittest.TestCase):
    def test_itens_base_zero_ou_um(self):
        self.assertEqual(sonda.itens(Colecao(["a", "b"])), ["a", "b"])
        self.assertEqual(sonda.itens(Colecao(["a", "b"], base=1)), ["a", "b"])
        self.assertEqual(sonda.itens(Colecao(["a", "b", "c"]), limite=2), ["a", "b"])
        self.assertEqual(sonda.itens(object()), [])

    def test_classes_do_ciclo_no_relatorio_e_todas_no_arquivo(self):
        linhas = []
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "classes.txt"
            sonda.listar_classes(META, linhas.append, arquivo)
            todas = arquivo.read_text(encoding="utf-8")
        self.assertIn("Flow Node", todas)
        self.assertEqual(ClasseQueAbreJanela.leituras, 0)   # cada leitura abriria uma janela de erro
        self.assertIn("atributos: CN_PART_NUMBER [None], REVISION [None], STATE [None] ->99", todas)
        texto = "\n".join(linhas)
        self.assertIn("Classes do banco: 3", texto)
        self.assertIn("classe 687 | CATIA Part | externo Peca CATIA | subclasse | tabela TN_CATIA_PART", texto)
        self.assertNotIn("Flow Node", texto)

    def test_por_padrao_nao_le_os_campos_do_documento(self):
        linhas = []
        with unittest.mock.patch.object(sonda, "sondar_objeto", side_effect=AssertionError("abre janelas")):
            achou = sonda.sondar_arquivo(SESSAO, Store([Objeto("H-1", "A", 7)]), META, PECA, linhas.append, {})
        self.assertTrue(achou)
        self.assertIn("leitura dos campos do documento desligada", "\n".join(linhas))

    @unittest.mock.patch.object(sonda, "SONDAR_OBJETO", True)
    def test_acha_pelo_part_number_e_sonda_o_objeto(self):
        assembly = Objeto("A-9", "B", 50)
        peca = Objeto("H-1", "A", 7, pais=[assembly])
        store = Store([peca])
        linhas = []
        achou = sonda.sondar_arquivo(SESSAO, store, META, PECA, linhas.append, {})
        texto = "\n".join(linhas)
        self.assertTrue(achou)
        self.assertEqual(store.modo, 1)   # rqmDirect
        self.assertEqual(store.sql, ["SELECT CLASS_ID, OBJECT_ID, TDM_ID, CN_PART_NUMBER, REVISION, STATE, PHASE, "
                                     "FILE_NAME FROM TN_DOCUMENTATION WHERE CN_PART_NUMBER = 'H-1'"])
        self.assertIn("leitura de registro por ValueAsString(coluna, linha) falhou", texto)
        self.assertIn("registros lidos por Value(coluna, linha)", texto)
        self.assertIn("1 documento(s) com o PN H-1", texto)
        self.assertIn("CLASS_ID=687 | OBJECT_ID=7 | TDM_ID=SJ_CATPRT-1 | CN_PART_NUMBER=H-1 | REVISION=A", texto)
        self.assertIn("objeto CATIA Part (687) | id 7 | H-1 | A", texto)
        self.assertIn("STATE = 3 (->lista 99)", texto)
        self.assertEqual(Store.lookups, 0)
        self.assertNotIn("StatesForClass", texto)
        for etapa in ("etapa: pesquisa", "etapa: objeto", "etapa: revisoes", "etapa: ligacoes"):
            self.assertIn(etapa, texto)
        self.assertNotIn("VAZIO", texto)
        self.assertIn("revisoes: 2", texto)
        self.assertIn("onde e usado (pais): 1", texto)
        self.assertIn("CATIA Part (687) | id 50 | A-9 | B", texto)
        self.assertIn("RetrieveChildren falhou: sem filhos para peca", texto)

    def test_leitor_que_funcionou_e_reusado(self):
        estado, linhas = {}, []
        store = Store([Objeto("H-1", "A", 7)])
        sonda.pesquisar_pn(store, "H-1", linhas.append, estado)
        sonda.pesquisar_pn(store, "H-1", linhas.append, estado)
        self.assertEqual(estado["leitor"], "Value")
        self.assertEqual(sum("ValueAsString" in l for l in linhas), 1)
        self.assertEqual(sum("membros do resultado" in l for l in linhas), 1)

    def test_depois_do_primeiro_select_com_erro_nao_tenta_outro(self):
        store = Store([], erro_sql="coluna invalida")
        estado, linhas = {}, []
        self.assertFalse(sonda.sondar_arquivo(SESSAO, store, META, PECA, linhas.append, estado))
        self.assertFalse(sonda.sondar_arquivo(SESSAO, store, META, Path("C:\\Work\\H-2.CATPart"), linhas.append, estado))
        texto = "\n".join(linhas)
        self.assertEqual(len(store.sql), 1)
        self.assertIn("falhou: coluna invalida", texto)
        self.assertIn("SELECT pulado", texto)
        self.assertIn("NAO achei documento com o PN H-2", texto)

    def test_componentes_criados_no_smarteam_e_integracao_do_catia(self):
        ciclo = objeto_com_tipo("ISmLifeCycleManager", "CheckIn", "NewRelease")
        especifica = objeto_com_tipo("ISmCatiaIntegration", "SaveAs")

        def criar(progid, local):
            if progid == "SmartMassLifeCycleOperation.SmLifeCycleManager":
                return ciclo
            raise RuntimeError("nao criado")
        integracao = objeto_com_tipo("ISmIntegrationStore", "Init")
        integracao.SpecificIntegrationStore = lambda nome: especifica
        app = SimpleNamespace(GetIntegrationTools=lambda s: integracao)
        sessao = SimpleNamespace(Engine=SimpleNamespace(CreateObject=criar))
        linhas = []
        sonda.componentes_de_operacao(app, sessao, META, linhas.append)
        texto = "\n".join(linhas)
        self.assertIn("Engine.CreateObject(SmartMassLifeCycleOperation.SmLifeCycleManager) [ISmLifeCycleManager] (2): "
                      "CheckIn(Objects) [metodo], NewRelease(Objects) [metodo]", texto)
        self.assertIn("Engine.CreateObject(SmarTeam.Std.DesignCopy.SmDesignCopy) falhou: nao criado", texto)
        self.assertIn("integracoes registradas: CATIA V5, SolidWorks", texto)
        self.assertIn("SpecificIntegrationStore(CATIA V5) [ISmCatiaIntegration] (1): SaveAs(Objects) [metodo]", texto)
        self.assertNotIn("SpecificIntegrationStore(SolidWorks)", texto)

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


class RegistrosComColunas(object):
    """Lista de registros com HeaderCount/HeaderName e ValueAsString, como o ISmRecordList real."""

    def __init__(self, linhas):
        self.linhas = linhas
        self.colunas = list(linhas[0].keys()) if linhas else ["OBJECT_ID1", "OBJECT_ID2", "CLASS_ID1"]

    @property
    def RecordCount(self):
        return len(self.linhas)

    @property
    def HeaderCount(self):
        return len(self.colunas)

    def HeaderName(self, i):
        return self.colunas[i]

    def ValueAsString(self, coluna, linha):
        return str(self.linhas[linha][coluna])


class StoreSql(object):
    """Responde SELECTs por pedaco do texto; o que nao conhece da erro (como o banco)."""

    def __init__(self, respostas):
        self.respostas, self.sql = respostas, []

    def NewSimpleQuery(self):
        store = self

        class Consulta(object):
            SelectStatement = ""

            def Run(self):
                store.sql.append(self.SelectStatement)
                for pedaco, linhas in store.respostas:
                    if pedaco in self.SelectStatement:
                        self.QueryResult = RegistrosComColunas(linhas)
                        return
                raise RuntimeError("ORA-00942: table or view does not exist")
        return Consulta()


class TesteListasELigacoes(unittest.TestCase):
    def test_listas_de_estado_pela_tabela_da_classe(self):
        meta = SimpleNamespace(SmClass=lambda c: SimpleNamespace(TableName={16392: "TN_STATES", 16393: "TN_PHASES"}[c]))
        store = StoreSql([("TN_STATES", [{"ID": 3, "NAME": "Released"}, {"ID": 1, "NAME": "Checked In"}]),
                          ("TN_PHASES", [{"ID": 8, "NAME": "Production Release"}])])
        linhas = []
        sonda.sondar_listas(meta, store, linhas.append, {})
        texto = "\n".join(linhas)
        self.assertIn("lista de STATE (classe 16392, tabela TN_STATES): 2 linha(s)", texto)
        self.assertIn("ID=3 | NAME=Released", texto)
        self.assertIn("ID=8 | NAME=Production Release", texto)
        self.assertEqual(store.sql[0], "SELECT * FROM TN_STATES")

    def test_ligacoes_por_coluna_object_id(self):
        store = StoreSql([("DOCUMEN_TREE WHERE ROWNUM", [{"OBJECT_ID1": 99, "OBJECT_ID2": 7, "CLASS_ID1": 688}]),
                          ("DOCUMEN_TREE WHERE OBJECT_ID2 = 7", [{"OBJECT_ID1": 99, "OBJECT_ID2": 7, "CLASS_ID1": 688}]),
                          ("DOCUMEN_TREE WHERE OBJECT_ID1 = 7", [])])
        linhas, estado = [], {}
        sonda.sondar_ligacoes(store, [(7, "P-1 rev C (3D)"), (7, "repetido")], linhas.append, estado)
        texto = "\n".join(linhas)
        self.assertIn("tabela DOCUMEN_TREE: colunas OBJECT_ID1, OBJECT_ID2, CLASS_ID1", texto)
        self.assertIn("DOCUMEN_TREE.OBJECT_ID2 = 7 (P-1 rev C (3D)): 1 linha(s)", texto)
        self.assertIn("OBJECT_ID1=99 | OBJECT_ID2=7 | CLASS_ID1=688", texto)
        self.assertNotIn("repetido", texto)
        # as tabelas que nao existem falham; depois de 3 falhas para de tentar
        self.assertEqual(estado["falhas_sql_extra"], 3)
        self.assertIn("SELECT pulado (ja falharam 3)", texto)

    def test_resumo_do_pn_no_relatorio(self):
        estado, linhas = {}, []
        sonda.sondar_arquivo(SESSAO, Store([Objeto("H-1", "A", 7)]), META, PECA, linhas.append, estado)
        texto = "\n".join(linhas)
        self.assertIn("o que o ciclo entende deste PN", texto)
        self.assertIn("3D liberado mais recente: rev A (id 7, SJ_CATPRT-1, x.CATPart) | em andamento: nada", texto)
        self.assertIn("2D liberado mais recente: NENHUM", texto)
        self.assertEqual(estado["ids_ligacao"], [(7, "H-1 rev A (3D)")])


if __name__ == "__main__":
    unittest.main()
