"""Interface do CATIA usada pelo ciclo.

O ciclo so conversa com esta interface. Existem duas implementacoes:
  - CatiaCOM (catia/com.py): o CATIA V5 de verdade, via pywin32.
  - CatiaFalso (catia/falso.py): imita os arquivos em JSON, para testar o ciclo
    inteiro sem CATIA (testes automaticos).
"""
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, List, Optional, Sequence, Tuple

from ..erros import ErroCicloPN
from ..modelos import Posicao, ResultadoDesenho, ResultadoSubstituicao


class ErroCatia(ErroCicloPN):
    """Falha numa operacao no CATIA."""


class ForaDoLugar(ErroCatia):
    """Peca da montagem fora da posicao esperada (ou que sumiu): nao e falha de leitura do CATIA."""


class Catia(ABC):
    @abstractmethod
    def abrir(self, caminho: Path) -> Any:
        """Abre o arquivo e devolve o documento."""

    @abstractmethod
    def salvar(self, documento: Any) -> None:
        """Salva no mesmo arquivo. Falha se o arquivo for somente leitura (Liberado)."""

    @abstractmethod
    def fechar(self, documento: Any) -> None:
        """Fecha sem salvar."""

    @abstractmethod
    def part_number(self, documento: Any) -> str:
        """Part Number gravado dentro do arquivo."""

    @abstractmethod
    def definir_part_number(self, documento: Any, novo_pn: str) -> None:
        """Troca o Part Number gravado dentro do arquivo."""

    @abstractmethod
    def substituir_componente(self, montagem: Any, pn_antigo: str, caminho_novo: Path,
                              tolerancia: float) -> List[ResultadoSubstituicao]:
        """Troca todas as instancias de pn_antigo (filhas diretas da montagem) pelo arquivo novo,
        garantindo a mesma posicao. Levanta ErroCatia se o PN estiver so em submontagem."""

    @abstractmethod
    def religar_desenho(self, desenho: Any, caminho_antigo: Path, caminho_novo: Path) -> ResultadoDesenho:
        """Faz as vistas que apontam para o 3D antigo apontarem para o novo e atualiza."""

    @abstractmethod
    def executar_macro(self, biblioteca: str, tipo: str, programa: str, funcao: str,
                       parametros: Sequence[Any]) -> Any:
        """Roda uma macro existente (CATScript, catvba ou catvbs)."""

    def documento_novo_ativo(self, pn_novo: str, arquivo_liberado: Any) -> Any:
        """Depois do SmarTeam > Save As: o documento ativo, so se for o novo (gravavel, com o PN novo no nome do arquivo
        ou no Part Number, e nao o arquivo do liberado). Senao ErroCatia: nada pode ser alterado."""
        raise ErroCatia("documento_novo_ativo nao existe neste CATIA")

    def na_sessao(self, caminho: Any) -> str:
        """O arquivo ja esta aberto nesta sessao do CATIA? "" (nao), "aberto" ou "aberto e modificado". So leitura."""
        return ""

    def modificados_na_arvore(self, documento: Any) -> List[str]:
        """Documentos da arvore (raiz e componentes carregados) que o CATIA marca como modificados. So leitura."""
        return []

    def fora_da_arvore(self, documento: Any) -> List[Tuple[str, bool]]:
        """Documentos carregados na sessao que nao sao da arvore do documento: (caminho, modificado). So leitura."""
        return []

    def somente_leitura(self, documento: Any) -> bool:
        """O documento esta aberto somente leitura (o liberado copiado do vault)?"""
        return False

    def componentes_diretos(self, documento: Any) -> Optional[List[str]]:
        """Part Number de cada componente direto da raiz (um por instancia). None: este CATIA nao sabe ler."""
        return None

    def posicoes_diretas(self, documento: Any) -> List[Tuple[str, str, Any]]:
        """(instancia, Part Number, posicao) de cada componente direto da raiz. Padrao: nada (sem como ler)."""
        return []

    def conferir_posicoes(self, documento: Any, esperadas: List[Tuple[str, str, Any]], tolerancia: float,
                          restaurar: bool) -> List[str]:
        """Componentes diretos na posicao esperada; restaura (restaurar) ou da erro. Padrao: nada a conferir."""
        return []

    def atualizar(self, documento: Any) -> bool:
        """Update da montagem (as restricoes de montagem se resolvem e podem mover pecas). False: este CATIA nao faz
        Update (nada a conferir depois)."""
        return False

    def restricoes_com(self, documento: Any, instancias: List[str]) -> List[str]:
        """Restricoes da raiz que usam alguma dessas instancias (nome e elementos), so para o log. Padrao: nada."""
        return []

    def ativo(self) -> Any:
        """Documento ativo (o da frente) no CATIA, ou None se nao houver. So leitura."""
        return None

    def caminho_do_documento(self, documento: Any) -> str:
        """Caminho completo do arquivo do documento (FullName no CATIA). So leitura."""
        return str(getattr(documento, "caminho", "") or "")

    def legenda(self) -> str:
        """Titulo da janela ativa do CATIA. Aberto pelo SmarTeam, ele traz "<PN> <ID> <revisao> <descricao>"
        (teste real de 2026-12-09); aberto pelo arquivo, o caminho. So leitura, "" se nao der."""
        return ""

    def definir_parametros(self, documento: Any, regras: List[Tuple[str, str]]) -> List[str]:
        """Para cada (texto no nome, valor) de 'regras', troca os parametros da raiz do documento com esse texto no
        nome para o valor; devolve o que fez (uma linha por parametro, inclusive o que nao deu). Padrao: nada (CATIA
        falso sem parametros)."""
        return []

    def definir_eccn_parametros(self, documento: Any, valor: str, filtro: str = "ECCN") -> List[str]:
        return self.definir_parametros(documento, [(filtro, valor)])


def posicao_confere(antes: Posicao, depois: Posicao, tolerancia: float) -> bool:
    return antes.diferenca(depois) <= tolerancia
