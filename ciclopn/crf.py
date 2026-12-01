"""Fase 2 - Leitura do CRF (Change Request Form).

Dois jeitos de ler, escolhidos automaticamente:

1. Tabela Design Impact (formato real da empresa, visto em 2026-11-29): uma linha por PN, com as
   colunas AFFECTED P/N, P/N REVISION AFFECTED, NEW P/N OR REVISION, P/N NEW REVISION e
   P/N DESCRIPTION. Nao existe coluna de tipo: o tipo sai da linha.
     - PN novo diferente do afetado ............ reidentificacao
     - PN novo igual ao afetado, vazio com revisao nova, ou so uma revisao ... revisao
     - afetado vazio/N/A (criacao de PN) ........ ignorado, fora do ciclo
   Um CRF tem varias linhas: o ciclo roda uma por vez, escolhida pela linha do Excel (--linha).
   "NC" nas colunas de revisao e guardado como veio (revisao inicial, ASME Y14.35); nao e "vazio".
   Cabecalhos no config: CRF_COL_PN_AFETADO, CRF_COL_REV_AFETADA, CRF_COL_PN_NOVO, CRF_COL_REV_NOVA,
   CRF_COL_DESCRICAO; valores que significam "nao se aplica": CRF_VAZIO.

2. Rotulos (CRF simples em txt, csv, docx, pdf): procura "PN antigo", "PN novo" e "Tipo" e pega o
   valor ao lado, abaixo ou depois de ":". Um PN por CRF. Config: CRF_ROTULO_*, CRF_VALOR_*.

Excel: le a aba CRF_ABA (padrao "Design Impact") com openpyxl. Se o openpyxl nao abrir (ex.: arquivo
protegido por rotulo de sensibilidade), le pelo proprio Excel, numa instancia separada, so leitura.
"""
import csv
import logging
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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
    # Tabela Design Impact
    "CRF_COL_PN_AFETADO": "AFFECTED P/N|AFFECTED PN|AFFECTED PART NUMBER",
    "CRF_COL_REV_AFETADA": "P/N REVISION AFFECTED|PN REVISION AFFECTED|AFFECTED REVISION",
    "CRF_COL_PN_NOVO": "NEW P/N OR REVISION|NEW PN OR REVISION|NEW P/N|NEW PN",
    "CRF_COL_REV_NOVA": "P/N NEW REVISION|PN NEW REVISION|NEW REVISION",
    "CRF_COL_DESCRICAO": "P/N DESCRIPTION|PN DESCRIPTION",
    "CRF_COL_MUDANCA": "DESCRIPTION OF CHANGE|CHANGE DESCRIPTION|DESCRICAO DA MUDANCA",
    "CRF_VAZIO": "N/A|NA|-|--|NONE",
    # valor de NEW P/N OR REVISION que e uma revisao, nao um PN (ex.: B, AC, 02)
    "CRF_REV_REGEX": r"^([A-Z]{1,2}|[0-9]{1,3})$",
    # palavra escrita em NEW P/N OR REVISION quando a mudanca e revisao (CRF real: "REVISION")
    "CRF_VALOR_NOVO_REVISAO": "REVISION|REVISAO|NEW REVISION",
    # PN afetado que comeca com estes prefixos e documentacao, nao peca do CATIA: fora do ciclo
    # (confirmado com o usuario em 2026-11-29: acabamento, relatorio de peso, MKL, laminado)
    "CRF_IGNORAR_PREFIXOS": "CF-|CDR|E55-|CDPA",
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
    if ext in (".xlsb", ".xls"):
        # O CRF da empresa e .xlsb (Excel binario), que o openpyxl nao le: vai direto pelo Excel
        return _grade_excel_com_erro_claro(caminho, config.get("CRF_ABA", ABA_PADRAO))
    if ext == ".csv":
        return _grade_csv(caminho)
    if ext == ".docx":
        return _grade_word(caminho)
    if ext == ".pdf":
        return _grade_pdf(caminho)
    if ext == ".txt":
        return [[linha] for linha in _texto(caminho).splitlines()]
    raise ErroCRF("formato de CRF nao suportado: {} (use xlsx, xlsb, xlsm, xls, csv, docx, pdf ou txt)".format(ext))


