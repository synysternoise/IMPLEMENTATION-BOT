"""SmarTeam real (MODO=REAL).

Leituras implementadas so com SELECT direto no banco (Fase 0, 2026-11-29): pesquisar, achar_desenho,
revisao_em_andamento, existe_pn e onde_usado. E o que o ciclo usa no modo ensaio (--ensaio), que so
valida e nao altera nada. Gravacao (2026-12-01): reidentificacao do 3D (Save As, vinculos dos componentes,
check-in), explicada no bloco "operacoes que gravam". Revisao (New Release) e desenho ainda recusam com erro.

Por que SQL e nao a API de objetos: no SmarTeam da empresa ler campos de um objeto (AddAllAttributes,
RetrieveAttributes, GetSmLookUp, StatesForClass) abre janelas de erro em serie (ORA-00904 "VALUE_ORDER").
O SELECT em modo direto (RunQueryMode=1) devolve erro como excecao, sem janela.
"""
import filecmp
import logging
import os
import shutil
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from . import smarteam_regras as regras
from .config import Config
from .erros import ErroSmarTeam
from .modelos import CHECKED_IN, NOVO, TIPO_2D, TIPO_3D, Documento
from .profile_card import campos_do_novo
from .smarteam import SmarTeam

log = logging.getLogger("ciclopn.smarteam_real")

# Nomes de automacao do SmarTeam. O primeiro e o da empresa (Fase 0); pode ser trocado com SMARTEAM_PROGID.
PROGIDS_CANDIDATOS = ("SmarTeam.Application", "SmApplic.SmApplication")

TABELA_DOCUMENTOS = "TN_DOCUMENTATION"
TABELA_ARVORE = "DOCUMEN_TREE"            # Documents Tree: PAR_OBJECT_ID (montagem) -> SON_OBJECT_ID (componente)
TABELA_DESENHO_3D = "TDM_CAT_DNSTR_LNK"   # desenho (OBJECT_ID1) -> 3D (OBJECT_ID2), uma linha por revisao do desenho
COLUNAS_DOCUMENTO = ("CLASS_ID", "OBJECT_ID", "TDM_ID", "CN_PART_NUMBER", "REVISION", "STATE", "PHASE",
                     "FILE_NAME")
RUN_QUERY_DIRETO = 1                       # RunQueryModeEnum.rqmDirect
MAX_ITENS_IN = 500                         # Oracle aceita ate 1000 itens num IN
CLASSE_ARVORE = 8                          # Documents Tree (vinculo montagem -> componente)
TABELAS_DAS_CLASSES = {687: "TN_CATIA_PART", 688: "TN_CATIA_PRODUCT", 684: "TN_CATIA_DRAWING"}
EXTENSOES_CATIA = (".catpart", ".catproduct", ".cgr", ".model")
CLASSES_NORMA_PADRAO = "790,791"           # CATIA Product/Part de norma (STDCATPR/STDCATPART); SMARTEAM_CLASSES_NORMA
PROIBIDOS_NO_NOME = set('\\/:*?"<>|')      # o Windows nao aceita em nome de arquivo
NOMES_RESERVADOS = {"CON", "PRN", "AUX", "NUL"} | {"COM%d" % i for i in range(1, 10)} | {"LPT%d" % i for i in range(1, 10)}
PALAVRAS_RASTRO = ("DATE", "USER", "_BY", "UPD", "MODIF", "CREAT")   # colunas de data/usuario (arvore-pn)
PALAVRAS_HISTORICO = ("HIST", "AUDIT", "LOG")                       # tabelas de historico (arvore-pn)
IGNORAR_HISTORICO = ("CONFLICT",)                                   # TDM_CONFLICT_LOG: XML enorme (estudo 01/12)
MAX_TABELAS_HISTORICO = 20
MAX_LINHAS_HISTORICO = 60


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


def nome_de_arquivo_valido(nome: str) -> bool:
    """O Windows aceita este nome de arquivo (sem pasta)? Peca de norma com "/" no PN (ex.: M-0000/00-000) nao vira
    <PN>.<ext>: o "/" vira pasta e o Copy File do SmarTeam falha com janela de erro (lote real de 2026-12-05)."""
    nome = nome or ""
    if not nome.strip() or nome != nome.strip() or nome.endswith("."):
        return False
    if any(c in PROIBIDOS_NO_NOME or ord(c) < 32 for c in nome):
        return False
    return nome.split(".")[0].upper() not in NOMES_RESERVADOS


def _lotes(valores: List, tamanho: int = MAX_ITENS_IN) -> Iterable[List]:
    for i in range(0, len(valores), tamanho):
        yield valores[i:i + tamanho]


def _rastro(registro: Dict[str, str]) -> str:
    """Colunas de data e usuario de um registro (TDM_* com DATE, USER, _BY, UPD, MODIF ou CREAT no nome: o "Modified
    by" e o "Last modification" da aba Revision), so as preenchidas."""
    campos = ["{}={}".format(k, v) for k, v in sorted(registro.items())
              if v and k.upper().startswith("TDM_") and any(x in k.upper() for x in PALAVRAS_RASTRO)]
    return " | " + ", ".join(campos) if campos else ""


def _vinculo(v: Dict[str, str], coluna_id: str, coluna_classe: str, registros: Dict[int, Dict[str, str]]) -> str:
    """Uma linha da DOCUMEN_TREE com o outro lado resolvido em TN_DOCUMENTATION (ou SEM REGISTRO)."""
    outro = _inteiro(v.get(coluna_id))
    r = registros.get(outro)
    lado = ("{} rev {} STATE {}".format(r.get("CN_PART_NUMBER"), r.get("REVISION"), r.get("STATE")) if r
            else "SEM REGISTRO em {}".format(TABELA_DOCUMENTOS))
    resto = ", ".join("{}={}".format(k, x) for k, x in sorted(v.items())
                      if x and k.upper() not in (coluna_id, coluna_classe))
    return "ID {} classe {}: {}{}".format(v.get(coluna_id), v.get(coluna_classe), lado,
                                          " | " + resto if resto else "")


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

    def select_tudo(self, sql: str) -> List[Dict[str, str]]:
        """SELECT * : as colunas vem do cabecalho do resultado (HeaderCount/HeaderName)."""
        try:
            consulta = self.store.NewSimpleQuery()
            consulta.SelectStatement = sql
            try:
                consulta.RunQueryMode = RUN_QUERY_DIRETO
            except Exception:
                pass
            consulta.Run()
            registros = consulta.QueryResult
            colunas = [str(registros.HeaderName(i)) for i in range(int(registros.HeaderCount))]
            return [{c: registros.ValueAsString(c, i) for c in colunas} for i in range(int(registros.RecordCount))]
        except Exception as e:
            raise ErroSmarTeam("consulta ao SmarTeam falhou [{}]: {}".format(sql, e))


