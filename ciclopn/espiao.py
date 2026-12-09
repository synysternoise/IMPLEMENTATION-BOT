"""Espiao de telas: so observa. Grava em <raiz>\\espiao.txt o que aparece na tela enquanto o usuario faz a mao o
SmarTeam > Save As, o Profile Card e o check-in (pedido do usuario, 2026-12-01), para depois automatizar essas telas.

Comando: python -m ciclopn espiar [--minutos 20]   (para antes com Ctrl+C)

O que registra (pywinauto, leitura UIA, sem clicar em nada):
  - cada janela que vem para a frente ou aparece (dialogos, menus abertos): titulo, classe e os controles dela
    (tipo, nome, id de automacao, valor de campos de texto/listas);
  - o controle que recebe o foco (botao/campo/menu em que o usuario clicou ou entrou);
  - o que mudou nos campos da janela da frente (ex.: Part Number "" -> "X"), lido a cada meio segundo.
Nao registra teclas digitadas e ignora campo de senha. Da janela principal do CATIA so pega titulo e menus
(a arvore inteira seria enorme).
"""
import logging
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .config import Config
from .erros import ErroCicloPN

log = logging.getLogger("ciclopn.espiao")

MAX_CONTROLES = 400
TIPOS_COM_VALOR = ("Edit", "ComboBox", "Document", "Spinner", "CheckBox", "RadioButton")
CLASSE_MENU = "#32768"
# Espiao da abertura (2026-12-09): so janelas destes programas; nada de Teams, Outlook, navegador...
PROCESSOS_DO_CICLO = ("smarteam.exe", "cnext.exe")


class Controle(object):
    """Um controle lido da tela (dados simples, sem COM)."""

    def __init__(self, tipo: str, nome: str, ident: str = "", classe: str = "", valor: Optional[str] = None,
                 nivel: int = 0):
        self.tipo, self.nome, self.ident, self.classe, self.valor, self.nivel = tipo, nome, ident, classe, valor, nivel

    def chave(self) -> str:
        return "{}|{}|{}".format(self.tipo, self.ident, self.nome)

    def texto(self) -> str:
        partes = ["{}{}".format("  " * self.nivel, self.tipo), repr(self.nome)]
        if self.ident:
            partes.append("id=" + self.ident)
        if self.classe:
            partes.append("classe=" + self.classe)
        if self.valor is not None:
            partes.append("valor=" + repr(self.valor))
        return " ".join(partes)


class Janela(object):
    def __init__(self, ident: int, titulo: str, classe: str, controles: List[Controle]):
        self.ident, self.titulo, self.classe, self.controles = ident, titulo, classe, controles

    def valores(self) -> Dict[str, str]:
        return {c.chave(): c.valor for c in self.controles if c.valor is not None}


class Espiao(object):
    """Logica do espiao, separada da tela (fonte) para poder testar."""

    def __init__(self, fonte, escrever: Callable[[str], None]):
        self.fonte = fonte
        self.escrever = escrever
        self.vistas: Dict[Tuple[int, str], Janela] = {}
        self.frente: Optional[Tuple[int, str]] = None
        self.foco = ""

    def _registrar(self, texto: str) -> None:
        self.escrever("{} | {}".format(datetime.now().strftime("%H:%M:%S.%f")[:-3], texto))

    def _mostrar_janela(self, janela: Janela, motivo: str) -> None:
        self._registrar("JANELA {}: {!r} (classe {}, {} controle(s))".format(
            motivo, janela.titulo, janela.classe, len(janela.controles)))
        for c in janela.controles:
            self.escrever("      " + c.texto())

    def passo(self) -> None:
        # menus abertos e outras janelas novas (nao precisam vir para a frente)
        for janela in self.fonte.janelas_novas():
            chave = (janela.ident, janela.titulo)
            if chave not in self.vistas:
                self.vistas[chave] = janela
                self._mostrar_janela(janela, "MENU ABERTO" if janela.classe == CLASSE_MENU else "NOVA")
        janela = self.fonte.janela_da_frente()
        if janela is not None:
            chave = (janela.ident, janela.titulo)
            anterior = self.vistas.get(chave)
            if chave != self.frente:
                self.frente = chave
                if anterior is None:
                    self._mostrar_janela(janela, "NA FRENTE")
                else:
                    self._registrar("JANELA NA FRENTE (ja vista): {!r}".format(janela.titulo))
            elif anterior is not None:
                antes, depois = anterior.valores(), janela.valores()
                for k in sorted(set(antes) | set(depois)):
                    if antes.get(k) != depois.get(k):
                        self._registrar("CAMPO {!r}: {!r} -> {!r}".format(k, antes.get(k), depois.get(k)))
            self.vistas[chave] = janela
        foco = self.fonte.foco()
        if foco and foco != self.foco:
            self.foco = foco
            self._registrar("FOCO: " + foco)


