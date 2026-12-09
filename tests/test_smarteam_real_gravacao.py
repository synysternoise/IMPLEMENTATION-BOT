"""SmarTeam real gravando (reidentificacao do 3D, Product de ponta a ponta) com um SmarTeam falso em memoria
e o CATIA falso. PNs e IDs ficticios."""
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from ciclopn.catia import falso
from ciclopn.catia.falso import CatiaFalso
from ciclopn.ciclo import Ciclo
from ciclopn.config import Config
from ciclopn.crf import ItemCRF
from ciclopn.erros import ErroSmarTeam
from ciclopn.modelos import TIPO_3D, REIDENTIFICACAO, PedidoMudanca
from ciclopn.smarteam_real import SmarTeamReal, chamar_por_nome

POS = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 10.0, 20.0, 30.0]


def documento(classe, oid, tdm, pn, rev, state, ext, **extra):
    d = {"CLASS_ID": str(classe), "OBJECT_ID": str(oid), "TDM_ID": tdm, "CN_PART_NUMBER": pn, "REVISION": rev,
         "STATE": str(state), "PHASE": "8", "FILE_NAME": "{}_{}_{}{}".format(pn, oid, classe, ext)}
    d.update({k: str(v) for k, v in extra.items()})
    return d


class BancoFalso(object):
    """Banco em memoria que entende os SELECTs simples do SmarTeamReal (WHERE col = x / IN (...), com AND)."""

    def __init__(self, store):
        self.store = store
        self.tabelas = {
            "TN_DOCUMENTATION": [
                documento(687, 10, "SJ_CATPRT-000000010", "P-1", "A", 3, ".CATPart"),
                documento(687, 11, "SJ_CATPRT-000000011", "P-2", "NC.00", 1, ".CATPart"),
                documento(791, 12, "SJ_STDCATPART-000000012", "S-1", "NC", 3, ".CATPart"),
                documento(688, 30, "SJ_CATPRD-000000030", "M-1", "A", 3, ".CATProduct", TDM_DESCRIPTION="SUPORTE",
                          CN_DRAWING_CODE1="IN", CN_PROJECT_CODE="X12", CN_PREPARED_BY1="FULANO",
                          APPROVAL_DATE="7/10/2023", CN_ECCN1="6"),
            ],
            "TN_CATIA_PRODUCT": [{"OBJECT_ID": "30", "CLASS_ID": "688", "CN_BOM_PART_NUMBER": "M-1",
                                  "CN_MASS1": "5"}],
            "DOCUMEN_TREE": [
                {"OBJECT_ID": "501", "CLASS_ID": "8", "PAR_OBJECT_ID": "30", "CLASS_ID1": "688",
                 "SON_OBJECT_ID": "10", "CLASS_ID2": "687", "CN_QUANTITY": "2", "CN_PL_SEQUENCE": "1"},
                {"OBJECT_ID": "502", "CLASS_ID": "8", "PAR_OBJECT_ID": "30", "CLASS_ID1": "688",
                 "SON_OBJECT_ID": "12", "CLASS_ID2": "791", "CN_QUANTITY": "4", "CN_PL_SEQUENCE": "2"},
            ],
            "TDM_SEQUENCE_USAGE": [{"TDM_REF_CLASS_ID": "688", "TDM_FIELD_NAME": "TDM_ID", "TDM_MASK_ID": "46"}],
        }
        self.sql = []

    def _linhas(self, sql):
        m = re.match(r"SELECT (.*?) FROM (\w+)(?: WHERE (.*))?$", sql)
        assert m, sql
        tabela = self.tabelas[m.group(2)]
        linhas = list(tabela)
        for cond in (m.group(3) or "").split(" AND ") if m.group(3) else []:
            c = re.match(r"(?:UPPER\()?(\w+)\)? (=|IN) (.*)$", cond.strip())
            coluna, op, valor = c.groups()
            if op == "=":
                valores = {valor.strip().strip("'")}
            else:
                valores = {v.strip().strip("'") for v in valor.strip("()").split(",")}
            linhas = [l for l in linhas if l.get(coluna, "") in valores]
        return m.group(1), linhas

    def select(self, sql, colunas):
        self.sql.append(sql)
        _, linhas = self._linhas(sql)
        return [{c: l.get(c, "") for c in colunas} for l in linhas]

    def select_tudo(self, sql):
        self.sql.append(sql)
        _, linhas = self._linhas(sql)
        return [dict(l) for l in linhas]

    def doc(self, oid):
        return next((d for d in self.tabelas["TN_DOCUMENTATION"] if d["OBJECT_ID"] == str(oid)), None)


