"""SmarTeam real (MODO=REAL).

Leituras implementadas so com SELECT direto no banco (Fase 0, 2026-11-29): pesquisar, achar_desenho,
revisao_em_andamento, existe_pn e onde_usado. E o que o ciclo usa no modo ensaio (--ensaio), que so
valida e nao altera nada. As operacoes que gravam (caminho/Copy File, Save As, New Release, check-in,
descartar) ainda NAO existem: recusam com erro.

Por que SQL e nao a API de objetos: no SmarTeam da empresa ler campos de um objeto (AddAllAttributes,
RetrieveAttributes, GetSmLookUp, StatesForClass) abre janelas de erro em serie (ORA-00904 "VALUE_ORDER").
O SELECT em modo direto (RunQueryMode=1) devolve erro como excecao, sem janela.
"""
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from . import smarteam_regras as regras
from .config import Config
from .erros import ErroSmarTeam
from .modelos import LIBERADO, TIPO_2D, TIPO_3D, Documento
from .smarteam import SmarTeam

# Nomes de automacao do SmarTeam. O primeiro e o da empresa (Fase 0); pode ser trocado com SMARTEAM_PROGID.
PROGIDS_CANDIDATOS = ("SmarTeam.Application", "SmApplic.SmApplication")

TABELA_DOCUMENTOS = "TN_DOCUMENTATION"
TABELA_ARVORE = "DOCUMEN_TREE"            # Documents Tree: PAR_OBJECT_ID (montagem) -> SON_OBJECT_ID (componente)
TABELA_DESENHO_3D = "TDM_CAT_DNSTR_LNK"   # desenho (OBJECT_ID1) -> 3D (OBJECT_ID2), uma linha por revisao do desenho
COLUNAS_DOCUMENTO = ("CLASS_ID", "OBJECT_ID", "TDM_ID", "CN_PART_NUMBER", "REVISION", "STATE", "PHASE",
                     "FILE_NAME")
RUN_QUERY_DIRETO = 1                       # RunQueryModeEnum.rqmDirect
MAX_ITENS_IN = 500                         # Oracle aceita ate 1000 itens num IN


def conectar_smarteam(config: Config) -> Tuple[object, str, List[str]]:
    """Tenta conectar no SmarTeam aberto. Devolve (objeto, progid usado, tentativas)."""
    try:
        import win32com.client  # type: ignore
    except ImportError:
        raise ErroSmarTeam("pywin32 nao instalado (pip install pywin32)")
    preferido = config.get("SMARTEAM_PROGID", "")
    candidatos = [preferido] if preferido else list(PROGIDS_CANDIDATOS)
    tentativas: List[str] = []
    for progid in candidatos:
        for modo in ("GetActiveObject", "Dispatch"):
            try:
                if modo == "GetActiveObject":
                    obj = win32com.client.GetActiveObject(progid)
                else:
                    obj = win32com.client.Dispatch(progid)
                tentativas.append("{}({}) OK".format(modo, progid))
                return obj, progid, tentativas
            except Exception as e:  # pywin32 levanta pywintypes.com_error
                tentativas.append("{}({}) falhou: {}".format(modo, progid, e))
    raise ErroSmarTeam("nao consegui conectar no SmarTeam: " + " | ".join(tentativas))


def conectar_object_store(config: Config):
    """ObjectStore da sessao do SmarTeam aberto (Engine.Sessions(0))."""
    from .diagnostico import pegar_sessao
    app, _, _ = conectar_smarteam(config)
    try:
        motor = app.Engine
    except Exception as e:
        raise ErroSmarTeam("SmarTeam sem Engine: {}".format(e))
    sessao, tentativas = pegar_sessao(motor)
    if sessao is None:
        raise ErroSmarTeam("SmarTeam sem sessao (esta logado?): " + " | ".join(tentativas))
    return sessao.ObjectStore


def _texto_sql(valor: str) -> str:
    return "'{}'".format(str(valor).replace("'", "''"))


def _lotes(valores: List, tamanho: int = MAX_ITENS_IN) -> Iterable[List]:
    for i in range(0, len(valores), tamanho):
        yield valores[i:i + tamanho]


class ConsultaSQL(object):
    """SELECT direto no banco do SmarTeam, so leitura. Erro vira ErroSmarTeam (o ciclo para)."""

    def __init__(self, store):
        self.store = store

    def select(self, sql: str, colunas: Iterable[str]) -> List[Dict[str, str]]:
        colunas = list(colunas)
        try:
            consulta = self.store.NewSimpleQuery()
            consulta.SelectStatement = sql
            try:
                consulta.RunQueryMode = RUN_QUERY_DIRETO
            except Exception:
                pass
            consulta.Run()
            registros = consulta.QueryResult
            total = int(registros.RecordCount)
            return [{c: registros.ValueAsString(c, i) for c in colunas} for i in range(total)]
        except Exception as e:
            raise ErroSmarTeam("consulta ao SmarTeam falhou [{}]: {}".format(sql, e))


