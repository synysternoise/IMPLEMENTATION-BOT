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


# Linhas que mostram o que tocou o SmarTeam ou o CATIA numa execucao (para cruzar com o "Last modification" do
# SmarTeam: o programa e o robo usam o login do usuario, entao o SmarTeam mostra o nome dele).
MARCAS_RESUMO = ("INICIO", "CopyFileFromVault", "Save As", "Check In", "check-in", "Replace", "Profile Card",
                 "Impacts", "Error", "FALTA VOCE", "parou", "falhou", "LOTE |", "SUCESSO", "PARCIAL")
MAX_LINHAS_RESUMO = 30


def resumo_dos_logs(pasta: Path, dia: datetime) -> list:
    """Execucoes do dia (um arquivo CicloPN_AAAAMMDD_HHMMSS.log por execucao): hora de inicio e fim e as linhas que
    tocaram o SmarTeam ou o CATIA (MARCAS_RESUMO), no maximo MAX_LINHAS_RESUMO por execucao. So le."""
    prefixo = "CicloPN_{:%Y%m%d}_".format(dia)
    arquivos = sorted(pasta.glob(prefixo + "*.log")) if pasta.is_dir() else []
    saida = ["execucoes do ciclo em {:%d/%m/%Y} ({}): {}".format(dia, pasta, len(arquivos))]
    for arquivo in arquivos:
        try:
            linhas = [l.rstrip() for l in arquivo.read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
        except OSError as e:
            saida.append("  {}: nao li ({})".format(arquivo.name, e))
            continue
        marcadas = [l for l in linhas if any(m in l for m in MARCAS_RESUMO)]
        fim = linhas[-1][:8] if linhas else "?"
        saida.append("  {} (ate {}, {} linha(s)):".format(arquivo.name, fim, len(linhas)))
        saida.extend("    " + l[:200] for l in marcadas[:MAX_LINHAS_RESUMO])
        if len(marcadas) > MAX_LINHAS_RESUMO:
            saida.append("    ... mais {} linha(s) no arquivo".format(len(marcadas) - MAX_LINHAS_RESUMO))
    return saida