class SmarTeamReal(SmarTeam):
    producao = True

    def __init__(self, config: Config, consulta: Optional[ConsultaSQL] = None):
        self.config = config
        self._consulta = consulta
        self._cache: Dict[str, List[regras.LinhaDocumento]] = {}
        self._classes: Dict[int, int] = {}          # OBJECT_ID -> CLASS_ID (RetrieveObject pede os dois)
        self._ignorados: Dict[int, List[str]] = {}  # montagem -> vinculos que nao viraram componente
        self._novos: Dict[int, dict] = {}           # documentos criados por este ciclo (ID provisorio -> dados)
        self._provisorio = 0
        self._temporaria: Optional[Path] = None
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
        self._classes[linha.id] = linha.classe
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
        """Filhos 3D diretos da montagem (DOCUMEN_TREE pelo PAR_OBJECT_ID da revisao). Vinculo que nao vira
        componente (classe que nao e Part/Product nem de norma, ou componente sem registro em TN_DOCUMENTATION) nao
        some em silencio: fica em vinculos_ignorados(montagem) e no log (ensaio real de 2026-12-05). Pecas de norma:
        componentes_norma."""
        vinculos = self.sql.select(
            "SELECT SON_OBJECT_ID, CLASS_ID2 FROM {} WHERE PAR_OBJECT_ID = {}".format(TABELA_ARVORE, int(montagem.id)),
            ("SON_OBJECT_ID", "CLASS_ID2"))
        ignorados, filhos, norma = [], set(), self.classes_norma()
        for r in vinculos:
            filho, classe = _inteiro(r.get("SON_OBJECT_ID")), _inteiro(r.get("CLASS_ID2"))
            if filho is not None and classe in regras.CLASSES_3D:
                filhos.add(filho)
            elif filho is not None and classe in norma:
                continue   # peca de norma: componentes_norma (conferencia final)
            else:
                ignorados.append("componente ID {} classe {} (nao e CATIA Part/Product)".format(
                    r.get("SON_OBJECT_ID"), r.get("CLASS_ID2")))
        documentos, achados = [], set()
        for lote in _lotes(sorted(filhos)):
            for r in self.sql.select("SELECT {} FROM {} WHERE OBJECT_ID IN ({})".format(
                    ", ".join(COLUNAS_DOCUMENTO), TABELA_DOCUMENTOS, ", ".join(str(i) for i in lote)), COLUNAS_DOCUMENTO):
                linha = regras.LinhaDocumento.de_registro(r)
                achados.add(linha.id)
                documentos.append(self._documento(linha))
        ignorados.extend("componente ID {} sem registro em {}".format(f, TABELA_DOCUMENTOS)
                         for f in sorted(filhos - achados))
        self._ignorados[montagem.id] = ignorados
        for texto in ignorados:
            log.warning("SMARTEAM REAL | montagem %s (ID %s): vinculo nao lido como componente: %s",
                        montagem.pn, montagem.id, texto)
        return documentos

    def classes_norma(self) -> Tuple[int, ...]:
        texto = self.config.get("SMARTEAM_CLASSES_NORMA", CLASSES_NORMA_PADRAO)
        return tuple(int(x) for x in texto.replace(";", ",").replace(" ", ",").split(",") if x.strip().isdigit())

    def componentes_norma(self, montagem: Documento) -> List[Documento]:
        """Pecas de norma diretas da montagem (DOCUMEN_TREE com CLASS_ID2 nas classes de norma, 790/791). Nao entram em
        componentes() (o ciclo nao troca peca de norma), mas a montagem nova tem que ter as mesmas: o lote real de
        2026-12-05 tinha peca de norma com "/" no PN e a conferencia final so olhava CATIA Part/Product."""
        classes = self.classes_norma()
        if not classes:
            return []
        vinculos = self.sql.select(
            "SELECT SON_OBJECT_ID, CLASS_ID2 FROM {} WHERE PAR_OBJECT_ID = {}".format(TABELA_ARVORE, int(montagem.id)),
            ("SON_OBJECT_ID", "CLASS_ID2"))
        ids = [_inteiro(r.get("SON_OBJECT_ID")) for r in vinculos if _inteiro(r.get("CLASS_ID2")) in classes]
        registros = self._registros(ids)
        return [self._documento(regras.LinhaDocumento.de_registro(registros[i])) for i in sorted(registros)]

    def arvore_do_liberado(self, pn: str) -> Tuple[int, List[Tuple[str, str]]]:
        """Foto da arvore do 3D Liberado mais recente do PN: (ID, vinculos da DOCUMEN_TREE (componente, classe)).
        Le do banco, sem cache. O lote tira antes e depois de cada montagem: o liberado nunca pode mudar."""
        self._cache.pop(pn.strip().upper(), None)
        doc = self.pesquisar(pn, TIPO_3D)
        vinculos = self.sql.select("SELECT SON_OBJECT_ID, CLASS_ID2 FROM {} WHERE PAR_OBJECT_ID = {}".format(
            TABELA_ARVORE, int(doc.id)), ("SON_OBJECT_ID", "CLASS_ID2"))
        return doc.id, sorted((str(v.get("SON_OBJECT_ID")), str(v.get("CLASS_ID2"))) for v in vinculos)

    def drawing_code(self, pn: str) -> str:
        """Drawing Code do 3D Liberado do PN (CN_DRAWING_CODE1 em TN_DOCUMENTATION; e o campo de texto logo abaixo
        do Project Code no Profile Card: "SA" no par estudado em 2026-12-01). So leitura; vazio se nao tem."""
        doc = self.pesquisar(pn, TIPO_3D)
        linhas = self.sql.select("SELECT CN_DRAWING_CODE1 FROM {} WHERE OBJECT_ID = {}".format(
            TABELA_DOCUMENTOS, int(doc.id)), ("CN_DRAWING_CODE1",))
        return str((linhas[0].get("CN_DRAWING_CODE1") if linhas else "") or "").strip()

    def vinculos_ignorados(self, montagem: Documento) -> List[str]:
        """Vinculos da ultima leitura de componentes(montagem) que nao viraram componente."""
        return list(self._ignorados.get(montagem.id, []))

    def arvore_no_banco(self, pn: str, pns_pedidos: Iterable[str] = ()) -> List[str]:
        """So leitura, para conferir a arvore direto no banco: cada documento do PN (todas as classes e revisoes)
        e cada vinculo da DOCUMEN_TREE em que ele e montagem, sem filtro de classe, com o componente resolvido em
        TN_DOCUMENTATION (ou SEM REGISTRO). Onde ele e componente: as montagens entre os PNs pedidos e a contagem
        das outras. Mostra as colunas de data e usuario (TDM_*DATE*, TDM_*USER*, TDM_*_BY) e as do vinculo."""
        pedidos = {p.strip().upper() for p in pns_pedidos}
        try:
            docs = self.sql.select_tudo("SELECT * FROM {} WHERE CN_PART_NUMBER = {}".format(
                TABELA_DOCUMENTOS, _texto_sql(pn.strip())))
        except ErroSmarTeam as e:
            return ["PN {}: nao li ({})".format(pn, e)]
        saida = ["PN {}: {} documento(s) em {} (todas as classes e revisoes)".format(pn, len(docs), TABELA_DOCUMENTOS)]
        for d in sorted(docs, key=lambda x: (_inteiro(x.get("CLASS_ID")) or 0, _inteiro(x.get("OBJECT_ID")) or 0)):
            oid = _inteiro(d.get("OBJECT_ID"))
            saida.append("  ID {} classe {} rev {} STATE {} TDM_ID {} arquivo {}{}".format(
                oid, d.get("CLASS_ID"), d.get("REVISION"), d.get("STATE"), d.get("TDM_ID"), d.get("FILE_NAME"),
                _rastro(d)))
            if oid is None:
                continue
            try:
                filhos = self.sql.select_tudo("SELECT * FROM {} WHERE PAR_OBJECT_ID = {}".format(TABELA_ARVORE, oid))
                pais = self.sql.select_tudo("SELECT * FROM {} WHERE SON_OBJECT_ID = {}".format(TABELA_ARVORE, oid))
                outros = self._registros([_inteiro(v.get("SON_OBJECT_ID")) for v in filhos] +
                                         [_inteiro(v.get("PAR_OBJECT_ID")) for v in pais])
            except ErroSmarTeam as e:
                saida.append("    DOCUMEN_TREE: nao li ({})".format(e))
                continue
            saida.append("    componentes na DOCUMEN_TREE: {}".format(len(filhos)))
            for v in filhos:
                saida.append("      " + _vinculo(v, "SON_OBJECT_ID", "CLASS_ID2", outros))
            dos_pedidos = [v for v in pais if (outros.get(_inteiro(v.get("PAR_OBJECT_ID"))) or {}).get(
                "CN_PART_NUMBER", "").strip().upper() in pedidos]
            saida.append("    usado em {} montagem(ns) na DOCUMEN_TREE{}".format(
                len(pais), "; entre os PNs pedidos:" if dos_pedidos else ""))
            for v in dos_pedidos:
                saida.append("      " + _vinculo(v, "PAR_OBJECT_ID", "CLASS_ID1", outros))
        return saida

    def historico_no_banco(self, ids: Iterable[int]) -> List[str]:
        """So leitura: linhas destes documentos nas tabelas do banco com HIST, AUDIT ou LOG no nome e coluna OBJECT_ID
        (o historico de operacoes do SmarTeam, se existir: quem fez o que e quando). Tabela que falha aparece e o
        resto segue."""
        lista = sorted({int(i) for i in ids if i is not None})
        if not lista:
            return ["historico no banco: nenhum documento"]
        filtro = " OR ".join("TABLE_NAME LIKE '%{}%'".format(p) for p in PALAVRAS_HISTORICO)
        try:
            tabelas = self.sql.select("SELECT DISTINCT TABLE_NAME FROM ALL_TAB_COLUMNS WHERE COLUMN_NAME = 'OBJECT_ID' "
                                      "AND ({})".format(filtro), ("TABLE_NAME",))
        except ErroSmarTeam as e:
            return ["historico no banco: nao li a lista de tabelas ({})".format(e)]
        nomes = sorted({(t.get("TABLE_NAME") or "").strip() for t in tabelas} - {""})
        nomes = [n for n in nomes if not any(x in n.upper() for x in IGNORAR_HISTORICO)]
        saida = ["historico no banco (tabelas com HIST/AUDIT/LOG e OBJECT_ID): {}".format(", ".join(nomes) or "nenhuma")]
        for tabela in nomes[:MAX_TABELAS_HISTORICO]:
            for lote in _lotes(lista):
                try:
                    linhas = self.sql.select_tudo("SELECT * FROM {} WHERE OBJECT_ID IN ({}) AND ROWNUM <= {}".format(
                        tabela, ", ".join(str(i) for i in lote), MAX_LINHAS_HISTORICO))
                except ErroSmarTeam as e:
                    saida.append("  {}: nao li ({})".format(tabela, e))
                    continue
                if linhas:
                    saida.append("  {}: {} linha(s)".format(tabela, len(linhas)))
                    saida.extend("    " + " | ".join("{}={}".format(k, str(v)[:80]) for k, v in sorted(l.items()) if v)
                                 for l in linhas)
        return saida

    def _registros(self, ids: List[Optional[int]]) -> Dict[int, Dict[str, str]]:
        registros: Dict[int, Dict[str, str]] = {}
        for lote in _lotes(sorted({i for i in ids if i is not None})):
            for r in self.sql.select("SELECT {} FROM {} WHERE OBJECT_ID IN ({})".format(
                    ", ".join(COLUNAS_DOCUMENTO), TABELA_DOCUMENTOS, ", ".join(str(i) for i in lote)), COLUNAS_DOCUMENTO):
                registros[_inteiro(r.get("OBJECT_ID"))] = r
        return registros

    def mais_recente(self, pn: str, tipo: str) -> Documento:
        achado = regras.mais_recente(self.linhas_do_pn(pn), tipo)
        if achado is None:
            raise ErroSmarTeam("PN {} ({}) nao existe no SmarTeam".format(pn, tipo))
        return self._documento(achado)

    def check_in_feito(self, pn: str) -> bool:
        """O 3D mais recente do PN esta Checked In (STATE 1)? Depois do Save As ele fica New (STATE 0) ate o
        check-in (teste 11 real, 2026-12-05). Le do banco, sem cache."""
        self._cache.pop(pn.strip().upper(), None)
        linha = regras.mais_recente(self.linhas_do_pn(pn), TIPO_3D)
        return linha is not None and linha.state == self.config.get("SMARTEAM_STATE_CHECKED_IN",
                                                                     regras.STATE_CHECKED_IN_PADRAO)

    def conferir_novo(self, pn: str, componentes_esperados: Optional[List[str]] = None,
                      permitidos: Optional[List[str]] = None) -> str:
        """Depois do robo: o PN novo tem que existir (3D) e, na montagem, os componentes gravados no SmarTeam
        (DOCUMEN_TREE: CATIA Part/Product e pecas de norma) tem que ser os esperados (os da afetada com as trocas).
        `permitidos`: componentes que estao no arquivo do liberado aberto no CATIA, mas nao na arvore dele no banco
        (liberado com arvore incompleta, usuario 2026-12-09: o admin nao corrige). Podem aparecer na montagem nova
        sem ser erro (o Save As grava o que o arquivo tem); aparecem como ATENCAO no texto. Le de novo do banco,
        sem cache."""
        self._cache.pop(pn.strip().upper(), None)
        try:
            doc = self.mais_recente(pn, TIPO_3D)
        except ErroSmarTeam:
            raise ErroSmarTeam("o robo terminou, mas {} nao apareceu no SmarTeam".format(pn))
        texto = "{} rev {} no SmarTeam (ID {}, {})".format(doc.pn, doc.rev, doc.id, doc.estado)
        if componentes_esperados is None:
            return texto
        achados = {c.pn.strip().upper(): c for c in self.componentes(doc) + self.componentes_norma(doc)}
        esperados = {p.strip().upper() for p in componentes_esperados}
        liberados = {p.strip().upper() for p in (permitidos or [])} - esperados
        faltam, sobram = sorted(esperados - set(achados)), sorted(set(achados) - esperados - liberados)
        if faltam or sobram:
            raise ErroSmarTeam("{} gravado, mas os componentes no SmarTeam nao conferem{}{}".format(
                texto, "; faltam: " + ", ".join(faltam) if faltam else "",
                "; sobram: " + ", ".join(sobram) if sobram else ""))
        extras = sorted(liberados & set(achados))
        return "{}; componentes conferidos: {}{}".format(texto, ", ".join(
            "{} rev {}".format(achados[k].pn, achados[k].rev) for k in sorted(achados)),
            "; ATENCAO: {} so no arquivo do liberado (arvore do liberado no SmarTeam incompleta)".format(
                ", ".join(extras)) if extras else "")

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
        saida.extend(self._relatorio_arquivos(pn))
        if doc3d is not None:
            montagens = self.onde_usado(doc3d)
            saida.append("  montagens que usam o PN (revisao liberada mais recente): {}".format(len(montagens)))
            for m in montagens:
                saida.append("    {} rev {} (ID {})".format(m.pn, m.rev, m.id))
        return saida

    def _relatorio_arquivos(self, pn: str) -> List[str]:
        """3D mais recente do PN e seus componentes com o arquivo de referencia do CATIA (CAD_REF_*: pasta e nome com
        que o documento foi gravado pela integracao). Teste de 2026-12-03: o Save As tentou criar de novo o
        componente trocado; aqui se compara a referencia dele com a pasta Work deste PC."""
        saida = ["  pasta Work deste PC: {}".format(self.pasta_work())]
        try:
            doc = self.mais_recente(pn, TIPO_3D)
            alvo = [doc] + self.componentes(doc)
            registros = {}
            for lote in _lotes([d.id for d in alvo]):
                for r in self.sql.select_tudo("SELECT * FROM {} WHERE OBJECT_ID IN ({})".format(
                        TABELA_DOCUMENTOS, ", ".join(str(int(i)) for i in lote))):
                    registros[_inteiro(r.get("OBJECT_ID"))] = r
            for i, d in enumerate(alvo):
                r = registros.get(d.id, {})
                ref = ", ".join("{}={}".format(k, v) for k, v in sorted(r.items()) if k.startswith("CAD_REF") and v)
                saida.append("  {}{} rev {} (ID {}, {}): {}".format(
                    "3D mais recente " if i == 0 else "    componente ", d.pn, d.rev, d.id, d.estado,
                    ref or "sem CAD_REF"))
        except Exception as e:   # relatorio: a parte que falha aparece e o resto segue
            saida.append("  arquivos de referencia (CAD_REF): nao li ({})".format(e))
        return saida

    # ------------------------------------------------------------ operacoes que gravam (3D, reidentificacao)
    #
    # Pedido do usuario (2026-12-01): o Product de ponta a ponta no real, gravando. O Save As dele e feito pelo
    # menu SmarTeam dentro do CATIA, com a montagem aberta. Aqui o mesmo resultado (visto no estudo do par feito
    # a mao) e montado pela API que o proprio SmarTeam usa nos scripts dele (PLMDB_CadBomExport.ebs):
    #   1. save_as: so disco. Copia o arquivo Liberado do vault para o Work como <PN novo>.<ext> e garante a
    #      arvore (componentes) no Work, para o CATIA abrir a montagem. Nada vai para o banco ainda.
    #   2. o ciclo troca o Part Number e os componentes no CATIA (posicao garantida) e salva.
    #   3. check_in: NewObject da mesma classe, Profile Card (profile_card.campos_do_novo), TDM_ID da sequencia
    #      da classe, InsertEx (estado New), vinculos da DOCUMEN_TREE copiados da montagem afetada (componente
    #      trocado aponta para o novo) e check-in pelo SmUtil.SmSessionUtil (New -> Checked In).
    # Metodo COM de assinatura nao confirmada (vinculo, check-in) so e chamado se todos os parametros tiverem
    # valor conhecido pelo nome (informacao de tipo); senao para com a assinatura no log, sem chutar.
    # Falha depois do InsertEx e antes do check-in: o documento criado e apagado (Delete).

    @property
    def store(self):
        return self.sql.store

    def _passo(self, texto: str) -> None:
        log.info("SMARTEAM REAL | %s", texto)

    def pasta_work(self) -> Path:
        configurada = self.config.get("SMARTEAM_WORK", "")
        if configurada:
            return Path(configurada)
        return Path(os.environ.get("USERPROFILE", "C:\\")) / "SmarTeam" / "Work"

    def _pasta_temporaria(self) -> Path:
        if self._temporaria is None:
            self._temporaria = Path(str(self.config.raiz)) / "trabalho" / datetime.now().strftime("%Y%m%d_%H%M%S")
            self._temporaria.mkdir(parents=True, exist_ok=True)
        return self._temporaria

    def _classe(self, oid: int) -> int:
        if oid in self._classes:
            return self._classes[oid]
        linhas = self.sql.select("SELECT CLASS_ID FROM {} WHERE OBJECT_ID = {}".format(TABELA_DOCUMENTOS, int(oid)),
                                 ("CLASS_ID",))
        if not linhas or _inteiro(linhas[0].get("CLASS_ID")) is None:
            raise ErroSmarTeam("documento {} nao existe no SmarTeam".format(oid))
        self._classes[oid] = _inteiro(linhas[0]["CLASS_ID"])
        return self._classes[oid]

    def _referencias(self, ids: Iterable[int]) -> Dict[int, str]:
        """CAD_REF_FILE_NAME (nome com que a integracao gravou o arquivo do CATIA) dos documentos. SELECT *: a coluna
        vem do cabecalho, sem pedir coluna que pode nao existir."""
        saida: Dict[int, str] = {}
        for lote in _lotes(sorted({int(i) for i in ids})):
            for r in self.sql.select_tudo("SELECT * FROM {} WHERE OBJECT_ID IN ({})".format(
                    TABELA_DOCUMENTOS, ", ".join(str(i) for i in lote))):
                saida[_inteiro(r.get("OBJECT_ID"))] = str(r.get("CAD_REF_FILE_NAME") or "").strip()
        return saida

    def nome_de_referencia(self, doc) -> str:
        """CAD_REF_FILE_NAME do documento: nome com que o SmarTeam poe o arquivo no Work ao abrir (Open For). So
        leitura; o ciclo usa para reconhecer a montagem que o usuario abriu."""
        return self._referencias([doc.id]).get(int(doc.id), "")

    def _nome_do_arquivo(self, oid: int, pn: str, extensao: str) -> str:
        """Nome do arquivo no Work: <PN>.<ext> (como o SmarTeam grava). PN que nao serve de nome de arquivo (peca de
        norma com "/", lote real de 2026-12-05): o CAD_REF_FILE_NAME do documento, se for nome valido com a mesma
        extensao. Senao para (ErroSmarTeam) sem chamar o Copy File, que abriria janela de erro no SmarTeam."""
        nome = pn.strip() + extensao
        if nome_de_arquivo_valido(nome):
            return nome
        referencia = self._referencias([oid]).get(int(oid), "")
        if nome_de_arquivo_valido(referencia) and Path(referencia).suffix.lower() == extensao.lower():
            self._passo("{} (ID {}): o PN nao serve de nome de arquivo; uso o nome de referencia do CATIA no SmarTeam "
                        "(CAD_REF_FILE_NAME): {}".format(pn.strip(), oid, referencia))
            return referencia
        raise ErroSmarTeam("{} (ID {}): o PN tem caractere que nao pode ir em nome de arquivo e o SmarTeam nao tem nome "
                           "de referencia valido (CAD_REF_FILE_NAME: {}). Nao chamei o Copy File (abriria janela de erro "
                           "no SmarTeam)".format(pn.strip(), oid, referencia or "vazio"))

    def _copiar_do_vault(self, classe: int, oid: int, nome: str) -> Path:
        """Copy File (CopyFileFromVault) para a pasta temporaria do ciclo. Devolve o arquivo copiado. Nome invalido
        para antes de chamar o SmarTeam: no lote real de 2026-12-05 o "/" do PN abriu janela de erro e travou o lote."""
        if not nome_de_arquivo_valido(nome):
            raise ErroSmarTeam("Copy File de {} (ID {}): nome de arquivo invalido no Windows; nao chamei o SmarTeam "
                               "(abriria janela de erro)".format(nome, oid))
        pasta = self._pasta_temporaria() / str(oid)
        pasta.mkdir(parents=True, exist_ok=True)
        self._passo("etapa: RetrieveObject({}, {}) e CopyFileFromVault({})".format(classe, oid, nome))
        try:
            self.store.RetrieveObject(classe, oid).CopyFileFromVault(nome, str(pasta))
        except Exception as e:
            raise ErroSmarTeam("Copy File de {} (ID {}) falhou: {}".format(nome, oid, e))
        arquivo = pasta / nome
        if not arquivo.is_file() or arquivo.stat().st_size == 0:
            raise ErroSmarTeam("Copy File de {} (ID {}) nao gerou o arquivo {}".format(nome, oid, arquivo))
        return arquivo

    def _no_work(self, classe: int, oid: int, nome: str) -> Path:
        """Garante <Work>/<nome>. Arquivo que ja esta no Work fica como esta (e o que o usuario usa)."""
        destino = self.pasta_work() / nome
        if destino.exists():
            return destino
        self.pasta_work().mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(self._copiar_do_vault(classe, oid, nome)), str(destino))
        self._passo("copiado do vault para o Work: {}".format(destino))
        return destino

    def _arquivos_da_arvore(self, oid: int) -> List[Tuple[int, int, str]]:
        """Componentes (todos os niveis) da montagem: (classe, ID, nome do arquivo no Work). So leitura. Nome que nao
        serve (_nome_do_arquivo) para aqui, antes de copiar qualquer arquivo."""
        limite = int(self.config.get("SMARTEAM_MAX_ARQUIVOS_ARVORE", "3000"))
        vistos, fila, arquivos = {oid}, [oid], []
        while fila:
            pais, fila = fila[:MAX_ITENS_IN], fila[MAX_ITENS_IN:]
            filhos = set()
            for r in self.sql.select("SELECT SON_OBJECT_ID FROM {} WHERE PAR_OBJECT_ID IN ({})".format(
                    TABELA_ARVORE, ", ".join(str(int(p)) for p in pais)), ("SON_OBJECT_ID",)):
                f = _inteiro(r.get("SON_OBJECT_ID"))
                if f is not None and f not in vistos:
                    filhos.add(f)
            if len(vistos) + len(filhos) > limite:
                raise ErroSmarTeam("arvore com mais de {} documentos (SMARTEAM_MAX_ARQUIVOS_ARVORE)".format(limite))
            vistos |= filhos
            for lote in _lotes(sorted(filhos)):
                for r in self.sql.select("SELECT {} FROM {} WHERE OBJECT_ID IN ({})".format(
                        ", ".join(COLUNAS_DOCUMENTO), TABELA_DOCUMENTOS, ", ".join(str(i) for i in lote)),
                        COLUNAS_DOCUMENTO):
                    linha = regras.LinhaDocumento.de_registro(r)
                    self._classes[linha.id] = linha.classe
                    extensao = Path(linha.arquivo).suffix
                    if extensao.lower() not in EXTENSOES_CATIA or not linha.pn.strip():
                        continue
                    arquivos.append((linha.classe, linha.id, self._nome_do_arquivo(linha.id, linha.pn, extensao)))
                    if extensao.lower() == ".catproduct":
                        fila.append(linha.id)
        return arquivos

    def _garantir_arvore(self, oid: int) -> int:
        """Componentes (todos os niveis) da montagem no Work, como <PN>.<ext> (ou o nome de referencia, se o PN nao
        serve de nome de arquivo: _nome_do_arquivo), para o CATIA abrir a montagem."""
        copiados = 0
        for classe, filho, nome in self._arquivos_da_arvore(oid):
            if not (self.pasta_work() / nome).exists():
                self._no_work(classe, filho, nome)
                copiados += 1
        return copiados

    def conferir_arvore(self, doc) -> str:
        """Ensaio (Conferir do lote): todo componente da montagem tem nome de arquivo que serve no Work? So leitura,
        nada e copiado. Peca sem nome valido para aqui (ErroSmarTeam), em vez de cair na hora de executar."""
        if Path(doc.arquivo).suffix.lower() != ".catproduct":
            return ""
        return "arvore de {}: {} arquivo(s), todos com nome valido para o Work".format(
            doc.pn, len(self._arquivos_da_arvore(doc.id)))

    def caminho(self, doc) -> Path:
        novo = self._novos.get(doc.id)
        if novo is not None:
            return novo["arquivo"]
        extensao = Path(doc.arquivo).suffix
        if not extensao:
            raise ErroSmarTeam("documento {} sem extensao no FILE_NAME ({})".format(doc.id, doc.arquivo))
        arquivo = self._no_work(self._classe(doc.id), doc.id, self._nome_do_arquivo(doc.id, doc.pn, extensao))
        if extensao.lower() == ".catproduct":
            self._garantir_arvore(doc.id)
        return arquivo

    def caminho_troca(self, doc) -> Path:
        """Arquivo do componente que entra na troca: tem que ser exatamente a revisao `doc` do SmarTeam (a mais
        recente, ex.: NC.01 em trabalho). O usuario troca sempre para PN ainda nao liberado (2026-12-05), e o Work pode
        ter uma copia velha (NC.00, ou de outra rodada): com ela o Save As do SmarTeam acha que o componente e novo e
        tenta cria-lo de novo ("part number already exists", teste 10). Copia do vault e compara; se o Work tiver
        outra versao, ela e guardada como backup (nada se perde) e entra a do SmarTeam."""
        extensao = Path(doc.arquivo).suffix
        if not extensao:
            raise ErroSmarTeam("documento {} sem extensao no FILE_NAME ({})".format(doc.id, doc.arquivo))
        nome = self._nome_do_arquivo(doc.id, doc.pn, extensao)
        destino = self.pasta_work() / nome
        do_vault = self._copiar_do_vault(self._classe(doc.id), doc.id, nome)
        if destino.exists():
            if filecmp.cmp(str(destino), str(do_vault), shallow=False):
                self._passo("troca: {} no Work e igual a rev {} do SmarTeam".format(nome, doc.rev))
                return destino
            backup = destino.with_name("{}_antes_ciclo_{}{}".format(destino.stem, datetime.now().strftime(
                "%Y%m%d_%H%M%S"), destino.suffix))
            try:
                destino.rename(backup)
            except OSError as e:
                raise ErroSmarTeam("o {} do Work nao e a rev {} do SmarTeam e nao consegui troca-lo ({}): feche-o no "
                                   "CATIA e rode de novo".format(nome, doc.rev, e))
            self._passo("troca: {} do Work era outra versao (guardada em {}); entrou a rev {} do SmarTeam".format(
                nome, backup.name, doc.rev))
        self.pasta_work().mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(do_vault), str(destino))
        return destino

    def save_as(self, doc, novo_pn):
        if doc.tipo != TIPO_3D:
            raise ErroSmarTeam("save_as no SmarTeam real: so o 3D por enquanto (rode o ciclo com --so-3d)")
        if not novo_pn.strip():
            raise ErroSmarTeam("save_as: PN novo vazio")
        classe = self._classe(doc.id)
        extensao = Path(doc.arquivo).suffix
        nome = novo_pn.strip() + extensao
        if not nome_de_arquivo_valido(nome):
            raise ErroSmarTeam("save_as: o PN novo {} nao serve de nome de arquivo".format(novo_pn.strip()))
        destino = self.pasta_work() / nome
        if destino.exists():
            raise ErroSmarTeam("{} ja existe no Work: apague ou renomeie esse arquivo antes (o ciclo nao "
                               "sobrescreve arquivo seu)".format(destino))
        origem = self._copiar_do_vault(classe, doc.id, self._nome_do_arquivo(doc.id, doc.pn, extensao))
        self.pasta_work().mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(origem), str(destino))
        self._passo("save_as (disco): {} rev {} -> {}".format(doc.pn, doc.rev, destino))
        if extensao.lower() == ".catproduct":
            self._passo("componentes copiados para o Work: {}".format(self._garantir_arvore(doc.id)))
        arvore = self.sql.select_tudo("SELECT * FROM {} WHERE PAR_OBJECT_ID = {}".format(TABELA_ARVORE, int(doc.id)))
        self._provisorio -= 1
        novo = Documento(id=self._provisorio, pn=novo_pn.strip(), rev="(novo)", tipo=doc.tipo, estado=NOVO,
                         arquivo=nome, componentes=[c.id for c in self.componentes(doc)])
        self._novos[novo.id] = {"afetado": doc, "classe": classe, "arquivo": destino, "arvore": arvore,
                                "oid": None, "check_in": False}
        return novo

    def new_release(self, doc):
        raise ErroSmarTeam("new_release (revisao) ainda nao implementado no SmarTeam real: so reidentificacao")

    def check_in(self, doc, link3d: Optional[int] = None, componentes=None):
        novo = self._novos.get(doc.id)
        if novo is None:
            raise ErroSmarTeam("check_in no SmarTeam real: so de documento criado por este ciclo")
        if link3d is not None:
            raise ErroSmarTeam("check_in de desenho ainda nao implementado no SmarTeam real (use --so-3d)")
        afetado: Documento = novo["afetado"]
        classe = novo["classe"]
        campos = self._campos_do_afetado(afetado.id, classe)
        gravar, apagar = campos_do_novo(campos, doc.pn, self.config)
        work = str(novo["arquivo"].parent)
        gravar.update({"FILE_NAME": novo["arquivo"].name, "DIRECTORY": work,
                       "CAD_REF_FILE_NAME": novo["arquivo"].name, "CAD_REF_DIRECTORY": work})
        self._passo("Profile Card do novo: {} campo(s) + TDM_ID; aprovacao apagada: {}".format(
            len(gravar), ", ".join(apagar) or "nada"))

        # Teste real de 2026-12-01: o Data de um NewObject vem sem cabecalho, e Data.ValueAsString(campo) = x
        # da "header does not exist in the record list" (uma janela por campo). ISmObject.Value(Name) "retrieves,
        # sets or adds a value to the object data" (API da empresa): ele acrescenta o campo. Qualquer falha para
        # na hora (no maximo uma janela) e o TDM_ID so e gasto depois que os campos entraram.
        self._passo("etapa: NewObject({}) e Value(campo) = valor".format(classe))
        try:
            objeto = self.store.NewObject(classe)
        except Exception as e:
            raise ErroSmarTeam("NewObject({}) falhou: {}".format(classe, e))
        for campo, valor in sorted(gravar.items()):
            try:
                definir_propriedade(objeto, "Value", campo, valor)
            except Exception as e:
                raise ErroSmarTeam("nao consegui preencher {} no documento novo: {}".format(campo, e))
        gravar["TDM_ID"] = self._proximo_tdm_id(classe, campos.get("TDM_ID", ""))
        try:
            definir_propriedade(objeto, "Value", "TDM_ID", gravar["TDM_ID"])
        except Exception as e:
            raise ErroSmarTeam("nao consegui preencher TDM_ID no documento novo: {}".format(e))

        self._passo("etapa: InsertEx (documento novo {}, TDM_ID {})".format(doc.pn, gravar["TDM_ID"]))
        try:
            comportamento = self.store.DefaultBehavior.Clone()
            objeto.InsertEx(comportamento)
        except Exception as e:
            raise ErroSmarTeam("InsertEx do documento novo falhou: {}".format(e))
        registro = self._registro_por_tdm_id(gravar["TDM_ID"])
        if registro is None:
            raise ErroSmarTeam("InsertEx nao gravou o documento {} (TDM_ID {} nao achado)".format(
                doc.pn, gravar["TDM_ID"]))
        oid = _inteiro(registro.get("OBJECT_ID"))
        novo["oid"] = oid
        self._classes[oid] = classe
        self._passo("documento novo gravado: ID {}, STATE {}, revisao {}".format(
            oid, registro.get("STATE"), registro.get("REVISION") or "(vazia)"))
        try:
            self._ligar_componentes(self.store.RetrieveObject(classe, oid), oid, novo["arvore"], doc.trocas)
            final = self._fazer_check_in(classe, oid)
        except Exception:
            self._apagar_criado(novo)
            raise
        novo["check_in"] = True
        estado = (final.get("STATE") or "").strip()
        if estado != self.config.get("SMARTEAM_STATE_CHECKED_IN", regras.STATE_CHECKED_IN_PADRAO):
            raise ErroSmarTeam("check-in de {} terminou com STATE {} (esperado Checked In)".format(doc.pn, estado))
        self._passo("check-in OK: {} rev {} (ID {}, arquivo no vault {})".format(
            doc.pn, final.get("REVISION"), oid, final.get("FILE_NAME")))
        return Documento(id=oid, pn=doc.pn, rev=final.get("REVISION") or "", tipo=doc.tipo, estado=CHECKED_IN,
                         arquivo=final.get("FILE_NAME") or doc.arquivo, componentes=list(componentes or []))

    def descartar(self, doc):
        novo = self._novos.get(doc.id)
        if novo is None:
            raise ErroSmarTeam("descartar: {} nao foi criado por este ciclo".format(doc.descricao()))
        if novo["check_in"]:
            raise ErroSmarTeam("{} ja teve check-in (ID {}): apagar so a mao".format(doc.pn, novo["oid"]))
        self._apagar_criado(novo)
        arquivo = novo["arquivo"]
        if arquivo.exists():
            arquivo.unlink()
            self._passo("rollback: apagado {}".format(arquivo))

    def profile_card_sugerido(self, doc, pn_novo: str) -> List[Tuple[str, str]]:
        """Campos do Profile Card do novo para o usuario digitar no Save As (plano B). So leitura."""
        campos = self._campos_do_afetado(doc.id, self._classe(doc.id))
        gravar, _ = campos_do_novo(campos, pn_novo, self.config)
        nomes = (("Part Number", "CN_PART_NUMBER"), ("Description", "TDM_DESCRIPTION"),
                 ("Nomenclature", "CN_NOMENCLATURE"), ("Drawing Code", "CN_DRAWING_CODE1"),
                 ("Project Code", "CN_PROJECT_CODE"), ("PAC", "CN_PAC"))
        saida = [(rotulo, gravar.get(campo, "")) for rotulo, campo in nomes]
        eccn = (gravar.get("CN_ECCN1", ""), gravar.get("CN_ECCN2", ""))
        saida.append(("ECCN", "EAR99" if eccn == ("9", "6") else "codigos {}/{}".format(*eccn)))
        saida.append(("Aprovacao (Prepared/Checked/Approved...)", "em branco"))
        return saida

    # ------------------------------------------------------------ apoio da gravacao

    def _campos_do_afetado(self, oid: int, classe: int) -> Dict[str, str]:
        campos: Dict[str, str] = {}
        tabelas = [TABELA_DOCUMENTOS]
        subclasse = self.config.get("SMARTEAM_TABELA_{}".format(classe), TABELAS_DAS_CLASSES.get(classe, ""))
        if subclasse:
            tabelas.append(subclasse)
        for tabela in tabelas:
            linhas = self.sql.select_tudo("SELECT * FROM {} WHERE OBJECT_ID = {}".format(tabela, int(oid)))
            if not linhas:
                raise ErroSmarTeam("documento afetado {} nao achado em {}".format(oid, tabela))
            for chave, valor in linhas[0].items():
                if valor not in (None, "") or chave.upper() not in campos:
                    campos[chave.upper()] = valor
        return campos

    def _proximo_tdm_id(self, classe: int, tdm_afetado: str) -> str:
        linhas = self.sql.select("SELECT TDM_MASK_ID FROM TDM_SEQUENCE_USAGE WHERE TDM_REF_CLASS_ID = {} AND "
                                 "TDM_FIELD_NAME = 'TDM_ID'".format(int(classe)), ("TDM_MASK_ID",))
        mascara = _inteiro(linhas[0].get("TDM_MASK_ID")) if linhas else None
        if mascara is None:
            raise ErroSmarTeam("classe {} sem sequencia de TDM_ID (TDM_SEQUENCE_USAGE)".format(classe))
        self._passo("etapa: Sequences.ItemById({}).IncrementGlobal".format(mascara))
        try:
            valor = self.store.Sequences.ItemById(mascara).IncrementGlobal
            valor = str(valor() if callable(valor) else valor).strip()
        except Exception as e:
            raise ErroSmarTeam("nao consegui o proximo TDM_ID (sequencia {}): {}".format(mascara, e))
        prefixo = tdm_afetado.rsplit("-", 1)[0] if "-" in tdm_afetado else ""
        if not valor or (prefixo and not valor.startswith(prefixo + "-")):
            raise ErroSmarTeam("TDM_ID novo {!r} fora do formato do afetado ({}): parei antes de gravar".format(
                valor, tdm_afetado))
        return valor

    def _registro_por_tdm_id(self, tdm_id: str) -> Optional[Dict[str, str]]:
        linhas = self.sql.select("SELECT OBJECT_ID, STATE, REVISION, FILE_NAME FROM {} WHERE TDM_ID = {}".format(
            TABELA_DOCUMENTOS, _texto_sql(tdm_id)), ("OBJECT_ID", "STATE", "REVISION", "FILE_NAME"))
        return linhas[-1] if linhas else None

    def _ligar_componentes(self, objeto, oid: int, arvore: List[Dict[str, str]], trocas: Dict[int, int]) -> None:
        """Copia os vinculos montagem -> componente (DOCUMEN_TREE) da montagem afetada para a nova."""
        if not arvore:
            return
        try:
            comportamento = self.store.DefaultBehavior.Clone()
        except Exception:
            comportamento = None
        sem_atributos = 0
        for linha in arvore:
            filho_antigo = _inteiro(linha.get("SON_OBJECT_ID"))
            filho = trocas.get(filho_antigo, filho_antigo)
            if filho != filho_antigo:
                classe_filho = self._classe(filho)
            else:
                classe_filho = _inteiro(linha.get("CLASS_ID2")) or self._classe(filho)
            self._passo("etapa: vinculo {} -> componente {} (classe {})".format(oid, filho, classe_filho))
            try:
                objeto_filho = self.store.RetrieveObject(classe_filho, filho)
            except Exception as e:
                raise ErroSmarTeam("RetrieveObject do componente {} falhou: {}".format(filho, e))
            valores = [("child", objeto_filho), ("son", objeto_filho), ("class", CLASSE_ARVORE),
                       ("behav", comportamento)]
            vinculo = chamar_por_nome(objeto, ("LinkToChild", "NewLinkToChild"), valores)
            atributos = {k: v for k, v in linha.items() if k.upper().startswith("CN_") and v not in (None, "")}
            if atributos and not _preencher_vinculo(vinculo, atributos):
                sem_atributos += 1
        criados = self.sql.select("SELECT SON_OBJECT_ID FROM {} WHERE PAR_OBJECT_ID = {}".format(
            TABELA_ARVORE, int(oid)), ("SON_OBJECT_ID",))
        if len(criados) != len(arvore):
            raise ErroSmarTeam("a montagem nova ficou com {} vinculo(s) na DOCUMEN_TREE; a afetada tem {}".format(
                len(criados), len(arvore)))
        self._passo("{} vinculo(s) de componente criados{}".format(
            len(arvore), "" if not sem_atributos else
            " (AVISO: quantidade/sequencia nao copiadas em {})".format(sem_atributos)))

    def _fazer_check_in(self, classe: int, oid: int) -> Dict[str, str]:
        self._passo("etapa: SmUtil.SmSessionUtil.CheckIn do documento {}".format(oid))
        try:
            util = self.store.Session.GetService("SmUtil.SmSessionUtil")
        except Exception as e:
            raise ErroSmarTeam("servico SmUtil.SmSessionUtil indisponivel: {}".format(e))
        objeto = self.store.RetrieveObject(classe, oid)
        scripts = self.config.get_bool("SMARTEAM_CHECKIN_SCRIPTS", False)
        valores = [("task", objeto_nulo()), ("rec", objeto_nulo()), ("script", scripts), ("invoke", scripts),
                   ("obj", objeto)]
        retorno = chamar_por_nome(util, ("CheckIn",), valores)
        if retorno is None:
            raise ErroSmarTeam("CheckIn devolveu vazio (o SmarTeam recusou o check-in)")
        final = self.sql.select("SELECT OBJECT_ID, STATE, REVISION, FILE_NAME FROM {} WHERE OBJECT_ID = {}".format(
            TABELA_DOCUMENTOS, int(oid)), ("OBJECT_ID", "STATE", "REVISION", "FILE_NAME"))
        if not final:
            raise ErroSmarTeam("documento {} sumiu depois do check-in".format(oid))
        return final[0]

    def _apagar_criado(self, novo: dict) -> None:
        if novo.get("oid") is None:
            return
        self._passo("rollback: apagando o documento criado (ID {})".format(novo["oid"]))
        try:
            self.store.RetrieveObject(novo["classe"], novo["oid"]).Delete()
        except Exception as e:
            raise ErroSmarTeam("nao consegui apagar o documento criado (ID {}): {}".format(novo["oid"], e))
        novo["oid"] = None


