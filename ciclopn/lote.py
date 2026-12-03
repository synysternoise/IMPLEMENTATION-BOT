"""Lote: varias montagens de uma vez a partir de uma planilha simples (pedido do usuario em 2026-12-03: ler a CRF
direto nao da certo; uma planilha modelo com PN afetado, PN novo, PN antes e depois da troca e uma coluna de erro).

Planilha (aba LOTE, cabecalho na linha 1; as colunas sao achadas pelo nome, em qualquer ordem):
    PN AFETADO | PN NOVO | TROCAR DE (PN ANTES) | TROCAR PARA (PN DEPOIS) | STATUS | ERRO / OBSERVACAO | DATA
- Uma montagem com varias trocas: uma linha por troca, repetindo PN AFETADO e PN NOVO (ou deixando os dois vazios
  nas linhas seguintes). Montagem sem troca: so PN AFETADO e PN NOVO.
- A planilha manda: so as trocas escritas nela sao feitas (nada e trocado por conta propria).
- As linhas rodam na ordem da planilha. O PN que entra na troca (PN DEPOIS) ja tem que existir no SmarTeam.
- O resultado vai para a propria planilha a cada montagem: STATUS (OK, ERRO, PARCIAL, ENSAIO OK, ENSAIO ERRO), o
  motivo em ERRO / OBSERVACAO, a data e a linha pintada (verde, vermelho, amarelo). Montagem com erro: o lote pula
  para a proxima. Linha com STATUS OK nao roda de novo (--refazer roda).
- O lote so para inteiro se uma janela do ciclo ficar aberta na tela (Profile Card, erro, check-in): a proxima
  montagem nao pode comecar por cima dela.
"""
import logging
import re
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .config import Config
from .erros import ErroCicloPN

log = logging.getLogger("ciclopn.lote")

ABA = "LOTE"
CABECALHO = ("PN AFETADO", "PN NOVO", "TROCAR DE (PN ANTES)", "TROCAR PARA (PN DEPOIS)", "STATUS",
             "ERRO / OBSERVACAO", "DATA")
# Nomes aceitos para cada coluna (comparados sem acento, pontuacao e caixa); o primeiro que casar vale.
ROTULOS = OrderedDict([
    ("afetado", ("PN AFETADO", "AFFECTED PN", "PN ANTIGO")),
    ("novo", ("PN NOVO", "NEW PN", "NOVO PN")),
    ("de", ("TROCAR DE", "PN ANTES", "PRE TROCA", "ANTES DA TROCA", "REPLACE")),
    ("para", ("TROCAR PARA", "PN DEPOIS", "POS TROCA", "DEPOIS DA TROCA", "BY")),
    ("status", ("STATUS",)),
    ("erro", ("ERRO", "OBSERVACAO")),
    ("data", ("DATA",)),
])
OK, ERRO, PARCIAL, ENSAIO_OK, ENSAIO_ERRO = "OK", "ERRO", "PARCIAL", "ENSAIO OK", "ENSAIO ERRO"
CORES = {OK: "C6EFCE", ERRO: "FFC7CE", PARCIAL: "FFEB9C", ENSAIO_OK: "DDEBF7", ENSAIO_ERRO: "FFC7CE"}

