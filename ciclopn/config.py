"""Configuracao do Ciclo de PN.

Le <raiz>/config.txt no formato CHAVE=valor (linhas com # sao comentarios).
A raiz padrao e C:\\CicloPN, ou o que estiver na variavel de ambiente CICLOPN_RAIZ.
Nenhum valor fixo deve ficar espalhado pelo codigo: tudo passa por aqui.
"""
import os
from pathlib import Path
from typing import Dict, Optional, Union

RAIZ_PADRAO = Path(os.environ.get("CICLOPN_RAIZ", r"C:\CicloPN"))

CaminhoLike = Union[str, Path]


class Config:
    def __init__(self, valores: Optional[Dict[str, str]] = None, raiz: Optional[CaminhoLike] = None):
        self.raiz = Path(raiz) if raiz is not None else RAIZ_PADRAO
        self._valores = {str(k).strip().upper(): str(v).strip() for k, v in (valores or {}).items()}

    @classmethod
    def carregar(cls, raiz: Optional[CaminhoLike] = None) -> "Config":
        raiz = Path(raiz) if raiz is not None else RAIZ_PADRAO
        arquivo = raiz / "config.txt"
        valores: Dict[str, str] = {}
        if arquivo.exists():
            for linha in _ler_texto(arquivo).splitlines():
                linha = linha.strip()
                if not linha or linha.startswith("#") or "=" not in linha:
                    continue
                chave, valor = linha.split("=", 1)
                if chave.strip():
                    valores[chave.strip().upper()] = valor.strip()
        return cls(valores, raiz)

    def get(self, chave: str, padrao: str = "") -> str:
        return self._valores.get(chave.upper(), padrao)

    def get_bool(self, chave: str, padrao: bool = False) -> bool:
        valor = self.get(chave, "")
        if valor == "":
            return padrao
        return valor.strip().lower() in ("1", "sim", "s", "true", "yes")

    def definir(self, chave: str, valor: str) -> None:
        """Muda um valor so na memoria (usado em testes). Nao grava no arquivo."""
        self._valores[chave.upper()] = str(valor)

    @property
    def modo(self) -> str:
        # Padrao seguro: sem config, fica no simulado e nunca toca o servidor real.
        return self.get("MODO", "SIMULADO").upper()


def _ler_texto(arquivo: Path) -> str:
    """Le o config salvo pelo Bloco de Notas, em UTF-8 ou no ANSI do Windows."""
    dados = arquivo.read_bytes()
    try:
        return dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        return dados.decode("cp1252", errors="replace")
