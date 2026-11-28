"""Camada do CATIA: interface (base), CATIA real (com) e CATIA falso para testes (falso)."""
from .base import Catia, ErroCatia, posicao_confere

__all__ = ["Catia", "ErroCatia", "posicao_confere"]
