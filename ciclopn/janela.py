"""Janela (interface) do lote: escolher a planilha, conferir (ensaio) ou executar, e acompanhar linha a linha.

Abre com `python -m ciclopn janela` (ou CicloPN.bat na pasta do projeto). O lote roda num processo separado
(`python -m ciclopn lote ...`), o mesmo comando da linha de comando: a janela so mostra a saida dele, e o botao Parar
encerra esse processo. Usa so tkinter (vem com o Python), nada para instalar.
"""
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path
from typing import List, Optional

from .config import Config

ENSAIO, REAL = "ensaio", "real"
PASTA_DO_PACOTE = Path(__file__).resolve().parent.parent


def montar_comando(planilha: str, modo: str, refazer: bool = False, python: Optional[str] = None,
                   raiz: Optional[str] = None) -> List[str]:
    """Linha de comando do lote para o modo escolhido na janela."""
    comando = [python or python_de_console(sys.executable), "-u", "-m", "ciclopn"]
    if raiz:
        comando += ["--raiz", str(raiz)]
    comando += ["lote", str(planilha), "--real"]
    if modo == ENSAIO:
        comando.append("--ensaio")
    elif modo != REAL:
        raise ValueError("modo desconhecido: {}".format(modo))
    if refazer:
        comando.append("--refazer")
    return comando


def python_de_console(executavel: str) -> str:
    """A janela pode ter sido aberta com pythonw.exe (sem console); o lote roda com o python.exe da mesma pasta."""
    caminho = Path(executavel)
    if caminho.name.lower() == "pythonw.exe":
        irmao = caminho.with_name("python.exe")
        if irmao.exists():
            return str(irmao)
    return str(caminho)


def _arquivo_memoria(config: Config) -> Path:
    return Path(str(config.raiz)) / "janela_ultima_planilha.txt"