# ------------------------------------------------------------ COM sem chute

def parametros_com(objeto, metodo: str) -> Optional[List[str]]:
    """Nomes dos parametros de um metodo COM pela informacao de tipo, ou None se o objeto nao tiver o metodo."""
    falsas = getattr(objeto, "ASSINATURAS", None)   # objetos falsos dos testes
    if isinstance(falsas, dict):
        return list(falsas[metodo]) if metodo in falsas else None
    try:
        info = objeto._oleobj_.GetTypeInfo()
        atributos = info.GetTypeAttr()
        total = atributos.cFuncs if hasattr(atributos, "cFuncs") else atributos[6]
    except Exception as e:
        raise ErroSmarTeam("sem informacao de tipo para descobrir {}: {}".format(metodo, e))
    for i in range(total):
        nomes = info.GetNames(info.GetFuncDesc(i).memid)
        if nomes and str(nomes[0]).lower() == metodo.lower():
            return [str(n) for n in nomes[1:]]
    return None


def chamar_por_nome(objeto, metodos, valores):
    """Chama o primeiro metodo que existe, preenchendo cada parametro pelo nome (palavra-chave -> valor).
    Parametro sem valor conhecido: para sem chamar e mostra a assinatura (chutar abre janela de erro)."""
    vistos = []
    for metodo in metodos:
        nomes = parametros_com(objeto, metodo)
        if nomes is None:
            continue
        vistos.append("{}({})".format(metodo, ", ".join(nomes)))
        argumentos, faltou = [], []
        for nome in nomes:
            achado = [v for chave, v in valores if chave in nome.lower()]
            if achado:
                argumentos.append(achado[0])
            else:
                faltou.append(nome)
        if faltou:
            continue
        log.info("SMARTEAM REAL | chamando %s", vistos[-1])
        try:
            return getattr(objeto, metodo)(*argumentos)
        except Exception as e:
            raise ErroSmarTeam("{} falhou: {}".format(vistos[-1], e))
    raise ErroSmarTeam("nao chamei {}: assinatura(s) {} com parametro sem valor conhecido".format(
        "/".join(metodos), "; ".join(vistos) or "nenhum metodo encontrado"))


