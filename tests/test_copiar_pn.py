"""copiar-pn (Copy File) com SmarTeam e CATIA falsos, PNs ficticios. Nada grava no banco."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from ciclopn import copiar_pn
from ciclopn.config import Config
from ciclopn.erros import ErroSmarTeam

DOCUMENTOS = [
    {"CLASS_ID": "688", "OBJECT_ID": "10", "TDM_ID": "PRD-1", "CN_PART_NUMBER": "P-1", "REVISION": "NC",
     "STATE": "3", "PHASE": "8", "FILE_NAME": "P-1_10_688.CATProduct"},
    {"CLASS_ID": "688", "OBJECT_ID": "11", "TDM_ID": "PRD-1", "CN_PART_NUMBER": "P-1", "REVISION": "NC.07",
     "STATE": "1", "PHASE": "8", "FILE_NAME": "P-1_11_688.CATProduct"},
    {"CLASS_ID": "684", "OBJECT_ID": "20", "TDM_ID": "DRW-1", "CN_PART_NUMBER": "P-1", "REVISION": "NC",
     "STATE": "3", "PHASE": "8", "FILE_NAME": "P-1_20_684.CATDrawing"},
    {"CLASS_ID": "687", "OBJECT_ID": "30", "TDM_ID": "PRT-3", "CN_PART_NUMBER": "P-3", "REVISION": "A.000",
     "STATE": "1", "PHASE": "1", "FILE_NAME": "P-3_30_687.CATPart"},
]


class Consulta(object):
    def select(self, sql, colunas):
        pn = sql.split("CN_PART_NUMBER = '")[1].rstrip("'")
        return [d for d in DOCUMENTOS if d["CN_PART_NUMBER"] == pn]


class Objeto(object):
    def __init__(self, store, classe, oid, escreve=True):
        self.store, self.classe, self.oid, self.escreve = store, classe, oid, escreve

    def CopyFileFromVault(self, nome, pasta):
        self.store.copias.append((self.classe, self.oid, nome, pasta))
        if self.escreve:
            (Path(pasta) / nome).write_bytes(b"conteudo")
        return True


class Store(object):
    def __init__(self, escreve=True):
        self.copias, self.escreve = [], escreve

    def RetrieveObject(self, classe, oid):
        return Objeto(self, classe, oid, self.escreve)


class Catia(object):
    def __init__(self, pn):
        self.pn, self.abertos, self.fechados = pn, [], []

    def abrir(self, caminho):
        self.abertos.append(caminho)
        return SimpleNamespace(ReadOnly=False, nome=caminho)

    def part_number(self, documento):
        return self.pn

    def fechar(self, documento):
        self.fechados.append(documento.nome)


class TestCopiarPN(unittest.TestCase):
    def setUp(self):
        self.pasta = tempfile.TemporaryDirectory()
        self.config = Config({}, self.pasta.name)

    def tearDown(self):
        self.pasta.cleanup()

    def test_copia_3d_e_desenho_liberados_com_nome_do_work(self):
        store, linhas = Store(), []
        copiados = copiar_pn.executar(self.config, "P-1", store=store, consulta=Consulta(), anotar=linhas.append)
        self.assertEqual([c[:3] for c in store.copias], [(688, 10, "P-1.CATProduct"), (684, 20, "P-1.CATDrawing")])
        self.assertEqual([p.name for p in copiados], ["P-1.CATProduct", "P-1.CATDrawing"])
        self.assertTrue(str(copiados[0].parent).startswith(str(Path(self.pasta.name) / "copia_teste")))
        self.assertTrue(any(l.startswith("etapa: 3D CopyFileFromVault") for l in linhas))

    def test_sem_liberado_para_antes_de_copiar(self):
        store = Store()
        with self.assertRaises(ErroSmarTeam):
            copiar_pn.executar(self.config, "P-3", store=store, consulta=Consulta())
        self.assertEqual(store.copias, [])

    def test_arquivo_que_nao_aparece_vira_erro(self):
        with self.assertRaises(ErroSmarTeam) as e:
            copiar_pn.executar(self.config, "P-1", store=Store(escreve=False), consulta=Consulta())
        self.assertIn("nao apareceu", str(e.exception))

    def test_catia_le_o_part_number_e_fecha(self):
        catia, linhas = Catia("P-1"), []
        copiar_pn.executar(self.config, "P-1", store=Store(), consulta=Consulta(), abrir_catia=True, catia=catia,
                           anotar=linhas.append)
        self.assertEqual(catia.abertos[0].name, "P-1.CATProduct")
        self.assertEqual(catia.fechados, catia.abertos)
        self.assertTrue(any("Part Number P-1" in l for l in linhas))
        self.assertFalse(any("ATENCAO" in l for l in linhas))

    def test_catia_avisa_part_number_diferente(self):
        linhas = []
        copiar_pn.executar(self.config, "P-1", store=Store(), consulta=Consulta(), abrir_catia=True,
                           catia=Catia("OUTRO"), anotar=linhas.append)
        self.assertTrue(any("ATENCAO" in l for l in linhas))


if __name__ == "__main__":
    unittest.main()
