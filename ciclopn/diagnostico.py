"""Fase 0 - Diagnostico do ambiente. So le, nao altera nada.

Verifica Python, pywin32, CATIA (versao e documentos abertos), os nomes de automacao do
SmarTeam registrados no Windows e, se pedido, a conexao com o SmarTeam.
O resultado vai para o log e para o terminal.
"""
import logging
import platform
import struct
import sys
from pathlib import Path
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
    for nome in ("SessionName", "ApplicationName", "ConfigurationName", "UserLoggedOn", "DefaultLanguage"):
        valor = _ler(sessao, nome)
        if valor is not None and not _e_com(valor):
            anotar("SmarTeam: Session.{} = {}".format(nome, valor))
    objetos = [app, motor, sessao]
    for nome in OBJETOS_DA_SESSAO:
        obj = _ler(sessao, nome)
        if _e_com(obj):
            objetos.append(obj)
            _anotar_membros(anotar, "Session.{}".format(nome), obj)
    _api(config, anotar, objetos)


def _api(config: Config, anotar, objetos) -> None:
    """Todos os tipos das bibliotecas do SmarTeam vao para um arquivo (no relatorio, so o total)."""
    arquivo = Path(str(config.raiz)) / "smarteam_api.txt"
    try:
        detalhe = api_com(objetos, detalhe=True)
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text("\n".join(detalhe) + "\n", encoding="utf-8")
        tipos = sum(1 for linha in detalhe if linha.startswith(("interface ", "enum ")))
        anotar("SmarTeam: API com {} tipos (e descricoes) gravada em {}".format(tipos, arquivo))
    except OSError as e:
        anotar("SmarTeam: nao gravei {}: {}".format(arquivo, e))


DOCUMENTOS_MOSTRADOS = 10
OBJETOS_DA_SESSAO = ("ObjectStore", "MetaInfo", "Database", "Services", "SmSecurity", "UserMetaInfo", "Constants")
_TKIND_ENUM, _TKIND_INTERFACE, _TKIND_DISPATCH = 0, 3, 4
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
        info.GetTypeAttr()
    except Exception as e:
        return ["(sem informacao de tipo: {})".format(e)]
    return _membros_do_tipo(info)


def _membros_do_tipo(info, detalhe: bool = False) -> List[str]:
    atributos = info.GetTypeAttr()
    achados = {}
    for i in range(atributos.cFuncs):
        funcao = info.GetFuncDesc(i)
        nomes = info.GetNames(funcao.memid)
        if not nomes or nomes[0] in _MEMBROS_BASE:
            continue
        nome = nomes[0] + ("({})".format(", ".join(nomes[1:])) if len(nomes) > 1 else "")
        tipo = "metodo" if funcao.invkind == 1 else "propriedade"
        texto = "{} [{}]".format(nome, tipo)
        if detalhe:
            texto += _descricao(info, funcao.memid)
        achados.setdefault(nomes[0], texto)
    for i in range(atributos.cVars):
        variavel = info.GetVarDesc(i)
        nome = info.GetNames(variavel.memid)[0]
        texto = "{} [propriedade]".format(nome)
        if detalhe:
            texto += _descricao(info, variavel.memid)
        achados.setdefault(nome, texto)
    return [achados[n] for n in sorted(achados, key=str.lower)]


def _descricao(info, memid) -> str:
    try:
        texto = info.GetDocumentation(memid)[1]
    except Exception:
        return ""
    return " - {}".format(texto) if texto else ""


def nome_do_tipo(obj) -> str:
    try:
        return obj._oleobj_.GetTypeInfo().GetDocumentation(-1)[0]
    except Exception:
        return "?"


def api_com(objetos, detalhe: bool = False) -> List[str]:
    """Todos os tipos (interfaces e enumeracoes) das bibliotecas de tipo de onde vem os objetos.
    Resumo: uma linha por tipo. Detalhe: uma linha por membro, com a descricao. So le."""
    bibliotecas = {}
    for obj in objetos:
        try:
            tlb = obj._oleobj_.GetTypeInfo().GetContainingTypeLib()[0]
            bibliotecas.setdefault(tlb.GetDocumentation(-1)[0], tlb)
        except Exception:
            continue
    linhas = []
    for nome_bib in sorted(bibliotecas, key=str.lower):
        tlb = bibliotecas[nome_bib]
        total = tlb.GetTypeInfoCount()
        linhas.append("Biblioteca {} ({} tipos)".format(nome_bib, total))
        vistos = set()
        for i in range(total):
            try:
                tipo = tlb.GetTypeInfoType(i)
                nome = tlb.GetDocumentation(i)[0]
                if nome in vistos or tipo not in (_TKIND_ENUM, _TKIND_INTERFACE, _TKIND_DISPATCH):
                    continue
                vistos.add(nome)
                info = tlb.GetTypeInfo(i)
                if tipo == _TKIND_ENUM:
                    membros = _valores_enum(info)
                    rotulo = "enum"
                else:
                    membros = _membros_do_tipo(info, detalhe)
                    rotulo = "interface"
            except Exception as e:
                linhas.append("  tipo {}: nao li: {}".format(i, e))
                continue
            if detalhe:
                linhas.append("{} {}{}".format(rotulo, nome, _descricao_tipo(tlb, i)))
                linhas.extend("    " + m for m in membros)
            else:
                linhas.append("{} {} ({}): {}".format(rotulo, nome, len(membros), ", ".join(membros)))
    return linhas


def _valores_enum(info) -> List[str]:
    valores = []
    for i in range(info.GetTypeAttr().cVars):
        variavel = info.GetVarDesc(i)
        valores.append("{}={}".format(info.GetNames(variavel.memid)[0], variavel.value))
    return valores


def _descricao_tipo(tlb, i) -> str:
    try:
        texto = tlb.GetDocumentation(i)[1]
    except Exception:
        return ""
    return " - {}".format(texto) if texto else ""


def _e_com(valor) -> bool:
    return hasattr(valor, "_oleobj_")


def _anotar_membros(anotar, rotulo: str, obj) -> None:
    membros = membros_com(obj)
    anotar("SmarTeam: membros de {} [{}] ({}): {}".format(rotulo, nome_do_tipo(obj), len(membros),
                                                          ", ".join(membros)))


def _ler(obj, nome: str):
    try:
        valor = getattr(obj, nome)
    except Exception:
        return None
    if _e_com(valor):
        return valor   # objeto COM: o CDispatch do pywin32 e "callable", mas e propriedade
    return None if callable(valor) else valor