def _grade_excel_com_erro_claro(caminho: Path, aba: str) -> Grade:
    try:
        return _grade_excel_com(caminho, aba)
    except ErroCRF:
        raise
    except Exception as e:
        raise ErroCRF("nao consegui ler {} pelo Excel: {}".format(caminho.name, e))


def _grade_excel(caminho: Path, aba: str) -> Grade:
    """Grade da aba pedida. A posicao na grade e a do Excel: grade[0] = linha 1, coluna A = 0."""
    try:
        import openpyxl  # type: ignore
    except ImportError:
        openpyxl = None
    erro_openpyxl = "openpyxl nao instalado"
    if openpyxl is not None:
        try:
            livro = openpyxl.load_workbook(str(caminho), data_only=True, read_only=True)
        except Exception as e:   # arquivo protegido/criptografado nao e um zip valido
            erro_openpyxl = "{}: {}".format(type(e).__name__, e)
        else:
            try:
                nomes = [ws.title for ws in livro.worksheets]
                grade: Grade = []
                for planilha in _escolher_abas(livro.worksheets, nomes, aba):
                    for linha in planilha.iter_rows(min_row=1, min_col=1, values_only=True):
                        grade.append([_texto_celula(v) for v in linha])
                return grade
            finally:
                livro.close()
    log.warning("CRF | openpyxl nao abriu %s (%s); lendo pelo Excel", caminho.name, erro_openpyxl)
    try:
        return _grade_excel_com(caminho, aba)
    except ErroCRF:
        raise
    except Exception as e:
        raise ErroCRF("nao consegui ler o Excel {}. openpyxl: {} | Excel: {}".format(caminho.name, erro_openpyxl, e))


def _escolher_abas(planilhas: List[Any], nomes: List[str], aba: str) -> List[Any]:
    if not aba:
        return list(planilhas)
    # nome da aba sem diferenciar maiusculas, acentos e espacos ("design impact" = "Design Impact")
    achadas = [p for p, nome in zip(planilhas, nomes) if normalizar(nome) == normalizar(aba)]
    if not achadas:
        raise ErroCRF("aba [{}] nao encontrada no CRF. Abas do arquivo: {}".format(aba, ", ".join(nomes)))
    return achadas[:1]


def _grade_excel_com(caminho: Path, aba: str) -> Grade:
    """Le pelo Excel (pywin32), numa instancia propria e invisivel: nao toca no Excel que o usuario
    estiver usando, abre so leitura, nao atualiza vinculos e fecha sem salvar."""
    try:
        import win32com.client  # type: ignore
    except ImportError:
        raise ErroCRF("o openpyxl nao abriu o arquivo e o pywin32 (para ler pelo Excel) nao esta instalado")
    excel = win32com.client.DispatchEx("Excel.Application")
    try:
        excel.Visible = False
        excel.DisplayAlerts = False
        livro = excel.Workbooks.Open(str(caminho), 0, True)   # UpdateLinks=0, ReadOnly=True
        try:
            planilhas = [livro.Worksheets.Item(i) for i in range(1, livro.Worksheets.Count + 1)]
            grade: Grade = []
            for planilha in _escolher_abas(planilhas, [str(p.Name) for p in planilhas], aba):
                usado = planilha.UsedRange
                valores = usado.Value
                if not isinstance(valores, tuple):
                    valores = ((valores,),)
                vazias_acima, vazias_esquerda = int(usado.Row) - 1, int(usado.Column) - 1
                grade.extend([] for _ in range(vazias_acima))   # mantem o numero da linha do Excel
                for linha in valores:
                    grade.append([""] * vazias_esquerda + [_texto_celula(v) for v in linha])
            return grade
        finally:
            livro.Close(False)
    finally:
        excel.Quit()


