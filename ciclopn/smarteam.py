"""Fachada do SmarTeam.

O resto do codigo so conversa com a classe SmarTeam. A funcao criar_smarteam escolhe,
pelo config, entre o simulador (MODO=SIMULADO) e o SmarTeam real (MODO=REAL).
Toda operacao recusada levanta ErroSmarTeam com a explicacao; nada falha em silencio.
"""
from abc import ABC, abstractmethod
from pathlib import Path
from typing import List, Optional

from .config import Config
from .erros import ErroCicloPN
from .modelos import Documento


class SmarTeam(ABC):
    producao = False   # True no SmarTeam real: troca de componente por arquivo proibida (ciclo.py)

    @abstractmethod
    def pesquisar(self, pn: str, tipo: str) -> Documento:
        """Revisao Liberada mais recente do PN."""

    @abstractmethod
    def achar_desenho(self, doc3d: Documento) -> Documento:
        """Desenho Liberado mais recente ligado ao 3D."""

    @abstractmethod
    def onde_usado(self, doc3d: Documento) -> List[Documento]:
        """Montagens Liberadas (revisao mais recente) que usam este 3D."""

    @abstractmethod
    def componentes(self, montagem: Documento) -> List[Documento]:
        """Documentos 3D usados diretamente pela montagem (um nivel)."""

    def vinculos_ignorados(self, montagem: Documento) -> List[str]:
        """Vinculos da montagem que a ultima leitura de componentes nao reconheceu (o real informa; os outros nao)."""
        return []

    @abstractmethod
    def mais_recente(self, pn: str, tipo: str) -> Documento:
        """Documento mais recente do PN em qualquer estado (ex.: PN novo ainda em trabalho)."""

    @abstractmethod
    def revisao_em_andamento(self, pn: str, tipo: str) -> bool:
        """True se ja existe revisao do PN ainda nao liberada."""

    @abstractmethod
    def existe_pn(self, pn: str, tipo: str) -> bool:
        """True se o PN ja existe, em qualquer revisao e estado."""

    @abstractmethod
    def caminho(self, doc: Documento) -> Path:
        """Arquivo do documento no disco, pronto para o CATIA abrir."""

    @abstractmethod
    def save_as(self, doc: Documento, novo_pn: str) -> Documento:
        """Reidentificacao: copia com PN novo, nasce no estado Novo."""

    @abstractmethod
    def new_release(self, doc: Documento) -> Documento:
        """Revisao: revisao seguinte do mesmo PN, a partir de um Liberado."""

    @abstractmethod
    def check_in(self, doc: Documento, link3d: Optional[int] = None,
                 componentes: Optional[List[int]] = None) -> Documento:
        """Sobe o documento. Desenho: link3d = ID do 3D. Montagem: componentes = IDs usados."""

    @abstractmethod
    def descartar(self, doc: Documento) -> None:
        """Descarta o que foi criado e ainda nao subiu (freio de emergencia do rollback)."""


def criar_smarteam(config: Config) -> SmarTeam:
    if config.modo == "SIMULADO":
        try:
            from .smarteam_sim import SmarTeamSimulado
        except ImportError:
            raise ErroCicloPN("MODO=SIMULADO, mas o simulador (ciclopn/smarteam_sim.py) nao esta nesta pasta. "
                              "No PC da empresa rode o ensaio no SmarTeam real: acrescente --ensaio --real")
        return SmarTeamSimulado(config)
    if config.modo == "REAL":
        from .smarteam_real import SmarTeamReal
        return SmarTeamReal(config)
    raise ErroCicloPN("MODO invalido no config: {} (use SIMULADO ou REAL)".format(config.modo))
