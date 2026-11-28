"""Erros do projeto. Toda falha esperada vira uma destas excecoes, com mensagem clara."""


class ErroCicloPN(Exception):
    """Erro geral do ciclo."""


class ErroSmarTeam(ErroCicloPN):
    """Operacao recusada ou falha no SmarTeam (real ou simulado)."""