class Generico(object):
    pass


class VinculoFalso(object):
    def __init__(self, linha):
        self.linha = linha
        self.atualizado = False

    def Value_put(self, campo, valor):
        self.linha[campo] = valor

    def Update(self):
        self.atualizado = True


class ObjetoFalso(object):
    ASSINATURAS = {"LinkToChild": ["ChildObject"]}

    def __init__(self, store, classe, oid):
        self.store, self.classe, self.oid = store, classe, oid

    def CopyFileFromVault(self, nome, pasta):
        self.store.copias.append(nome)
        falso._gravar(Path(pasta) / nome, self.store.vault[self.oid])
        return True

    def LinkToChild(self, filho):
        linha = {"OBJECT_ID": str(600 + len(self.store.banco.tabelas["DOCUMEN_TREE"])), "CLASS_ID": "8",
                 "PAR_OBJECT_ID": str(self.oid), "CLASS_ID1": str(self.classe), "SON_OBJECT_ID": str(filho.oid),
                 "CLASS_ID2": str(filho.classe)}
        self.store.banco.tabelas["DOCUMEN_TREE"].append(linha)
        return VinculoFalso(linha)

    def Delete(self):
        self.store.apagados.append(self.oid)
        tabela = self.store.banco.tabelas["TN_DOCUMENTATION"]
        tabela[:] = [d for d in tabela if d["OBJECT_ID"] != str(self.oid)]
        arvore = self.store.banco.tabelas["DOCUMEN_TREE"]
        arvore[:] = [l for l in arvore if l["PAR_OBJECT_ID"] != str(self.oid)]


class NovoFalso(object):
    def __init__(self, store, classe):
        self.store, self.classe, self.campos = store, classe, {}

    def Value_put(self, campo, valor):
        if campo in self.store.campos_recusados:
            raise ValueError("ORA-00904")
        self.campos[campo] = valor

    def InsertEx(self, comportamento):
        d = dict(self.campos)
        d.update({"OBJECT_ID": "900", "CLASS_ID": str(self.classe), "STATE": "0", "REVISION": ""})
        self.store.banco.tabelas["TN_DOCUMENTATION"].append(d)
        self.store.inseridos.append(dict(d))


class UtilFalso(object):
    ASSINATURAS = {"CheckIn": ["SmObject", "TaskRecord", "InvokeScripts"]}

    def __init__(self, store):
        self.store = store

    def CheckIn(self, objeto, tarefa, scripts):
        if self.store.falhar_check_in:
            raise RuntimeError("check-in recusado")
        d = self.store.banco.doc(objeto.oid)
        d.update({"STATE": "1", "REVISION": "NC.00",
                  "FILE_NAME": "{}_{}_{}.CATProduct".format(d["CN_PART_NUMBER"], objeto.oid, objeto.classe)})
        self.store.check_ins.append((objeto.oid, scripts))
        return objeto