def _texto_celula(valor: Any) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return " ".join(str(valor).split())   # junta quebras de linha e espacos repetidos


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


# ------------------------------------------------------------------ tabela Design Impact

@dataclass
class ItemCRF:
    """Uma linha da tabela Design Impact. pedido = None quando a linha fica fora do ciclo."""
    linha: int                 # numero da linha no Excel
    pn_afetado: str
    rev_afetada: str
    pn_novo: str
    rev_nova: str
    descricao: str
    pedido: Optional[PedidoMudanca] = None
    motivo: str = ""           # por que ficou fora do ciclo
    mudanca: str = ""          # DESCRIPTION OF CHANGE (ex.: "Replace H0001-23 by H0001-21")

    @property
    def trocas(self) -> Dict[str, str]:
        """Componentes que a DESCRIPTION OF CHANGE manda trocar nesta montagem: PN que sai -> PN que entra."""
        return trocas_da_mudanca(self.mudanca)

    def resumo(self) -> str:
        de = "{} ({})".format(self.pn_afetado or "-", self.rev_afetada or "-")
        para = "{} ({})".format(self.pn_novo or "-", self.rev_nova or "-")
        situacao = self.pedido.descricao() if self.pedido else "FORA DO CICLO: " + self.motivo
        texto = "linha {}: {} -> {} | {}".format(self.linha, de, para, situacao)
        if self.trocas:
            texto += " | troca: " + ", ".join("{} por {}".format(a, b) for a, b in self.trocas.items())
        return texto + (" | {}".format(self.descricao) if self.descricao else "")


_REGEX_TROCA = re.compile(r"\b(?:REPLACE|SUBSTITUIR|TROCAR)\s+([A-Z0-9][A-Z0-9._-]*)\s+(?:BY|WITH|FOR|POR|PELO|PELA)\s+"
                          r"([A-Z0-9][A-Z0-9._-]*)", re.IGNORECASE)


def trocas_da_mudanca(texto: str) -> Dict[str, str]:
    """"Replace X by Y" (usuario, foto da CRF de 2026-12-01), uma ou varias vezes no texto."""
    return {a.strip(".-"): b.strip(".-") for a, b in _REGEX_TROCA.findall(texto or "")}


_COLUNAS = (("pn_afetado", "CRF_COL_PN_AFETADO"), ("rev_afetada", "CRF_COL_REV_AFETADA"),
            ("pn_novo", "CRF_COL_PN_NOVO"), ("rev_nova", "CRF_COL_REV_NOVA"),
            ("descricao", "CRF_COL_DESCRICAO"), ("mudanca", "CRF_COL_MUDANCA"))


def _cabecalho_tabela(grade: Grade, config: Config) -> Optional[Tuple[int, Dict[str, int]]]:
    """(indice da linha do cabecalho, {campo: coluna}) se a grade tiver a tabela Design Impact."""
    for i, linha in enumerate(grade):
        normais = [normalizar(c) for c in linha]
        colunas: Dict[str, int] = {}
        for campo, chave in _COLUNAS:
            for rotulo in _opcoes(config, chave):   # rotulo mais longo primeiro
                if rotulo in normais and normais.index(rotulo) not in colunas.values():
                    colunas[campo] = normais.index(rotulo)
                    break
        if "pn_afetado" in colunas and "pn_novo" in colunas:
            return i, colunas
    return None


def _letra_coluna(indice: int) -> str:
    letras = ""
    indice += 1
    while indice:
        indice, resto = divmod(indice - 1, 26)
        letras = chr(ord("A") + resto) + letras
    return letras


