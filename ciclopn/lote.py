"""Lote: varias montagens de uma vez a partir de uma planilha simples (pedido do usuario em 2026-12-03: ler a CRF
direto nao da certo; uma planilha modelo com PN afetado, PN novo, PN antes e depois da troca e uma coluna de erro).

Planilha (aba LOTE, cabecalho na linha 1; as colunas sao achadas pelo nome, em qualquer ordem):
    NIVEL | PN AFETADO | PN NOVO | TROCAR DE (PN ANTES) | TROCAR PARA (PN DEPOIS) | STATUS | ERRO / OBSERVACAO | DATA |
    DRAWING CODE | PROJECT CODE
- PROJECT CODE (usuario, 2026-12-09: "pode ser o da planilha"): o robo escreve no Profile Card do PN novo. Vazio = o
  que a ficha trouxer; ficha vazia = as 3 primeiras letras do PN novo (como o usuario fazia a mao). Planilha antiga sem
  a coluna: ela e criada no fim do cabecalho.
- DRAWING CODE (pedido do usuario em 2026-12-05: o Save As travou no Drawing Code vazio do Profile Card): o robo
  escreve na ficha do PN novo. Vazio = fica o do afetado; vazio aqui e no afetado = erro antes de comecar (o Conferir
  ja mostra). Planilha antiga sem a coluna: ela e criada no fim do cabecalho.
- NIVEL (pedido do usuario em 2026-12-03): 1 = a montagem mais de baixo. O lote roda o nivel 1 inteiro, depois o 2 e
  assim por diante (dentro do nivel, na ordem da planilha), porque a montagem de cima recebe o PN novo das de baixo.
  Se a montagem de baixo der erro, a de cima que depende dela (TROCAR PARA = PN NOVO dela) nao roda: erro anotado.
  Planilha sem a coluna NIVEL roda na ordem das linhas.
- Uma montagem com varias trocas: uma linha por troca, repetindo PN AFETADO e PN NOVO (ou deixando os dois vazios
  nas linhas seguintes). Montagem sem troca: so PN AFETADO e PN NOVO.
- A planilha manda: so as trocas escritas nela sao feitas (nada e trocado por conta propria).
- O PN que entra na troca (PN DEPOIS) ja tem que existir no SmarTeam ou ser o PN NOVO de um nivel abaixo no lote.
- O resultado vai para a propria planilha a cada montagem: STATUS (OK, ERRO, PARCIAL, ENSAIO OK, ENSAIO ERRO), o
  motivo em ERRO / OBSERVACAO, a data e a linha pintada (verde, vermelho, amarelo). Montagem com erro: o lote pula
  para a proxima. Linha com STATUS OK nao roda de novo (--refazer roda).
- O lote so para inteiro se uma janela do ciclo ficar aberta na tela (Profile Card, erro, check-in): a proxima
  montagem nao pode comecar por cima dela.
- Relatorio JSON (pedido do usuario em 2026-12-05): ao fim de cada montagem executada (nao no Conferir), a pasta
  "resultados" ao lado da planilha recebe resultado_<PN NOVO>.json (ciclopn/relatorio.py).
"""
import logging
import re
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .config import Config
from .erros import ErroCicloPN

log = logging.getLogger("ciclopn.lote")

ABA = "LOTE"
CABECALHO = ("NIVEL", "PN AFETADO", "PN NOVO", "TROCAR DE (PN ANTES)", "TROCAR PARA (PN DEPOIS)", "STATUS",
             "ERRO / OBSERVACAO", "DATA", "DRAWING CODE", "PROJECT CODE")
# Nomes aceitos para cada coluna (comparados sem acento, pontuacao e caixa); o primeiro que casar vale.
ROTULOS = OrderedDict([
    ("nivel", ("NIVEL", "LEVEL")),
    ("afetado", ("PN AFETADO", "AFFECTED PN", "PN ANTIGO")),
    ("novo", ("PN NOVO", "NEW PN", "NOVO PN")),
    ("drawing", ("DRAWING CODE", "DRAWING", "CODIGO DO DESENHO")),
    ("projeto", ("PROJECT CODE", "PROJECT", "CODIGO DO PROJETO")),
    ("de", ("TROCAR DE", "PN ANTES", "PRE TROCA", "ANTES DA TROCA", "REPLACE")),
    ("para", ("TROCAR PARA", "PN DEPOIS", "POS TROCA", "DEPOIS DA TROCA", "BY")),
    ("status", ("STATUS",)),
    ("erro", ("ERRO", "OBSERVACAO")),
    ("data", ("DATA",)),
])
OK, ERRO, PARCIAL, ENSAIO_OK, ENSAIO_ERRO = "OK", "ERRO", "PARCIAL", "ENSAIO OK", "ENSAIO ERRO"
# PN NOVO escrito assim = revisao (New Release) do PN AFETADO, como na CRF real (usuario, 2026-12-09, foto da planilha).
PALAVRAS_REVISAO = ("REVISION", "REVISAO", "NEW REVISION", "NEW RELEASE")
TEXTO_REVISAO = ("revisao (New Release) de {}: o lote ainda nao faz revisao, so reidentificacao. Nada foi feito nesta "
                 "linha; faca a mao. Montagem de cima que troca esse PN nao roda")
CORES = {OK: "C6EFCE", ERRO: "FFC7CE", PARCIAL: "FFEB9C", ENSAIO_OK: "DDEBF7", ENSAIO_ERRO: "FFC7CE"}