class StoreFalso(object):
    def __init__(self, pasta_work):
        self.banco = BancoFalso(self)
        self.copias, self.apagados, self.inseridos, self.check_ins = [], [], [], []
        self.campos_recusados, self.falhar_check_in = set(), False
        w = str(pasta_work)
        self.vault = {
            10: {"tipo": "part", "part_number": "P-1"},
            11: {"tipo": "part", "part_number": "P-2"},
            12: {"tipo": "part", "part_number": "S-1"},
            30: {"tipo": "product", "part_number": "M-1", "componentes": [
                {"instancia": "P-1.1", "arquivo": w + "\\P-1.CATPart", "part_number": "P-1", "posicao": POS},
                {"instancia": "S-1.1", "arquivo": w + "\\S-1.CATPart", "part_number": "S-1", "posicao": POS}]},
        }
        self.Sequences = Generico()
        self.Sequences.ItemById = lambda mascara: self._sequencia(mascara)
        self.DefaultBehavior = Generico()
        self.DefaultBehavior.Clone = lambda: "comportamento"
        self.Session = Generico()
        self.Session.GetService = lambda nome: UtilFalso(self) if nome == "SmUtil.SmSessionUtil" else None
        self.proximo_tdm = "SJ_CATPRD-000000999"

    def _sequencia(self, mascara):
        s = Generico()
        s.IncrementGlobal = lambda: self.proximo_tdm
        self.mascara = mascara
        return s

    def RetrieveObject(self, classe, oid):
        return ObjetoFalso(self, int(classe), int(oid))

    def NewObject(self, classe):
        return NovoFalso(self, classe)


def itens_da_crf():
    return [ItemCRF(9, "P-1", "A", "P-2", "NC", "PECA", PedidoMudanca("P-1", "P-2", REIDENTIFICACAO)),
            ItemCRF(10, "M-1", "A", "M-2", "NC", "MONTAGEM", PedidoMudanca("M-1", "M-2", REIDENTIFICACAO))]