INSTRUCOES = [
    "COMO PREENCHER A ABA LOTE",
    "",
    "Uma linha por troca de componente. Cada montagem e reidentificada (Save As + Profile Card + check-in).",
    "PN AFETADO: a montagem Liberada de hoje.",
    "PN NOVO: o PN que a montagem passa a ter.",
    "TROCAR DE (PN ANTES): componente da montagem que sai (o X do 'Replace X by Y').",
    "TROCAR PARA (PN DEPOIS): componente que entra no lugar (o Y). Ele ja tem que existir no SmarTeam.",
    "Montagem com varias trocas: repita PN AFETADO e PN NOVO em cada linha (ou deixe os dois vazios nas seguintes).",
    "Montagem sem troca: preencha so PN AFETADO e PN NOVO.",
    "",
    "Exemplo (PNs ficticios):",
    "  PN-0100 | PN-0200 | PN-0011 | PN-0012     -> a montagem PN-0100 vira PN-0200 e troca PN-0011 por PN-0012",
    "  PN-0100 | PN-0200 | PN-0021 | PN-0022     -> a mesma montagem, segunda troca",
    "  PN-0300 | PN-0400 |         |             -> so reidentifica a montagem PN-0300",
    "",
    "STATUS, ERRO / OBSERVACAO e DATA sao preenchidos pelo programa. Linha com STATUS OK nao roda de novo.",
    "Verde = OK, vermelho = erro (o motivo fica na coluna ERRO), amarelo = parou para voce terminar na tela.",
    "Feche a planilha no Excel antes de rodar: o programa grava o resultado nela a cada montagem.",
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

    def descricao(self) -> str:
        trocas = ", ".join("{} -> {}".format(a, b) for a, b in self.trocas.items())
        return "{} -> {}{} (linha{} {})".format(self.pn_afetado or "?", self.pn_novo or "?",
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
    for i, largura in enumerate((18, 18, 24, 24, 12, 70, 18), 1):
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
        for campo, titulo in (("status", "STATUS"), ("erro", "ERRO / OBSERVACAO"), ("data", "DATA")):
            if campo not in self.colunas:   # planilha antiga sem as colunas de resultado: cria no fim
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
                    tarefa = Tarefa(afetado, novo, status=self._valor(n, "status").upper())
                    por_chave[chave] = tarefa
                    tarefas.append(tarefa)
                    if not afetado or not novo:
                        tarefa.erro = "falta {} na linha {}".format("PN AFETADO" if not afetado else "PN NOVO", n)
                    elif afetado.upper() == novo.upper():
                        tarefa.erro = "PN NOVO igual ao PN AFETADO na linha {}".format(n)
            tarefa.linhas.append(n)
            ultima = tarefa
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
        return tarefas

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


def executar_lote(planilha: Planilha, rodar: Rodar, anotar: Callable[[str], None] = print,
                  refazer: bool = False) -> Dict[str, int]:
    """Roda as montagens na ordem, grava o resultado de cada uma na planilha e pula as que dao erro.
    Devolve a contagem por status (mais 'pulada' = ja OK antes)."""
    tarefas = planilha.tarefas()
    contagem: Dict[str, int] = {}
    anotar("Lote: {} montagem(ns) em {} (aba {})".format(len(tarefas), planilha.caminho, planilha.aba.title))
    for i, tarefa in enumerate(tarefas, 1):
        cabeca = "[{}/{}] {}".format(i, len(tarefas), tarefa.descricao())
        if tarefa.status == OK and not refazer:
            anotar(cabeca + " | ja OK, pulando")
            contagem["pulada"] = contagem.get("pulada", 0) + 1
            continue
        anotar(cabeca)
        seguir = True
        if tarefa.erro:
            status, texto = ERRO, "preenchimento: " + tarefa.erro
        else:
            try:
                status, texto, seguir = rodar(tarefa)
            except Exception as e:   # erro inesperado de uma montagem nao derruba o lote; vai para a planilha
                log.exception("LOTE | erro inesperado em %s", tarefa.descricao())
                status, texto = ERRO, str(e) if isinstance(e, ErroCicloPN) else "{}: {}".format(type(e).__name__, e)
        log.info("LOTE | %s | %s | %s", tarefa.descricao(), status, texto)
        anotar("    {}: {}".format(status, texto))
        planilha.marcar(tarefa, status, texto)
        contagem[status] = contagem.get(status, 0) + 1
        if not seguir:
            anotar("LOTE PARADO na montagem {}/{}: {}".format(i, len(tarefas), texto))
            contagem["parado"] = 1
            break
    anotar("Lote terminado: " + ", ".join("{} {}".format(v, k) for k, v in sorted(contagem.items())) +
           (" | resultado gravado em {}".format(planilha.salvar_em)))
    return contagem


class RodarNoCiclo(object):
    """Roda uma montagem do lote no ciclo de verdade.
    - ensaio: so valida no SmarTeam (le), nada muda;
    - real (sem ensaio): ciclo --real --preparar (abre, troca, PN novo no CATIA) + robo (Save As, Profile Card,
      check-in) + conferencia no banco; no fim fecha a montagem no CATIA;
    - simulado (sem real e sem ensaio): ciclo completo no vault simulado (PC de casa)."""

    def __init__(self, config: Config, real: bool, ensaio: bool, anotar: Callable[[str], None] = print,
                 catia=None, criar_smarteam=None, robo=None, pendentes=None):
        self.config, self.real, self.ensaio, self.anotar = config, real, ensaio, anotar
        self._catia = catia
        self._criar_smarteam = criar_smarteam
        self._robo = robo
        self._pendentes = pendentes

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

    def robo(self, pn_antigo: str, pn_novo: str, conferir) -> str:
        if self._robo is not None:
            return self._robo(pn_antigo, pn_novo, conferir)
        from .robo_smarteam import executar
        return executar(self.config, pn_antigo, pn_novo, conferir=conferir, anotar=self.anotar)

    def __call__(self, tarefa: Tarefa) -> Tuple[str, str, bool]:
        from .ciclo import Ciclo
        from .modelos import REIDENTIFICACAO, PedidoMudanca
        robo = self.real and not self.ensaio
        if robo:
            abertas = self.pendentes()
            if abertas:
                return ERRO, "nao comecei: janela do ciclo aberta na tela ({})".format(", ".join(abertas)), False
        pedido = PedidoMudanca(tarefa.pn_afetado, tarefa.pn_novo, REIDENTIFICACAO, origem="lote")
        smarteam = self.smarteam()
        ciclo = Ciclo(self.config, smarteam, self.catia(), crf_itens=None, so_3d=True, trocas_manuais=tarefa.trocas)
        resultado = ciclo.executar(pedido, ensaio=self.ensaio, preparar=robo)
        for passo in resultado.passos:
            self.anotar("    " + passo)
        aviso = ""
        if resultado.montagens_fora_da_crf:
            aviso = " | aviso: {} montagem(ns) fora do lote usam {}".format(len(resultado.montagens_fora_da_crf),
                                                                             tarefa.pn_afetado)
        if self.ensaio:
            return (ENSAIO_OK, "validado, nada alterado" + aviso, True) if resultado.sucesso else \
                (ENSAIO_ERRO, resultado.erro, True)
        if not resultado.sucesso:
            return ERRO, resultado.erro + (" | ACOES MANUAIS: " + "; ".join(resultado.acoes_manuais)
                                           if resultado.acoes_manuais else ""), True
        if not robo:
            return OK, resultado.resumo(), True
        try:
            final = self.robo(tarefa.pn_afetado, tarefa.pn_novo,
                              lambda: smarteam.conferir_novo(tarefa.pn_novo, resultado.componentes_esperados))
        except Exception as e:
            texto = str(e) if isinstance(e, ErroCicloPN) else "{}: {}".format(type(e).__name__, e)
            abertas = self.pendentes()
            if abertas:
                return ERRO, texto + " | lote parado: janela aberta na tela ({})".format(", ".join(abertas)), False
            return ERRO, texto, True
        if final.startswith("parcial"):
            return PARCIAL, final[len("parcial - "):], False
        if resultado.documento_aberto is not None and self._catia is not None:
            self._catia.fechar(resultado.documento_aberto)   # a proxima montagem comeca com o CATIA limpo dela
        return OK, final + aviso, True


def executar(config: Config, caminho, real: bool = False, ensaio: bool = False, refazer: bool = False,
             anotar: Callable[[str], None] = print) -> Dict[str, int]:
    planilha = Planilha(caminho)
    planilha.gravar()   # falha ja no comeco se a planilha estiver aberta no Excel (vai para _resultado.xlsx)
    return executar_lote(planilha, RodarNoCiclo(config, real, ensaio, anotar), anotar=anotar, refazer=refazer)