INSTRUCOES = [
    "COMO PREENCHER A ABA LOTE",
    "",
    "Uma linha por troca de componente. Cada montagem e reidentificada (Save As + Profile Card + check-in).",
    "NIVEL: 1 = a montagem mais de baixo; a montagem que usa uma de nivel 1 e nivel 2, e assim por diante.",
    "  O programa roda todo o nivel 1, depois o 2, depois o 3... (dentro do nivel, na ordem da planilha).",
    "  Se uma montagem de baixo der erro, a de cima que recebe o PN novo dela nao roda (erro anotado na linha).",
    "PN AFETADO: a montagem Liberada de hoje.",
    "PN NOVO: o PN que a montagem passa a ter.",
    "DRAWING CODE: o Drawing Code do Profile Card do PN novo (ex.: SA). Vazio = fica o do PN afetado; se o afetado",
    "  tambem nao tiver, a montagem nao roda (o SmarTeam exige). O Conferir mostra qual vai ser usado.",
    "PROJECT CODE (ultima coluna): o Project Code do Profile Card do PN novo. Vazio = o que a ficha trouxer; ficha vazia =",
    "  as 3 primeiras letras do PN novo.",
    "TROCAR DE (PN ANTES): componente da montagem que sai (o X do 'Replace X by Y').",
    "TROCAR PARA (PN DEPOIS): componente que entra no lugar (o Y). Ele ja tem que existir no SmarTeam, ou ser o",
    "  PN NOVO de uma montagem de nivel mais baixo nesta mesma planilha.",
    "Montagem com varias trocas: repita NIVEL, PN AFETADO e PN NOVO em cada linha (ou deixe vazios nas seguintes).",
    "Montagem sem troca: preencha so PN AFETADO e PN NOVO.",
    "Revisao (New Release): escreva REVISION no PN NOVO, como na CRF. O lote ainda nao faz revisao: a linha fica em",
    "  ERRO sem mexer em nada, e a montagem de cima que troca esse PN nao roda.",
    "",
    "Exemplo (PNs ficticios):",
    "  1 | PN-0100 | PN-0200 | PN-0011 | PN-0012   -> a montagem PN-0100 vira PN-0200 e troca PN-0011 por PN-0012",
    "  1 | PN-0100 | PN-0200 | PN-0021 | PN-0022   -> a mesma montagem, segunda troca",
    "  1 | PN-0300 | PN-0400 |         |           -> so reidentifica a montagem PN-0300",
    "  2 | PN-0500 | PN-0600 | PN-0100 | PN-0200   -> montagem de cima: recebe a PN-0200 criada no nivel 1",
    "  (DRAWING CODE e PROJECT CODE ficam depois de DATA: ex. SA e PN0 na primeira linha da montagem PN-0100)",
    "",
    "STATUS, ERRO / OBSERVACAO e DATA sao preenchidos pelo programa. Linha com STATUS OK nao roda de novo.",
    "Verde = OK, vermelho = erro (o motivo fica na coluna ERRO), amarelo = parou para voce terminar na tela.",
    "Feche a planilha no Excel antes de rodar: o programa grava o resultado nela a cada montagem.",
    "",
    "EXECUTAR: o robo abre cada montagem pelo SmarTeam como voce faz (Find Object, Part Number, botao direito > File",
    "  Operation > Open For > read-only) e segue sozinho (Save As, Profile Card, trocas, check-in). Se ele nao conseguir",
    "  abrir, a janela mostra FALTA VOCE: abra voce do mesmo jeito e ele segue. Deixe o SmarTeam aberto. Antes de rodar,",
    "  feche o CATIA e abra de novo (sessao limpa).",
]


@dataclass
class Tarefa:
    """Uma montagem do lote: pode ocupar varias linhas da planilha (uma por troca)."""
    pn_afetado: str
    pn_novo: str
    linhas: List[int] = field(default_factory=list)
    trocas: Dict[str, str] = field(default_factory=OrderedDict)
    erro: str = ""          # erro de preenchimento: a montagem nem roda
    status: str = ""        # STATUS ja escrito na planilha (primeira linha)
    nivel: Optional[int] = None
    drawing_code: str = ""  # DRAWING CODE da planilha (vazio = o do afetado)
    project_code: str = ""  # PROJECT CODE da planilha (vazio = o da ficha; ficha vazia = 3 letras do PN novo)
    # PNs que entram nas trocas e sao criados por outra montagem deste lote (nivel mais baixo): PN -> linha dela
    criados_no_lote: Dict[str, int] = field(default_factory=dict)
    revisao: bool = False   # PN NOVO = REVISION: New Release do PN AFETADO (o lote ainda nao faz)

    @property
    def pn_resultante(self) -> str:
        """PN que sai desta linha (o que a montagem de cima recebe): o novo, ou o proprio afetado na revisao."""
        return self.pn_afetado if self.revisao else self.pn_novo

    def descricao(self) -> str:
        trocas = ", ".join("{} -> {}".format(a, b) for a, b in self.trocas.items())
        return "{}{} -> {}{} (linha{} {})".format("nivel {}: ".format(self.nivel) if self.nivel is not None else "",
                                                 self.pn_afetado or "?", self.pn_novo or "?",
                                               " | trocas: " + trocas if trocas else "",
                                               "s" if len(self.linhas) > 1 else "",
                                               ", ".join(str(n) for n in self.linhas))


