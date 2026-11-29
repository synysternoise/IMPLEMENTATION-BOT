"""Sonda do SmarTeam real (Fase 0, passo 2). So le: nao cria, nao altera, nao faz check-out.

O que mostra, para escrever o smarteam_real.py com base no que o SmarTeam da empresa responde:
  1. as classes do CATIA (Part, Product, Drawing...) e os atributos de cada uma
     (a lista completa das 539 classes vai para <raiz>\\smarteam_classes.txt);
  2. para cada arquivo de exemplo (aberto no CATIA a partir do SmarTeam\\Work), o objeto do
     SmarTeam com aquele PN, procurado de varias formas (o relatorio mostra qual funcionou), e
     dele: atributos preenchidos, estado, bloqueio, revisoes, onde e usado, filhos e ligacoes;
  3. os componentes do SmarTeam que devem fazer Save As, New Release e check-in
     (integracao, ciclo de vida, Design Copy): so os nomes dos comandos, sem chamar nenhum.

Cada chamada fica num try: um erro aparece no relatorio e a sonda segue.
ATENCAO: o SmarTeam abre janela de erro (modal) em alguns parametros invalidos, em vez de so
devolver o erro (ex.: NewQuery com Role "A" -> "Error No 02201 Invalid Role"). Por isso a sonda
nao chuta parametros de NewQuery: so usa chamadas sem parametro duvidoso.
"""
import logging
import os
from pathlib import Path
from typing import Callable, List, Optional

from .config import Config
from .diagnostico import _e_com, _ler, api_com, membros_com, nome_do_tipo, pegar_sessao

log = logging.getLogger("ciclopn.sonda_smarteam")

EXTENSOES = (".catpart", ".catproduct", ".catdrawing")
MAX_RELACIONADOS = 15
TIPOS_DE_CLASSE = {1: "superclasse", 2: "subclasse", 3: "interna", 4: "subclasse de link", 5: "lookup",
                   6: "link hierarquico", 7: "link um nivel", 8: "link complexo", 9: "lookup interno"}
# Classes vistas no SmarTeam da empresa (sonda de 2026-11-29)
CLASSE_DOCUMENTOS = 5          # superclasse Documents, tabela TN_DOCUMENTATION
CLASSE_ITENS = 376             # Parts (Items), tabela TN_ITEMS
CLASSE_POR_EXTENSAO = {".catpart": 687, ".catproduct": 688, ".catdrawing": 684}
CLASSES_COM_ATRIBUTOS = (CLASSE_DOCUMENTOS, 687, 688, 684, CLASSE_ITENS)
# Atributos que podem guardar o PN ou o nome do arquivo (escolhidos pelo nome do atributo)
PISTAS_DE_PN = ("FILE", "PART", "NUMBER", "_ID", "CN_ID", "TDM_ID", "DOC_NAME")
MAX_ATRIBUTOS_TESTADOS = 3
# Componentes que podem fazer as operacoes que gravam (so a lista de comandos e lida)
PROGIDS_OPERACOES = ("SmartMassLifeCycleOperation.SmLifeCycleManager",
                     "SmarTeam.Std.PerformLCOperations.PerformLCOperations",
                     "SmarTeam.Std.DesignCopy.SmDesignCopy",
                     "SmartClientServices.SmClientServices")


def executar(config: Config, arquivos: Optional[List[str]] = None, anotar: Callable[[str], None] = None) -> bool:
    """As linhas vao para o log (que tambem escreve no terminal); anotar recebe uma copia."""
    escrever = _com_log(anotar)
    conexao = _sessao(config, escrever)
    if conexao is None:
        return False
    app, sessao = conexao
    store = _tente(escrever, "Session.ObjectStore", lambda: sessao.ObjectStore)
    meta = _tente(escrever, "Session.MetaInfo", lambda: sessao.MetaInfo)
    if store is None or meta is None:
        return False
    listar_classes(meta, escrever, Path(str(config.raiz)) / "smarteam_classes.txt")
    if not arquivos:
        arquivos = arquivos_de_exemplo(escrever)
    achou = False
    estado = {}
    for caminho in arquivos:
        achou = sondar_arquivo(sessao, store, meta, Path(caminho), escrever, estado) or achou
    if not arquivos:
        escrever("Nenhum arquivo de exemplo. Abra pelo SmarTeam uma peca, uma montagem e um desenho no "
                 "CATIA, ou passe os arquivos: python -m ciclopn sonda-smarteam <arquivo>")
    componentes_de_operacao(app, sessao, escrever, Path(str(config.raiz)) / "smarteam_api_operacoes.txt")
    escrever("Sonda do SmarTeam terminou: {}".format("objeto(s) encontrado(s)" if achou else "NENHUM objeto encontrado"))
    return achou


