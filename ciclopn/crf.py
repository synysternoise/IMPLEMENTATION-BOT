"""Fase 2 - Leitura do CRF (Change Request Form).

O formato real do CRF ainda nao foi confirmado, entao o leitor:
  - aceita .xlsx/.xlsm, .csv, .docx, .pdf e .txt;
  - procura cada campo pelo ROTULO (ex.: "PN antigo") e pega o valor ao lado,
    abaixo (tabelas) ou depois de ":" na mesma celula/linha.
Rotulos e valores aceitos ficam no config (varias opcoes separadas por |):
  CRF_ROTULO_PN_ANTIGO, CRF_ROTULO_PN_NOVO, CRF_ROTULO_TIPO,
  CRF_VALOR_REID, CRF_VALOR_REV, CRF_PN_REGEX, CRF_ABA (planilha especifica; na empresa,
  "Design Impact").
Limitacao atual: um PN por CRF. CRF com varios PNs e recusado com mensagem clara.
"""
import csv
import logging
import re
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .config import Config
from .erros import ErroCicloPN
from .modelos import REIDENTIFICACAO, REVISAO, PedidoMudanca

log = logging.getLogger("ciclopn.crf")

PADROES = {
    "CRF_ROTULO_PN_ANTIGO": "PN ANTIGO|PN ATUAL|PART NUMBER ANTIGO|PART NUMBER ATUAL|PN DE",
    "CRF_ROTULO_PN_NOVO": "PN NOVO|NOVO PN|PART NUMBER NOVO|PN PARA",
    "CRF_ROTULO_TIPO": "TIPO DE MUDANCA|TIPO DE ALTERACAO|TIPO DA MUDANCA|TIPO DA ALTERACAO|TIPO",
    "CRF_VALOR_REID": "REIDENTIFICACAO|REIDENTIFICAR|REID",
    "CRF_VALOR_REV": "REVISAO|REVISAR|NEW RELEASE|REV",
    "CRF_PN_REGEX": r"^[A-Za-z0-9._-]{1,60}$",
}


# Aba do CRF da empresa onde ficam os PNs. CRF_ABA= (vazio) no config le todas as abas.
ABA_PADRAO = "Design Impact"


class ErroCRF(ErroCicloPN):
    """CRF ilegivel, incompleto ou ambiguo."""


Grade = List[List[str]]   # linhas de celulas de texto


class _PontoEVirgula(csv.excel):
    delimiter = ";"


# ------------------------------------------------------------------ leitura dos formatos

def _ler_grade(caminho: Path, config: Config) -> Grade:
    ext = caminho.suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        return _grade_excel(caminho, config.get("CRF_ABA", ABA_PADRAO))
    if ext == ".csv":
        return _grade_csv(caminho)
    if ext == ".docx":
        return _grade_word(caminho)
    if ext == ".pdf":
        return _grade_pdf(caminho)
    if ext == ".txt":
        return [[linha] for linha in _texto(caminho).splitlines()]
    raise ErroCRF("formato de CRF nao suportado: {} (use xlsx, csv, docx, pdf ou txt)".format(ext))


def _grade_excel(caminho: Path, aba: str) -> Grade:
    try:
        import openpyxl  # type: ignore
    except ImportError:
        raise ErroCRF("para ler Excel instale openpyxl (pip install openpyxl)")
    livro = openpyxl.load_workbook(str(caminho), data_only=True, read_only=True)
    try:
        if aba:
            # nome da aba sem diferenciar maiusculas, acentos e espacos ("design impact" = "Design Impact")
            achadas = [ws for ws in livro.worksheets if normalizar(ws.title) == normalizar(aba)]
            if not achadas:
                raise ErroCRF("aba [{}] nao encontrada no CRF. Abas do arquivo: {}".format(
                    aba, ", ".join(ws.title for ws in livro.worksheets)))
            planilhas = achadas[:1]
        else:
            planilhas = list(livro.worksheets)
        grade: Grade = []
        for planilha in planilhas:
            for linha in planilha.iter_rows(values_only=True):
                grade.append(["" if v is None else str(v).strip() for v in linha])
        return grade
    finally:
        livro.close()


