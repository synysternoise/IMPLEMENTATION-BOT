"""Janela para preencher a CRF com Description e Drawing Code do SmarTeam (tkinter: vem com o Python).

    python janela_crf.py            (ou no PyCharm: botao direito > Run 'janela_crf')
    python -m ciclopn.janela_crf

1. Escolher o arquivo da CRF.
2. "Pesquisar no SmarTeam": le a CRF e o SmarTeam (so leitura) e mostra a tabela. Nada e alterado.
3. "Gerar copia preenchida": copia a CRF para C:\\CicloPN\\preencher_crf\\ e preenche so a copia.

A consulta roda numa thread separada: a janela nao trava. Erros aparecem na propria janela (barra de
status e registro), sem caixa de dialogo. No SmarTeam so ha SELECT direto (ver preencher_crf.py).
"""
import logging
import os
import queue
import re
import sys
import threading
from pathlib import Path
from typing import Callable, List, Optional

from .config import Config
from .erros import ErroCicloPN
from . import preencher_crf as preencher

log = logging.getLogger("ciclopn.janela_crf")

EXTENSOES = (("Excel", "*.xlsb *.xlsx *.xlsm *.xls"), ("Todos os arquivos", "*.*"))
INTERVALO_FILA_MS = 100
LINHA_POR_PN = re.compile(r"^linha \d+: ")
COLUNAS = (("linha", "Linha", 50), ("pn", "PN", 140), ("fonte", "Fonte no SmarTeam", 170),
           ("descricao", "Description (SmarTeam)", 260), ("sit_desc", "Description", 110),
           ("dc", "Drawing Code", 90), ("sit_dc", "Drawing Code ", 110),
           ("crf_desc", "Na CRF: Description", 220), ("crf_dc", "Na CRF: DWG Code", 110),
           ("fora", "Fora do ciclo", 90))
CORES = {preencher.CRF_VAZIO: "#dff3df", preencher.DIFERENTE: "#ffe2b8", preencher.SEM_DADO: "#eeeeee"}


def _iniciar_com() -> bool:
    """Cada thread que usa COM (SmarTeam, Excel) precisa do CoInitialize."""
    try:
        import pythoncom  # type: ignore
    except ImportError:
        return False
    pythoncom.CoInitialize()
    return True


def _encerrar_com(iniciado: bool) -> None:
    if iniciado:
        import pythoncom  # type: ignore
        pythoncom.CoUninitialize()


def crf_padrao(config: Config) -> str:
    pasta = Path(str(config.raiz)) / "crf"
    try:
        nomes = sorted(n for n in os.listdir(str(pasta))
                       if n.lower().endswith((".xlsb", ".xlsx", ".xlsm", ".xls")) and not n.startswith("~$"))
    except OSError:
        return ""
    return str(pasta / nomes[0]) if nomes else ""


