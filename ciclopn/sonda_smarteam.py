"""Sonda do SmarTeam real (Fase 0, passo 2). So le: nao cria, nao altera, nao faz check-out.

O que mostra, para escrever o smarteam_real.py com base no que o SmarTeam da empresa responde:
  1. as classes do banco (todas em <raiz>\\smarteam_classes.txt; no relatorio so as do ciclo);
  2. para cada arquivo de exemplo (aberto no CATIA a partir do SmarTeam\\Work), os documentos com
     aquele PN: SELECT em TN_DOCUMENTATION por CN_PART_NUMBER (atributos vistos na sonda de
     2026-11-29) e RetrieveObject(CLASS_ID, OBJECT_ID); de cada objeto: atributos preenchidos,
     estado, bloqueio, revisoes, onde e usado, filhos e ligacoes;
  3. os componentes que devem fazer Save As, New Release e check-in, criados dentro do processo
     do SmarTeam (Engine.CreateObject; pelo Python 64 bits davam "Class not registered"), e a
     integracao do CATIA: so os nomes dos comandos, sem chamar nenhum.

Cada chamada fica num try: um erro aparece no relatorio e a sonda segue.
ATENCAO: o SmarTeam abre janela de erro (modal) em vez de so devolver o erro em: NewQuery com Role
"A" (Error 02201); ler Attributes de classes de lookup e traduzir codigos de lista (GetSmLookUp,
StatesForClass) -> ORA-00904 "VALUE_ORDER", uma janela por chamada. A sonda nao faz nada disso.
Cada etapa escreve "etapa: ..." no log antes de comecar: se abrir janela, a ultima etapa do log
(C:\\CicloPN\\logs) diz onde foi.
"""
import logging
import os
from pathlib import Path, PureWindowsPath
from typing import Callable, List, Optional

from .config import Config
from . import smarteam_regras as regras
from .diagnostico import _e_com, _ler, api_com, membros_com, nome_do_tipo, pegar_sessao

log = logging.getLogger("ciclopn.sonda_smarteam")

EXTENSOES = (".catpart", ".catproduct", ".catdrawing")
MAX_RELACIONADOS = 15
MAX_DOCUMENTOS_SONDADOS = 1
# Log de 2026-11-29: as janelas ORA-00904 comecaram ao abrir o primeiro documento achado
# (AddAllAttributes/RetrieveAttributes/GetSmLookUp). A pesquisa e o RetrieveObject passaram sem janela.
SONDAR_OBJETO = False
TIPOS_DE_CLASSE = {1: "superclasse", 2: "subclasse", 3: "interna", 4: "subclasse de link", 5: "lookup",
                   6: "link hierarquico", 7: "link um nivel", 8: "link complexo", 9: "lookup interno"}
# Classes e atributos vistos no SmarTeam da empresa (sonda de 2026-11-29)
CLASSE_DOCUMENTOS = 5          # superclasse Documents, tabela TN_DOCUMENTATION
TABELA_DOCUMENTOS = "TN_DOCUMENTATION"
CLASSES_DO_CICLO = (CLASSE_DOCUMENTOS, 684, 687, 688)   # Documents, CATIA Drawing, Part, Product
ATRIBUTO_PN = "CN_PART_NUMBER"
COLUNAS_PESQUISA = ("CLASS_ID", "OBJECT_ID", "TDM_ID", "CN_PART_NUMBER", "REVISION", "STATE", "PHASE",
                    "FILE_NAME")   # STATE/PHASE vem como codigo (numero), sem traduzir
RUN_QUERY_DIRETO = 1   # RunQueryModeEnum.rqmDirect
# Componentes que podem fazer as operacoes que gravam (so a lista de comandos e lida)
PROGIDS_OPERACOES = ("SmartMassLifeCycleOperation.SmLifeCycleManager",
                     "SmarTeam.Std.PerformLCOperations.PerformLCOperations",
                     "SmarTeam.Std.DesignCopy.SmDesignCopy",
                     "SmartClientServices.SmClientServices")
