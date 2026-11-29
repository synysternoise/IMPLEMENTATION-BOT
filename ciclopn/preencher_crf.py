"""Preencher a CRF com Description e Drawing Code do SmarTeam real. So le o SmarTeam.

    python janela_crf.py                         janela (ciclopn/janela_crf.py): ensaio e copia preenchida
    python -m ciclopn preencher-crf <arquivo>    linha de comando: so o ensaio

Ensaio (ensaiar): le a CRF (aba Design Impact), pesquisa cada PN no SmarTeam e mostra o que
preencheria; grava uma planilha de conferencia (CSV, abre no Excel) em <raiz>\\preencher_crf\\.
Copia preenchida (gravar_copia): copia o arquivo da CRF para <raiz>\\preencher_crf\\ e preenche so a
copia pelo Excel; por padrao so celulas vazias. A CRF original nunca e aberta para escrita.

De qual documento sai cada valor: revisao liberada mais recente do 3D do PN; sem 3D, o desenho
principal liberado; sem os dois, qualquer documento liberado do PN (a planilha diz qual foi).
PN pesquisado: o AFFECTED P/N; se a linha nao tiver (criacao de PN), o NEW P/N.

SmarTeam, so SELECT direto no banco (ver CLAUDE.md, cada item abaixo ja abriu janela de erro):
  - nada de AddAllAttributes, RetrieveAttributes, GetSmLookUp, StatesForClass, NewQuery com Role;
  - antes de usar uma coluna, le o cabecalho da tabela (SELECT * ... WHERE ROWNUM <= 1);
  - depois de poucas falhas de SQL, para de consultar (sonda_smarteam._consultar);
  - cada parte escreve "etapa: ..." no log antes de comecar.
Campos: Description = TDM_DESCRIPTION, Nomenclature = CN_NOMENCLATURE (TN_DOCUMENTATION);
Drawing Code = CN_DRAWING_CODE, so nas tabelas das subclasses (CATIA Part/Product/Drawing), codigo
traduzido pela tabela da lista (classe 866, colunas OBJECT_ID e TDM_NAME).
"""
import csv
import logging
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .config import Config
from . import crf as leitor_crf
from . import smarteam_regras as regras
from .erros import ErroCicloPN
from .modelos import TIPO_3D

log = logging.getLogger("ciclopn.preencher_crf")

TABELA_DOCUMENTOS = "TN_DOCUMENTATION"
COLUNAS_BASE = ("CLASS_ID", "OBJECT_ID", "TDM_ID", "CN_PART_NUMBER", "REVISION", "STATE", "PHASE", "FILE_NAME")
COL_DESCRICAO = "TDM_DESCRIPTION"
COL_NOMENCLATURA = "CN_NOMENCLATURE"
COL_DC1 = "CN_DRAWING_CODE1"          # em TN_DOCUMENTATION; significado desconhecido, so mostrado
COL_DRAWING_CODE = "CN_DRAWING_CODE"  # nas subclasses
COLUNAS_EXTRAS = (COL_DESCRICAO, COL_NOMENCLATURA, COL_DC1)
CLASSE_LISTA_DRAWING_CODE = 866
# Tabelas das subclasses com CN_DRAWING_CODE (CLAUDE.md). O nome vem de MetaInfo.SmClass(id).TableName;
# esta lista so vale se a leitura falhar.
TABELAS_SUBCLASSE = {687: "TN_CATIA_PART", 688: "TN_CATIA_PRODUCT", 684: "TN_CATIA_DRAWING"}
LOTE_PADRAO = 50                      # PNs por SELECT (... IN (...)); config PREENCHER_LOTE
# Cabecalho da coluna do Drawing Code na CRF (CRF real: "P/N DWG CODE", coluna H); config CRF_COL_DRAWING_CODE
COLUNA_DC_PADRAO = "P/N DWG CODE|PN DWG CODE|DWG CODE|P/N DRAWING CODE|DRAWING CODE"
PN_SEGURO = re.compile(r"^[A-Za-z0-9._/ -]{1,60}$")   # so PN com estes caracteres entra no SQL