def _ler_tabela(grade: Grade, inicio: int, colunas: Dict[str, int], config: Config, origem: str) -> List[ItemCRF]:
    vazios = set(_opcoes(config, "CRF_VAZIO")) | {""}
    regex_pn = re.compile(config.get("CRF_PN_REGEX", PADROES["CRF_PN_REGEX"]))
    regex_rev = re.compile(config.get("CRF_REV_REGEX", PADROES["CRF_REV_REGEX"]), re.IGNORECASE)
    palavras_rev = set(_opcoes(config, "CRF_VALOR_NOVO_REVISAO"))
    prefixos_doc = tuple(p.strip().upper() for p in config.get("CRF_IGNORAR_PREFIXOS",
                                                              PADROES["CRF_IGNORAR_PREFIXOS"]).split("|") if p.strip())

    def celula(linha: List[str], campo: str) -> str:
        j = colunas.get(campo)
        if j is None or j >= len(linha):
            return ""
        valor = linha[j].strip()
        return "" if normalizar(valor) in vazios else valor

    itens: List[ItemCRF] = []
    for i in range(inicio + 1, len(grade)):
        linha = grade[i]
        valores = {campo: celula(linha, campo) for campo, _ in _COLUNAS}
        brutos = [linha[colunas[c]].strip() if colunas[c] < len(linha) else "" for c in ("pn_afetado", "pn_novo")]
        if not any(brutos):
            continue   # linha em branco (ou so com outras colunas preenchidas)
        item = ItemCRF(linha=i + 1, **valores)
        documento = next((p for p in prefixos_doc if item.pn_afetado.upper().startswith(p)), None)
        if documento:
            item.motivo = "documentacao (prefixo {}), nao entra no ciclo".format(documento)
        else:
            item.pedido, item.motivo = _classificar(item, regex_pn, regex_rev, palavras_rev, origem)
        itens.append(item)
    return itens


def _classificar(item: ItemCRF, regex_pn, regex_rev, palavras_rev, origem: str) -> Tuple[Optional[PedidoMudanca], str]:
    afetado, novo = item.pn_afetado, item.pn_novo
    if not afetado:
        return None, "sem PN afetado (criacao de PN novo)"
    if not regex_pn.match(afetado):
        return None, "PN afetado invalido: [{}]".format(afetado)
    if novo.upper() == "NC":
        return None, "NEW P/N OR REVISION = NC: confirmar o que significa nesta coluna"
    if normalizar(novo) in palavras_rev:
        # CRF real: a coluna diz "REVISION" e a revisao nova vem em P/N NEW REVISION (ex.: C -> D)
        return PedidoMudanca(afetado, afetado, REVISAO, origem), ""
    if novo and novo.upper() != afetado.upper() and not regex_rev.match(novo):
        if not regex_pn.match(novo):
            return None, "PN novo invalido: [{}]".format(novo)
        return PedidoMudanca(afetado, novo, REIDENTIFICACAO, origem), ""
    if novo or (item.rev_nova and item.rev_nova.upper() != "NC"):
        return PedidoMudanca(afetado, afetado, REVISAO, origem), ""
    return None, "sem PN novo nem revisao nova"


def ler_itens(caminho, config: Config) -> List[ItemCRF]:
    """Todas as linhas da tabela Design Impact. Lista vazia se o CRF nao tiver a tabela."""
    caminho = Path(caminho)
    if not caminho.exists():
        raise ErroCRF("CRF nao encontrado: {}".format(caminho))
    return _itens_da_grade(_ler_grade(caminho, config), config, str(caminho))


def _itens_da_grade(grade: Grade, config: Config, origem: str) -> List[ItemCRF]:
    achado = _cabecalho_tabela(grade, config)
    if achado is None:
        return []
    inicio, colunas = achado
    return _ler_tabela(grade, inicio, colunas, config, origem)


