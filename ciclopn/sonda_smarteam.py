"""Sonda do SmarTeam real (Fase 0, passo 2). So le: nao cria, nao altera, nao faz check-out.

O que mostra, para escrever o smarteam_real.py com base no que o SmarTeam da empresa responde:
  1. as classes (tipos de objeto) do banco: nome, tabela, se tem revisao e arquivo;
  2. para cada arquivo de exemplo (aberto no CATIA a partir do SmarTeam\\Work), o objeto do
     SmarTeam que o referencia: todos os atributos preenchidos, estado, bloqueio, revisoes,
     onde e usado, filhos, relacoes e dependencias;
  3. uma pesquisa pelo PN (nome do arquivo) de dois jeitos, para ver qual funciona.

Cada chamada fica num try: um erro aparece no relatorio e a sonda segue.
Comandos usados: so os de leitura (Retrieve*, NewQuery*, NewSearchObjectsByReferencedFile).
"""
import logging
import os
from pathlib import Path
from typing import Callable, List, Optional

from .config import Config
from .diagnostico import _e_com, _ler, nome_do_tipo, pegar_sessao

log = logging.getLogger("ciclopn.sonda_smarteam")

EXTENSOES = (".catpart", ".catproduct", ".catdrawing")
MAX_RELACIONADOS = 15
TIPOS_DE_CLASSE = {1: "superclasse", 2: "subclasse", 3: "interna", 4: "subclasse de link", 5: "lookup",
                   6: "link hierarquico", 7: "link um nivel", 8: "link complexo", 9: "lookup interno"}
CLASSES_MOSTRADAS = (1, 2, 4, 6, 7, 8)


def executar(config: Config, arquivos: Optional[List[str]] = None, anotar: Callable[[str], None] = None) -> bool:
    if anotar is None:
        def anotar(texto):
            print(texto, flush=True)
    escrever = _com_log(anotar)
    sessao = _sessao(config, escrever)
    if sessao is None:
        return False
    store = _tente(escrever, "Session.ObjectStore", lambda: sessao.ObjectStore)
    meta = _tente(escrever, "Session.MetaInfo", lambda: sessao.MetaInfo)
    if store is None or meta is None:
        return False
    listar_classes(meta, escrever)
    if not arquivos:
        arquivos = arquivos_de_exemplo(escrever)
    if not arquivos:
        escrever("Nenhum arquivo de exemplo. Abra pelo SmarTeam uma peca, uma montagem e um desenho no "
                 "CATIA, ou passe os arquivos: python -m ciclopn sonda-smarteam <arquivo>")
        return False
    achou = False
    for caminho in arquivos:
        achou = sondar_arquivo(sessao, store, meta, Path(caminho), escrever) or achou
    escrever("Sonda do SmarTeam terminou: {}".format("objeto(s) encontrado(s)" if achou else "NENHUM objeto encontrado"))
    return achou


def _com_log(anotar):
    def escrever(texto: str) -> None:
        log.info("SONDA ST | %s", texto)
        anotar(texto)
    return escrever


def _sessao(config: Config, escrever):
    from .erros import ErroSmarTeam
    from .smarteam_real import conectar_smarteam
    try:
        app, progid, _ = conectar_smarteam(config)
    except ErroSmarTeam as e:
        escrever("SmarTeam: {}".format(e))
        return None
    motor = _tente(escrever, "Application.Engine", lambda: app.Engine)
    if motor is None:
        return None
    sessao, tentativas = pegar_sessao(motor)
    if sessao is None:
        escrever("SmarTeam: sem sessao: {}".format(" | ".join(tentativas)))
        return None
    escrever("SmarTeam conectado ({}), sessao {}".format(progid, tentativas[-1]))
    return sessao


# ---------------------------------------------------------------- utilitarios

def _tente(escrever, rotulo: str, funcao):
    try:
        return funcao()
    except Exception as e:
        escrever("  {} falhou: {}".format(rotulo, e))
        return None