IGUAL, CRF_VAZIO, DIFERENTE, SEM_DADO = "igual", "CRF vazia", "DIFERENTE", "sem dado no SmarTeam"


# ------------------------------------------------------------------ CRF

@dataclass
class LinhaCRF:
    linha: int                 # numero da linha no Excel
    pn: str                    # PN pesquisado no SmarTeam
    origem_pn: str             # "afetado" ou "novo"
    descricao_crf: str
    drawing_code_crf: str
    fora_do_ciclo: str = ""    # motivo, se a linha fica fora do ciclo de troca de PN


@dataclass
class TabelaCRF:
    linhas: List[LinhaCRF]
    linha_cabecalho: int
    cabecalho: List[str]       # textos do cabecalho, coluna A = 0
    coluna_descricao: Optional[int]
    coluna_drawing_code: Optional[int]
    rotulos_drawing_code: List[str] = field(default_factory=list)


def _indice_da_letra(letra: str) -> Optional[int]:
    letra = letra.strip().upper()
    if not letra or not letra.isalpha():
        return None
    indice = 0
    for c in letra:
        indice = indice * 26 + (ord(c) - ord("A") + 1)
    return indice - 1


def ler_tabela(grade: leitor_crf.Grade, config: Config) -> TabelaCRF:
    """As linhas da tabela Design Impact com o PN a pesquisar e o que a CRF ja tem."""
    achado = leitor_crf._cabecalho_tabela(grade, config)
    if achado is None:
        raise ErroCicloPN("a CRF nao tem a tabela Design Impact (cabecalho AFFECTED P/N / NEW P/N OR REVISION)")
    inicio, colunas = achado
    cabecalho = list(grade[inicio])
    rotulos = [leitor_crf.normalizar(r) for r in config.get("CRF_COL_DRAWING_CODE", COLUNA_DC_PADRAO).split("|")
               if leitor_crf.normalizar(r)]
    col_dc = _indice_da_letra(config.get("CRF_LETRA_DRAWING_CODE", ""))
    if col_dc is None:
        normais = [leitor_crf.normalizar(c) for c in cabecalho]
        col_dc = next((normais.index(r) for r in sorted(rotulos, key=len, reverse=True) if r in normais), None)
    col_desc = colunas.get("descricao")
    regex_pn = re.compile(config.get("CRF_PN_REGEX", leitor_crf.PADROES["CRF_PN_REGEX"]))
    palavras_rev = set(leitor_crf._opcoes(config, "CRF_VALOR_NOVO_REVISAO"))

    def celula(linha, j):
        return linha[j].strip() if j is not None and j < len(linha) else ""

    saida = []
    for item in leitor_crf._ler_tabela(grade, inicio, colunas, config, "CRF"):
        linha = grade[item.linha - 1]
        pn, origem = item.pn_afetado, "afetado"
        novo = item.pn_novo
        if not pn and novo and regex_pn.match(novo) and leitor_crf.normalizar(novo) not in palavras_rev:
            pn, origem = novo, "novo"
        if not pn:
            continue
        saida.append(LinhaCRF(linha=item.linha, pn=pn.strip(), origem_pn=origem,
                              descricao_crf=celula(linha, col_desc), drawing_code_crf=celula(linha, col_dc),
                              fora_do_ciclo="" if item.pedido else item.motivo))
    return TabelaCRF(saida, inicio + 1, cabecalho, col_desc, col_dc, rotulos)


def cabecalho_com_letras(tabela: TabelaCRF) -> str:
    return ", ".join("{}={}".format(leitor_crf._letra_coluna(j), texto)
                     for j, texto in enumerate(tabela.cabecalho) if texto.strip())


