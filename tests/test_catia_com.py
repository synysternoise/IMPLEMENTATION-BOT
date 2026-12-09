"""CatiaCOM com objetos COM falsos: so a logica em volta das chamadas ao CATIA (roda sem CATIA)."""
import shutil
import tempfile
import unittest
from pathlib import Path

from ciclopn.catia.base import ErroCatia
from ciclopn.catia.com import CatiaCOM


class AppCOM(object):
    DisplayFileAlerts = True


class DocumentoCOM(object):
    """Imita um Document do CATIA. grava=False imita o R20: aceita o comando e nao grava nada."""

    def __init__(self, caminho, grava=True, somente_leitura=False, erro=None):
        self.FullName = str(caminho)
        self.ReadOnly = somente_leitura
        self.grava, self.erro = grava, erro
        self.chamadas = []

    def Save(self):
        self.chamadas.append(("Save",))

    def SaveAs(self, caminho):
        self.chamadas.append(("SaveAs", caminho))
        if self.erro:
            raise RuntimeError(self.erro)
        if self.grava:
            Path(caminho).write_text("conteudo gravado pelo CATIA", encoding="utf-8")


class TesteSalvar(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ciclopn_com_"))
        self.arquivo = self.tmp / "PN2000_A.CATPart"
        self.arquivo.write_text("original", encoding="utf-8")
        self.catia = CatiaCOM(app=AppCOM())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_desliga_alertas_ao_conectar(self):
        self.assertFalse(self.catia.app.DisplayFileAlerts)

    def test_grava_com_saveas_no_mesmo_caminho(self):
        doc = DocumentoCOM(self.arquivo)
        self.catia.salvar(doc)
        self.assertEqual(doc.chamadas, [("SaveAs", str(self.arquivo))])
        self.assertEqual(self.arquivo.read_text(encoding="utf-8"), "conteudo gravado pelo CATIA")

    def test_arquivo_inalterado_depois_de_salvar_e_erro(self):
        with self.assertRaises(ErroCatia) as ctx:
            self.catia.salvar(DocumentoCOM(self.arquivo, grava=False))
        self.assertIn("nao regravou", str(ctx.exception))

    def test_somente_leitura_nao_tenta_salvar(self):
        doc = DocumentoCOM(self.arquivo, somente_leitura=True)
        with self.assertRaises(ErroCatia):
            self.catia.salvar(doc)
        self.assertEqual(doc.chamadas, [])

    def test_erro_do_catia_vira_errocatia(self):
        with self.assertRaises(ErroCatia) as ctx:
            self.catia.salvar(DocumentoCOM(self.arquivo, erro="disco cheio"))
        self.assertIn("disco cheio", str(ctx.exception))


class TesteArquivoDoComponente(unittest.TestCase):
    def test_le_o_arquivo_da_referencia(self):
        class Doc(object):
            FullName = r"C:\v\PN2000_A.CATPart"

        class Ref(object):
            Parent = Doc()

        class Instancia(object):
            ReferenceProduct = Ref()

        self.assertEqual(CatiaCOM._arquivo_do_componente(Instancia()), r"C:\v\PN2000_A.CATPart")

    def test_sem_referencia_devolve_none(self):
        self.assertIsNone(CatiaCOM._arquivo_do_componente(object()))


if __name__ == "__main__":
    unittest.main()


class DocsCOM(object):
    def __init__(self, docs):
        self.docs = docs
        self.Count = len(docs)

    def Item(self, i):
        return self.docs[i - 1]


class TesteSessao(unittest.TestCase):
    def doc(self, caminho, salvo=True):
        d = DocumentoCOM(caminho)
        d.Name = Path(caminho).name
        d.Saved = salvo
        return d

    def catia(self, docs):
        app = AppCOM()
        app.Documents = DocsCOM(docs)
        return CatiaCOM(app=app)

    def test_componente_da_troca_aberto_de_outra_pasta_ou_modificado_para(self):
        alvo = Path("C:/Work/P-2.CATPart")
        with self.assertRaisesRegex(ErroCatia, "outra pasta"):
            self.catia([self.doc("C:/Outra/P-2.CATPart")])._conferir_sessao(alvo)
        with self.assertRaisesRegex(ErroCatia, "modificado"):
            self.catia([self.doc(str(alvo), salvo=False)])._conferir_sessao(alvo)
        self.catia([self.doc(str(alvo)), self.doc("C:/Outra/X.CATPart")])._conferir_sessao(alvo)   # ok

    def test_na_sessao_diz_se_ja_esta_aberto_e_modificado(self):
        catia = self.catia([self.doc("C:/Work/M-1.CATProduct", salvo=False), self.doc("C:/Work/M-2.CATProduct")])
        self.assertEqual(catia.na_sessao(Path("C:/Work/M-1.CATProduct")), "aberto e modificado")
        self.assertEqual(catia.na_sessao(Path("C:/Work/M-2.CATProduct")), "aberto")
        self.assertEqual(catia.na_sessao(Path("C:/Work/M-3.CATProduct")), "")

    def test_modificados_na_arvore_percorre_os_componentes_uma_vez_por_documento(self):
        def no(caminho, salvo, filhos=()):
            documento = self.doc(caminho, salvo)
            referencia = type("Ref", (), {})()
            referencia.Parent = documento
            referencia.Products = Colecao(filhos)
            documento.Product = referencia
            return type("Inst", (), {"ReferenceProduct": referencia})(), documento

        peca, _ = no("C:/Work/P-1.CATPart", False)
        norma, _ = no("C:/Work/N-1.CATPart", True)
        sub, _ = no("C:/Work/S-1.CATProduct", True, [peca, norma])
        quebrado = type("Inst", (), {})()                 # componente nao carregado: sem ReferenceProduct
        _, raiz = no("C:/Work/M-1.CATProduct", False, [sub, peca, quebrado])
        self.assertEqual(self.catia([]).modificados_na_arvore(raiz), ["C:/Work/M-1.CATProduct", "C:/Work/P-1.CATPart"])
        self.assertTrue(self.catia([]).somente_leitura(DocumentoCOM("x", somente_leitura=True)))

    def test_fora_da_arvore_lista_o_que_esta_carregado_e_nao_e_da_montagem(self):
        def no(caminho, salvo, filhos=()):
            documento = self.doc(caminho, salvo)
            referencia = type("Ref", (), {})()
            referencia.Parent = documento
            referencia.Products = Colecao(filhos)
            documento.Product = referencia
            return type("Inst", (), {"ReferenceProduct": referencia})(), documento

        peca, doc_peca = no("C:/Work/P-1.CATPart", True)
        _, raiz = no("C:/Work/M-1.CATProduct", True, [peca])
        outro = self.doc("C:/Work/OUTRO.CATProduct", salvo=False)     # trabalho do usuario, modificado
        solto = self.doc("C:/Projetos/X-9.CATPart")
        catia = self.catia([raiz, outro, doc_peca, solto])
        self.assertEqual(catia.fora_da_arvore(raiz), [("C:/Work/OUTRO.CATProduct", True),
                                                      ("C:/Projetos/X-9.CATPart", False)])
        self.assertEqual(outro.chamadas, [])   # so leitura: nada fechado nem salvo


class Colecao(object):
    def __init__(self, itens):
        self.itens = list(itens)

    @property
    def Count(self):
        return len(self.itens)

    def Item(self, i):
        return self.itens[i - 1]


class Param(object):
    def __init__(self, nome, valor, aceita=True):
        self.Name, self.valor, self.aceita = nome, valor, aceita

    def ValueAsString(self):
        return self.valor

    def ValuateFromString(self, v):
        if not self.aceita:
            raise RuntimeError("valor fora da lista")
        self.valor = v


class Prod(object):
    def __init__(self, nome, pn, pos=None, filhos=(), params=(), props=()):
        self.Name, self.PartNumber = nome, pn
        self.pos = list(pos or [1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0])
        self.Products = Colecao(filhos)
        self.Parameters = Colecao(params)
        self.ReferenceProduct = type("Ref", (), {"UserRefProperties": Colecao(props)})()


class Sel(object):
    def __init__(self):
        self.itens = []

    def Clear(self):
        self.itens = []

    def Add(self, x):
        self.itens.append(x)


class AppTroca(object):
    DisplayFileAlerts = True

    def __init__(self):
        self.comandos = []
        app = self

        class Servico(object):
            def Evaluate(self, codigo, linguagem, funcao, args):
                return args[0].pos

        self.SystemService = Servico()

    def StartCommand(self, nome):
        self.comandos.append(nome)


class DocTroca(object):
    def __init__(self, raiz):
        self.Product, self.Selection, self.ativado = raiz, Sel(), False

    def Activate(self):
        self.ativado = True


class TesteTrocaPeloSmarTeamCOM(unittest.TestCase):
    def setUp(self):
        self.app = AppTroca()
        self.catia = CatiaCOM(app=self.app)
        self.p1 = Prod("inst.1", "P-1", pos=[1, 0, 0, 0, 1, 0, 0, 0, 1, 5, 0, 0])
        self.raiz = Prod("M-1", "M-1", filhos=[self.p1, Prod("inst.2", "S-1")])
        self.doc = DocTroca(self.raiz)

    def test_seleciona_a_instancia_e_abre_o_replace(self):
        antes = self.catia.preparar_troca_pelo_smarteam(self.doc, "P-1")
        self.assertEqual(self.doc.Selection.itens, [self.p1])
        self.assertTrue(self.doc.ativado)
        self.assertEqual(self.app.comandos, ["Replace Component"])
        self.assertEqual([n for n, _ in antes], ["inst.1"])

    def test_pn_que_nao_e_componente_nao_abre_nada(self):
        with self.assertRaises(ErroCatia):
            self.catia.preparar_troca_pelo_smarteam(self.doc, "P-9")
        self.assertEqual(self.app.comandos, [])

    def test_confere_troca_e_restaura_posicao(self):
        antes = self.catia.preparar_troca_pelo_smarteam(self.doc, "P-1")
        novo = Prod("inst.1", "P-2", pos=[1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0])
        novo.Position = type("Pos", (), {"SetComponents": lambda s, v: setattr(novo, "pos", list(v))})()
        self.raiz.Products.itens[0] = novo
        feitas = self.catia.conferir_troca(self.doc, "P-1", "P-2", antes, 0.001)
        self.assertTrue(feitas[0].restaurada)
        self.assertEqual(novo.pos[9], 5)

    def test_pn_antigo_que_ficou_e_erro(self):
        antes = self.catia.preparar_troca_pelo_smarteam(self.doc, "P-1")
        with self.assertRaises(ErroCatia) as ctx:
            self.catia.conferir_troca(self.doc, "P-1", "P-2", antes, 0.001)
        self.assertIn("ainda ha 1 instancia(s) de P-1", str(ctx.exception))


class Conjunto(object):
    """ParameterSet do CATIA: parametros diretos e subconjuntos (ex.: Signatories)."""
    def __init__(self, params=(), subs=()):
        self.DirectParameters = Colecao(params)
        self.ParameterSets = Colecao(subs)


class ParametrosComConjunto(Colecao):
    def __init__(self, todos, conjunto):
        Colecao.__init__(self, todos)
        self.RootParameterSet = conjunto


class TesteEccnParametros(unittest.TestCase):
    def test_lista_inteira_so_os_da_raiz_e_mostra_os_ignorados(self):
        # Sem RootParameterSet nem SubList (CATIA que nao aceita): lista inteira filtrada pelo caminho.
        filho = Prod("inst.1", "P-1")
        raiz = Prod("M-2", "M-2", filhos=[filho],
                    params=[Param("ECCN Product", "9A991.d"), Param(r"inst.1\ECCN Product", "9A991"),
                            Param("Massa", "1"), Param("ECCN Document", "9E991", aceita=False)],
                    props=[Param("ECCN Product", "9A991.d")])
        feitos = CatiaCOM(app=AppTroca()).definir_eccn_parametros(DocTroca(raiz), "EAR99")
        self.assertEqual(feitos, [
            "ECCN Product (propriedades): 9A991.d -> EAR99",
            r"inst.1\ECCN Product (parametros, lista inteira): ignorado (de um componente)",
            "ECCN Document (parametros, lista inteira): NAO TROQUEI (ficou 9E991, queria EAR99)"])
        self.assertEqual(raiz.Parameters.Item(2).valor, "9A991")   # do componente: nao mexe

    def test_lista_inteira_ignora_parametro_de_neto(self):
        # Lote real de 2026-12-08: "NAS514P832-5\ECCN_Prod_Matl" (peca de dentro de uma submontagem).
        raiz = Prod("M-2", "M-2", filhos=[Prod("HW.1", "HW-1")],
                    params=[Param(r"NAS-5\ECCN_Prod_Matl", "9A991"), Param(r"M-2\ECCN_Doc", "9E991")])
        feitos = CatiaCOM(app=AppTroca()).definir_eccn_parametros(DocTroca(raiz), "EAR99")
        self.assertEqual(raiz.Parameters.Item(1).valor, "9A991")
        self.assertEqual(feitos, [r"NAS-5\ECCN_Prod_Matl (parametros, lista inteira): ignorado (caminho de outro "
                                  "documento)", r"M-2\ECCN_Doc (parametros, lista inteira): 9E991 -> EAR99"])

    def test_conjunto_parameters_da_raiz_eccn_e_cage_code(self):
        # Foto do usuario (2026-12-08): no Parameters da montagem: ECCN_Tech_Data, ECCN_Prod_Matl, CAGE_CODE=56135 e
        # o subconjunto Signatories. ECCN -> EAR99, CAGE_CODE -> "CAGE CODE". O nome pode vir com o caminho de outro
        # documento (modelo): pelo conjunto da raiz, vale mesmo assim.
        tech, prod = Param(r"NAS-5\ECCN_Tech_Data", "EAR99"), Param(r"NAS-5\ECCN_Prod_Matl", "9A991")
        cage, assinatura = Param("CAGE_CODE", "56135"), Param("Signatories\\Prepared_By", "FULANO")
        do_filho = Param(r"P-1\ECCN_Prod_Matl", "9A991")
        conjunto = Conjunto([tech, prod, cage], subs=[Conjunto([assinatura])])
        raiz = Prod("M-2", "M-2", filhos=[Prod("inst.1", "P-1")])
        raiz.Parameters = ParametrosComConjunto([do_filho, tech, prod, cage, assinatura], conjunto)
        feitos = CatiaCOM(app=AppTroca()).definir_parametros(DocTroca(raiz), [("ECCN", "EAR99"),
                                                                                 ("CAGE_CODE", "CAGE CODE")])
        self.assertEqual(feitos, [r"NAS-5\ECCN_Tech_Data (parametros): ja EAR99",
                                  r"NAS-5\ECCN_Prod_Matl (parametros): 9A991 -> EAR99",
                                  "CAGE_CODE (parametros): 56135 -> CAGE CODE"])
        self.assertEqual((do_filho.valor, assinatura.valor), ("9A991", "FULANO"))   # componente e Signatories: nada

    def test_montagem_sem_o_parametro_diz_que_nao_tem(self):
        raiz = Prod("M-2", "M-2")
        raiz.Parameters = ParametrosComConjunto([], Conjunto([Param("CAGE_CODE", "56135")]))
        feitos = CatiaCOM(app=AppTroca()).definir_parametros(DocTroca(raiz), [("ECCN", "EAR99"),
                                                                                 ("CAGE_CODE", "CAGE CODE")])
        self.assertEqual(feitos, ["CAGE_CODE (parametros): 56135 -> CAGE CODE",
                                  "ECCN: nenhum parametro com esse nome na montagem (nada trocado)"])


class TestePartNumber(unittest.TestCase):
    def test_pn_igual_nao_e_regravado(self):
        class Raiz(object):
            def __init__(self):
                self.gravacoes = 0
                self._pn = "M-2"

            @property
            def PartNumber(self):
                return self._pn

            @PartNumber.setter
            def PartNumber(self, valor):
                self.gravacoes += 1
                self._pn = valor

        raiz = Raiz()
        doc = type("Doc", (), {"Product": raiz})()
        CatiaCOM(app=AppTroca()).definir_part_number(doc, "m-2 ")
        self.assertEqual(raiz.gravacoes, 0)
        CatiaCOM(app=AppTroca()).definir_part_number(doc, "M-3")
        self.assertEqual((raiz.gravacoes, raiz.PartNumber), (1, "M-3"))