def itens(colecao, limite: Optional[int] = None) -> list:
    """Itens de uma colecao COM (Count + Item). Tenta base 0 e depois base 1."""
    try:
        total = int(colecao.Count)
    except Exception:
        return []
    if limite is not None:
        total = min(total, limite)
    for base in (0, 1):
        try:
            return [colecao.Item(i) for i in range(base, base + total)]
        except Exception:
            continue
    return []


def _total(colecao) -> str:
    try:
        return str(int(colecao.Count))
    except Exception:
        return "?"


def _resumo_objeto(obj) -> str:
    partes = []
    classe = _ler(obj, "SmClass")
    nome = _ler(classe, "Name") if classe is not None else None
    partes.append("{} ({})".format(nome or "?", _ler(obj, "ClassId")))
    partes.append("id {}".format(_ler(obj, "ObjectId")))
    try:
        partes.append(str(obj.PrimaryAttributesAsString(" | ")))
    except Exception:
        pass
    return " | ".join(partes)


def _descrever(valor) -> str:
    if not _e_com(valor):
        return repr(valor)
    texto = "[{}]".format(nome_do_tipo(valor))
    if _ler(valor, "Count") is not None:
        nomes = []
        for item in itens(valor, MAX_RELACIONADOS):
            campos = [str(_ler(item, c)) for c in ("Id", "Name", "DisplayName") if _ler(item, c) is not None]
            nomes.append("/".join(campos) if campos else _descrever_simples(item))
        texto += " {} item(ns): {}".format(_total(valor), ", ".join(nomes))
    return texto


def _descrever_simples(item) -> str:
    return "[{}]".format(nome_do_tipo(item)) if _e_com(item) else repr(item)


# ---------------------------------------------------------------- 1. classes

def listar_classes(meta, escrever) -> None:
    classes = _tente(escrever, "MetaInfo.SmAllClasses", lambda: meta.SmAllClasses)
    if classes is None:
        return
    lista = itens(classes)
    escrever("Classes do banco: {}".format(len(lista)))
    contagem = {}
    for c in lista:
        tipo = _ler(c, "ClassType")
        contagem[tipo] = contagem.get(tipo, 0) + 1
        if tipo not in CLASSES_MOSTRADAS:
            continue
        escrever("  classe {} | {} | externo {} | {} | tabela {} | super {} | revisao {} | arquivo {}".format(
            _ler(c, "ClassId"), _ler(c, "Name"), _ler(c, "ExternalName"), TIPOS_DE_CLASSE.get(tipo, tipo),
            _ler(c, "TableName"), _ler(c, "SuperClassId"), _ler(c, "RevisionManaged"), _ler(c, "FileManaged")))
    escrever("  por tipo: {}".format(", ".join("{} {}".format(n, TIPOS_DE_CLASSE.get(t, t))
                                                for t, n in sorted(contagem.items(), key=lambda x: str(x[0])))))


# ---------------------------------------------------------------- 2. arquivos de exemplo

def pasta_work() -> Path:
    return Path(os.environ.get("USERPROFILE", "")) / "SmarTeam" / "Work"


def arquivos_de_exemplo(escrever) -> List[str]:
    """Uma peca, uma montagem e um desenho abertos no CATIA a partir da pasta Work do SmarTeam
    (ou, sem CATIA, os primeiros da propria pasta Work)."""
    candidatos = []
    try:
        from .catia.com import conectar_catia
        docs = conectar_catia().Documents
        for i in range(1, docs.Count + 1):
            candidatos.append(str(docs.Item(i).FullName))
    except Exception as e:
        escrever("  CATIA nao listou os documentos abertos: {}".format(e))
    work = str(pasta_work()).lower()
    candidatos = [c for c in candidatos if c.lower().startswith(work)]
    if not candidatos and pasta_work().is_dir():
        candidatos = [str(pasta_work() / n) for n in sorted(os.listdir(str(pasta_work())))]
    escolhidos = []
    for extensao in EXTENSOES:
        for c in candidatos:
            if c.lower().endswith(extensao):
                escolhidos.append(c)
                break
    escrever("Arquivos de exemplo: {}".format(", ".join(escolhidos) or "nenhum"))
    return escolhidos