def estrutura_tabela(caminho, config: Config) -> List[str]:
    """Diagnostico: onde o leitor achou o cabecalho e cada coluna (para conferir no CRF real)."""
    grade = _ler_grade(Path(caminho), config)
    achado = _cabecalho_tabela(grade, config)
    if achado is None:
        return ["tabela Design Impact NAO encontrada (procurei os cabecalhos {} e {})".format(
            " | ".join(_opcoes(config, "CRF_COL_PN_AFETADO")), " | ".join(_opcoes(config, "CRF_COL_PN_NOVO")))]
    inicio, colunas = achado
    saida = ["cabecalho na linha {} do Excel".format(inicio + 1)]
    for campo, chave in _COLUNAS:
        if campo in colunas:
            saida.append("  {:<12} coluna {} = [{}]".format(campo, _letra_coluna(colunas[campo]),
                                                           grade[inicio][colunas[campo]]))
        else:
            saida.append("  {:<12} nao encontrada ({})".format(campo, chave))
    return saida


# ------------------------------------------------------------------ entrada principal

def ler_crf(caminho, config: Config, linha: Optional[int] = None) -> PedidoMudanca:
    """O pedido do CRF. Na tabela Design Impact com mais de uma linha valida, `linha` (numero da
    linha no Excel) escolhe qual; sem ela, o CRF e recusado com a lista de linhas."""
    caminho = Path(caminho)
    if not caminho.exists():
        raise ErroCRF("CRF nao encontrado: {}".format(caminho))
    grade = _ler_grade(caminho, config)

    itens = _itens_da_grade(grade, config, str(caminho))
    if itens:
        return _escolher_item(itens, linha, caminho)
    if linha is not None:
        raise ErroCRF("--linha so vale para CRF com a tabela Design Impact")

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


def ler_crf_e_itens(caminho, config: Config, linha: Optional[int] = None):
    """(pedido, todas as linhas) lendo o arquivo uma vez so. Sem tabela Design Impact: (ler_crf, [])."""
    caminho = Path(caminho)
    if not caminho.exists():
        raise ErroCRF("CRF nao encontrado: {}".format(caminho))
    itens = _itens_da_grade(_ler_grade(caminho, config), config, str(caminho))
    if itens:
        return _escolher_item(itens, linha, caminho), itens
    return ler_crf(caminho, config, linha=linha), []


def _escolher_item(itens: List[ItemCRF], linha: Optional[int], caminho: Path) -> PedidoMudanca:
    validos = [it for it in itens if it.pedido is not None]
    if linha is not None:
        item = next((it for it in itens if it.linha == linha), None)
        if item is None:
            raise ErroCRF("linha {} nao tem PN na tabela Design Impact (linhas com PN: {})".format(
                linha, ", ".join(str(it.linha) for it in itens)))
        if item.pedido is None:
            raise ErroCRF("linha {} esta fora do ciclo: {}".format(linha, item.motivo))
    elif len(validos) == 1:
        item = validos[0]
    elif not validos:
        raise ErroCRF("nenhuma linha da tabela Design Impact entra no ciclo: " +
                      "; ".join(it.resumo() for it in itens))
    else:
        raise ErroCRF("o CRF tem {} PNs para o ciclo (linhas {}): escolha um com --linha".format(
            len(validos), ", ".join(str(it.linha) for it in validos)))
    log.info("CRF | %s | %s", caminho.name, item.resumo())
    return item.pedido


def campos_encontrados(caminho, config: Config) -> Dict[str, List[str]]:
    """Diagnostico: o que o leitor achou para cada rotulo (ajuda a ajustar o config)."""
    grade = _ler_grade(Path(caminho), config)
    campos = {"PN antigo": "CRF_ROTULO_PN_ANTIGO", "PN novo": "CRF_ROTULO_PN_NOVO", "Tipo": "CRF_ROTULO_TIPO"}
    todos = [r for chave in campos.values() for r in _opcoes(config, chave)]
    return {nome: [v for _, v in _buscar(grade, _opcoes(config, chave), todos)] for nome, chave in campos.items()}
