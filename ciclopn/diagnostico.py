"""Fase 0 - Diagnostico do ambiente. So le, nao altera nada.

Verifica Python, pywin32, CATIA (versao e documentos abertos), os nomes de automacao do
SmarTeam registrados no Windows e, se pedido, a conexao com o SmarTeam.
O resultado vai para o log e para o terminal.
"""
import logging
import platform
import struct
import sys
from typing import List

from .config import Config

log = logging.getLogger("ciclopn.diagnostico")


def executar(config: Config, testar_smarteam: bool = False) -> List[str]:
    linhas: List[str] = []

    def anotar(texto: str) -> None:
        linhas.append(texto)
        log.info("DIAG | %s", texto)

    anotar("Python {} ({} bits) em {}".format(platform.python_version(), struct.calcsize("P") * 8,
                                              platform.platform()))
    anotar("Raiz do projeto: {} | MODO={}".format(config.raiz, config.modo))

    if sys.platform != "win32":
        anotar("Nao e Windows: CATIA e SmarTeam nao se aplicam aqui")
        return linhas

    try:
        import win32com.client  # type: ignore  # noqa: F401
        anotar("pywin32: OK")
    except ImportError:
        anotar("pywin32: NAO INSTALADO (pip install pywin32)")
        return linhas

    _catia(anotar)
    _progids(anotar)
    if testar_smarteam:
        _smarteam(config, anotar)
    return linhas


def _catia(anotar) -> None:
    from .catia.base import ErroCatia
    from .catia.com import conectar_catia
    try:
        app = conectar_catia()
    except ErroCatia as e:
        anotar("CATIA: {}".format(e))
        return
    try:
        cfg = app.SystemConfiguration
        anotar("CATIA: V{} R{} SP{}".format(cfg.Version, cfg.Release, cfg.ServicePack))
    except Exception as e:
        anotar("CATIA: conectado, mas nao li a versao: {}".format(e))
    try:
        anotar("CATIA: {} documento(s) aberto(s)".format(app.Documents.Count))
        for i in range(1, app.Documents.Count + 1):
            doc = app.Documents.Item(i)
            anotar("  {} | {}".format(doc.Name, doc.FullName))
    except Exception as e:
        anotar("CATIA: falha ao listar documentos: {}".format(e))


def _progids(anotar) -> None:
    import winreg  # type: ignore
    achados = []
    with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "") as raiz:
        i = 0
        while True:
            try:
                nome = winreg.EnumKey(raiz, i)
            except OSError:
                break
            i += 1
            baixo = nome.lower()
            if "smar" in baixo or baixo.startswith("smapplic") or baixo.startswith("catia."):
                achados.append(nome)
    anotar("Nomes de automacao encontrados ({}): {}".format(len(achados), ", ".join(achados) or "nenhum"))


def _smarteam(config: Config, anotar) -> None:
    from .erros import ErroSmarTeam
    from .smarteam_real import conectar_smarteam
    try:
        app, progid, tentativas = conectar_smarteam(config)
    except ErroSmarTeam as e:
        anotar("SmarTeam: {}".format(e))
        return
    for t in tentativas:
        anotar("SmarTeam: {}".format(t))
    try:
        motor = app.Engine
        anotar("SmarTeam: Engine OK")
        anotar("SmarTeam: sessoes abertas: {}".format(motor.Sessions.Count))
    except Exception as e:
        anotar("SmarTeam: conectado via {}, mas falhou ao ler Engine/Sessions: {}".format(progid, e))