def _com_log(anotar):
    def escrever(texto: str) -> None:
        log.info("SONDA ST | %s", texto)
        if anotar is not None:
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
    return app, sessao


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

def _linha_classe(c) -> str:
    tipo = _ler(c, "ClassType")
    return "classe {} | {} | externo {} | {} | tabela {} | super {} | revisao {} | arquivo {}".format(
        _ler(c, "ClassId"), _ler(c, "Name"), _ler(c, "ExternalName"), TIPOS_DE_CLASSE.get(tipo, tipo),
        _ler(c, "TableName"), _ler(c, "SuperClassId"), _ler(c, "RevisionManaged"), _ler(c, "FileManaged"))


def _classe_do_catia(c) -> bool:
    nome = str(_ler(c, "Name") or "").upper()
    return "CATIA" in nome or _ler(c, "ClassId") in (CLASSE_DOCUMENTOS, CLASSE_ITENS, 7, 8, 378, 386)


def listar_classes(meta, escrever, arquivo: Optional[Path] = None) -> None:
    """Todas as classes vao para o arquivo; no relatorio, so as do CATIA e as de documento/item,
    e os atributos das classes que o ciclo usa."""
    classes = _tente(escrever, "MetaInfo.SmAllClasses", lambda: meta.SmAllClasses)
    if classes is None:
        return
    lista = itens(classes)
    if arquivo is not None:
        try:
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            arquivo.write_text("\n".join(_linha_classe(c) for c in lista) + "\n", encoding="utf-8")
            escrever("Classes do banco: {} (todas em {})".format(len(lista), arquivo))
        except OSError as e:
            escrever("Classes do banco: {} (nao gravei {}: {})".format(len(lista), arquivo, e))
    for c in lista:
        if _classe_do_catia(c):
            escrever("  " + _linha_classe(c))
    for classe_id in CLASSES_COM_ATRIBUTOS:
        classe = _tente(escrever, "MetaInfo.SmClass({})".format(classe_id), lambda i=classe_id: meta.SmClass(i))
        if classe is not None:
            escrever("  atributos de {} ({}), identificador primario {}: {}".format(
                _ler(classe, "Name"), classe_id, _descrever(_ler(classe, "PrimaryIdentifier")),
                ", ".join(_texto_atributo(a) for a in itens(_ler(classe, "Attributes")))))


def _texto_atributo(a) -> str:
    texto = "{} [{}]".format(_ler(a, "Name"), _ler(a, "ExternalName"))
    if _ler(a, "ReferencedClassId"):
        texto += " ->{}".format(_ler(a, "ReferencedClassId"))
    return texto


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


def sondar_arquivo(sessao, store, meta, caminho: Path, escrever, estado: Optional[dict] = None) -> bool:
    escrever("=== Arquivo {}".format(caminho))
    pn = caminho.stem
    classe_id = CLASSE_POR_EXTENSAO.get(caminho.suffix.lower(), CLASSE_DOCUMENTOS)
    objetos = achar_objetos(store, meta, caminho, classe_id, escrever, estado)
    if not objetos:
        escrever("  NAO achei o objeto do PN {} de nenhuma forma".format(pn))
        return False
    for obj in objetos[:2]:
        sondar_objeto(sessao, store, meta, obj, pn, escrever)
    return True


def achar_objetos(store, meta, caminho: Path, classe_id: int, escrever, estado: Optional[dict] = None) -> list:
    """Tenta, em ordem: busca pelo arquivo (com e sem a classe), identidade primaria e SELECT/consulta
    nos atributos que podem ter o PN. Devolve os objetos da primeira forma que achar.
    estado["sql_falhou"]: depois do primeiro SELECT com erro, nao tenta outro na execucao."""
    estado = {} if estado is None else estado
    pn = caminho.stem
    for com_classe in (False, True):
        achados = itens(_busca_por_arquivo(store, meta, caminho, classe_id if com_classe else None, escrever), 3)
        if achados:
            return achados
    for classe in (classe_id, CLASSE_DOCUMENTOS):
        obj = _tente(escrever, "RetrieveObjectByPrimaryIdentity({}, {})".format(classe, pn),
                     lambda c=classe: store.RetrieveObjectByPrimaryIdentity(c, pn))
        if obj is not None and _ler(obj, "ObjectId"):
            escrever("  RetrieveObjectByPrimaryIdentity({}, {}) achou: {}".format(classe, pn, _resumo_objeto(obj)))
            return [obj]
    classe = _tente(escrever, "MetaInfo.SmClass({})".format(classe_id), lambda: meta.SmClass(classe_id))
    if classe is None:
        return []
    tabelas = [t for t in (_ler(classe, "TableName"), "TN_DOCUMENTATION") if t]
    for atributo in atributos_candidatos(classe):
        for tabela in tabelas:
            if estado.get("sql_falhou"):
                escrever("  SELECT pulado: um SELECT ja falhou (evita janela de erro repetida no SmarTeam)")
                return []
            achados = itens(_select(store, tabela, atributo, pn, escrever, estado), 3)
            if achados:
                return achados
    return []


