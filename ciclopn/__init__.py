"""Ciclo de PN - automacao CATIA V5 + SmarTeam."""

__version__ = "0.1.0"

import logging as _logging

# Biblioteca nao imprime nada sozinha; quem configura a saida e o log.configurar_log.
_logging.getLogger("ciclopn").addHandler(_logging.NullHandler())