# ------------------------------------------------------------------ SmarTeam (so SELECT)

def _texto(valor) -> str:
    return "" if valor is None else " ".join(str(valor).split())


def _codigo(valor) -> str:
    """'3', '3.0' e 3 viram '3' (ValueAsString devolve texto; o codigo da lista e numero)."""
    texto = _texto(valor)
    try:
        numero = float(texto)
    except ValueError:
        return texto
    return str(int(numero)) if numero.is_integer() else texto


class LeitorSmarTeam(object):
    def __init__(self, store, meta, escrever: Callable[[str], None], config: Config):
        from . import sonda_smarteam as sonda
        self._sonda = sonda
        self.store, self.meta, self.escrever = store, meta, escrever
        self.estado: Dict[str, object] = {}
        self.lote = max(1, int(config.get("PREENCHER_LOTE", str(LOTE_PADRAO)) or LOTE_PADRAO))

    def consultar(self, sql: str) -> Optional[List[dict]]:
        registros = self._sonda._consultar(self.store, sql, self.escrever, self.estado)
        if registros is None:
            return None
        return self._sonda.ler_registros(registros, None, self.escrever, self.estado)

    def colunas(self, tabela: str) -> List[str]:
        registros = self._sonda._consultar(self.store, "SELECT * FROM {} WHERE ROWNUM <= 1".format(tabela),
                                           self.escrever, self.estado)
        return [c.upper() for c in self._sonda.colunas_do_resultado(registros)] if registros is not None else []

    def tabela_da_classe(self, classe_id: int) -> str:
        try:
            tabela = self.meta.SmClass(classe_id).TableName
        except Exception as e:
            self.escrever("  MetaInfo.SmClass({}).TableName falhou: {}".format(classe_id, e))
            tabela = None
        return str(tabela) if tabela else TABELAS_SUBCLASSE.get(classe_id, "")

    # ---- pesquisa por PN
    def pesquisar(self, pns: List[str]) -> Tuple[Dict[str, List[dict]], List[str]]:
        """{PN em maiusculas: [registros]} e os PNs que nao foram pesquisados (SQL falhou ou PN estranho)."""
        self.escrever("etapa: colunas de {}".format(TABELA_DOCUMENTOS))
        existentes = self.colunas(TABELA_DOCUMENTOS)
        if not existentes:
            self.escrever("  nao li as colunas de {}: pesquisa cancelada".format(TABELA_DOCUMENTOS))
            return {}, list(pns)
        faltam = [c for c in COLUNAS_BASE + (COL_DESCRICAO,) if c not in existentes]
        if faltam:
            self.escrever("  {} nao tem as colunas {}: pesquisa cancelada".format(TABELA_DOCUMENTOS, ", ".join(faltam)))
            return {}, list(pns)
        colunas = list(COLUNAS_BASE) + [c for c in COLUNAS_EXTRAS if c in existentes]
        seguros = [p for p in pns if PN_SEGURO.match(p)]
        nao_pesquisados = [p for p in pns if not PN_SEGURO.match(p)]
        por_pn: Dict[str, List[dict]] = {}
        for inicio in range(0, len(seguros), self.lote):
            lote = seguros[inicio:inicio + self.lote]
            self.escrever("etapa: pesquisa de {} PN(s) ({} a {} de {})".format(
                len(lote), inicio + 1, inicio + len(lote), len(seguros)))
            sql = "SELECT {} FROM {} WHERE {} IN ({})".format(
                ", ".join(colunas), TABELA_DOCUMENTOS, "CN_PART_NUMBER",
                ", ".join("'{}'".format(p.replace("'", "''")) for p in lote))
            linhas = self.consultar(sql)
            if linhas is None:
                nao_pesquisados.extend(lote)
                continue
            for registro in linhas:
                por_pn.setdefault(_texto(registro.get("CN_PART_NUMBER")).upper(), []).append(registro)
        return por_pn, nao_pesquisados

    # ---- Drawing Code
    def drawing_codes(self, ids_por_classe: Dict[int, List[int]]) -> Dict[int, str]:
        """{OBJECT_ID: codigo do Drawing Code}, lido na tabela de cada subclasse."""
        codigos: Dict[int, str] = {}
        for classe_id, ids in sorted(ids_por_classe.items()):
            tabela = self.tabela_da_classe(classe_id)
            if not tabela:
                continue
            self.escrever("etapa: Drawing Code na tabela {} (classe {})".format(tabela, classe_id))
            existentes = self.colunas(tabela)
            if "OBJECT_ID" not in existentes or COL_DRAWING_CODE not in existentes:
                self.escrever("  {} sem OBJECT_ID ou {}: colunas {}".format(
                    tabela, COL_DRAWING_CODE, ", ".join(existentes) or "(nao li)"))
                continue
            achados = 0
            for inicio in range(0, len(ids), self.lote):
                lote = ids[inicio:inicio + self.lote]
                sql = "SELECT OBJECT_ID, {} FROM {} WHERE OBJECT_ID IN ({})".format(
                    COL_DRAWING_CODE, tabela, ", ".join(str(int(i)) for i in lote))
                linhas = self.consultar(sql)
                for registro in linhas or []:
                    try:
                        objeto_id = int(float(_texto(registro.get("OBJECT_ID"))))
                    except ValueError:
                        continue
                    codigos[objeto_id] = _codigo(registro.get(COL_DRAWING_CODE))
                    achados += 1
            self.escrever("  {}: {} de {} documento(s) achados pelo OBJECT_ID".format(tabela, achados, len(ids)))
            if ids and not achados:
                self.escrever("  ATENCAO: nenhum achado. OBJECT_ID pode nao ser a chave de {}".format(tabela))
        return codigos

    def lista_drawing_code(self) -> Dict[str, str]:
        """{codigo: nome} da lista do Drawing Code (classe 866), lida com SELECT * na tabela dela."""
        self.escrever("etapa: lista do Drawing Code (classe {})".format(CLASSE_LISTA_DRAWING_CODE))
        tabela = self.tabela_da_classe(CLASSE_LISTA_DRAWING_CODE)
        if not tabela:
            self.escrever("  lista do Drawing Code sem tabela: fica o codigo")
            return {}
        linhas = self.consultar("SELECT * FROM {}".format(tabela))
        if not linhas:
            self.escrever("  lista do Drawing Code ({}) vazia ou nao lida: fica o codigo".format(tabela))
            return {}
        if "TDM_NAME" not in linhas[0] or "OBJECT_ID" not in linhas[0]:
            self.escrever("  lista {} sem OBJECT_ID/TDM_NAME: colunas {}".format(tabela, ", ".join(linhas[0])))
            return {}
        lista = {_codigo(l.get("OBJECT_ID")): _texto(l.get("TDM_NAME")) for l in linhas}
        self.escrever("  lista do Drawing Code ({}): {}".format(
            tabela, ", ".join("{}={}".format(k, v) for k, v in sorted(lista.items())[:30])))
        return lista