# Listas (lookup) de STATE e PHASE e tabelas de ligacao vistas na sonda de 2026-11-29: lidas so por SQL
CLASSES_DE_LISTA = {"STATE": 16392, "PHASE": 16393}
TABELAS_LIGACAO = ("DOCUMEN_TREE", "TDM_CAT_REF_LNK", "TDM_CAT_DESIGN_LNK", "TDM_CATIA_INSTANCE_LINK",
                   "CATIA_0_TREE", "TN_LINK_00007")
MAX_FALHAS_SQL_EXTRA = 3
MAX_LINHAS_MOSTRADAS = 20
# Jeitos de ler um valor de uma lista de registros do SmarTeam (a sonda mostra qual funciona)
LEITORES_DE_REGISTRO = ("ValueAsString", "Value", "GetValue")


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
    escrever("etapa: classes")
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
    escrever("etapa: listas de estado e fase")
    sondar_listas(meta, store, escrever, estado)
    escrever("etapa: ligacoes (so SQL)")
    sondar_ligacoes(store, estado.get("ids_ligacao", []), escrever, estado)
    escrever("etapa: componentes")
    componentes_de_operacao(app, sessao, meta, escrever, Path(str(config.raiz)) / "smarteam_api_operacoes.txt")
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


def listar_classes(meta, escrever, arquivo: Optional[Path] = None) -> None:
    """Todas as classes vao para o arquivo; no relatorio, so as do ciclo. Atributos so das classes do
    ciclo: ler os atributos de todas abriu uma janela de erro do SmarTeam por classe (ORA-00904
    "VALUE_ORDER" em classes de lookup/internas, 2026-11-29)."""
    classes = _tente(escrever, "MetaInfo.SmAllClasses", lambda: meta.SmAllClasses)
    if classes is None:
        return
    lista = itens(classes)
    if arquivo is not None:
        linhas = []
        for c in lista:
            linhas.append(_linha_classe(c))
            if _ler(c, "ClassId") in CLASSES_DO_CICLO:
                atributos = itens(_ler(c, "Attributes"))
                linhas.append("    atributos: " + ", ".join(_texto_atributo(a) for a in atributos))
        try:
            arquivo.parent.mkdir(parents=True, exist_ok=True)
            arquivo.write_text("\n".join(linhas) + "\n", encoding="utf-8")
            escrever("Classes do banco: {} (todas, com atributos, em {})".format(len(lista), arquivo))
        except OSError as e:
            escrever("Classes do banco: {} (nao gravei {}: {})".format(len(lista), arquivo, e))
    for c in lista:
        if _ler(c, "ClassId") in CLASSES_DO_CICLO:
            escrever("  " + _linha_classe(c))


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
    # Caminhos do CATIA sao do Windows: compara como Windows (igual no PC; os testes rodam tambem no Linux).
    work = str(PureWindowsPath(os.environ.get("USERPROFILE", ""), "SmarTeam", "Work")).lower()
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
    pn = PureWindowsPath(str(caminho)).stem
    objetos = pesquisar_pn(store, pn, escrever, estado)
    if not objetos:
        escrever("  NAO achei documento com o PN {}".format(pn))
        return False
    linhas = [regras.LinhaDocumento.de_registro(r) for r in (estado or {}).get("ultimas_linhas", [])]
    escrever("  o que o ciclo entende deste PN (confira com a tela do SmarTeam):")
    for texto in regras.resumo(linhas, pn):
        escrever("    " + texto)
    if estado is not None:
        for doc in (regras.liberado_mais_recente(linhas, "3D"), regras.desenho_principal(linhas, pn)):
            if doc is not None:
                estado.setdefault("ids_ligacao", []).append((doc.id, "{} rev {} ({})".format(doc.pn, doc.rev, doc.tipo)))
    if not SONDAR_OBJETO:
        escrever("  leitura dos campos do documento desligada (abria janelas de erro no SmarTeam)")
        return True
    for obj in objetos[:MAX_DOCUMENTOS_SONDADOS]:
        sondar_objeto(sessao, store, meta, obj, pn, escrever)
    return True