class SmarTeamReal(SmarTeam):
    def __init__(self, config: Config, consulta: Optional[ConsultaSQL] = None):
        self.config = config
        self._consulta = consulta
        self._cache: Dict[str, List[regras.LinhaDocumento]] = {}
        self.state_liberado = config.get("SMARTEAM_STATE_LIBERADO", regras.STATE_LIBERADO_PADRAO)

    # ------------------------------------------------------------ leitura (SQL)

    @property
    def sql(self) -> ConsultaSQL:
        if self._consulta is None:
            self._consulta = ConsultaSQL(conectar_object_store(self.config))
        return self._consulta

    def linhas_do_pn(self, pn: str) -> List[regras.LinhaDocumento]:
        chave = pn.strip().upper()
        if chave not in self._cache:
            registros = self.sql.select("SELECT {} FROM {} WHERE CN_PART_NUMBER = {}".format(
                ", ".join(COLUNAS_DOCUMENTO), TABELA_DOCUMENTOS, _texto_sql(pn.strip())), COLUNAS_DOCUMENTO)
            self._cache[chave] = [regras.LinhaDocumento.de_registro(r) for r in registros]
        return self._cache[chave]

    def carregar_pns(self, pns: List[str]) -> None:
        """Busca varios PNs de uma vez (IN em lotes) e guarda no cache: menos consultas ao banco."""
        faltam = sorted({p.strip().upper() for p in pns if p.strip()} - set(self._cache))
        for lote in _lotes(faltam):
            registros = self.sql.select("SELECT {} FROM {} WHERE UPPER(CN_PART_NUMBER) IN ({})".format(
                ", ".join(COLUNAS_DOCUMENTO), TABELA_DOCUMENTOS, ", ".join(_texto_sql(p) for p in lote)),
                COLUNAS_DOCUMENTO)
            achados = {p: [] for p in lote}
            for r in registros:
                linha = regras.LinhaDocumento.de_registro(r)
                achados.setdefault(linha.pn.strip().upper(), []).append(linha)
            self._cache.update(achados)

    def _documento(self, linha: regras.LinhaDocumento) -> Documento:
        return Documento(id=linha.id, pn=linha.pn, rev=linha.rev, tipo=linha.tipo or "",
                         estado=regras.estado(linha, self.state_liberado), arquivo=linha.arquivo)

    def pesquisar(self, pn: str, tipo: str) -> Documento:
        linhas = self.linhas_do_pn(pn)
        if not linhas:
            raise ErroSmarTeam("PN {} nao existe no SmarTeam".format(pn))
        if tipo == TIPO_2D:
            achado = regras.desenho_principal(linhas, pn, self.state_liberado)
        else:
            achado = regras.liberado_mais_recente(linhas, tipo, self.state_liberado)
        if achado is None:
            raise ErroSmarTeam("PN {} nao tem {} Liberado no SmarTeam".format(pn, tipo))
        return self._documento(achado)

    def achar_desenho(self, doc3d: Documento) -> Documento:
        """Desenho Liberado ligado ao 3D pela TDM_CAT_DNSTR_LNK (OBJECT_ID1 = desenho, OBJECT_ID2 = 3D; achada
        no estudo de 2026-12-01). Sem ligacao (ou se a consulta falhar), a regra antiga: desenho principal do
        mesmo PN (arquivo comeca com o PN)."""
        try:
            ligados = {_inteiro(r.get("OBJECT_ID1")) for r in self.sql.select(
                "SELECT OBJECT_ID1 FROM {} WHERE OBJECT_ID2 = {} AND CLASS_ID1 IN ({})".format(
                    TABELA_DESENHO_3D, int(doc3d.id), ", ".join(str(c) for c in regras.CLASSES_2D)),
                ("OBJECT_ID1",))}
        except ErroSmarTeam:
            ligados = set()
        candidatos = [l for l in regras.do_tipo(self.linhas_do_pn(doc3d.pn), TIPO_2D)
                      if l.id in ligados and regras.liberado(l, self.state_liberado)]
        if candidatos:
            return self._documento(max(candidatos, key=lambda l: regras.chave_revisao(l.rev)))
        return self.pesquisar(doc3d.pn, TIPO_2D)

    def revisao_em_andamento(self, pn: str, tipo: str) -> bool:
        return bool(regras.em_andamento(self.linhas_do_pn(pn), tipo, self.state_liberado, pn=pn))

    def existe_pn(self, pn: str, tipo: str) -> bool:
        return bool(regras.do_tipo(self.linhas_do_pn(pn), tipo))

    def onde_usado(self, doc3d: Documento) -> List[Documento]:
        """Montagens (CATIA Product) cuja revisao Liberada mais recente tem este PN como componente
        (DOCUMEN_TREE, qualquer revisao 3D do PN)."""
        ids_do_pn = [l.id for l in regras.do_tipo(self.linhas_do_pn(doc3d.pn), TIPO_3D)]
        pais = set()
        for lote in _lotes(ids_do_pn):
            for r in self.sql.select("SELECT PAR_OBJECT_ID, CLASS_ID1 FROM {} WHERE SON_OBJECT_ID IN ({})".format(
                    TABELA_ARVORE, ", ".join(str(int(i)) for i in lote)), ("PAR_OBJECT_ID", "CLASS_ID1")):
                if _inteiro(r.get("CLASS_ID1")) in regras.CLASSES_3D:
                    pais.add(_inteiro(r.get("PAR_OBJECT_ID")))
        pais.discard(None)
        pns = []
        for lote in _lotes(sorted(pais)):
            for r in self.sql.select("SELECT CN_PART_NUMBER FROM {} WHERE OBJECT_ID IN ({})".format(
                    TABELA_DOCUMENTOS, ", ".join(str(i) for i in lote)), ("CN_PART_NUMBER",)):
                pn = (r.get("CN_PART_NUMBER") or "").strip()
                if pn and pn not in pns and pn.upper() != doc3d.pn.strip().upper():
                    pns.append(pn)
        montagens = []
        for pn in pns:
            atual = regras.liberado_mais_recente(self.linhas_do_pn(pn), TIPO_3D, self.state_liberado)
            if atual is not None and atual.id in pais:
                montagens.append(self._documento(atual))
        return montagens

    def componentes(self, montagem: Documento) -> List[Documento]:
        """Filhos 3D diretos da montagem (DOCUMEN_TREE pelo PAR_OBJECT_ID da revisao)."""
        filhos = [_inteiro(r.get("SON_OBJECT_ID")) for r in self.sql.select(
            "SELECT SON_OBJECT_ID, CLASS_ID2 FROM {} WHERE PAR_OBJECT_ID = {}".format(TABELA_ARVORE, int(montagem.id)),
            ("SON_OBJECT_ID", "CLASS_ID2")) if _inteiro(r.get("CLASS_ID2")) in regras.CLASSES_3D]
        filhos = sorted({f for f in filhos if f is not None})
        documentos = []
        for lote in _lotes(filhos):
            for r in self.sql.select("SELECT {} FROM {} WHERE OBJECT_ID IN ({})".format(
                    ", ".join(COLUNAS_DOCUMENTO), TABELA_DOCUMENTOS, ", ".join(str(i) for i in lote)), COLUNAS_DOCUMENTO):
                documentos.append(self._documento(regras.LinhaDocumento.de_registro(r)))
        return documentos

    def mais_recente(self, pn: str, tipo: str) -> Documento:
        achado = regras.mais_recente(self.linhas_do_pn(pn), tipo)
        if achado is None:
            raise ErroSmarTeam("PN {} ({}) nao existe no SmarTeam".format(pn, tipo))
        return self._documento(achado)

    def relatorio(self, pn: str) -> List[str]:
        """O que o ciclo enxerga de um PN, so lendo: 3D e desenho liberados, revisoes em andamento e
        montagens que usam o PN. Cada parte que falha aparece no texto e o resto segue."""
        linhas = self.linhas_do_pn(pn)
        saida = ["PN {}: {} documento(s) no SmarTeam".format(pn, len(linhas))]
        if not linhas:
            return saida
        doc3d = None
        for tipo in (TIPO_3D, TIPO_2D):
            try:
                doc = self.pesquisar(pn, tipo)
                saida.append("  {} Liberado: rev {} (ID {}, arquivo {})".format(tipo, doc.rev, doc.id, doc.arquivo))
                if tipo == TIPO_3D:
                    doc3d = doc
            except ErroSmarTeam as e:
                saida.append("  {}: {}".format(tipo, e))
            andamento = regras.em_andamento(linhas, tipo, self.state_liberado, pn=pn)
            saida.append("  {} em andamento: {}".format(
                tipo, ", ".join("rev {} (ID {})".format(l.rev, l.id) for l in andamento) or "nada"))
        if doc3d is not None:
            montagens = self.onde_usado(doc3d)
            saida.append("  montagens que usam o PN (revisao liberada mais recente): {}".format(len(montagens)))
            for m in montagens:
                saida.append("    {} rev {} (ID {})".format(m.pn, m.rev, m.id))
        return saida

    # ------------------------------------------------------------ operacoes que gravam (ainda nao)

    def _sem_real(self, operacao: str):
        raise ErroSmarTeam("{}: operacao que grava no SmarTeam ainda nao implementada no MODO=REAL "
                           "(so o ensaio roda)".format(operacao))

    def caminho(self, doc) -> Path:
        self._sem_real("caminho (Copy File)")

    def save_as(self, doc, novo_pn):
        self._sem_real("save_as")

    def new_release(self, doc):
        self._sem_real("new_release")

    def check_in(self, doc, link3d: Optional[int] = None, componentes=None):
        self._sem_real("check_in")

    def descartar(self, doc):
        self._sem_real("descartar")


def _inteiro(valor) -> Optional[int]:
    try:
        return int(float(str(valor).strip()))
    except (TypeError, ValueError):
        return None