# ------------------------------------------------------------------ regra de escolha e comparacao

@dataclass
class DadosPN:
    fonte: str = ""             # de onde saiu (ex.: "3D rev C"), ou por que nao ha dado
    linha: Optional[regras.LinhaDocumento] = None
    descricao: str = ""
    nomenclatura: str = ""
    dc1: str = ""
    codigo_dc: str = ""
    drawing_code: str = ""


def escolher(registros: List[dict], pn: str, state_liberado: str) -> Tuple[Optional[dict], str]:
    """(registro, fonte). 3D liberado mais recente; senao desenho principal; senao outro liberado."""
    pares = []
    for r in registros:
        try:
            pares.append((regras.LinhaDocumento.de_registro(r), r))
        except ValueError:
            continue
    linhas = [l for l, _ in pares]
    doc = regras.liberado_mais_recente(linhas, TIPO_3D, state_liberado)
    fonte = "3D"
    if doc is None:
        doc, fonte = regras.desenho_principal(linhas, pn, state_liberado), "desenho"
    if doc is None:
        liberados = [l for l in linhas if regras.liberado(l, state_liberado)]
        if liberados:
            doc, fonte = max(liberados, key=lambda l: regras.chave_revisao(l.rev)), "outro documento"
    if doc is None:
        return None, "sem revisao liberada" if linhas else "PN nao achado"
    registro = next(r for l, r in pares if l is doc)
    return registro, "{} rev {} (classe {})".format(fonte, doc.rev, doc.classe)