def abrir(config: Config) -> None:
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext

    raiz = tk.Tk()
    raiz.title("Ciclo de PN - lote")
    raiz.geometry("980x640")
    fila: "queue.Queue[Optional[str]]" = queue.Queue()
    estado = {"processo": None}

    planilha = tk.StringVar()
    try:
        planilha.set(_arquivo_memoria(config).read_text(encoding="utf-8").strip())
    except OSError:
        pass
    modo = tk.StringVar(value=ENSAIO)
    refazer = tk.BooleanVar(value=False)
    situacao = tk.StringVar(value="Escolha a planilha do lote e clique Rodar.")

    def escrever(texto: str) -> None:
        tag = ""
        limpo = texto.strip()
        if limpo.startswith("OK:") or limpo.startswith("ENSAIO OK:"):
            tag = "ok"
        elif limpo.startswith("ERRO") or limpo.startswith("ENSAIO ERRO") or "LOTE PARADO" in limpo:
            tag = "erro"
        elif limpo.startswith("PARCIAL") or "FALTA VOCE" in limpo:
            tag = "atencao"
        elif limpo.startswith("["):
            tag = "titulo"
        saida.insert("end", texto + "\n", tag)
        saida.see("end")

    def procurar() -> None:
        escolhido = filedialog.askopenfilename(title="Planilha do lote",
                                               filetypes=[("Excel", "*.xlsx *.xlsm"), ("Todos", "*.*")])
        if escolhido:
            planilha.set(escolhido)

    def criar_modelo() -> None:
        from .lote import criar_modelo as criar
        destino = filedialog.asksaveasfilename(title="Criar planilha modelo", defaultextension=".xlsx",
                                               initialfile="lote_ciclopn.xlsx", filetypes=[("Excel", "*.xlsx")])
        if not destino:
            return
        try:
            if Path(destino).exists():
                Path(destino).unlink()   # o proprio dialogo ja perguntou se substitui
            criado = criar(destino)
        except Exception as e:
            messagebox.showerror("Ciclo de PN", "Nao consegui criar a planilha: {}".format(e))
            return
        planilha.set(str(criado))
        escrever("Planilha modelo criada: {}".format(criado))
        abrir_no_excel()

    def abrir_no_excel() -> None:
        if planilha.get() and Path(planilha.get()).exists():
            os.startfile(planilha.get())   # type: ignore[attr-defined]  (so Windows)

    def rodar() -> None:
        if estado["processo"] is not None:
            return
        arquivo = planilha.get().strip()
        if not arquivo or not Path(arquivo).is_file():
            messagebox.showwarning("Ciclo de PN", "Escolha a planilha do lote (.xlsx).")
            return
        if modo.get() == REAL and not messagebox.askyesno(
                "Ciclo de PN", "Vai GRAVAR no SmarTeam real (Save As, Profile Card e check-in de cada montagem).\n\n"
                               "Deixe o CATIA aberto, feche a planilha no Excel e nao use o mouse nem o teclado "
                               "enquanto roda.\n\nContinuar?"):
            return
        try:
            _arquivo_memoria(config).write_text(arquivo, encoding="utf-8")
        except OSError:
            pass
        comando = montar_comando(arquivo, modo.get(), refazer.get(), raiz=str(config.raiz))
        saida.delete("1.0", "end")
        escrever("Rodando: " + " ".join(comando[2:]))
        ambiente = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        try:
            processo = subprocess.Popen(comando, cwd=str(PASTA_DO_PACOTE), env=ambiente, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as e:
            messagebox.showerror("Ciclo de PN", "Nao consegui iniciar o lote: {}".format(e))
            return
        estado["processo"] = processo
        botao_rodar.config(state="disabled")
        botao_parar.config(state="normal")
        situacao.set("Rodando... ({})".format("gravando no SmarTeam real" if modo.get() == REAL else "so conferindo"))
        if modo.get() == REAL:
            raiz.iconify()   # a janela nao fica na frente do CATIA enquanto o robo trabalha

        def ler() -> None:
            for linha in iter(processo.stdout.readline, b""):
                fila.put(linha.decode("utf-8", errors="replace").rstrip("\r\n"))
            processo.wait()
            fila.put(None)

        threading.Thread(target=ler, daemon=True).start()

    def parar() -> None:
        processo = estado["processo"]
        if processo is not None and processo.poll() is None:
            processo.terminate()
            escrever("PARADO por voce. A montagem que estava rodando pode ter ficado pela metade: confira a tela do "
                     "CATIA/SmarTeam. O que ja terminou esta gravado na planilha.")

    def acompanhar() -> None:
        try:
            while True:
                linha = fila.get_nowait()
                if linha is None:
                    processo = estado["processo"]
                    codigo = processo.returncode if processo is not None else None
                    estado["processo"] = None
                    botao_rodar.config(state="normal")
                    botao_parar.config(state="disabled")
                    situacao.set("Terminou: {}. O resultado de cada montagem esta na planilha (STATUS e ERRO).".format(
                        "tudo certo" if codigo == 0 else "tem montagem com erro ou parada"))
                    raiz.deiconify()
                    raiz.lift()
                    raiz.bell()
                else:
                    escrever(linha)
        except queue.Empty:
            pass
        raiz.after(150, acompanhar)

    # --- montagem da janela
    topo = tk.Frame(raiz, padx=8, pady=6)
    topo.pack(fill="x")
    tk.Label(topo, text="Planilha do lote:").pack(side="left")
    tk.Entry(topo, textvariable=planilha).pack(side="left", fill="x", expand=True, padx=4)
    tk.Button(topo, text="Procurar...", command=procurar).pack(side="left", padx=2)
    tk.Button(topo, text="Criar planilha modelo...", command=criar_modelo).pack(side="left", padx=2)
    tk.Button(topo, text="Abrir no Excel", command=abrir_no_excel).pack(side="left", padx=2)

    opcoes = tk.LabelFrame(raiz, text="O que fazer", padx=8, pady=4)
    opcoes.pack(fill="x", padx=8)
    tk.Radiobutton(opcoes, text="Conferir (ensaio): so le o SmarTeam e diz o que daria erro; nada e alterado",
                   variable=modo, value=ENSAIO).pack(anchor="w")
    tk.Radiobutton(opcoes, text="Executar: robo faz Save As antes de mudar, depois PN, ECCN, trocas e check-in; para se o liberado mudar",
                   variable=modo, value=REAL).pack(anchor="w")
    tk.Checkbutton(opcoes, text="Refazer montagens que ja estao com STATUS OK", variable=refazer).pack(anchor="w")

    botoes = tk.Frame(raiz, padx=8, pady=6)
    botoes.pack(fill="x")
    botao_rodar = tk.Button(botoes, text="Rodar", width=14, command=rodar)
    botao_rodar.pack(side="left")
    botao_parar = tk.Button(botoes, text="Parar", width=14, command=parar, state="disabled")
    botao_parar.pack(side="left", padx=6)
    tk.Label(botoes, textvariable=situacao, anchor="w").pack(side="left", fill="x", expand=True, padx=8)

    saida = scrolledtext.ScrolledText(raiz, font=("Consolas", 9), wrap="word")
    saida.pack(fill="both", expand=True, padx=8, pady=(0, 8))
    saida.tag_config("ok", foreground="#1b7f2a")
    saida.tag_config("erro", foreground="#c00000")
    saida.tag_config("atencao", foreground="#a06000")
    saida.tag_config("titulo", font=("Consolas", 9, "bold"))

    def fechar() -> None:
        if estado["processo"] is not None and not messagebox.askyesno(
                "Ciclo de PN", "O lote ainda esta rodando. Parar e fechar?"):
            return
        parar()
        raiz.destroy()

    raiz.protocol("WM_DELETE_WINDOW", fechar)
    raiz.after(150, acompanhar)
    raiz.mainloop()