def pesquisar_pn(store, pn: str, escrever, estado: Optional[dict] = None) -> list:
    """SELECT em TN_DOCUMENTATION por CN_PART_NUMBER; cada linha vira objeto por RetrieveObject.
    Depois do primeiro SELECT com erro, nao tenta outro na execucao (estado["sql_falhou"])."""
    estado = {} if estado is None else estado
    if estado.get("sql_falhou"):
        escrever("  SELECT pulado: um SELECT ja falhou nesta execucao")
        return []
    sql = "SELECT {} FROM {} WHERE {} = '{}'".format(", ".join(COLUNAS_PESQUISA), TABELA_DOCUMENTOS,
                                                     ATRIBUTO_PN, pn.replace("'", "''"))
    escrever("  etapa: pesquisa ({})".format(sql))
    try:
        consulta = store.NewSimpleQuery()
        consulta.SelectStatement = sql
        try:
            consulta.RunQueryMode = RUN_QUERY_DIRETO   # SQL vai direto ao banco, sem o SmarTeam reescrever
        except Exception:
            pass
        consulta.Run()
        registros = consulta.QueryResult
    except Exception as e:
        estado["sql_falhou"] = True
        escrever("  SELECT [{}] falhou: {}".format(sql, e))
        return []
    escrever("  SELECT [{}]: resultado [{}]".format(sql, nome_do_tipo(registros)))
    if not estado.get("membros_registro"):
        estado["membros_registro"] = True
        membros = membros_com(registros)
        escrever("  membros do resultado ({}): {}".format(len(membros), ", ".join(membros)))
    linhas = ler_registros(registros, COLUNAS_PESQUISA, escrever, estado)
    estado["ultimas_linhas"] = linhas
    escrever("  {} documento(s) com o PN {}".format(len(linhas), pn))
    objetos = []
    for linha in linhas:
        escrever("    " + " | ".join("{}={}".format(c, linha.get(c)) for c in COLUNAS_PESQUISA))
        try:
            classe_id, objeto_id = int(linha["CLASS_ID"]), int(linha["OBJECT_ID"])
        except (KeyError, TypeError, ValueError):
            continue
        obj = _tente(escrever, "RetrieveObject({}, {})".format(classe_id, objeto_id),
                     lambda c=classe_id, o=objeto_id: store.RetrieveObject(c, o))
        if obj is not None:
            objetos.append(obj)
    if not linhas:
        convertidos = _tente(escrever, "ObjectsFromData", lambda: store.ObjectsFromData(registros, True))
        objetos = itens(convertidos, MAX_DOCUMENTOS_SONDADOS) if convertidos is not None else []
        if objetos:
            escrever("  ObjectsFromData converteu {} objeto(s)".format(len(objetos)))
    return objetos


def ler_registros(registros, colunas, escrever, estado: Optional[dict] = None) -> List[dict]:
    """Le as linhas de uma lista de registros do SmarTeam. Tenta RecordCount/Count e os leitores
    de LEITORES_DE_REGISTRO; guarda em estado["leitor"] o que funcionou.
    colunas=None: usa todas as colunas do resultado (HeaderCount/HeaderName)."""
    estado = {} if estado is None else estado
    if colunas is None:
        colunas = colunas_do_resultado(registros)
    total = None
    for nome in ("RecordCount", "Count"):
        valor = _ler(registros, nome)
        if isinstance(valor, int):
            total = valor
            break
    if total is None:
        escrever("  nao li a quantidade de registros (RecordCount/Count)")
        return []
    leitores = [estado["leitor"]] if estado.get("leitor") else list(LEITORES_DE_REGISTRO)
    for leitor in leitores:
        try:
            ler = getattr(registros, leitor)
            linhas = [{c: ler(c, i) for c in colunas} for i in range(total)]
        except Exception as e:
            escrever("  leitura de registro por {}(coluna, linha) falhou: {}".format(leitor, e))
            continue
        if not estado.get("leitor"):
            escrever("  registros lidos por {}(coluna, linha)".format(leitor))
        estado["leitor"] = leitor
        return linhas
    return []