def definir_propriedade(alvo, nome: str, *argumentos) -> None:
    """Propriedade com parametro (ex.: Data.ValueAsString(campo) = valor), que o pywin32 nao faz com '='."""
    if not hasattr(alvo, "_oleobj_"):
        getattr(alvo, nome + "_put")(*argumentos)   # objetos falsos dos testes
        return
    import pythoncom  # type: ignore
    dispid = alvo._oleobj_.GetIDsOfNames(nome)
    alvo._oleobj_.Invoke(dispid, 0, pythoncom.DISPATCH_PROPERTYPUT, 0, *argumentos)


def objeto_nulo():
    """Nothing do VB (objeto vazio), como o script da empresa passa no CheckOut."""
    try:
        import pythoncom  # type: ignore
        import win32com.client  # type: ignore
        return win32com.client.VARIANT(pythoncom.VT_DISPATCH, None)
    except ImportError:
        return None


def _preencher_vinculo(vinculo, atributos: Dict[str, str]) -> bool:
    try:
        for campo, valor in atributos.items():   # Value(Name) acrescenta o campo (Data vem sem cabecalho)
            definir_propriedade(vinculo, "Value", campo, valor)
        vinculo.Update()
        return True
    except Exception as e:
        log.warning("SMARTEAM REAL | atributos do vinculo nao copiados: %s", e)
        return False


def _inteiro(valor) -> Optional[int]:
    try:
        return int(float(str(valor).strip()))
    except (TypeError, ValueError):
        return None