def atributos_candidatos(classe) -> List[str]:
    """Atributos que podem ter o PN: primeiro o Part Number (campo que o usuario usa na pesquisa
    "All Documents"), depois o nome do arquivo (<PN>.<extensao>), depois os outros com cara de PN."""
    def prioridade(atributo):
        texto = "{} {}".format(_ler(atributo, "Name") or "", _ler(atributo, "ExternalName") or "").upper()
        if ("PART" in texto and ("NUMBER" in texto or "NO" in texto.split())) or texto.split()[-1:] in (["PN"], ["P/N"]):
            return 0
        if "FILE" in texto and "NAME" in texto:
            return 1
        if any(p in texto for p in PISTAS_DE_PN):
            return 2
        return None
    pontuados = []
    for a in itens(_ler(classe, "Attributes")):
        nome, nota = _ler(a, "Name"), prioridade(a)
        if nome and nota is not None:
            pontuados.append((nota, len(pontuados), str(nome)))
    return [nome for _, _, nome in sorted(pontuados)][:MAX_ATRIBUTOS_TESTADOS]


def _busca_por_arquivo(store, meta, caminho: Path, classe_id, escrever):
    """ObjectStore.NewSearchObjectsByReferencedFile (o Work e copia local: pode nao achar)."""
    rotulo = "busca pelo arquivo {}{}".format(caminho.name, " na classe {}".format(classe_id) if classe_id else "")
    try:
        busca = store.NewSearchObjectsByReferencedFile()
        busca.FileName = caminho.name
        busca.Directory = str(caminho.parent)
        if classe_id:
            classes = meta.NewSmClasses()
            classes.Add(classe_id)
            busca.Classes = classes
        busca.Execute()
        resultado = busca.ResultObjects
    except Exception as e:
        escrever("  {} falhou: {}".format(rotulo, e))
        return None
    escrever("  {}: {} objeto(s)".format(rotulo, _total(resultado)))
    return resultado


def _select(store, tabela: str, atributo: str, pn: str, escrever, estado: Optional[dict] = None):
    sql = "SELECT * FROM {} WHERE {} LIKE '%{}%'".format(tabela, atributo, pn.replace("'", "''"))
    try:
        consulta = store.NewSimpleQuery()
        consulta.SelectStatement = sql
        try:
            consulta.MaxSelectedRecords = 20
        except Exception:
            pass
        consulta.Run()
        objetos = store.ObjectsFromData(consulta.QueryResult, True)
    except Exception as e:
        escrever("  SELECT [{}] falhou: {}".format(sql, e))
        if estado is not None:
            estado["sql_falhou"] = True
        return None
    escrever("  SELECT [{}]: {} objeto(s)".format(sql, _total(objetos)))
    return objetos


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
    com_pn = [n for n, v, _ in valores if pn.upper() in str(v).strip().upper()]
    escrever("    atributo(s) que contem o PN {}: {}".format(pn, ", ".join(com_pn) or "nenhum"))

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


# ---------------------------------------------------------------- 3. componentes das operacoes que gravam

def componentes_de_operacao(app, sessao, escrever, arquivo: Optional[Path] = None) -> None:
    """Le so a lista de comandos (informacao de tipo) dos componentes que podem fazer Save As,
    New Release, check-out e check-in. Nao chama nenhum comando deles."""
    escrever("Componentes para Save As / New Release / check-in (so os nomes dos comandos):")
    achados = []
    obj = _tente(escrever, "Application.GetIntegrationTools", lambda: app.GetIntegrationTools(sessao))
    if _e_com(obj):
        achados.append(("GetIntegrationTools", obj))
    try:
        import win32com.client  # type: ignore
    except ImportError:
        win32com = None
    for progid in PROGIDS_OPERACOES:
        if win32com is None:
            break
        obj = _tente(escrever, progid, lambda p=progid: win32com.client.Dispatch(p))
        if _e_com(obj):
            achados.append((progid, obj))
    for nome, obj in achados:
        membros = membros_com(obj)
        escrever("  {} [{}] ({}): {}".format(nome, nome_do_tipo(obj), len(membros), ", ".join(membros)))
    if arquivo is not None and achados:
        try:
            linhas = api_com([obj for _, obj in achados], detalhe=True)
            arquivo.write_text("\n".join(linhas) + "\n", encoding="utf-8")
            escrever("  API desses componentes (com descricoes) em {}".format(arquivo))
        except Exception as e:
            escrever("  nao gravei {}: {}".format(arquivo, e))
