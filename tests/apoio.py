"""Apoio aos testes: pasta temporaria, config de teste e cenarios prontos."""
import shutil
import tempfile
import unittest
from pathlib import Path

from ciclopn.catia import falso
from ciclopn.config import Config
from ciclopn.smarteam_sim import SmarTeamSimulado

POS_A = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 150.0, -20.5, 33.0]
POS_B = [0.0, -1.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, -80.0, 10.0, 0.0]


class BaseTeste(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="ciclopn_"))
        self.config = Config({
            "MODO": "SIMULADO",
            "SIM_VAULT": str(self.tmp / "sim_vault_teste"),
            "SIM_REV_INICIAL": "A",
            "SIM_REV_PULAR": "IO",
            "SIM_ADMIN": "0",
            "SIM_OBSOLETAR_ANTERIOR": "1",
        }, raiz=self.tmp)
        self.sim = SmarTeamSimulado(self.config)
        self.sim.zerar()
        self.entrada = self.tmp / "entrada"
        self.entrada.mkdir()

    def tearDown(self):
        import logging
        logger = logging.getLogger("ciclopn")
        for h in list(logger.handlers):
            if not isinstance(h, logging.NullHandler):
                logger.removeHandler(h)
                h.close()
        # devolve permissao de escrita para conseguir apagar no Windows
        for p in self.tmp.rglob("*"):
            try:
                p.chmod(0o666 if p.is_file() else 0o777)
            except OSError:
                pass
        shutil.rmtree(self.tmp, ignore_errors=True)

    def cenario_completo(self, pn="PN1000", montagem="M500"):
        """3D, 2D e uma montagem Liberados, como estariam no SmarTeam, com arquivos 'CATIA' falsos."""
        pasta = self.sim.pasta_arquivos
        peca = pasta / "{}_A.CATPart".format(pn)
        falso.criar_peca(peca, pn)
        desenho = pasta / "{}_A.CATDrawing".format(pn)
        falso.criar_desenho(desenho, [
            {"nome": "Frente", "link": str(peca), "cotas": 4},
            {"nome": "Lateral", "link": str(peca), "cotas": 2},
            {"nome": "Isometrica", "link": str(peca), "cotas": 0},
        ])
        doc3d = self.sim.registrar(peca, pn, "A", "3D", "Liberado")
        doc2d = self.sim.registrar(desenho, pn, "A", "2D", "Liberado", link3d=doc3d.id)
        docm = None
        if montagem:
            arq_m = pasta / "{}_A.CATProduct".format(montagem)
            falso.criar_montagem(arq_m, montagem, [
                {"instancia": "{}.1".format(pn), "arquivo": str(peca), "part_number": pn, "posicao": POS_A},
                {"instancia": "{}.2".format(pn), "arquivo": str(peca), "part_number": pn, "posicao": POS_B},
                {"instancia": "PARAFUSO.1", "arquivo": "x", "part_number": "PARAFUSO", "posicao": POS_A},
            ])
            docm = self.sim.registrar(arq_m, montagem, "A", "3D", "Liberado", componentes=[doc3d.id])
        return doc3d, doc2d, docm

    def arquivo_ficticio(self, nome: str) -> Path:
        caminho = self.entrada / nome
        caminho.write_text("arquivo ficticio", encoding="utf-8")
        return caminho