def _normal(texto) -> str:
    texto = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^A-Z0-9]+", " ", texto.upper()).strip()


def _celula(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    return str(valor).strip()


def achar_colunas(valores: List) -> Dict[str, int]:
    """{campo: coluna (1..n)} a partir dos textos de uma linha de cabecalho."""
    normais = [_normal(v) for v in valores]
    colunas: Dict[str, int] = {}
    for campo, rotulos in ROTULOS.items():
        for rotulo in (_normal(r) for r in rotulos):
            for i, texto in enumerate(normais, 1):
                if i in colunas.values() or not texto:
                    continue
                if texto == rotulo or texto.startswith(rotulo + " "):
                    colunas[campo] = i
                    break
            if campo in colunas:
                break
    return colunas


def criar_modelo(destino) -> Path:
    """Grava a planilha modelo do lote (aba LOTE vazia + aba COMO PREENCHER). Nao sobrescreve arquivo existente."""
    from openpyxl import Workbook  # type: ignore
    from openpyxl.styles import Font, PatternFill  # type: ignore
    destino = Path(destino)
    if destino.suffix.lower() != ".xlsx":
        destino = destino.with_suffix(".xlsx")
    if destino.exists():
        raise ErroCicloPN("{} ja existe: escolha outro nome (o modelo nao sobrescreve arquivo)".format(destino))
    livro = Workbook()
    aba = livro.active
    aba.title = ABA
    aba.append(list(CABECALHO))
    for i, largura in enumerate((8, 18, 18, 24, 24, 12, 70, 18, 14), 1):
        celula = aba.cell(row=1, column=i)
        celula.font = Font(bold=True)
        celula.fill = PatternFill("solid", fgColor="D9D9D9")
        aba.column_dimensions[celula.column_letter].width = largura
    aba.freeze_panes = "A2"
    ajuda = livro.create_sheet("COMO PREENCHER")
    for linha in INSTRUCOES:
        ajuda.append([linha])
    ajuda["A1"].font = Font(bold=True)
    ajuda.column_dimensions["A"].width = 120
    destino.parent.mkdir(parents=True, exist_ok=True)
    livro.save(str(destino))
    return destino


class Planilha(object):
    """A planilha do lote aberta para ler as tarefas e gravar o resultado de cada uma."""

    def __init__(self, caminho):
        try:
            from openpyxl import load_workbook  # type: ignore
        except ImportError as e:
            raise ErroCicloPN("falta biblioteca: {} (python -m pip install openpyxl)".format(e))
        self.caminho = Path(caminho)
        if self.caminho.suffix.lower() not in (".xlsx", ".xlsm"):
            raise ErroCicloPN("a planilha do lote precisa ser .xlsx (crie pelo modelo): {}".format(self.caminho))
        if not self.caminho.is_file():
            raise ErroCicloPN("planilha nao encontrada: {}".format(self.caminho))
        self.salvar_em = self.caminho
        self.livro = load_workbook(str(self.caminho))
        self.aba = self.livro[ABA] if ABA in self.livro.sheetnames else self.livro.active
        self.linha_cabecalho, self.colunas = 0, {}
        for n in range(1, min(self.aba.max_row, 15) + 1):
            colunas = achar_colunas([c.value for c in self.aba[n]])
            if "afetado" in colunas and "novo" in colunas:
                self.linha_cabecalho, self.colunas = n, colunas
                break
        if not self.linha_cabecalho:
            raise ErroCicloPN("a aba {} nao tem o cabecalho do lote (PN AFETADO, PN NOVO, ...): crie pelo modelo".format(
                self.aba.title))
        proxima = max(self.colunas.values()) + 1
        for campo, titulo in (("status", "STATUS"), ("erro", "ERRO / OBSERVACAO"), ("data", "DATA"),
                              ("drawing", "DRAWING CODE"), ("projeto", "PROJECT CODE")):
            if campo not in self.colunas:   # planilha antiga sem a coluna: cria no fim do cabecalho
                self.aba.cell(row=self.linha_cabecalho, column=proxima, value=titulo)
                self.colunas[campo] = proxima
                proxima += 1

    def _valor(self, linha: int, campo: str) -> str:
        coluna = self.colunas.get(campo)
        return _celula(self.aba.cell(row=linha, column=coluna).value) if coluna else ""

    def tarefas(self) -> List[Tarefa]:
        tarefas: List[Tarefa] = []
        por_chave: Dict[Tuple[str, str], Tarefa] = {}
        ultima: Optional[Tarefa] = None
        for n in range(self.linha_cabecalho + 1, self.aba.max_row + 1):
            afetado, novo = self._valor(n, "afetado"), self._valor(n, "novo")
            de, para = self._valor(n, "de"), self._valor(n, "para")
            if not (afetado or novo or de or para):
                continue
            if not afetado and not novo:
                if ultima is None:
                    tarefas.append(Tarefa("", "", [n], erro="troca sem PN AFETADO e PN NOVO (nem na linha de cima)"))
                    continue
                tarefa = ultima
            else:
                chave = (afetado.upper(), novo.upper())
                tarefa = por_chave.get(chave)
                if tarefa is None:
                    tarefa = Tarefa(afetado, novo, status=self._valor(n, "status").upper(),
                                    revisao=_normal(novo) in PALAVRAS_REVISAO)
                    por_chave[chave] = tarefa
                    tarefas.append(tarefa)
                    if not afetado or not novo:
                        tarefa.erro = "falta {} na linha {}".format("PN AFETADO" if not afetado else "PN NOVO", n)
                    elif afetado.upper() == novo.upper():
                        tarefa.erro = "PN NOVO igual ao PN AFETADO na linha {}".format(n)
            tarefa.linhas.append(n)
            ultima = tarefa
            if "nivel" in self.colunas:
                self._ler_nivel(tarefa, n, primeira=len(tarefa.linhas) == 1)
            codigo = self._valor(n, "drawing")
            if codigo:
                if tarefa.drawing_code and tarefa.drawing_code.upper() != codigo.upper():
                    tarefa.erro = tarefa.erro or "linha {}: DRAWING CODE {} diferente de {} da mesma montagem".format(
                        n, codigo, tarefa.drawing_code)
                else:
                    tarefa.drawing_code = codigo
            projeto = self._valor(n, "projeto")
            if projeto:
                if tarefa.project_code and tarefa.project_code.upper() != projeto.upper():
                    tarefa.erro = tarefa.erro or "linha {}: PROJECT CODE {} diferente de {} da mesma montagem".format(
                        n, projeto, tarefa.project_code)
                else:
                    tarefa.project_code = projeto
            if de or para:
                if not de or not para:
                    tarefa.erro = tarefa.erro or "troca incompleta na linha {}: falta {}".format(
                        n, "TROCAR DE (PN ANTES)" if not de else "TROCAR PARA (PN DEPOIS)")
                elif de.upper() == para.upper():
                    tarefa.erro = tarefa.erro or "troca da linha {}: PN ANTES igual ao PN DEPOIS".format(n)
                elif de.upper() in {k.upper() for k in tarefa.trocas} and tarefa.trocas.get(de) != para:
                    tarefa.erro = tarefa.erro or "linha {}: {} ja tem outra troca nesta montagem".format(n, de)
                else:
                    tarefa.trocas[de] = para
        self._conferir_niveis(tarefas)
        return tarefas

    def _ler_nivel(self, tarefa: Tarefa, n: int, primeira: bool) -> None:
        texto = self._valor(n, "nivel")
        if not texto:
            if primeira:
                tarefa.erro = tarefa.erro or "falta NIVEL na linha {}".format(n)
            return
        try:
            nivel = int(float(texto.replace(",", ".")))
            if nivel < 1 or float(texto.replace(",", ".")) != nivel:
                raise ValueError(texto)
        except ValueError:
            tarefa.erro = tarefa.erro or "NIVEL invalido na linha {}: '{}' (use 1, 2, 3...)".format(n, texto)
            return
        if tarefa.nivel is None:
            tarefa.nivel = nivel
        elif tarefa.nivel != nivel:
            tarefa.erro = tarefa.erro or "linha {}: NIVEL {} diferente do NIVEL {} da mesma montagem".format(
                n, nivel, tarefa.nivel)

    @staticmethod
    def _conferir_niveis(tarefas: List[Tarefa]) -> None:
        """A montagem que recebe o PN NOVO de outra do lote tem que estar num nivel acima dela."""
        criadoras = {t.pn_resultante.upper(): t for t in tarefas if t.pn_resultante}
        for tarefa in tarefas:
            # Revisao: o PN nao muda, entao a montagem de cima depende dela pelo PN que sai OU que entra na troca.
            pns = list(tarefa.trocas.values()) + [de for de in tarefa.trocas
                                                   if getattr(criadoras.get(de.upper()), "revisao", False)]
            for para in pns:
                criadora = criadoras.get(para.upper())
                if criadora is None or criadora is tarefa:
                    continue
                tarefa.criados_no_lote[para] = criadora.linhas[0]
                if tarefa.nivel is not None and criadora.nivel is not None and criadora.nivel >= tarefa.nivel:
                    tarefa.erro = tarefa.erro or (
                        "NIVEL {} errado: recebe {}, criado pela montagem da linha {} (nivel {}); esta montagem tem "
                        "que ter nivel maior".format(tarefa.nivel, para, criadora.linhas[0], criadora.nivel))

    def tarefas_em_ordem(self) -> List[Tarefa]:
        """Nivel 1 primeiro, depois 2, 3...; dentro do nivel, a ordem da planilha. Sem nivel: no fim."""
        tarefas = self.tarefas()
        return [t for _, t in sorted(enumerate(tarefas), key=lambda par: (
            par[1].nivel if par[1].nivel is not None else 10 ** 9, par[0]))]

    def marcar(self, tarefa: Tarefa, status: str, texto: str) -> None:
        """Escreve STATUS, ERRO / OBSERVACAO e DATA em todas as linhas da montagem, pinta e grava a planilha."""
        from openpyxl.styles import PatternFill  # type: ignore
        cor = CORES.get(status)
        preenchimento = PatternFill("solid", fgColor=cor) if cor else PatternFill(fill_type=None)
        ultima_coluna = max(max(self.colunas.values()), self.aba.max_column)
        agora = datetime.now().strftime("%Y-%m-%d %H:%M")
        for n in tarefa.linhas:
            self.aba.cell(row=n, column=self.colunas["status"], value=status)
            self.aba.cell(row=n, column=self.colunas["erro"], value=texto[:32000])
            self.aba.cell(row=n, column=self.colunas["data"], value=agora)
            for c in range(1, ultima_coluna + 1):
                self.aba.cell(row=n, column=c).fill = preenchimento
        self.gravar()

    def gravar(self) -> None:
        try:
            self.livro.save(str(self.salvar_em))
            return
        except PermissionError:
            if self.salvar_em != self.caminho:
                raise ErroCicloPN("nao consegui gravar o resultado em {} (aberto no Excel?)".format(self.salvar_em))
        self.salvar_em = self.caminho.with_name(self.caminho.stem + "_resultado" + self.caminho.suffix)
        log.warning("LOTE | %s esta aberta (Excel?): resultado gravado em %s", self.caminho, self.salvar_em)
        self.livro.save(str(self.salvar_em))


# Resultado de uma montagem: (status, texto, seguir com o lote?)
Rodar = Callable[[Tarefa], Tuple[str, str, bool]]


def robo_abre(config: Config) -> bool:
    """ABRIR_LIBERADO=ROBO (padrao desde 2026-12-11): o robo abre o liberado pelo SmarTeam; USUARIO: o usuario abre e
    o ciclo espera; ARQUIVO: jeito antigo (copia para o Work)."""
    return (config.get("ABRIR_LIBERADO", "ROBO") or "ROBO").strip().upper() == "ROBO"


def executar_lote(planilha: Planilha, rodar: Rodar, anotar: Callable[[str], None] = print,
                  refazer: bool = False, relatorios: Optional[Path] = None) -> Dict[str, int]:
    """Roda as montagens na ordem, grava o resultado de cada uma na planilha e pula as que dao erro.
    Com 'relatorios': grava tambem resultado_<PN NOVO>.json de cada montagem nessa pasta (etapas = linhas que o
    anotar guardou, se ele guarda: relatorio.Registro). Devolve a contagem por status (mais 'pulada' = ja OK antes)."""
    tarefas = planilha.tarefas_em_ordem()
    contagem: Dict[str, int] = {}
    resultado: Dict[str, str] = {}   # PN NOVO -> status desta rodada (para as montagens de cima que dependem dele)
    nivel_atual = object()
    anotar("Lote: {} montagem(ns) em {} (aba {})".format(len(tarefas), planilha.caminho, planilha.aba.title))
    for i, tarefa in enumerate(tarefas, 1):
        if tarefa.nivel != nivel_atual and "nivel" in planilha.colunas:
            nivel_atual = tarefa.nivel
            anotar("--- NIVEL {} ---".format(nivel_atual if nivel_atual is not None else "nao preenchido"))
        cabeca = "[{}/{}] {}".format(i, len(tarefas), tarefa.descricao())
        if tarefa.status == OK and not refazer:
            anotar(cabeca + " | ja OK, pulando")
            contagem["pulada"] = contagem.get("pulada", 0) + 1
            resultado[tarefa.pn_resultante.upper()] = OK
            continue
        anotar(cabeca)
        inicio = len(getattr(anotar, "linhas", []))
        seguir = True
        dependencias = [(pn, linha, resultado.get(pn.upper(), "nao rodou"))
                        for pn, linha in tarefa.criados_no_lote.items()]
        falhas = [d for d in dependencias if d[2] not in (OK, ENSAIO_OK)]
        if tarefa.revisao and not tarefa.erro:
            status, texto = ERRO, TEXTO_REVISAO.format(tarefa.pn_afetado)
        elif tarefa.erro:
            status, texto = ERRO, "preenchimento: " + tarefa.erro
        elif falhas:
            status = ENSAIO_ERRO if any(d[2].startswith("ENSAIO") for d in falhas) else ERRO
            texto = "nao rodou: depende de " + "; ".join(
                "{} (montagem da linha {}: {})".format(pn, linha, st) for pn, linha, st in falhas)
        else:
            try:
                status, texto, seguir = rodar(tarefa)
            except Exception as e:   # erro inesperado de uma montagem nao derruba o lote; vai para a planilha
                log.exception("LOTE | erro inesperado em %s", tarefa.descricao())
                status, texto = ERRO, str(e) if isinstance(e, ErroCicloPN) else "{}: {}".format(type(e).__name__, e)
        log.info("LOTE | %s | %s | %s", tarefa.descricao(), status, texto)
        etapas = list(getattr(anotar, "linhas", [])[inicio:])
        anotar("    {}: {}".format(status, texto))
        planilha.marcar(tarefa, status, texto)
        if relatorios is not None:
            _gravar_relatorio(relatorios, rodar, tarefa, status, texto, etapas, anotar)
        contagem[status] = contagem.get(status, 0) + 1
        if tarefa.pn_resultante:
            resultado[tarefa.pn_resultante.upper()] = status
        if not seguir:
            anotar("LOTE PARADO na montagem {}/{}: {}".format(i, len(tarefas), texto))
            contagem["parado"] = 1
            break
    anotar("Lote terminado: " + ", ".join("{} {}".format(v, k) for k, v in sorted(contagem.items())) +
           (" | resultado gravado em {}".format(planilha.salvar_em)) +
           (" | relatorios em {}".format(relatorios) if relatorios is not None else ""))
    return contagem


def _gravar_relatorio(pasta: Path, rodar, tarefa: Tarefa, status: str, texto: str, etapas: List[str],
                      anotar: Callable[[str], None]) -> None:
    """resultado_<PN NOVO>.json da montagem. Falha ao montar ou gravar o relatorio nao para o lote (vai para a tela)."""
    from . import relatorio
    dados: Dict[str, Any] = {}
    ler = getattr(rodar, "dados_do_relatorio", None)
    if ler is not None:
        try:
            dados = ler(tarefa, status)
        except Exception as e:
            dados = {"leitura_do_smarteam": "nao li ({}: {})".format(type(e).__name__, e)}
    try:
        anotar("    relatorio: {}".format(relatorio.gravar(pasta, tarefa, status, texto, etapas, dados)))
    except Exception as e:
        log.exception("LOTE | relatorio de %s nao gravado", tarefa.descricao())
        anotar("    relatorio NAO gravado ({}: {})".format(type(e).__name__, e))


def foto_do_liberado(smarteam, pn: str):
    """Arvore do 3D Liberado do PN no banco (SmarTeam real); None se o SmarTeam nao sabe tirar a foto."""
    foto = getattr(smarteam, "arvore_do_liberado", None)
    return foto(pn) if foto is not None else None


def liberado_mudou(smarteam, pn: str, antes) -> str:
    """Texto do alerta se a arvore do liberado mudou desde a foto 'antes'; vazio se esta igual."""
    depois = smarteam.arvore_do_liberado(pn)
    if depois == antes:
        return ""
    return ("ATENCAO: a arvore do LIBERADO {} mudou durante esta montagem (antes: ID {} com {} vinculo(s); depois: ID {} com {} vinculo(s)). "
            "Lote parado. Nao mexa no liberado; avise o administrador do SmarTeam".format(
                pn, antes[0], len(antes[1]), depois[0], len(depois[1])))


class RodarNoCiclo(object):
    """Roda uma montagem do lote no ciclo de verdade.
    - ensaio: so valida no SmarTeam (le), nada muda;
    - real (sem ensaio): ciclo --real --preparar (abre, PN novo e ECCN no CATIA) + robo (troca dos componentes
      pelo SmarTeam, Save As, Profile Card, check-in) + conferencia no banco; no fim fecha a montagem no CATIA;
    - simulado (sem real e sem ensaio): ciclo completo no vault simulado (PC de casa)."""

    def __init__(self, config: Config, real: bool, ensaio: bool, anotar: Callable[[str], None] = print,
                 catia=None, criar_smarteam=None, robo=None, pendentes=None):
        self.config, self.real, self.ensaio, self.anotar = config, real, ensaio, anotar
        self._catia = catia
        self._criar_smarteam = criar_smarteam
        self._robo = robo
        self._pendentes = pendentes
        self._foto = None   # arvore do liberado da montagem em execucao (o robo vigia)
        self._dados: Dict[str, Any] = {}   # o que a montagem em execucao ja sabe, para o relatorio JSON

    def catia(self):
        if self.ensaio:
            return None
        if self._catia is None:
            from .catia.com import CatiaCOM
            self._catia = CatiaCOM(self.config)
        return self._catia

    def smarteam(self):
        if self._criar_smarteam is not None:
            return self._criar_smarteam()
        if self.real:
            from .smarteam_real import SmarTeamReal
            return SmarTeamReal(self.config)   # um por montagem: o que a anterior criou e lido de novo
        from .smarteam import criar_smarteam
        return criar_smarteam(self.config)

    def pendentes(self) -> List[str]:
        if self._pendentes is not None:
            return self._pendentes()
        from .robo_smarteam import janelas_pendentes
        return janelas_pendentes()

    def abrir_liberado(self, doc) -> None:
        """O robo abre o liberado pelo SmarTeam (Open For > read-only); erro = o ciclo pede ao usuario."""
        from .robo_smarteam import abrir_liberado, classe_do_arquivo
        abrir_liberado(self.config, doc.pn, doc.rev, classe_do_arquivo(doc.arquivo), anotar=self.anotar)

    def robo(self, pn_antigo: str, pn_novo: str, conferir, checkin_feito=None, trocas=None, depois_do_save_as=None,
             vigiar=None, drawing_code: str = "", drawing_code_afetado: Optional[str] = None,
             pn_do_arquivo: str = "", posicoes=None, project_code: str = "") -> str:
        if self._robo is not None:
            return self._robo(pn_antigo, pn_novo, conferir, trocas or [])
        from .robo_smarteam import executar
        return executar(self.config, pn_antigo, pn_novo, conferir=conferir, anotar=self.anotar,
                        checkin_feito=checkin_feito, trocas=trocas or [], depois_do_save_as=depois_do_save_as,
                        vigiar=vigiar, drawing_code=drawing_code, drawing_code_afetado=drawing_code_afetado,
                        pn_do_arquivo=pn_do_arquivo, posicoes=posicoes, project_code=project_code)

    @staticmethod
    def drawing_code(smarteam, tarefa: Tarefa) -> Tuple[Optional[str], str, str]:
        """(Drawing Code do afetado no banco ou None se nao lido, erro que impede a montagem, texto para o resultado).
        SmarTeam sem a leitura (simulador): nao confere."""
        ler = getattr(smarteam, "drawing_code", None)
        if ler is None:
            return None, "", ""
        try:
            afetado = ler(tarefa.pn_afetado)
        except Exception as e:
            if tarefa.drawing_code:
                return None, "", "Drawing Code {} (planilha; o do afetado nao foi lido: {})".format(tarefa.drawing_code, e)
            return None, "nao li o Drawing Code de {} no SmarTeam ({}): preencha a coluna DRAWING CODE".format(
                tarefa.pn_afetado, e), ""
        if tarefa.drawing_code:
            return afetado, "", "Drawing Code {} (planilha{})".format(
                tarefa.drawing_code, "; o afetado tem {}".format(afetado) if afetado else "; o afetado nao tem")
        if not afetado:
            return afetado, ("Drawing Code vazio em {} no SmarTeam e na planilha: preencha a coluna DRAWING CODE (o "
                             "Profile Card do Save As exige)".format(tarefa.pn_afetado)), ""
        return afetado, "", "Drawing Code {} (do afetado)".format(afetado)

    def __call__(self, tarefa: Tarefa) -> Tuple[str, str, bool]:
        """Execucao real: foto da arvore do liberado antes e depois da montagem. Se o liberado mudou, ERRO e o lote
        para (2026-12-05: um Save As de teste tirou um componente da arvore de uma montagem liberada)."""
        self._dados = {}
        if not (self.real and not self.ensaio):
            return self._rodar(tarefa)
        try:
            antes = foto_do_liberado(self.smarteam(), tarefa.pn_afetado)
        except Exception as e:
            return ERRO, "nao comecei: nao li a arvore do liberado {} ({})".format(tarefa.pn_afetado, e), True
        self._foto = antes
        try:
            status, texto, continuar = self._rodar(tarefa)
        finally:
            self._foto = None
        if antes is None:
            self._dados["arvore_do_liberado"] = "nao conferida (SmarTeam sem a foto da arvore)"
            return status, texto, continuar
        try:
            mudou = liberado_mudou(self.smarteam(), tarefa.pn_afetado, antes)
        except Exception as e:
            mudou = "nao consegui conferir a arvore do liberado {} depois da montagem ({}): lote parado".format(
                tarefa.pn_afetado, e)
        if mudou:
            self._dados["arvore_do_liberado"] = mudou
            return ERRO, mudou + " | " + texto, False
        self._dados["arvore_do_liberado"] = "igual antes e depois (ID {}, {} vinculo(s))".format(antes[0], len(antes[1]))
        return status, texto, continuar

    def _limpar_depois_do_erro(self, documento: Any) -> str:
        """Robo parou com erro e o lote segue. Lote real de 2026-12-05: no Save As o CATIA avisou que o liberado estava
        modificado na sessao. Antes, so a montagem que deu OK era fechada; a que deu erro ficava carregada no CATIA e
        podia sujar a sessao da proxima. Agora: anota os documentos modificados da arvore e fecha a montagem se ela
        ainda for o liberado (somente leitura: nada dela pode ser gravado). Documento novo (gravavel) fica aberto."""
        if documento is None or self._catia is None:
            return ""
        texto = ""
        try:
            modificados = self._catia.modificados_na_arvore(documento)
            if modificados:
                from .ciclo import _resumo_lista
                texto = " | modificados na sessao do CATIA: {}".format(_resumo_lista(modificados))
            if self._catia.somente_leitura(documento):
                self._catia.fechar(documento)
                self.anotar("    liberado fechado no CATIA sem salvar (a proxima montagem comeca limpa)")
        except Exception as e:   # limpeza: nunca esconde o erro da montagem
            log.warning("LOTE | limpeza depois do erro falhou: %s", e)
        return texto

    def dados_do_relatorio(self, tarefa: Tarefa, status: str) -> Dict[str, Any]:
        """O que vai para o resultado_<PN NOVO>.json alem da planilha: lido de novo do banco depois da montagem
        (revisao liberada do afetado; revisao, ID, estado e componentes do novo se deu OK). So leitura."""
        from .modelos import TIPO_3D
        dados = dict(self._dados)
        try:
            st = self.smarteam()
            dados["revisao_liberada"] = st.pesquisar(tarefa.pn_afetado, TIPO_3D).rev
            if status == OK and tarefa.pn_novo:
                novo = st.mais_recente(tarefa.pn_novo, TIPO_3D)
                dados.update(revisao_nova=novo.rev, id_smarteam=novo.id, estado=novo.estado)
                norma = getattr(st, "componentes_norma", None)
                comps = list(st.componentes(novo)) + (norma(novo) if norma is not None else [])
                dados["componentes_no_smarteam"] = ["{} rev {}".format(c.pn, c.rev) for c in comps]
        except Exception as e:
            dados["leitura_do_smarteam"] = "nao li ({}: {})".format(type(e).__name__, e)
        return dados

    def _rodar(self, tarefa: Tarefa) -> Tuple[str, str, bool]:
        from .ciclo import Ciclo
        from .modelos import REIDENTIFICACAO, PedidoMudanca
        if tarefa.revisao or _normal(tarefa.pn_novo) in PALAVRAS_REVISAO:   # nunca Save As com o nome REVISION
            return ERRO, TEXTO_REVISAO.format(tarefa.pn_afetado), True
        robo = self.real and not self.ensaio
        if robo:
            abertas = self.pendentes()
            if abertas:
                return ERRO, "nao comecei: janela do ciclo aberta na tela ({})".format(", ".join(abertas)), False
        pedido = PedidoMudanca(tarefa.pn_afetado, tarefa.pn_novo, REIDENTIFICACAO, origem="lote")
        smarteam = self.smarteam()
        drawing_afetado, falta_drawing, texto_drawing = self.drawing_code(smarteam, tarefa)
        self._dados["drawing_code"] = tarefa.drawing_code or drawing_afetado or ""
        self._dados["project_code"] = getattr(tarefa, "project_code", "") or "o da ficha (vazia: 3 letras do PN novo)"
        if robo:
            self._dados["eccn"] = self.config.get("PROFILE_ECCN_TEXTO", "EAR99")
        if falta_drawing and robo:
            return ERRO, "nao comecei: " + falta_drawing, True
        ciclo = Ciclo(self.config, smarteam, self.catia(), crf_itens=None, so_3d=True, trocas_manuais=tarefa.trocas,
                      trocas_pelo_robo=robo)
        if robo and self._robo is None and robo_abre(self.config):
            ciclo.abrir_pelo_robo = self.abrir_liberado
        resultado = ciclo.executar(pedido, ensaio=self.ensaio, preparar=robo)
        for passo in resultado.passos:
            self.anotar("    " + passo)
        aviso = ""
        if self.ensaio and not resultado.sucesso and tarefa.criados_no_lote:
            # No ensaio o nivel de baixo nao cria nada: o PN novo dele ainda nao existe. Os componentes que saem ja
            # foram conferidos (o ciclo confere todos antes da existencia); confere o resto sem essas trocas.
            pendentes = [pn for pn in tarefa.criados_no_lote
                         if "{} nao existe".format(pn).upper() in (resultado.erro or "").upper()]
            if pendentes:
                resto = OrderedDict((de, para) for de, para in tarefa.trocas.items() if para not in tarefa.criados_no_lote)
                ciclo = Ciclo(self.config, self.smarteam(), None, crf_itens=None, so_3d=True, trocas_manuais=resto)
                resultado = ciclo.executar(pedido, ensaio=True, preparar=False)
                aviso = " | {} ainda nao existe (criado no nivel de baixo deste lote): troca conferida na execucao".format(
                    ", ".join(tarefa.criados_no_lote))
        if resultado.montagens_fora_da_crf:
            aviso += " | aviso: {} montagem(ns) fora do lote usam {}".format(len(resultado.montagens_fora_da_crf),
                                                                              tarefa.pn_afetado)
        for texto in resultado.avisos:   # ex.: arvore do liberado no SmarTeam diferente do arquivo no CATIA
            aviso += " | " + texto
        if texto_drawing:
            aviso += " | " + texto_drawing
        if getattr(tarefa, "project_code", ""):
            aviso += " | Project Code {} (planilha)".format(tarefa.project_code)
        if self.ensaio:
            if not resultado.sucesso:
                return ENSAIO_ERRO, resultado.erro + (" | " + falta_drawing if falta_drawing else ""), True
            if falta_drawing:
                return ENSAIO_ERRO, falta_drawing, True
            return ENSAIO_OK, "validado, nada alterado" + aviso, True
        if not resultado.sucesso:
            # Ninguem abriu a montagem pelo SmarTeam no tempo (2026-12-09): as proximas tambem esperariam; o lote para.
            return ERRO, resultado.erro + (" | ACOES MANUAIS: " + "; ".join(resultado.acoes_manuais)
                                           if resultado.acoes_manuais else ""), not resultado.parar_lote
        if not robo:
            return OK, resultado.resumo(), True
        try:
            final = self.robo(tarefa.pn_afetado, tarefa.pn_novo,
                              lambda: smarteam.conferir_novo(tarefa.pn_novo, resultado.componentes_esperados,
                                                             permitidos=resultado.componentes_permitidos),
                              checkin_feito=getattr(smarteam, "check_in_feito", None) and
                              (lambda: smarteam.check_in_feito(tarefa.pn_novo)),
                              trocas=resultado.trocas_robo, depois_do_save_as=resultado.depois_do_save_as,
                              vigiar=(lambda: liberado_mudou(smarteam, tarefa.pn_afetado, self._foto))
                              if self._foto is not None else None,
                              drawing_code=tarefa.drawing_code, drawing_code_afetado=drawing_afetado,
                              pn_do_arquivo=resultado.pn_no_arquivo, posicoes=resultado.posicoes,
                              project_code=getattr(tarefa, "project_code", ""))
        except Exception as e:
            texto = str(e) if isinstance(e, ErroCicloPN) else "{}: {}".format(type(e).__name__, e)
            abertas = self.pendentes()
            if abertas:
                return ERRO, texto + " | lote parado: janela aberta na tela ({})".format(", ".join(abertas)), False
            return ERRO, texto + self._limpar_depois_do_erro(resultado.documento_aberto), True
        if final.startswith("parcial"):
            return PARCIAL, final[len("parcial - "):], False
        if resultado.documento_aberto is not None and self._catia is not None:
            self._catia.fechar(resultado.documento_aberto)   # a proxima montagem comeca com o CATIA limpo dela
        return OK, final + aviso, True


def executar(config: Config, caminho, real: bool = False, ensaio: bool = False, refazer: bool = False,
             anotar: Callable[[str], None] = print) -> Dict[str, int]:
    from .relatorio import PASTA, Registro
    planilha = Planilha(caminho)
    planilha.gravar()   # falha ja no comeco se a planilha estiver aberta no Excel (vai para _resultado.xlsx)
    registro = Registro(anotar)   # guarda as linhas de cada montagem para as etapas do relatorio JSON
    relatorios = None if ensaio else Path(str(planilha.caminho)).parent / PASTA   # o ensaio nao substitui relatorio
    return executar_lote(planilha, RodarNoCiclo(config, real, ensaio, registro), anotar=registro, refazer=refazer,
                         relatorios=relatorios)