def colunas_do_resultado(registros) -> List[str]:
    try:
        return [str(registros.HeaderName(i)) for i in range(int(registros.HeaderCount))]
    except Exception:
        return []


def atributos_preenchidos(obj, store) -> List[tuple]:
    """[(nome, valor, texto)] dos atributos da classe que tem valor. NAO traduz os codigos das listas
    (GetSmLookUp): no SmarTeam da empresa cada traducao abriu uma janela de erro (ORA-00904 VALUE_ORDER)."""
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
        referencia = _ler(atributo, "ReferencedClassId")
        texto = " (->lista {})".format(referencia) if referencia else ""
        achados.append((nome, valor, texto))
    return achados


def sondar_objeto(sessao, store, meta, obj, pn: str, escrever) -> None:
    escrever("  etapa: objeto (atributos)")
    escrever("  --- objeto {}".format(_resumo_objeto(obj)))
    _tente(escrever, "AddAllAttributes", obj.AddAllAttributes)
    _tente(escrever, "RetrieveAttributes", obj.RetrieveAttributes)
    valores = atributos_preenchidos(obj, store)
    escrever("    {} atributo(s) preenchido(s):".format(len(valores)))
    for nome, valor, texto in valores:
        escrever("      {} = {}{}".format(nome, valor, texto))

    trava = _tente(escrever, "RetrieveLockStatus", obj.RetrieveLockStatus)
    if trava is not None:
        escrever("    bloqueio: travado={} por={} operacao={} data={}".format(
            _ler(trava, "IsLocked"), _ler(trava, "LockedBy"), _ler(trava, "LockOperation"), _ler(trava, "LockDate")))

    escrever("    etapa: revisoes")
    revisoes = _tente(escrever, "RetrieveAllRevisions", lambda: obj.RetrieveAllRevisions(sessao.NewSmStrings()))
    _listar("revisoes", revisoes, escrever)
    for filtro, nome in ((1, "ultima (rfLast)"), (2, "mais recente (rfLatest)")):
        ultima = _tente(escrever, "RetrieveLastRevisionObject", lambda f=filtro: obj.RetrieveLastRevisionObject(f))
        if ultima is not None:
            escrever("    revisao {}: {}".format(nome, _resumo_objeto(ultima)))
    escrever("    etapa: ligacoes")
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

def componentes_de_operacao(app, sessao, meta, escrever, arquivo: Optional[Path] = None) -> None:
    """Le so a lista de comandos (informacao de tipo) dos componentes que podem fazer Save As,
    New Release, check-out e check-in, e da integracao do CATIA. Nao chama nenhum comando deles."""
    escrever("Componentes para Save As / New Release / check-in (so os nomes dos comandos):")
    achados = []
    motor = _ler(sessao, "Engine")
    for progid in PROGIDS_OPERACOES:
        obj = None
        if motor is not None:
            obj = _tente(escrever, "Engine.CreateObject({})".format(progid),
                         lambda p=progid: motor.CreateObject(p, ""))
        if _e_com(obj):
            achados.append(("Engine.CreateObject({})".format(progid), obj))
    integracao = _tente(escrever, "Application.GetIntegrationTools", lambda: app.GetIntegrationTools(sessao))
    if _e_com(integracao):
        achados.append(("GetIntegrationTools", integracao))
        integracoes = _tente(escrever, "MetaInfo.SmIntegrations", lambda: meta.SmIntegrations)
        nomes = []
        for item in itens(integracoes):
            nome = _ler(item, "Name") or _ler(item, "IntegrationName") or (item if isinstance(item, str) else None)
            if nome:
                nomes.append(str(nome))
        escrever("  integracoes registradas: {}".format(", ".join(nomes) or _descrever(integracoes)))
        for nome in [n for n in nomes if "CATIA" in n.upper()]:
            especifica = _tente(escrever, "SpecificIntegrationStore({})".format(nome),
                                lambda n=nome: integracao.SpecificIntegrationStore(n))
            if _e_com(especifica):
                achados.append(("SpecificIntegrationStore({})".format(nome), especifica))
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


