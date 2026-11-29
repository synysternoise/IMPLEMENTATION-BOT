"""SmarTeam real (MODO=REAL).

As operacoes ainda nao estao implementadas: dependem da Fase 0, que diz como o SmarTeam
da empresa responde (nome do componente COM, sessao, atributos, comandos da integracao).
O que ja existe aqui e a conexao, usada pelo diagnostico da Fase 0.
"""
from typing import List, Optional, Tuple

from .config import Config
from .erros import ErroSmarTeam
from .smarteam import SmarTeam

# Nomes de automacao mais comuns do SmarTeam. A Fase 0 confirma o da empresa;
# pode ser trocado no config com SMARTEAM_PROGID.
PROGIDS_CANDIDATOS = ("SmarTeam.Application", "SmApplic.SmApplication")   # o primeiro e o da empresa (Fase 0)


def conectar_smarteam(config: Config) -> Tuple[object, str, List[str]]:
    """Tenta conectar no SmarTeam aberto. Devolve (objeto, progid usado, tentativas)."""
    try:
        import win32com.client  # type: ignore
    except ImportError:
        raise ErroSmarTeam("pywin32 nao instalado (pip install pywin32)")
    preferido = config.get("SMARTEAM_PROGID", "")
    candidatos = [preferido] if preferido else list(PROGIDS_CANDIDATOS)
    tentativas: List[str] = []
    for progid in candidatos:
        for modo in ("GetActiveObject", "Dispatch"):
            try:
                if modo == "GetActiveObject":
                    obj = win32com.client.GetActiveObject(progid)
                else:
                    obj = win32com.client.Dispatch(progid)
                tentativas.append("{}({}) OK".format(modo, progid))
                return obj, progid, tentativas
            except Exception as e:  # pywin32 levanta pywintypes.com_error
                tentativas.append("{}({}) falhou: {}".format(modo, progid, e))
    raise ErroSmarTeam("nao consegui conectar no SmarTeam: " + " | ".join(tentativas))


class SmarTeamReal(SmarTeam):
    def __init__(self, config: Config):
        self.config = config

    def _sem_real(self, operacao: str):
        raise ErroSmarTeam("{}: MODO=REAL ainda nao implementado (depende da Fase 0)".format(operacao))

    def pesquisar(self, pn, tipo):
        self._sem_real("pesquisar")

    def achar_desenho(self, doc3d):
        self._sem_real("achar_desenho")

    def onde_usado(self, doc3d):
        self._sem_real("onde_usado")

    def revisao_em_andamento(self, pn, tipo):
        self._sem_real("revisao_em_andamento")

    def existe_pn(self, pn, tipo):
        self._sem_real("existe_pn")

    def caminho(self, doc):
        self._sem_real("caminho")

    def save_as(self, doc, novo_pn):
        self._sem_real("save_as")

    def new_release(self, doc):
        self._sem_real("new_release")

    def check_in(self, doc, link3d: Optional[int] = None, componentes=None):
        self._sem_real("check_in")

    def descartar(self, doc):
        self._sem_real("descartar")