def _grade_csv(caminho: Path) -> Grade:
    texto = _texto(caminho)
    try:
        dialeto = csv.Sniffer().sniff(texto[:2048], delimiters=";,\t")
    except csv.Error:
        dialeto = _PontoEVirgula
    return [[c.strip() for c in linha] for linha in csv.reader(texto.splitlines(), dialeto)]


def _grade_word(caminho: Path) -> Grade:
    try:
        import docx  # type: ignore
    except ImportError:
        raise ErroCRF("para ler Word instale python-docx (pip install python-docx)")
    documento = docx.Document(str(caminho))
    grade: Grade = [[p.text.strip()] for p in documento.paragraphs if p.text.strip()]
    for tabela in documento.tables:
        for linha in tabela.rows:
            grade.append([c.text.strip() for c in linha.cells])
    return grade


def _grade_pdf(caminho: Path) -> Grade:
    try:
        import pdfplumber  # type: ignore
    except ImportError:
        raise ErroCRF("para ler PDF instale pdfplumber (pip install pdfplumber)")
    grade: Grade = []
    with pdfplumber.open(str(caminho)) as pdf:
        for pagina in pdf.pages:
            for tabela in pagina.extract_tables() or []:
                for linha in tabela:
                    grade.append(["" if c is None else str(c).strip() for c in linha])
            for linha in (pagina.extract_text() or "").splitlines():
                # colunas no PDF costumam virar 2+ espacos
                grade.append([parte.strip() for parte in re.split(r"\s{2,}", linha) if parte.strip()])
    return grade


def _texto(caminho: Path) -> str:
    dados = caminho.read_bytes()
    try:
        return dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        return dados.decode("cp1252", errors="replace")


# ------------------------------------------------------------------ busca por rotulo