class JanelaCRF(object):
    def __init__(self, raiz, config: Config, ensaiar: Callable = None, gravar: Callable = None):
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.config = raiz, config
        self._ensaiar = ensaiar or preencher.ensaiar
        self._gravar = gravar or preencher.gravar_copia
        self.fila: "queue.Queue" = queue.Queue()
        self.resultado: Optional[preencher.Resultado] = None
        self.copia: Optional[Path] = None
        self.ocupado = False

        raiz.title("Preencher CRF com o SmarTeam")
        raiz.geometry("1300x720")
        raiz.minsize(900, 500)
        quadro = ttk.Frame(raiz, padding=8)
        quadro.pack(fill="both", expand=True)

        topo = ttk.Frame(quadro)
        topo.pack(fill="x")
        ttk.Label(topo, text="CRF:").pack(side="left")
        self.arquivo = tk.StringVar(value=crf_padrao(config))
        ttk.Entry(topo, textvariable=self.arquivo).pack(side="left", fill="x", expand=True, padx=4)
        self.bt_escolher = ttk.Button(topo, text="Escolher...", command=self.escolher)
        self.bt_escolher.pack(side="left")

        acoes = ttk.Frame(quadro)
        acoes.pack(fill="x", pady=6)
        self.bt_pesquisar = ttk.Button(acoes, text="Pesquisar no SmarTeam", command=self.pesquisar)
        self.bt_pesquisar.pack(side="left")
        self.sobrescrever = tk.BooleanVar(value=False)
        self.fora_do_ciclo = tk.BooleanVar(value=True)
        ttk.Checkbutton(acoes, text="Sobrescrever o que ja esta preenchido e diferente", variable=self.sobrescrever,
                        command=self._atualizar_contagem).pack(side="left", padx=(16, 4))
        ttk.Checkbutton(acoes, text="Preencher tambem linhas fora do ciclo", variable=self.fora_do_ciclo,
                        command=self._atualizar_contagem).pack(side="left", padx=4)
        self.bt_gravar = ttk.Button(acoes, text="Gerar copia preenchida", command=self.gerar_copia, state="disabled")
        self.bt_gravar.pack(side="left", padx=(16, 4))
        self.bt_pasta = ttk.Button(acoes, text="Abrir pasta das copias", command=self.abrir_pasta)
        self.bt_pasta.pack(side="left", padx=4)
        self.contagem = tk.StringVar(value="")
        ttk.Label(acoes, textvariable=self.contagem).pack(side="left", padx=8)
        self.progresso = ttk.Progressbar(acoes, mode="indeterminate", length=120)
        self.progresso.pack(side="right")

        meio = ttk.PanedWindow(quadro, orient="vertical")
        meio.pack(fill="both", expand=True)
        caixa_tabela = ttk.Frame(meio)
        self.tabela = ttk.Treeview(caixa_tabela, columns=[c for c, _, _ in COLUNAS], show="headings")
        for chave, titulo, largura in COLUNAS:
            self.tabela.heading(chave, text=titulo)
            self.tabela.column(chave, width=largura, stretch=chave in ("descricao", "crf_desc"))
        for situacao, cor in CORES.items():
            self.tabela.tag_configure(situacao, background=cor)
        rolagem_y = ttk.Scrollbar(caixa_tabela, orient="vertical", command=self.tabela.yview)
        rolagem_x = ttk.Scrollbar(caixa_tabela, orient="horizontal", command=self.tabela.xview)
        self.tabela.configure(yscrollcommand=rolagem_y.set, xscrollcommand=rolagem_x.set)
        self.tabela.grid(row=0, column=0, sticky="nsew")
        rolagem_y.grid(row=0, column=1, sticky="ns")
        rolagem_x.grid(row=1, column=0, sticky="ew")
        caixa_tabela.rowconfigure(0, weight=1)
        caixa_tabela.columnconfigure(0, weight=1)
        meio.add(caixa_tabela, weight=4)

        caixa_registro = ttk.Frame(meio)
        self.registro = tk.Text(caixa_registro, height=8, wrap="none", state="disabled")
        rolagem_r = ttk.Scrollbar(caixa_registro, orient="vertical", command=self.registro.yview)
        self.registro.configure(yscrollcommand=rolagem_r.set)
        self.registro.pack(side="left", fill="both", expand=True)
        rolagem_r.pack(side="right", fill="y")
        meio.add(caixa_registro, weight=1)

        self.status = tk.StringVar(value="Escolha a CRF e clique em Pesquisar no SmarTeam. Nada e alterado.")
        self.rotulo_status = tk.Label(quadro, textvariable=self.status, anchor="w")
        self.rotulo_status.pack(fill="x", pady=(6, 0))
        raiz.after(INTERVALO_FILA_MS, self._ler_fila)

    # ------------------------------------------------------------ acoes
    def escolher(self) -> None:
        from tkinter import filedialog
        atual = self.arquivo.get().strip()
        pasta = os.path.dirname(atual) if atual else str(Path(str(self.config.raiz)) / "crf")
        escolhido = filedialog.askopenfilename(parent=self.tk, title="CRF", initialdir=pasta, filetypes=EXTENSOES)
        if escolhido:
            self.arquivo.set(escolhido)

    def pesquisar(self) -> None:
        arquivo = self.arquivo.get().strip()
        if not arquivo:
            self._mostrar_erro("Escolha o arquivo da CRF.")
            return
        self.resultado, self.copia = None, None
        self.tabela.delete(*self.tabela.get_children())
        self.contagem.set("")
        self._rodar("Pesquisando no SmarTeam (so leitura)...",
                    lambda anotar: self._ensaiar(self.config, arquivo, anotar), self._pesquisa_terminou)

    def gerar_copia(self) -> None:
        if self.resultado is None:
            return
        valores = self._valores()
        if not valores:
            self._mostrar_erro("Nada para preencher: o SmarTeam nao tem valor para nenhuma celula vazia.")
            return
        resultado = self.resultado
        self._rodar("Gerando a copia preenchida (a CRF original nao e alterada)...",
                    lambda anotar: self._gravar(self.config, resultado, valores, anotar), self._copia_terminou)

    def abrir_pasta(self) -> None:
        pasta = preencher.pasta_saida(self.config)
        if not pasta.is_dir():
            self._mostrar_erro("A pasta {} ainda nao existe: gere uma copia primeiro.".format(pasta))
            return
        try:
            os.startfile(str(pasta))   # type: ignore  # so Windows
        except (AttributeError, OSError) as e:
            self._mostrar_erro("Nao abri a pasta {}: {}".format(pasta, e))

    # ------------------------------------------------------------ segundo plano
    def _rodar(self, texto: str, funcao: Callable, ao_terminar: Callable) -> None:
        if self.ocupado:
            return
        self._ocupar(True, texto)

        def alvo():
            com = _iniciar_com()
            try:
                retorno = funcao(lambda t: self.fila.put(("log", t)))
                self.fila.put(("fim", ao_terminar, retorno, None))
            except ErroCicloPN as e:
                self.fila.put(("fim", ao_terminar, None, str(e)))
            except Exception as e:   # nada pode morrer em silencio: vai para a janela e para o log
                log.exception("JANELA | erro inesperado")
                self.fila.put(("fim", ao_terminar, None, "erro inesperado: {}: {}".format(type(e).__name__, e)))
            finally:
                _encerrar_com(com)

        threading.Thread(target=alvo, daemon=True).start()

    def _ler_fila(self) -> None:
        try:
            while True:
                mensagem = self.fila.get_nowait()
                if mensagem[0] == "log":
                    if not LINHA_POR_PN.match(mensagem[1]):
                        self._registrar(mensagem[1])
                else:
                    _, ao_terminar, retorno, erro = mensagem
                    self._ocupar(False)
                    if erro:
                        self._mostrar_erro(erro)
                    else:
                        ao_terminar(retorno)
        except queue.Empty:
            pass
        try:
            self.tk.after(INTERVALO_FILA_MS, self._ler_fila)
        except Exception:
            pass   # janela fechada

    def _ocupar(self, ocupado: bool, texto: str = "") -> None:
        self.ocupado = ocupado
        estado = "disabled" if ocupado else "normal"
        for botao in (self.bt_pesquisar, self.bt_escolher):
            botao.configure(state=estado)
        self.bt_gravar.configure(state="disabled" if ocupado or self.resultado is None else "normal")
        if ocupado:
            self.progresso.start(12)
            self._mostrar(texto)
        else:
            self.progresso.stop()

    # ------------------------------------------------------------ resultados
    def _pesquisa_terminou(self, resultado: preencher.Resultado) -> None:
        self.resultado = resultado
        for l in resultado.linhas:
            self.tabela.insert("", "end", values=(l.linha, l.pn, l.fonte, l.descricao, l.situacao_descricao,
                                                  l.drawing_code, l.situacao_dc, l.descricao_crf,
                                                  l.drawing_code_crf, "sim" if l.fora_do_ciclo else ""),
                               tags=(l.situacao_descricao,))
        self.bt_gravar.configure(state="normal")
        self._atualizar_contagem()
        texto = preencher.resumo(resultado.linhas, resultado.nao_pesquisados)
        if resultado.tabela.coluna_drawing_code is None:
            texto += " | A CRF nao tem coluna de Drawing Code (veja o registro)"
        if resultado.nao_pesquisados:
            self._mostrar_erro(texto)
        else:
            self._mostrar(texto + " | Confira e clique em Gerar copia preenchida.")

    def _copia_terminou(self, copia: Path) -> None:
        self.copia = copia
        self._mostrar("Copia preenchida: {} (a CRF original nao foi alterada)".format(copia))

    def _valores(self) -> List[tuple]:
        if self.resultado is None:
            return []
        return preencher.valores_a_gravar(self.resultado, self.sobrescrever.get(), self.fora_do_ciclo.get())

    def _atualizar_contagem(self) -> None:
        if self.resultado is not None:
            self.contagem.set("Vai preencher {} celula(s)".format(len(self._valores())))

    # ------------------------------------------------------------ mensagens (sempre na janela)
    def _registrar(self, texto: str) -> None:
        self.registro.configure(state="normal")
        self.registro.insert("end", texto + "\n")
        self.registro.see("end")
        self.registro.configure(state="disabled")

    def _mostrar(self, texto: str) -> None:
        self.status.set(texto)
        self.rotulo_status.configure(foreground="black")

    def _mostrar_erro(self, texto: str) -> None:
        self.status.set("ERRO: " + texto)
        self.rotulo_status.configure(foreground="#b00020")
        self._registrar("ERRO: " + texto)


def main(argv=None) -> int:
    import tkinter as tk
    from .log import configurar_log
    raiz_projeto = None
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) >= 2 and argv[0] == "--raiz":
        raiz_projeto = argv[1]
    config = Config.carregar(raiz_projeto)
    configurar_log(config, "janela: preencher CRF")
    janela = tk.Tk()
    JanelaCRF(janela, config)
    janela.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