class FonteTela(object):
    """Le a tela de verdade com pywinauto (backend UIA). So leitura."""

    def __init__(self, processos: Optional[Tuple[str, ...]] = None):
        """processos: so janelas desses programas (nome do .exe); None = todas (comando espiar)."""
        try:
            from pywinauto import Desktop  # type: ignore
            import win32gui  # type: ignore
        except ImportError as e:
            raise ErroCicloPN("falta biblioteca: {} (pip install pywinauto)".format(e))
        self.desktop = Desktop(backend="uia")
        self.win32gui = win32gui
        self.conhecidas = set()
        self.processos = {p.lower() for p in processos} if processos else None
        self._nomes: Dict[int, str] = {}

    def _permitida(self, info) -> bool:
        if self.processos is None:
            return True
        try:
            pid = int(info.process_id)
        except Exception:
            return False
        if pid not in self._nomes:
            self._nomes[pid] = _nome_do_processo(pid)
        return self._nomes[pid] in self.processos

    def _controles(self, elemento, so_menus: bool = False) -> List[Controle]:
        saida: List[Controle] = []

        def andar(el, nivel):
            if len(saida) >= MAX_CONTROLES:
                return
            try:
                info = el.element_info
                tipo = str(info.control_type or "")
                if so_menus and tipo not in ("MenuBar", "MenuItem", "Menu"):
                    filhos = [] if nivel > 2 else el.children()
                else:
                    valor = None
                    senha = False
                    try:
                        senha = bool(info.element.CurrentIsPassword)
                    except Exception:
                        pass
                    if tipo in TIPOS_COM_VALOR and not senha:
                        valor = _valor(el, tipo)
                    saida.append(Controle(tipo, str(info.name or ""), str(info.automation_id or ""),
                                          str(info.class_name or ""), valor, nivel))
                    filhos = el.children()
            except Exception:
                return
            for f in filhos:
                andar(f, nivel + 1)

        andar(elemento, 0)
        return saida

    def _janela(self, el) -> Janela:
        info = el.element_info
        titulo = str(info.name or "")
        catia = titulo.startswith("CATIA V5")
        return Janela(int(info.handle or 0), titulo, str(info.class_name or ""),
                      self._controles(el, so_menus=catia))

    def janela_da_frente(self) -> Optional[Janela]:
        try:
            hwnd = self.win32gui.GetForegroundWindow()
            if not hwnd:
                return None
            janela = self.desktop.window(handle=hwnd).wrapper_object()
            if not self._permitida(janela.element_info):
                return None
            return self._janela(janela)
        except Exception:
            return None

    def janelas_novas(self) -> List[Janela]:
        novas = []
        try:
            todas = self.desktop.windows(visible_only=True)
        except Exception:
            return novas
        atuais = set()
        for w in todas:
            try:
                info = w.element_info
                chave = (int(info.handle or 0), str(info.name or ""))
                atuais.add(chave)
                if chave in self.conhecidas or not self._permitida(info):
                    continue
                if info.class_name == CLASSE_MENU or _de_interesse(str(info.name or "")):
                    novas.append(self._janela(w))
            except Exception:
                continue
        self.conhecidas = atuais
        return novas

    def foco(self) -> str:
        try:
            from pywinauto.uia_defines import IUIA  # type: ignore
            from pywinauto.uia_element_info import UIAElementInfo  # type: ignore
            info = UIAElementInfo(IUIA().iuia.GetFocusedElement())
            if not self._permitida(info):
                return ""
            return "{} {!r} id={} (janela {!r})".format(info.control_type, info.name, info.automation_id,
                                                        _titulo_da_janela(info))
        except Exception:
            return ""


def _nome_do_processo(pid: int) -> str:
    """Nome do .exe do processo (minusculo); "" se nao der (a janela fica de fora)."""
    try:
        import os
        import win32api  # type: ignore
        import win32process  # type: ignore
        alca = win32api.OpenProcess(0x0400 | 0x0010, False, int(pid))   # QUERY_INFORMATION | VM_READ
        try:
            return os.path.basename(win32process.GetModuleFileNameEx(alca, 0)).lower()
        finally:
            win32api.CloseHandle(alca)
    except Exception:
        return ""


def _valor(el, tipo: str) -> Optional[str]:
    for metodo in ("get_value", "selected_text", "window_text"):
        try:
            if tipo in ("CheckBox", "RadioButton"):
                return str(el.get_toggle_state())
            valor = getattr(el, metodo)()
            if valor is not None:
                return str(valor)
        except Exception:
            continue
    return None


def _titulo_da_janela(info) -> str:
    try:
        atual = info
        for _ in range(20):
            pai = atual.parent
            if pai is None or not pai.name and not pai.handle:
                break
            if pai.control_type == "Window":
                return str(pai.name)
            atual = pai
    except Exception:
        pass
    return ""


def _de_interesse(titulo: str) -> bool:
    t = titulo.lower()
    return any(p in t for p in ("smarteam", "save", "profile", "check", "life cycle", "catia", "replace", "error"))


def executar(config: Config, minutos: float = 20.0, intervalo: float = 0.5, fonte=None,
             relogio=time.monotonic, dormir=time.sleep) -> Path:
    arquivo = Path(str(config.raiz)) / "espiao.txt"
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    fonte = fonte or FonteTela()
    with open(str(arquivo), "w", encoding="utf-8") as saida:
        def escrever(texto: str) -> None:
            saida.write(texto + "\n")
            saida.flush()

        escrever("Espiao de telas (so leitura) - inicio {}".format(datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        espiao = Espiao(fonte, escrever)
        fim = relogio() + minutos * 60
        print("Espiao ligado por ate {:.0f} min. Faca agora o Save As, o Profile Card e o check-in a mao. "
              "Ctrl+C para parar.".format(minutos))
        try:
            while relogio() < fim:
                try:
                    espiao.passo()
                except Exception as e:   # o espiao nunca pode derrubar nada: anota e segue
                    escrever("(falha ao ler a tela: {})".format(e))
                dormir(intervalo)
        except KeyboardInterrupt:
            pass
        escrever("fim {}".format(datetime.now().strftime("%H:%M:%S")))
    return arquivo