def sondar_arquivo(sessao, store, meta, caminho: Path, escrever) -> bool:
    escrever("=== Arquivo {}".format(caminho))
    objetos = achar_por_arquivo(store, caminho, escrever)
    lista = itens(objetos, 3) if objetos is not None else []
    if not lista:
        escrever("  nenhum objeto do SmarTeam referencia este arquivo")
    for obj in lista:
        sondar_objeto(sessao, store, meta, obj, caminho.stem, escrever)
    pesquisar_pn(store, lista[0] if lista else None, caminho.stem, escrever)
    return bool(lista)


def achar_por_arquivo(store, caminho: Path, escrever):
    """ObjectStore.NewSearchObjectsByReferencedFile: objeto(s) que referenciam o arquivo."""
    for pasta in (str(caminho.parent), str(caminho.parent) + "\\"):
        busca = _tente(escrever, "NewSearchObjectsByReferencedFile", store.NewSearchObjectsByReferencedFile)
        if busca is None:
            return None
        try:
            busca.FileName = caminho.name
            busca.Directory = pasta
            retorno = busca.Execute()
            resultado = busca.ResultObjects
        except Exception as e:
            escrever("  busca pelo arquivo (pasta [{}]) falhou: {}".format(pasta, e))
            continue
        escrever("  busca pelo arquivo (pasta [{}]): Execute devolveu {} | {} objeto(s)".format(
            pasta, _descrever_simples(retorno), _total(resultado)))
        if itens(resultado, 1):
            return resultado
    return None


def atributos_preenchidos(obj, store) -> List[tuple]:
    """[(nome, valor, texto do lookup)] dos atributos da classe que tem valor."""
    classe = _ler(obj, "SmClass")
    lista = _ler(classe, "Attributes") if classe is not None else None
    achados = []
    for atributo in itens(lista) if lista is not None else []:
        nome = _ler(atributo, "Name")
        if not nome:
            continue
        try:
            valor = obj.Value(nome)
        except Exception:
            continue
        if valor is None or (isinstance(valor, str) and not valor.strip()):
            continue
        texto = ""
        referencia = _ler(atributo, "ReferencedClassId")
        if referencia and isinstance(valor, (int, float)) and valor:
            try:
                item = store.GetSmLookUp(referencia, int(valor))
                texto = " ({})".format(_ler(item, "DisplayName") or _ler(item, "Name"))
            except Exception:
                pass
        achados.append((nome, valor, texto))
    return achados


def sondar_objeto(sessao, store, meta, obj, pn: str, escrever) -> None:
    escrever("  --- objeto {}".format(_resumo_objeto(obj)))
    _tente(escrever, "AddAllAttributes", obj.AddAllAttributes)
    _tente(escrever, "RetrieveAttributes", obj.RetrieveAttributes)
    valores = atributos_preenchidos(obj, store)
    escrever("    {} atributo(s) preenchido(s):".format(len(valores)))
    for nome, valor, texto in valores:
        escrever("      {} = {}{}".format(nome, valor, texto))
    com_pn = [n for n, v, _ in valores if str(v).strip().upper() == pn.upper()]
    escrever("    atributo(s) com o PN {}: {}".format(pn, ", ".join(com_pn) or "nenhum"))

    trava = _tente(escrever, "RetrieveLockStatus", obj.RetrieveLockStatus)
    if trava is not None:
        escrever("    bloqueio: travado={} por={} operacao={} data={}".format(
            _ler(trava, "IsLocked"), _ler(trava, "LockedBy"), _ler(trava, "LockOperation"), _ler(trava, "LockDate")))
    identidade = _tente(escrever, "RetrievePrimaryIdentity", obj.RetrievePrimaryIdentity)
    escrever("    identidade primaria: {}".format(_descrever(identidade)))
    estados = _tente(escrever, "MetaInfo.StatesForClass", lambda: meta.StatesForClass(obj.ClassId))
    if estados is not None:
        escrever("    estados da classe: {}".format(_descrever(estados)))

    revisoes = _tente(escrever, "RetrieveAllRevisions", lambda: obj.RetrieveAllRevisions(sessao.NewSmStrings()))
    _listar("revisoes", revisoes, escrever)
    for filtro, nome in ((1, "ultima (rfLast)"), (2, "mais recente (rfLatest)")):
        ultima = _tente(escrever, "RetrieveLastRevisionObject", lambda f=filtro: obj.RetrieveLastRevisionObject(f))
        if ultima is not None:
            escrever("    revisao {}: {}".format(nome, _resumo_objeto(ultima)))
    for metodo, rotulo in (("RetrieveParents", "onde e usado (pais)"), ("RetrieveChildren", "filhos"),
                           ("RetrieveRelations", "relacoes"), ("RetrieveDependencies", "dependencias"),
                           ("RetrieveReverseDependencies", "dependencias reversas")):
        definicao = _tente(escrever, "NewQueryDefinition", store.NewQueryDefinition)
        if definicao is None:
            return
        _listar(rotulo, _tente(escrever, metodo, lambda m=metodo: getattr(obj, m)(definicao)), escrever)


