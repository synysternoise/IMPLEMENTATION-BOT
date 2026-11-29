"""Log do Ciclo de PN: um arquivo por execucao em <raiz>/logs, e a mesma saida no terminal."""
import logging
import sys
from datetime import datetime
from pathlib import Path

from .config import Config

NOME_LOGGER = "ciclopn"


def configurar_log(config: Config, titulo: str) -> Path:
    pasta = config.raiz / "logs"
    pasta.mkdir(parents=True, exist_ok=True)
    arquivo = pasta / "CicloPN_{:%Y%m%d_%H%M%S}.log".format(datetime.now())

    logger = logging.getLogger(NOME_LOGGER)
    logger.setLevel(logging.INFO)
    for handler in list(logger.handlers):
        if isinstance(handler, logging.NullHandler):
            continue   # mantem o silencio padrao da biblioteca quando o log for desligado
        logger.removeHandler(handler)
        handler.close()

    formato = logging.Formatter("%(asctime)s | %(levelname)-5s | %(message)s", "%H:%M:%S")

    em_arquivo = logging.FileHandler(arquivo, encoding="utf-8")
    em_arquivo.setFormatter(formato)
    logger.addHandler(em_arquivo)

    # O console do Windows nem sempre aceita acentos; troca o que nao der por '?'.
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(errors="replace")
        except Exception:
            pass
    no_terminal = logging.StreamHandler(sys.stdout)
    no_terminal.setFormatter(formato)
    logger.addHandler(no_terminal)

    logger.info("INICIO | %s", titulo)
    return arquivo