def comparar(no_smarteam: str, na_crf: str) -> str:
    if not no_smarteam:
        return SEM_DADO
    if not na_crf:
        return CRF_VAZIO
    return IGUAL if leitor_crf.normalizar(no_smarteam) == leitor_crf.normalizar(na_crf) else DIFERENTE


# ------------------------------------------------------------------ execucao

def levantar(tabela: TabelaCRF, leitor: LeitorSmarTeam, config: Config) -> Tuple[Dict[str, DadosPN], List[str]]:
    state_liberado = config.get("SMARTEAM_STATE_LIBERADO", regras.STATE_LIBERADO_PADRAO)
    pns = []
    for l in tabela.linhas:
        if l.pn.upper() not in [p.upper() for p in pns]:
            pns.append(l.pn)
    por_pn, nao_pesquisados = leitor.pesquisar(pns)
    dados: Dict[str, DadosPN] = {}
    ids_por_classe: Dict[int, List[int]] = {}
    for pn in pns:
        if pn in nao_pesquisados:
            dados[pn.upper()] = DadosPN(fonte="nao pesquisado (SQL falhou ou PN com caractere estranho)")
            continue
        registro, fonte = escolher(por_pn.get(pn.upper(), []), pn, state_liberado)
        d = DadosPN(fonte=fonte)
        if registro is not None:
            d.linha = regras.LinhaDocumento.de_registro(registro)
            d.descricao = _texto(registro.get(COL_DESCRICAO))
            d.nomenclatura = _texto(registro.get(COL_NOMENCLATURA))
            d.dc1 = _codigo(registro.get(COL_DC1))
            if d.linha.classe in TABELAS_SUBCLASSE:
                ids_por_classe.setdefault(d.linha.classe, []).append(d.linha.id)
        dados[pn.upper()] = d
    if ids_por_classe:
        codigos = leitor.drawing_codes(ids_por_classe)
        lista = leitor.lista_drawing_code() if any(codigos.values()) else {}
        for d in dados.values():
            if d.linha is not None and d.linha.id in codigos:
                d.codigo_dc = codigos[d.linha.id]
                d.drawing_code = lista.get(d.codigo_dc, d.codigo_dc)
    return dados, nao_pesquisados


@dataclass
class LinhaResultado:
    """Uma linha da CRF com o que o SmarTeam tem para ela."""
    linha: int
    pn: str
    origem_pn: str
    fora_do_ciclo: str
    fonte: str
    descricao: str
    descricao_crf: str
    situacao_descricao: str
    drawing_code: str
    codigo_dc: str
    drawing_code_crf: str
    situacao_dc: str           # "" quando a CRF nao tem coluna de Drawing Code
    nomenclatura: str
    dc1: str

    def como_csv(self) -> tuple:
        return (self.linha, self.pn, self.origem_pn, self.fora_do_ciclo, self.fonte, self.descricao,
                self.descricao_crf, self.situacao_descricao, self.drawing_code, self.codigo_dc,
                self.drawing_code_crf, self.situacao_dc, self.nomenclatura, self.dc1)

    def texto(self) -> str:
        texto = "linha {}: {} | {} | Description: {} [{}]".format(
            self.linha, self.pn, self.fonte, self.descricao or "-", self.situacao_descricao)
        texto += " | Drawing Code: {}{}".format(self.drawing_code or "-",
                                                " [{}]".format(self.situacao_dc) if self.situacao_dc else "")
        return texto + (" | fora do ciclo" if self.fora_do_ciclo else "")


