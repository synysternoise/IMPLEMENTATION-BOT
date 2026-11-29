"""Diagnostico (Fase 0): sessao do SmarTeam, membros dos objetos COM e lista de documentos (sem COM real)."""
import unittest
import unittest.mock
from types import SimpleNamespace

from ciclopn import diagnostico


class Sessao(object):
    UserName = "usuario.teste"


class MotorComSessionsMetodo(object):
    """Como no SmarTeam da empresa: Engine.Sessions e metodo, nao colecao."""

    def Sessions(self, indice=None):
        if indice == 0:
            return Sessao()
        raise RuntimeError("indice invalido")


class TesteSessao(unittest.TestCase):
    def test_sessions_como_metodo(self):
        sessao, tentativas = diagnostico.pegar_sessao(MotorComSessionsMetodo())
        self.assertIsInstance(sessao, Sessao)
        self.assertEqual(tentativas, ["Sessions(0) OK"])

    def test_sessions_como_colecao(self):
        colecao = SimpleNamespace(Item=lambda i: Sessao() if i == 1 else None)
        sessao, tentativas = diagnostico.pegar_sessao(SimpleNamespace(Sessions=colecao))
        self.assertIsInstance(sessao, Sessao)
        self.assertEqual(tentativas, ["Sessions.Item(0) devolveu vazio", "Sessions.Item(1) OK"])

    def test_sem_sessao_mostra_todas_as_tentativas(self):
        def falha(indice=None):
            raise RuntimeError("SmarTeam sem login")
        sessao, tentativas = diagnostico.pegar_sessao(SimpleNamespace(Sessions=falha))
        self.assertIsNone(sessao)
        self.assertEqual(len(tentativas), 3)
        self.assertIn("SmarTeam sem login", tentativas[0])


class InfoDeTipo(object):
    """Imita o ITypeInfo do pywin32 (so o que membros_com usa)."""

    def __init__(self, funcoes):
        self.funcoes = funcoes   # [(nomes, invkind)]

    def GetTypeAttr(self):
        return SimpleNamespace(cFuncs=len(self.funcoes), cVars=0)

    def GetFuncDesc(self, i):
        return SimpleNamespace(memid=i, invkind=self.funcoes[i][1])

    def GetNames(self, memid):
        return self.funcoes[memid][0]


class TesteMembros(unittest.TestCase):
    def test_lista_metodos_e_propriedades_sem_os_da_base(self):
        info = InfoDeTipo([(("QueryInterface", "riid"), 1), (("Sessions", "Index"), 1), (("Engine",), 2),
                           (("Engine", "valor"), 4), (("ObjectStore",), 2)])
        obj = SimpleNamespace(_oleobj_=SimpleNamespace(GetTypeInfo=lambda: info))
        self.assertEqual(diagnostico.membros_com(obj),
                         ["Engine [propriedade]", "ObjectStore [propriedade]", "Sessions(Index) [metodo]"])

    def test_objeto_sem_informacao_de_tipo(self):
        self.assertIn("sem informacao de tipo", diagnostico.membros_com(object())[0])


class TesteDocumentosCATIA(unittest.TestCase):
    def test_lista_cortada_com_muitos_documentos(self):
        docs = [SimpleNamespace(Name="P{}.CATPart".format(i), FullName="C:\\w\\P{}.CATPart".format(i))
                for i in range(1, 250)]
        app = SimpleNamespace(SystemConfiguration=SimpleNamespace(Version=5, Release=32, ServicePack=5),
                              Documents=SimpleNamespace(Count=len(docs), Item=lambda i: docs[i - 1]))
        linhas = []
        with unittest.mock.patch("ciclopn.catia.com.conectar_catia", return_value=app):
            diagnostico._catia(linhas.append)
        self.assertEqual(linhas[0], "CATIA: V5 R32 SP5")
        self.assertEqual(linhas[1], "CATIA: 249 documento(s) aberto(s)")
        self.assertEqual(len(linhas), 2 + diagnostico.DOCUMENTOS_MOSTRADOS + 1)
        self.assertEqual(linhas[-1], "  ... e mais 239 (lista cortada)")


if __name__ == "__main__":
    unittest.main()
