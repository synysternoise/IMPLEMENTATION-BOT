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
        total = app.Documents.Count
        anotar("CATIA: {} documento(s) aberto(s)".format(total))
        for i in range(1, min(total, DOCUMENTOS_MOSTRADOS) + 1):
            doc = app.Documents.Item(i)
            anotar("  {} | {}".format(doc.Name, doc.FullName))
        if total > DOCUMENTOS_MOSTRADOS:
            anotar("  ... e mais {} (lista cortada)".format(total - DOCUMENTOS_MOSTRADOS))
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
    _anotar_membros(anotar, "Application ({})".format(progid), app)
    try:
        motor = app.Engine
    except Exception as e:
        anotar("SmarTeam: conectado via {}, mas nao li o Engine: {}".format(progid, e))
        return
    anotar("SmarTeam: Engine OK")
    _anotar_membros(anotar, "Engine", motor)
    sessao, como = pegar_sessao(motor)
    for c in como:
        anotar("SmarTeam: sessao: {}".format(c))
    if sessao is None:
        return
    _anotar_membros(anotar, "Session", sessao)
    for nome in ("UserName", "UserLogin", "DatabaseName", "DBName", "Name"):
        valor = _ler(sessao, nome)
        if valor is not None:
            anotar("SmarTeam: Session.{} = {}".format(nome, valor))
    for nome in ("ObjectStore", "MetaInfo"):
        obj = _ler(sessao, nome)
        if obj is not None:
            _anotar_membros(anotar, "Session.{}".format(nome), obj)


DOCUMENTOS_MOSTRADOS = 10
_MEMBROS_BASE = {"QueryInterface", "AddRef", "Release", "GetTypeInfoCount", "GetTypeInfo", "GetIDsOfNames", "Invoke"}


def pegar_sessao(motor):
    """(sessao, tentativas). No SmarTeam da empresa Engine.Sessions e metodo: Sessions(0), nao colecao."""
    tentativas = []
    colecao = getattr(motor, "Sessions", None)
    formas = []
    if callable(colecao):
        formas += [("Sessions(0)", lambda: colecao(0)), ("Sessions(1)", lambda: colecao(1)),
                   ("Sessions().Item(0)", lambda: colecao().Item(0))]
    else:
        formas += [("Sessions.Item(0)", lambda: colecao.Item(0)), ("Sessions.Item(1)", lambda: colecao.Item(1))]
    for descricao, forma in formas:
        try:
            sessao = forma()
        except Exception as e:
            tentativas.append("{} falhou: {}".format(descricao, e))
            continue
        if sessao is None:
            tentativas.append("{} devolveu vazio".format(descricao))
            continue
        tentativas.append("{} OK".format(descricao))
        return sessao, tentativas
    return None, tentativas


def membros_com(obj) -> List[str]:
    """Nomes dos metodos/propriedades que um objeto COM declara, com os parametros. So le a
    informacao de tipo; nao chama nada no objeto."""
    try:
        info = obj._oleobj_.GetTypeInfo()
        atributos = info.GetTypeAttr()
    except Exception as e:
        return ["(sem informacao de tipo: {})".format(e)]
    achados = {}
    for i in range(atributos.cFuncs):
        funcao = info.GetFuncDesc(i)
        nomes = info.GetNames(funcao.memid)
        if not nomes or nomes[0] in _MEMBROS_BASE:
            continue
        nome = nomes[0] + ("({})".format(", ".join(nomes[1:])) if len(nomes) > 1 else "")
        tipo = "metodo" if funcao.invkind == 1 else "propriedade"
        achados.setdefault(nomes[0], "{} [{}]".format(nome, tipo))
    for i in range(atributos.cVars):
        nome = info.GetNames(info.GetVarDesc(i).memid)[0]
        achados.setdefault(nome, "{} [propriedade]".format(nome))
    return [achados[n] for n in sorted(achados, key=str.lower)]


def _anotar_membros(anotar, rotulo: str, obj) -> None:
    membros = membros_com(obj)
    anotar("SmarTeam: membros de {} ({}): {}".format(rotulo, len(membros), ", ".join(membros)))


def _ler(obj, nome: str):
    try:
        valor = getattr(obj, nome)
    except Exception:
        return None
    return None if callable(valor) else valor