# ---------------------------------------------------------------- 4. listas e ligacoes (so SQL)

def _consultar(store, sql: str, escrever, estado: dict):
    """SELECT direto no banco. Depois de MAX_FALHAS_SQL_EXTRA falhas, nao tenta mais nesta execucao."""
    if estado.get("falhas_sql_extra", 0) >= MAX_FALHAS_SQL_EXTRA:
        escrever("  SELECT pulado (ja falharam {}): {}".format(MAX_FALHAS_SQL_EXTRA, sql))
        return None
    try:
        consulta = store.NewSimpleQuery()
        consulta.SelectStatement = sql
        try:
            consulta.RunQueryMode = RUN_QUERY_DIRETO
        except Exception:
            pass
        consulta.Run()
        return consulta.QueryResult
    except Exception as e:
        estado["falhas_sql_extra"] = estado.get("falhas_sql_extra", 0) + 1
        escrever("  SELECT [{}] falhou: {}".format(sql, e))
        return None


def _mostrar(rotulo: str, linhas: List[dict], escrever) -> None:
    escrever("  {}: {} linha(s)".format(rotulo, len(linhas)))
    for linha in linhas[:MAX_LINHAS_MOSTRADAS]:
        escrever("    " + " | ".join("{}={}".format(k, v) for k, v in linha.items()))


def sondar_listas(meta, store, escrever, estado: dict) -> None:
    """Tabela de cada lista (STATE, PHASE) pelo TableName da classe, lida com SELECT *.
    Nao usa GetSmLookUp nem StatesForClass (abrem janela de erro)."""
    for atributo, classe_id in CLASSES_DE_LISTA.items():
        classe = _tente(escrever, "MetaInfo.SmClass({})".format(classe_id), lambda c=classe_id: meta.SmClass(c))
        tabela = _ler(classe, "TableName") if classe is not None else None
        if not tabela:
            escrever("  lista de {}: sem tabela".format(atributo))
            continue
        registros = _consultar(store, "SELECT * FROM {}".format(tabela), escrever, estado)
        if registros is not None:
            _mostrar("lista de {} (classe {}, tabela {})".format(atributo, classe_id, tabela),
                     ler_registros(registros, None, escrever, estado), escrever)


def sondar_ligacoes(store, ids: List[tuple], escrever, estado: dict) -> None:
    """Para cada tabela de ligacao: as colunas (SELECT * ... ROWNUM <= 1) e as linhas que citam o 3D
    liberado e o desenho principal achados, em cada coluna com OBJECT_ID no nome."""
    vistos = set()
    ids = [(i, d) for i, d in ids if not (i in vistos or vistos.add(i))]
    for tabela in TABELAS_LIGACAO:
        registros = _consultar(store, "SELECT * FROM {} WHERE ROWNUM <= 1".format(tabela), escrever, estado)
        if registros is None:
            continue
        colunas = colunas_do_resultado(registros)
        escrever("  tabela {}: colunas {}".format(tabela, ", ".join(colunas) or "(nao li)"))
        for coluna in [c for c in colunas if "OBJECT_ID" in c.upper()]:
            for objeto_id, descricao in ids:
                sql = "SELECT * FROM {} WHERE {} = {} AND ROWNUM <= {}".format(tabela, coluna, int(objeto_id),
                                                                             MAX_LINHAS_MOSTRADAS)
                achados = _consultar(store, sql, escrever, estado)
                if achados is None:
                    continue
                linhas = ler_registros(achados, colunas, escrever, estado)
                if linhas:
                    _mostrar("{}.{} = {} ({})".format(tabela, coluna, objeto_id, descricao), linhas, escrever)