@dataclass
class Resultado:
    arquivo: Path
    tabela: TabelaCRF
    linhas: List[LinhaResultado]
    nao_pesquisados: List[str]
    planilha: Optional[Path] = None


CABECALHO_CSV = ("Linha CRF", "PN", "PN da coluna", "Fora do ciclo", "Fonte no SmarTeam", "Description SmarTeam",
                 "Description CRF", "Description", "Drawing Code SmarTeam", "Codigo DC", "Drawing Code CRF",
                 "Drawing Code", "Nomenclature SmarTeam", "CN_DRAWING_CODE1")


def linhas_de_saida(tabela: TabelaCRF, dados: Dict[str, DadosPN]) -> List[LinhaResultado]:
    saida = []
    for l in tabela.linhas:
        d = dados.get(l.pn.upper(), DadosPN(fonte="nao pesquisado"))
        sit_dc = comparar(d.drawing_code, l.drawing_code_crf) if tabela.coluna_drawing_code is not None else ""
        saida.append(LinhaResultado(l.linha, l.pn, l.origem_pn, l.fora_do_ciclo, d.fonte, d.descricao,
                                    l.descricao_crf, comparar(d.descricao, l.descricao_crf), d.drawing_code,
                                    d.codigo_dc, l.drawing_code_crf, sit_dc, d.nomenclatura, d.dc1))
    return saida


def gravar_csv(arquivo: Path, linhas: List[LinhaResultado]) -> None:
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    with open(str(arquivo), "w", encoding="utf-8-sig", newline="") as f:
        escritor = csv.writer(f, delimiter=";")
        escritor.writerow(CABECALHO_CSV)
        escritor.writerows(l.como_csv() for l in linhas)


def _conectar(config: Config, escrever):
    from . import sonda_smarteam as sonda
    conexao = sonda._sessao(config, escrever)
    if conexao is None:
        return None
    _, sessao = conexao
    try:
        return sessao.ObjectStore, sessao.MetaInfo
    except Exception as e:
        escrever("SmarTeam: nao li ObjectStore/MetaInfo: {}".format(e))
        return None


def pasta_saida(config: Config) -> Path:
    return Path(str(config.raiz)) / "preencher_crf"


def _com_log(anotar: Optional[Callable[[str], None]]) -> Callable[[str], None]:
    def escrever(texto: str) -> None:
        log.info("PREENCHER | %s", texto)
        if anotar is not None:
            anotar(texto)
    return escrever