def normalizar(texto: str) -> str:
    """Maiusculo, sem acento, so letras/numeros separados por um espaco."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return re.sub(r"[^A-Z0-9]+", " ", sem_acento.upper()).strip()


def _sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))


def _opcoes(config: Config, chave: str) -> List[str]:
    bruto = config.get(chave, PADROES[chave])
    opcoes = [normalizar(o) for o in bruto.split("|") if normalizar(o)]
    return sorted(opcoes, key=len, reverse=True)   # rotulos mais longos primeiro


def _valor_inline(celula: str, rotulo: str) -> Optional[str]:
    """'PN antigo: 123-4' -> '123-4'. O rotulo precisa estar no inicio da celula."""
    palavras = rotulo.split()
    padrao = r"^\W*" + r"[\W_]+".join(re.escape(p) for p in palavras) + r"\s*[:=\-]\s*(.+)$"
    m = re.match(padrao, _sem_acento(celula).upper())
    if not m:
        return None
    inicio = m.start(1)
    return _sem_acento(celula)[inicio:].strip()


def _buscar(grade: Grade, rotulos: List[str], todos_rotulos: Optional[List[str]] = None) -> List[Tuple[str, str]]:
    """Devolve (rotulo encontrado, valor) para cada ocorrencia.

    Valor: a proxima celula preenchida a direita; se ela for outro rotulo (cabecalho de tabela),
    a celula logo abaixo; ou o texto depois de ':' na propria celula.
    """
    outros = set(todos_rotulos or rotulos)
    achados: List[Tuple[str, str]] = []
    for i, linha in enumerate(grade):
        for j, celula in enumerate(linha):
            norm = normalizar(celula)
            if not norm:
                continue
            for rotulo in rotulos:
                if norm == rotulo:
                    valor = next((c for c in linha[j + 1:] if c.strip()), "")
                    if normalizar(valor) in outros:
                        valor = ""
                    if not valor:
                        # rotulo como cabecalho de coluna: pega TODAS as linhas de baixo ate a primeira vazia,
                        # para que uma tabela com varios PNs seja recusada em vez de lida pela metade
                        for abaixo in grade[i + 1:]:
                            celula_abaixo = abaixo[j].strip() if j < len(abaixo) else ""
                            if not celula_abaixo or normalizar(celula_abaixo) in outros:
                                break
                            achados.append((rotulo, celula_abaixo))
                    elif valor:
                        achados.append((rotulo, valor.strip()))
                    break
                if norm.startswith(rotulo + " "):
                    valor = _valor_inline(celula, rotulo)
                    if valor:
                        achados.append((rotulo, valor))
                        break
    return achados


def _unico(achados: List[Tuple[str, str]], campo: str) -> Optional[str]:
    valores = []
    for _, v in achados:
        v = v.strip().strip(".;,")
        if v and v not in valores:
            valores.append(v)
    if len(valores) > 1:
        raise ErroCRF("{} aparece com valores diferentes no CRF: {}. CRF com mais de um PN ainda nao e "
                      "suportado.".format(campo, ", ".join(valores)))
    return valores[0] if valores else None


def _tipo(valor: str, config: Config) -> str:
    norm = normalizar(valor)
    for opcao in _opcoes(config, "CRF_VALOR_REID"):
        if norm == opcao or norm.startswith(opcao + " "):
            return REIDENTIFICACAO
    for opcao in _opcoes(config, "CRF_VALOR_REV"):
        if norm == opcao or norm.startswith(opcao + " "):
            return REVISAO
    raise ErroCRF("tipo de mudanca nao reconhecido: [{}] (esperado reidentificacao ou revisao)".format(valor))


# ------------------------------------------------------------------ entrada principal

def ler_crf(caminho, config: Config) -> PedidoMudanca:
    caminho = Path(caminho)
    if not caminho.exists():
        raise ErroCRF("CRF nao encontrado: {}".format(caminho))
    grade = _ler_grade(caminho, config)

    # Busca do PN antigo sem confundir com o rotulo do PN novo (e vice-versa).
    rot_antigo = _opcoes(config, "CRF_ROTULO_PN_ANTIGO")
    rot_novo = _opcoes(config, "CRF_ROTULO_PN_NOVO")
    rot_tipo = _opcoes(config, "CRF_ROTULO_TIPO")
    todos = rot_antigo + rot_novo + rot_tipo
    pn_antigo = _unico(_buscar(grade, rot_antigo, todos), "PN antigo")
    pn_novo = _unico(_buscar(grade, rot_novo, todos), "PN novo")
    tipo_txt = _unico(_buscar(grade, rot_tipo, todos), "Tipo de mudanca")

    if not pn_antigo:
        raise ErroCRF("nao achei o PN antigo no CRF (rotulos: {})".format(" | ".join(rot_antigo)))
    if not tipo_txt:
        raise ErroCRF("nao achei o tipo de mudanca no CRF")
    tipo = _tipo(tipo_txt, config)

    regex = re.compile(config.get("CRF_PN_REGEX", PADROES["CRF_PN_REGEX"]))
    if not regex.match(pn_antigo):
        raise ErroCRF("PN antigo invalido no CRF: [{}]".format(pn_antigo))

    if tipo == REIDENTIFICACAO:
        if not pn_novo:
            raise ErroCRF("CRF de reidentificacao sem PN novo")
        if not regex.match(pn_novo):
            raise ErroCRF("PN novo invalido no CRF: [{}]".format(pn_novo))
        if pn_novo.upper() == pn_antigo.upper():
            raise ErroCRF("reidentificacao com PN novo igual ao antigo ({})".format(pn_antigo))
    else:
        if pn_novo and pn_novo.upper() != pn_antigo.upper():
            raise ErroCRF("CRF de revisao com PN novo diferente do antigo ({} x {}): confira o tipo".format(
                pn_antigo, pn_novo))
        pn_novo = pn_antigo

    pedido = PedidoMudanca(pn_antigo=pn_antigo, pn_novo=pn_novo, tipo=tipo, origem=str(caminho))
    log.info("CRF | %s | %s", caminho.name, pedido.descricao())
    return pedido


def campos_encontrados(caminho, config: Config) -> Dict[str, List[str]]:
    """Diagnostico: o que o leitor achou para cada rotulo (ajuda a ajustar o config)."""
    grade = _ler_grade(Path(caminho), config)
    campos = {"PN antigo": "CRF_ROTULO_PN_ANTIGO", "PN novo": "CRF_ROTULO_PN_NOVO", "Tipo": "CRF_ROTULO_TIPO"}
    todos = [r for chave in campos.values() for r in _opcoes(config, chave)]
    return {nome: [v for _, v in _buscar(grade, _opcoes(config, chave), todos)] for nome, chave in campos.items()}