def _listar(rotulo: str, colecao, escrever) -> None:
    if colecao is None:
        return
    escrever("    {}: {} [{}]".format(rotulo, _total(colecao), nome_do_tipo(colecao)))
    for item in itens(colecao, MAX_RELACIONADOS):
        escrever("      {}".format(_resumo_objeto(item) if _ler(item, "ObjectId") is not None
                                   else _descrever_simples(item)))


# ---------------------------------------------------------------- 3. pesquisa pelo PN

def pesquisar_pn(store, exemplo, pn: str, escrever) -> None:
    """Pesquisa o PN de dois jeitos (consulta do SmarTeam e SELECT simples) usando a classe e os
    atributos do objeto de exemplo que contem o PN."""
    if exemplo is None:
        return
    valores = atributos_preenchidos(exemplo, store)
    atributos = [n for n, v, _ in valores if str(v).strip().upper() == pn.upper()]
    if not atributos:
        escrever("  pesquisa pelo PN: nenhum atributo do objeto tem o valor {}".format(pn))
        return
    classe = _ler(exemplo, "SmClass")
    tabela = _ler(classe, "TableName")
    for atributo in atributos[:2]:
        _consulta(store, exemplo.ClassId, atributo, pn, escrever)
        if tabela:
            _select(store, tabela, atributo, pn, escrever)


def _consulta(store, classe_id, atributo: str, pn: str, escrever) -> None:
    rotulo = "consulta NewQuery {}={}".format(atributo, pn)
    try:
        consulta = store.NewQuery()
        definicao = consulta.QueryDefinition
        definicao.Roles.Add(classe_id, "A")
        definicao.Select.Add(atributo, "A", False)
        definicao.Where.Add("", atributo, "=", pn, False, "A")
        consulta.Run()
        resultado = consulta.QueryResult
        escrever("  {}: RecordCount={} | resultado [{}]".format(rotulo, _ler(consulta, "RecordCount"),
                                                               nome_do_tipo(resultado)))
        _listar("achados", store.ObjectsFromData(resultado, True), escrever)
    except Exception as e:
        escrever("  {} falhou: {}".format(rotulo, e))


def _select(store, tabela: str, atributo: str, pn: str, escrever) -> None:
    sql = "SELECT * FROM {} WHERE {} = '{}'".format(tabela, atributo, pn.replace("'", "''"))
    try:
        consulta = store.NewSimpleQuery()
        consulta.SelectStatement = sql
        consulta.Run()
        resultado = consulta.QueryResult
        escrever("  SELECT [{}]: resultado [{}]".format(sql, nome_do_tipo(resultado)))
        _listar("achados", store.ObjectsFromData(resultado, True), escrever)
    except Exception as e:
        escrever("  SELECT [{}] falhou: {}".format(sql, e))