def ensaiar(config: Config, arquivo, anotar: Callable[[str], None] = None, conexao=None) -> Resultado:
    """Le a CRF, pesquisa no SmarTeam e grava a planilha de conferencia. Nao altera a CRF.
    conexao = (store, meta) nos testes; sem ela, conecta no SmarTeam aberto. Erro -> ErroCicloPN."""
    escrever = _com_log(anotar)
    caminho = Path(arquivo)
    escrever("etapa: leitura da CRF {} (so leitura)".format(caminho.name))
    if not caminho.exists():
        raise ErroCicloPN("CRF nao encontrada: {}".format(caminho))
    tabela = ler_tabela(leitor_crf._ler_grade(caminho, config), config)
    escrever("CRF: cabecalho na linha {}, {} linha(s) com PN".format(tabela.linha_cabecalho, len(tabela.linhas)))
    escrever("  Description vai na coluna {}".format(
        leitor_crf._letra_coluna(tabela.coluna_descricao) if tabela.coluna_descricao is not None else "NAO ACHADA"))
    if tabela.coluna_drawing_code is not None:
        escrever("  Drawing Code vai na coluna {}".format(leitor_crf._letra_coluna(tabela.coluna_drawing_code)))
    else:
        escrever("  A CRF NAO tem coluna de Drawing Code (procurei: {}). Diga a letra da coluna.".format(
            " | ".join(tabela.rotulos_drawing_code)))
        escrever("  Cabecalho da linha {}: {}".format(tabela.linha_cabecalho, cabecalho_com_letras(tabela)))
    if not tabela.linhas:
        raise ErroCicloPN("a tabela Design Impact da CRF nao tem nenhuma linha com PN")

    if conexao is None:
        escrever("etapa: conexao com o SmarTeam")
        conexao = _conectar(config, escrever)
        if conexao is None:
            raise ErroCicloPN("nao conectei no SmarTeam: abra o SmarTeam, entre com seu usuario e tente de novo")
    store, meta = conexao
    leitor = LeitorSmarTeam(store, meta, escrever, config)
    dados, nao_pesquisados = levantar(tabela, leitor, config)

    escrever("etapa: resultado (ENSAIO: a CRF nao foi alterada)")
    saida = linhas_de_saida(tabela, dados)
    for linha in saida:
        escrever(linha.texto())
    escrever(resumo(saida, nao_pesquisados))
    resultado = Resultado(caminho, tabela, saida, nao_pesquisados)
    destino = pasta_saida(config) / "{}_ensaio_{:%Y%m%d_%H%M%S}.csv".format(caminho.stem, datetime.now())
    try:
        gravar_csv(destino, saida)
        resultado.planilha = destino
        escrever("Planilha de conferencia (abre no Excel): {}".format(destino))
    except OSError as e:
        escrever("Nao gravei a planilha de conferencia {}: {}".format(destino, e))
    return resultado


def resumo(saida: List[LinhaResultado], nao_pesquisados: List[str]) -> str:
    contagem: Dict[str, int] = {}
    for linha in saida:
        contagem[linha.situacao_descricao] = contagem.get(linha.situacao_descricao, 0) + 1
    return "Resumo: {} linha(s) | Description: {} | com Drawing Code: {} | PNs nao pesquisados: {}".format(
        len(saida), ", ".join("{} {}".format(v, k) for k, v in sorted(contagem.items())),
        sum(1 for l in saida if l.drawing_code), len(nao_pesquisados))


# ------------------------------------------------------------------ copia preenchida

def valores_a_gravar(resultado: Resultado, sobrescrever: bool = False,
                     fora_do_ciclo: bool = True) -> List[Tuple[int, int, str]]:
    """[(linha do Excel, coluna (A = 0), valor)]. So o que o SmarTeam tem; celula ja preenchida so com
    sobrescrever (e so se for diferente)."""
    tabela = resultado.tabela
    valores = []
    for l in resultado.linhas:
        if l.fora_do_ciclo and not fora_do_ciclo:
            continue
        for coluna, novo, situacao in ((tabela.coluna_descricao, l.descricao, l.situacao_descricao),
                                       (tabela.coluna_drawing_code, l.drawing_code, l.situacao_dc)):
            if coluna is None or not novo:
                continue
            if situacao == CRF_VAZIO or (sobrescrever and situacao == DIFERENTE):
                valores.append((l.linha, coluna, novo))
    return valores


def _valor_de_celula(valor: str) -> str:
    """Texto entra como texto: sem virar formula (=...) nem numero (0012 -> 12)."""
    if valor[:1] in "=+-@" or re.match(r"^[0-9.,]+$", valor):
        return "'" + valor
    return valor


def _abrir_excel():
    try:
        import win32com.client  # type: ignore
    except ImportError:
        raise ErroCicloPN("pywin32 nao instalado: a copia preenchida e gravada pelo Excel")
    return win32com.client.DispatchEx("Excel.Application")


