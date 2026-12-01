"""Modelos de dados compartilhados por todas as fases."""
from dataclasses import dataclass, field
from typing import Dict, List, Optional

# Estados do ciclo de vida (nomes do SmarTeam padrao; confirmar os da empresa na Fase 0).
NOVO = "Novo"
CHECKED_IN = "Checked-in"
CHECKED_OUT = "Checked-out"
LIBERADO = "Liberado"
OBSOLETO = "Obsoleto"

EM_TRABALHO = (NOVO, CHECKED_IN, CHECKED_OUT)   # revisao ainda nao liberada

TIPO_3D = "3D"
TIPO_2D = "2D"

REIDENTIFICACAO = "REIDENTIFICACAO"
REVISAO = "REVISAO"


@dataclass
class Documento:
    """Um documento no SmarTeam (uma revisao de um PN)."""
    id: int
    pn: str
    rev: str
    tipo: str                       # "3D" ou "2D"
    estado: str
    arquivo: str                    # nome do arquivo (ex.: PN1000_A.CATPart)
    link3d: Optional[int] = None    # desenho: ID do 3D para onde aponta
    atualizado: str = ""
    componentes: List[int] = field(default_factory=list)   # montagem: IDs dos componentes usados
    trocas: Dict[int, int] = field(default_factory=dict)   # montagem nova: ID antigo -> ID novo do componente

    def descricao(self) -> str:
        return "{} rev {} ({}, {}, ID {})".format(self.pn, self.rev, self.tipo, self.estado, self.id)


@dataclass
class PedidoMudanca:
    """O que o CRF pede."""
    pn_antigo: str
    pn_novo: str          # na revisao e igual ao antigo
    tipo: str             # REIDENTIFICACAO ou REVISAO
    origem: str = ""      # arquivo do CRF

    def descricao(self) -> str:
        if self.tipo == REIDENTIFICACAO:
            return "reidentificacao {} -> {}".format(self.pn_antigo, self.pn_novo)
        return "revisao de {}".format(self.pn_antigo)


@dataclass
class Posicao:
    """Matriz de posicao do CATIA: 9 valores de rotacao + 3 de translacao (mm)."""
    valores: List[float]

    def diferenca(self, outra: "Posicao") -> float:
        return max(abs(a - b) for a, b in zip(self.valores, outra.valores))


@dataclass
class ResultadoSubstituicao:
    instancia: str
    montagem: str
    posicao_antes: Posicao
    posicao_depois: Posicao
    restaurada: bool = False


@dataclass
class ResultadoDesenho:
    vistas_total: int
    vistas_religadas: int
    cotas_antes: int
    cotas_depois: int
    vistas_ainda_no_antigo: List[str] = field(default_factory=list)