class TesteProductDePontaAPonta(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.work = self.tmp / "Work"
        self.config = Config({"SMARTEAM_WORK": str(self.work), "ABRIR_LIBERADO": "ARQUIVO"}, raiz=self.tmp)
        self.store = StoreFalso(self.work)
        self.st = SmarTeamReal(self.config, consulta=self.store.banco)
        self.st.producao = False   # logica da troca por arquivo; no real ela e proibida (TesteTravas)

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def rodar(self, catia=None):
        ciclo = Ciclo(self.config, self.st, catia or CatiaFalso(), crf_itens=itens_da_crf(), so_3d=True)
        return ciclo.executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO))

    def test_componente_da_troca_vem_da_revisao_do_smarteam_e_copia_velha_do_work_vira_backup(self):
        doc = self.st.mais_recente("P-2", TIPO_3D)
        self.work.mkdir(parents=True)
        velho = self.work / "P-2.CATPart"
        velho.write_text("versao velha (NC.00)", encoding="utf-8")
        caminho = self.st.caminho_troca(doc)
        self.assertEqual(caminho, velho)
        self.assertEqual(falso.ler(caminho)["part_number"], "P-2")            # agora e a do vault
        backups = list(self.work.glob("P-2_antes_ciclo_*.CATPart"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(encoding="utf-8"), "versao velha (NC.00)")
        # rodando de novo, o Work ja e igual ao vault: nao mexe
        self.assertEqual(self.st.caminho_troca(doc), velho)
        self.assertEqual(len(list(self.work.glob("P-2_antes_ciclo_*.CATPart"))), 1)

    def test_reidentifica_a_montagem_troca_o_componente_e_faz_check_in(self):
        r = self.rodar()
        self.assertTrue(r.sucesso, r.erro)
        self.assertIsNone(r.novo2d)
        self.assertEqual((r.novo3d.pn, r.novo3d.rev, r.novo3d.id), ("M-2", "NC.00", 900))
        # arquivo novo no Work: PN trocado e o componente P-1 trocado por P-2 na mesma posicao
        dados = falso.ler(self.work / "M-2.CATProduct")
        self.assertEqual(dados["part_number"], "M-2")
        self.assertEqual([(c["part_number"], c["posicao"]) for c in dados["componentes"]],
                         [("P-2", POS), ("S-1", POS)])
        self.assertTrue((self.work / "P-1.CATPart").exists() and (self.work / "S-1.CATPart").exists())
        # Profile Card: codigos do afetado, PN novo, ECCN EAR99, aprovacao vazia, ID da sequencia da classe
        novo = self.store.inseridos[0]
        self.assertEqual(self.store.mascara, 46)
        self.assertEqual((novo["CN_PART_NUMBER"], novo["CN_BOM_PART_NUMBER"], novo["TDM_ID"]),
                         ("M-2", "M-2", "SJ_CATPRD-000000999"))
        self.assertEqual((novo["CN_DRAWING_CODE1"], novo["CN_PROJECT_CODE"], novo["TDM_DESCRIPTION"]),
                         ("IN", "X12", "SUPORTE"))
        self.assertEqual((novo["CN_ECCN1"], novo["CN_ECCN2"]), ("9", "6"))
        for campo in ("CN_PREPARED_BY1", "APPROVAL_DATE", "CN_MASS1"):
            self.assertNotIn(campo, novo)
        self.assertEqual((novo["FILE_NAME"], novo["DIRECTORY"]), ("M-2.CATProduct", str(self.work)))
        # vinculos: P-2 no lugar de P-1, S-1 mantida, quantidade e sequencia copiadas
        filhos = [(l["SON_OBJECT_ID"], l.get("CN_QUANTITY"), l.get("CN_PL_SEQUENCE"))
                  for l in self.store.banco.tabelas["DOCUMEN_TREE"] if l["PAR_OBJECT_ID"] == "900"]
        self.assertEqual(filhos, [("11", "2", "1"), ("12", "4", "2")])
        self.assertEqual(self.store.check_ins, [(900, False)])
        # o afetado continua intocado
        self.assertEqual(self.store.banco.doc(30)["STATE"], "3")

    def test_falha_no_check_in_apaga_o_documento_criado_e_o_arquivo(self):
        self.store.falhar_check_in = True
        r = self.rodar()
        self.assertFalse(r.sucesso)
        self.assertIn("check-in recusado", r.erro)
        self.assertEqual(self.store.apagados, [900])
        self.assertIsNone(self.store.banco.doc(900))
        self.assertFalse((self.work / "M-2.CATProduct").exists())
        self.assertEqual(r.acoes_manuais, [])

    def test_tdm_id_fora_do_formato_para_antes_de_gravar(self):
        self.store.proximo_tdm = "OUTRO-1"
        r = self.rodar()
        self.assertFalse(r.sucesso)
        self.assertIn("fora do formato", r.erro)
        self.assertEqual(self.store.inseridos, [])

    def test_campo_recusado_para_na_hora_sem_gastar_tdm_id(self):
        self.store.campos_recusados = {"CAD_REF_DIRECTORY"}
        r = self.rodar()
        self.assertFalse(r.sucesso)
        self.assertIn("CAD_REF_DIRECTORY", r.erro)
        self.assertEqual(self.store.inseridos, [])
        self.assertFalse(hasattr(self.store, "mascara"))   # a sequencia nem foi chamada

    def test_nao_sobrescreve_arquivo_do_usuario_no_work(self):
        self.work.mkdir(parents=True)
        (self.work / "M-2.CATProduct").write_text("meu", encoding="utf-8")
        r = self.rodar()
        self.assertFalse(r.sucesso)
        self.assertIn("ja existe no Work", r.erro)
        self.assertEqual((self.work / "M-2.CATProduct").read_text(encoding="utf-8"), "meu")

    def test_arquivo_ja_no_work_nao_e_copiado_de_novo(self):
        self.work.mkdir(parents=True)
        falso._gravar(self.work / "S-1.CATPart", {"tipo": "part", "part_number": "S-1"})
        r = self.rodar()
        self.assertTrue(r.sucesso, r.erro)
        self.assertNotIn("S-1.CATPart", self.store.copias)


class TestePreparar(TesteProductDePontaAPonta):
    def test_deixa_a_montagem_aberta_arrumada_sem_salvar_nem_gravar(self):
        catia = CatiaFalso()
        ciclo = Ciclo(self.config, self.st, catia, crf_itens=itens_da_crf(), so_3d=True)
        r = ciclo.executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertEqual(len(catia.abertos), 1)
        aberto = catia.abertos[0]
        self.assertEqual(aberto.dados["part_number"], "M-2")
        self.assertEqual([(c["part_number"], c["posicao"]) for c in aberto.dados["componentes"]],
                         [("P-2", POS), ("S-1", POS)])
        self.assertEqual(falso.ler(self.work / "M-1.CATProduct")["part_number"], "M-1")   # nada salvo
        self.assertEqual((self.store.inseridos, self.store.check_ins), ([], []))          # nada gravado
        self.assertFalse((self.work / "M-2.CATProduct").exists())
        passos = " | ".join(r.passos)
        for texto in ("Profile Card | Part Number: M-2", "Drawing Code: IN", "Project Code: X12", "ECCN: EAR99",
                      "Description: SUPORTE", "SmarTeam > Save As"):
            self.assertIn(texto, passos)


class TestePrepararComRobo(TesteProductDePontaAPonta):
    def test_troca_fica_para_o_robo_pelo_smarteam_e_nao_por_arquivo(self):
        catia = CatiaFalso()
        ciclo = Ciclo(self.config, self.st, catia, crf_itens=itens_da_crf(), so_3d=True, trocas_pelo_robo=True)
        r = ciclo.executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        aberto = catia.abertos[0]
        # Save As primeiro (2026-12-05): o liberado aberto nao e alterado em nada antes do Save As
        self.assertEqual(aberto.dados["part_number"], "M-1")
        self.assertEqual([c["part_number"] for c in aberto.dados["componentes"]], ["P-1", "S-1"])   # nao trocou
        self.assertEqual([(t.de, t.para, t.classe) for t in r.trocas_robo], [("P-1", "P-2", "CATIA Part")])
        self.assertIn("P-2", r.componentes_esperados)
        self.assertNotIn("P-1", r.componentes_esperados)
        self.assertTrue(any("pelo robo, no documento novo, depois do Save As" in p for p in r.passos))
        self.assertTrue(any("aberto sem nenhuma alteracao" in p for p in r.passos))
        self.assertIsNotNone(r.depois_do_save_as)

    def test_liberado_ja_aberto_ou_modificado_na_sessao_fica_no_log_antes_do_save_as(self):
        class CatiaSessao(CatiaFalso):
            def na_sessao(self, caminho):
                return "aberto e modificado"

            def modificados_na_arvore(self, documento):
                return ["C:\\Work\\M-1.CATProduct", "C:\\Work\\P-1.CATPart"]

        ciclo = Ciclo(self.config, self.st, CatiaSessao(), crf_itens=itens_da_crf(), so_3d=True, trocas_pelo_robo=True)
        r = ciclo.executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        passos = " | ".join(r.passos)
        self.assertIn("M-1.CATProduct ja estava aberto e modificado no CATIA antes do ciclo", passos)
        self.assertIn("2 documento(s) da arvore de M-1 ja modificado(s) na sessao do CATIA antes do Save As (o CATIA "
                      "vai avisar no Save As): M-1.CATProduct, P-1.CATPart", passos)

    def test_documentos_fora_da_montagem_ficam_no_log_antes_do_save_as(self):
        class CatiaSessao(CatiaFalso):
            def fora_da_arvore(self, documento):
                return [("C:\\Work\\OUTRO.CATProduct", True), ("C:\\Work\\X-9.CATPart", False)]

        ciclo = Ciclo(self.config, self.st, CatiaSessao(), crf_itens=itens_da_crf(), so_3d=True, trocas_pelo_robo=True)
        r = ciclo.executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertIn("sessao do CATIA: 2 documento(s) carregado(s) fora da arvore de M-1; ATENCAO: 1 modificado(s), "
                      "que o SmarTeam pode querer salvar junto: OUTRO.CATProduct", " | ".join(r.passos))

    def test_nada_e_alterado_antes_de_conferir_o_documento_novo(self):
        from ciclopn.catia.base import ErroCatia
        from ciclopn.erros import ErroCicloPN
        novos = []

        class CatiaSaveAs(CatiaFalso):
            ativo_e_novo = False

            def documento_novo_ativo(self, pn_novo, arquivo_liberado):
                if not self.ativo_e_novo:
                    raise ErroCatia("o documento ativo continua somente leitura: e o liberado, nada alterado")
                novos.append((pn_novo, Path(arquivo_liberado).name))
                return self.abertos[0]

        catia = CatiaSaveAs()
        ciclo = Ciclo(self.config, self.st, catia, crf_itens=itens_da_crf(), so_3d=True, trocas_pelo_robo=True)
        r = ciclo.executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        with self.assertRaisesRegex(ErroCicloPN, "documento novo nao conferido"):
            r.trocas_robo[0].iniciar()                      # troca antes da conferencia: recusada
        with self.assertRaisesRegex(ErroCatia, "somente leitura"):
            r.depois_do_save_as()                           # ativo ainda e o liberado: nada muda
        self.assertEqual(catia.abertos[0].dados["part_number"], "M-1")
        catia.ativo_e_novo = True
        texto = r.depois_do_save_as()
        self.assertEqual(novos, [("M-2", "M-1.CATProduct")])
        self.assertEqual(catia.abertos[0].dados["part_number"], "M-2")
        self.assertIn("Part Number no CATIA: M-2", texto)
        self.assertIn("parametro no CATIA: nenhum parametro de ECCN ou CAGE_CODE", texto)


class TesteTrocarManual(unittest.TestCase):
    """--trocar X=Y: o replace da description of change, sem linha propria do componente na CRF."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.work = self.tmp / "Work"
        self.config = Config({"SMARTEAM_WORK": str(self.work), "ABRIR_LIBERADO": "ARQUIVO"}, raiz=self.tmp)
        self.store = StoreFalso(self.work)
        self.st = SmarTeamReal(self.config, consulta=self.store.banco)
        self.st.producao = False   # logica da troca por arquivo; no real ela e proibida (TesteTravas)
        so_montagem = [ItemCRF(10, "M-1", "A", "M-2", "NC", "MONTAGEM", PedidoMudanca("M-1", "M-2", REIDENTIFICACAO))]
        self.itens = so_montagem

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def rodar(self, trocas):
        catia = CatiaFalso()
        ciclo = Ciclo(self.config, self.st, catia, crf_itens=self.itens, so_3d=True, trocas_manuais=trocas)
        return ciclo.executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True), catia

    def test_sem_trocar_nada_e_trocado(self):
        r, catia = self.rodar({})
        self.assertTrue(r.sucesso, r.erro)
        self.assertEqual([c["part_number"] for c in catia.abertos[0].dados["componentes"]], ["P-1", "S-1"])

    def test_trocar_x_por_y(self):
        r, catia = self.rodar({"p-1": "P-2"})
        self.assertTrue(r.sucesso, r.erro)
        self.assertEqual([(c["part_number"], c["posicao"]) for c in catia.abertos[0].dados["componentes"]],
                         [("P-2", POS), ("S-1", POS)])
        self.assertTrue(any("(--trocar)" in p for p in r.passos))

    def test_x_que_nao_e_componente_para_e_lista_os_componentes(self):
        r, _ = self.rodar({"P-9": "P-2"})
        self.assertFalse(r.sucesso)
        self.assertIn("P-9 nao e componente direto de M-1", r.erro)
        self.assertIn("P-1", r.erro)

    def test_y_que_nao_existe_para(self):
        r, _ = self.rodar({"P-1": "P-77"})
        self.assertFalse(r.sucesso)
        self.assertIn("P-77 nao existe", r.erro)


class TestePecaDeNormaComBarra(unittest.TestCase):
    """Lote real de 2026-12-05: peca de norma com "/" no PN. O ciclo pedia CopyFileFromVault("<PN>.CATPart"), o "/"
    virava pasta, o SmarTeam abria janela de erro e a montagem caia. PN ficticio."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.work = self.tmp / "Work"
        self.config = Config({"SMARTEAM_WORK": str(self.work), "ABRIR_LIBERADO": "ARQUIVO"}, raiz=self.tmp)
        self.store = StoreFalso(self.work)
        self.norma = documento(791, 13, "SJ_STDCATPART-000000013", "S/2-X", "NC", 3, ".CATPart",
                               CAD_REF_FILE_NAME="S_2-X.CATPart")
        self.store.banco.tabelas["TN_DOCUMENTATION"].append(self.norma)
        self.store.banco.tabelas["DOCUMEN_TREE"].append(
            {"OBJECT_ID": "503", "CLASS_ID": "8", "PAR_OBJECT_ID": "30", "CLASS_ID1": "688",
             "SON_OBJECT_ID": "13", "CLASS_ID2": "791", "CN_QUANTITY": "6", "CN_PL_SEQUENCE": "3"})
        self.store.vault[13] = {"tipo": "part", "part_number": "S/2-X"}
        self.st = SmarTeamReal(self.config, consulta=self.store.banco)

    def tearDown(self):
        shutil.rmtree(str(self.tmp), ignore_errors=True)

    def test_nome_de_arquivo_valido(self):
        from ciclopn.smarteam_real import nome_de_arquivo_valido
        for nome in ("P-1.CATPart", "S_2-X.CATPart", "M-1 A.CATProduct"):
            self.assertTrue(nome_de_arquivo_valido(nome), nome)
        for nome in ("S/2-X.CATPart", "S\\2.CATPart", "A:B.CATPart", "A*.CATPart", "CON.CATPart", "x.", "", " a",
                     "a\tb"):
            self.assertFalse(nome_de_arquivo_valido(nome), repr(nome))

    def test_vai_para_o_work_com_o_nome_de_referencia_do_smarteam(self):
        self.st.caminho(self.st.pesquisar("M-1", TIPO_3D))
        self.assertTrue((self.work / "S_2-X.CATPart").is_file())
        self.assertIn("S_2-X.CATPart", self.store.copias)
        self.assertFalse([c for c in self.store.copias if "/" in c or "\\" in c])

    def test_sem_nome_de_referencia_valido_para_sem_chamar_o_copy_file(self):
        for referencia in ("", "S/2-X.CATPart", "S_2-X.CATProduct"):
            self.norma["CAD_REF_FILE_NAME"] = referencia
            self.store.copias[:] = []
            st = SmarTeamReal(self.config, consulta=self.store.banco)
            with self.assertRaisesRegex(ErroSmarTeam, r"S/2-X \(ID 13\).*Nao chamei o Copy File"):
                st.caminho(st.pesquisar("M-1", TIPO_3D))
            self.assertFalse([c for c in self.store.copias if "/" in c], referencia)

    def test_ensaio_acusa_antes_de_executar_sem_copiar_nada(self):
        ciclo = Ciclo(self.config, self.st, None, crf_itens=itens_da_crf(), so_3d=True)
        r = ciclo.executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), ensaio=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertTrue(any("todos com nome valido para o Work" in p for p in r.passos), r.passos)
        self.norma["CAD_REF_FILE_NAME"] = ""
        st = SmarTeamReal(self.config, consulta=self.store.banco)
        r = Ciclo(self.config, st, None, crf_itens=itens_da_crf(), so_3d=True).executar(
            PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), ensaio=True)
        self.assertFalse(r.sucesso)
        self.assertIn("S/2-X (ID 13)", r.erro)
        self.assertEqual(self.store.copias, [])
        self.assertFalse(self.work.exists())

    def test_aberta_pelo_smarteam_o_ensaio_nao_barra_nome_que_o_ciclo_nao_usa(self):
        # 2026-12-09: no real a montagem e aberta pelo SmarTeam (Open For); o ciclo nao copia nada para o Work.
        self.norma["CAD_REF_FILE_NAME"] = ""
        config = Config({"SMARTEAM_WORK": str(self.work)}, raiz=self.tmp)
        st = SmarTeamReal(config, consulta=self.store.banco)
        r = Ciclo(config, st, None, crf_itens=itens_da_crf(), so_3d=True).executar(
            PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), ensaio=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertFalse(any("nome valido para o Work" in p for p in r.passos))
        self.assertEqual(self.store.copias, [])

    def test_copy_file_com_nome_invalido_nao_chama_o_smarteam(self):
        with self.assertRaisesRegex(ErroSmarTeam, "nome de arquivo invalido"):
            self.st._copiar_do_vault(791, 13, "S/2-X.CATPart")
        self.assertEqual(self.store.copias, [])

    def test_peca_de_norma_nao_e_vinculo_ignorado_e_entra_na_conferencia_final(self):
        montagem = self.st.pesquisar("M-1", TIPO_3D)
        self.assertEqual([c.pn for c in self.st.componentes(montagem)], ["P-1"])
        self.assertEqual(self.st.vinculos_ignorados(montagem), [])
        self.assertEqual([c.pn for c in self.st.componentes_norma(montagem)], ["S-1", "S/2-X"])
        ciclo = Ciclo(self.config, self.st, CatiaFalso(), crf_itens=itens_da_crf(), so_3d=True, trocas_pelo_robo=True)
        r = ciclo.executar(PedidoMudanca("M-1", "M-2", REIDENTIFICACAO), preparar=True)
        self.assertTrue(r.sucesso, r.erro)
        self.assertEqual(sorted(r.componentes_esperados), ["P-2", "S-1", "S/2-X"])
        # montagem nova gravada pelo robo sem a peca S/2-X: a conferencia final acusa
        banco = self.store.banco.tabelas
        banco["TN_DOCUMENTATION"].append(documento(688, 40, "SJ_CATPRD-000000040", "M-2", "NC.00", 1, ".CATProduct"))
        for oid, filho, classe in (("601", "11", "687"), ("602", "12", "791")):
            banco["DOCUMEN_TREE"].append({"OBJECT_ID": oid, "CLASS_ID": "8", "PAR_OBJECT_ID": "40", "CLASS_ID1": "688",
                                          "SON_OBJECT_ID": filho, "CLASS_ID2": classe})
        with self.assertRaisesRegex(ErroSmarTeam, "faltam: S/2-X"):
            self.st.conferir_novo("M-2", r.componentes_esperados)
        banco["DOCUMEN_TREE"].append({"OBJECT_ID": "603", "CLASS_ID": "8", "PAR_OBJECT_ID": "40", "CLASS_ID1": "688",
                                      "SON_OBJECT_ID": "13", "CLASS_ID2": "791"})
        self.assertIn("S/2-X rev NC", self.st.conferir_novo("M-2", r.componentes_esperados))


class TesteChamarPorNome(unittest.TestCase):
    def test_parametro_desconhecido_nao_chama(self):
        class Objeto(object):
            ASSINATURAS = {"LinkToChild": ["ChildObject", "LinkData"]}
            chamado = False

            def LinkToChild(self, *a):
                Objeto.chamado = True

        with self.assertRaisesRegex(ErroSmarTeam, r"LinkToChild\(ChildObject, LinkData\)"):
            chamar_por_nome(Objeto(), ("LinkToChild", "NewLinkToChild"), [("child", 1)])
        self.assertFalse(Objeto.chamado)

    def test_preenche_pelo_nome(self):
        class Util(object):
            ASSINATURAS = {"CheckIn": ["SmObject", "TaskRecord", "InvokeScripts"]}

            def CheckIn(self, *a):
                return a

        retorno = chamar_por_nome(Util(), ("CheckIn",), [("task", None), ("script", False), ("obj", "O")])
        self.assertEqual(retorno, ("O", None, False))


if __name__ == "__main__":
    unittest.main()