def _aba(livro, config: Config):
    nome = config.get("CRF_ABA", leitor_crf.ABA_PADRAO)
    planilhas = [livro.Worksheets.Item(i) for i in range(1, livro.Worksheets.Count + 1)]
    for p in planilhas:
        if leitor_crf.normalizar(str(p.Name)) == leitor_crf.normalizar(nome):
            return p
    raise ErroCicloPN("aba [{}] nao encontrada na copia. Abas: {}".format(nome, ", ".join(str(p.Name) for p in planilhas)))


def gravar_copia(config: Config, resultado: Resultado, valores: List[Tuple[int, int, str]],
                 anotar: Callable[[str], None] = None, abrir_excel: Callable[[], object] = None) -> Path:
    """Copia o arquivo da CRF (o original nunca e aberto para escrita) e preenche a copia pelo Excel,
    numa instancia propria e invisivel, sem alertas. Depois reabre a copia e confere cada celula.
    Se algo falhar, apaga a copia e levanta ErroCicloPN."""
    escrever = _com_log(anotar)
    if not valores:
        raise ErroCicloPN("nada para preencher (o SmarTeam nao tem valor para nenhuma celula vazia)")
    origem = resultado.arquivo
    destino = pasta_saida(config) / "{}_preenchida_{:%Y%m%d_%H%M%S}{}".format(origem.stem, datetime.now(),
                                                                             origem.suffix)
    escrever("etapa: copia da CRF para {}".format(destino))
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(str(origem), str(destino))
    abrir_excel = abrir_excel or _abrir_excel
    try:
        excel = abrir_excel()
        try:
            excel.Visible = False
            excel.DisplayAlerts = False
            try:
                excel.AskToUpdateLinks = False
            except Exception:
                pass
            escrever("etapa: preenchimento de {} celula(s) na copia".format(len(valores)))
            livro = excel.Workbooks.Open(str(destino), 0, False)   # UpdateLinks=0, ReadOnly=False
            try:
                aba = _aba(livro, config)
                for linha, coluna, valor in valores:
                    aba.Cells(linha, coluna + 1).Value = _valor_de_celula(valor)
                livro.Save()
            finally:
                livro.Close(False)
            escrever("etapa: conferencia da copia gravada")
            livro = excel.Workbooks.Open(str(destino), 0, True)
            try:
                aba = _aba(livro, config)
                erradas = [(linha, coluna) for linha, coluna, valor in valores
                           if _texto(aba.Cells(linha, coluna + 1).Value) != _texto(valor)]
            finally:
                livro.Close(False)
        finally:
            excel.Quit()
        if erradas:
            raise ErroCicloPN("a copia nao ficou com {} celula(s), ex.: {}{}".format(
                len(erradas), leitor_crf._letra_coluna(erradas[0][1]), erradas[0][0]))
    except Exception as e:
        try:
            destino.unlink()
        except OSError:
            pass
        if isinstance(e, ErroCicloPN):
            raise
        raise ErroCicloPN("nao gravei a copia preenchida pelo Excel: {}".format(e))
    escrever("Copia preenchida: {} ({} celula(s)). A CRF original nao foi alterada.".format(destino, len(valores)))
    return destino


# ------------------------------------------------------------------ linha de comando

def executar(config: Config, arquivo, anotar: Callable[[str], None] = None, conexao=None,
             gravar: bool = False, sobrescrever: bool = False) -> int:
    """Linha de comando. Devolve 0 se pesquisou todos os PNs (e gravou, se pedido), 1 se algo falhou."""
    escrever = _com_log(anotar)
    try:
        resultado = ensaiar(config, arquivo, anotar, conexao)
        if gravar:
            gravar_copia(config, resultado, valores_a_gravar(resultado, sobrescrever), anotar)
    except ErroCicloPN as e:
        escrever("ERRO: {}".format(e))
        return 1
    return 1 if resultado.nao_pesquisados or resultado.planilha is None else 0
