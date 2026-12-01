"""Estudo do Save As no SmarTeam real (so leitura).
Comando: python -m ciclopn estudo-save-as --crf <arquivo>   (acha sozinho um PN ja reidentificado a mao)
     ou: python -m ciclopn estudo-save-as <PN antigo> <PN novo>

Prepara a primeira operacao que grava (abrir o Liberado, Save As, Profile Card, check-in). Usa um PN que o
usuario ja reidentificou A MAO (PN antigo Liberado -> PN novo Checked In NC.00) e mostra, num arquivo so
(<raiz>\\estudo_save_as.txt):
  1. Profile Card: todas as colunas do documento antigo e do novo (TN_DOCUMENTATION e a tabela da subclasse),
     lado a lado, com o que MUDA. E o que o Save As + Profile Card + check-in gravaram de verdade.
  2. Ligacoes do documento novo e do antigo em todas as tabelas de ligacao do banco (colunas OBJECT_ID1/2):
     mostra a ligacao desenho -> 3D e se o Save As deixa rastro do original.
  3. API: so os trechos de smarteam_api.txt / smarteam_api_operacoes.txt que falam de copiar arquivo, copia
     de objeto, check-in/out, ciclo de vida, vault, Profile Card e apagar.
  4. Tabelas do assunto (operacoes, ciclo de vida, sequencias, historico): as linhas do antigo e do novo, ou
     as primeiras linhas quando a tabela nao tem OBJECT_ID. Mostra que operacao o SmarTeam registrou.
  5. (--registro) Componentes registrados no Windows: 32 ou 64 bits e servidor ("Class not registered").
Rodada de 2026-11-30: o par dado nao existia; a API e o registro ja vieram (so voltam com --api/--registro).
So SELECT (erro volta como excecao, sem janela) e leitura de registro/arquivos. Nao chama nenhum metodo que
grava, nao le campos pela API de objetos (abre janelas ORA-00904), nao traduz listas.
"""
import logging
import re
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from . import smarteam_regras as regras
from .config import Config
from .modelos import TIPO_2D, TIPO_3D

log = logging.getLogger("ciclopn.estudo_save_as")

TABELA_DOCUMENTOS = "TN_DOCUMENTATION"
RUN_QUERY_DIRETO = 1
MAX_FALHAS_SQL = 8
MAX_TABELAS_ASSUNTO = 40
MAX_LINHAS_ASSUNTO = 30
MAX_PARES = 15
MAX_TABELAS_LIGACAO = 120
MAX_LINHAS_LIGACAO = 20
MAX_PROGIDS = 400
ARQUIVOS_API = ("smarteam_api.txt", "smarteam_api_operacoes.txt")

# Assuntos da API que interessam para a primeira gravacao
_ASSUNTO = re.compile(r"check.?in|check.?out|copy|clone|insert|save.?as|new.?release|release|life.?cycle|"
                      r"vault|profile|lock|addtodb|undo|delete|remove|newobject|duplicate", re.I)
_ASSUNTO_NOVO = re.compile(r"operation|sequence|lifecycle|state|revision|history", re.I)
_ASSUNTO_SIGLA = re.compile(r"LC|Lc(?=[A-Z])")


def tem_assunto(texto: str) -> bool:
    return bool(_ASSUNTO.search(texto) or _ASSUNTO_SIGLA.search(texto))


# ---------------------------------------------------------------- SQL

class Banco(object):
    """SELECT direto que devolve todas as colunas. Depois de MAX_FALHAS_SQL falhas, para de tentar."""

    def __init__(self, store, escrever):
        self.store, self.escrever, self.falhas = store, escrever, 0

    def select(self, sql: str) -> Optional[Tuple[List[str], List[Dict[str, str]]]]:
        if self.falhas >= MAX_FALHAS_SQL:
            self.escrever("  SELECT pulado ({} falhas): {}".format(MAX_FALHAS_SQL, sql))
            return None
        log.info("etapa: %s", sql)
        try:
            consulta = self.store.NewSimpleQuery()
            consulta.SelectStatement = sql
            try:
                consulta.RunQueryMode = RUN_QUERY_DIRETO
            except Exception:
                pass
            consulta.Run()
            r = consulta.QueryResult
            colunas = [str(r.HeaderName(i)) for i in range(int(r.HeaderCount))]
            linhas = [{c: _texto(r.ValueAsString(c, i)) for c in colunas} for i in range(int(r.RecordCount))]
            return colunas, linhas
        except Exception as e:
            self.falhas += 1
            self.escrever("  SELECT [{}] falhou: {}".format(sql, e))
            return None


def _texto(valor) -> str:
    return "" if valor is None else str(valor).strip()


# ---------------------------------------------------------------- 1. Profile Card (antes x depois)

def escolher(linhas: List[regras.LinhaDocumento], pn: str, tipo: str, antigo: bool):
    """Antigo: Liberado mais recente (2D: desenho principal). Novo: mais recente em qualquer estado
    (2D: so os desenhos cujo arquivo comeca com o PN)."""
    if antigo:
        if tipo == TIPO_2D:
            return regras.desenho_principal(linhas, pn)
        return regras.liberado_mais_recente(linhas, tipo)
    if tipo == TIPO_2D:
        linhas = [l for l in linhas if l.arquivo.upper().startswith(pn.strip().upper())]
    return regras.mais_recente(linhas, tipo)


def comparar(antigo: Dict[str, str], novo: Dict[str, str], ids_antigos=()) -> List[str]:
    """Uma linha por coluna preenchida: primeiro as que MUDAM. Marca coluna do novo que aponta para o antigo."""
    ids_antigos = {str(i) for i in ids_antigos if str(i)}
    muda, igual = [], []
    for coluna in list(antigo) + [c for c in novo if c not in antigo]:
        a, n = antigo.get(coluna, ""), novo.get(coluna, "")
        if not a and not n:
            continue
        if a != n:
            marca = "  <- aponta para o ANTIGO" if n in ids_antigos else ""
            muda.append("  MUDA  {} | antigo: {} | novo: {}{}".format(coluna, a or "(vazio)", n or "(vazio)", marca))
        else:
            igual.append("  igual {} | {}".format(coluna, a))
    return muda + igual


def profile_card(banco: Banco, meta, pn_antigo: str, pn_novo: str, escrever) -> List[int]:
    """Compara antigo x novo no 3D e no 2D. Devolve os OBJECT_ID estudados (para as ligacoes)."""
    colunas = ", ".join(("CLASS_ID", "OBJECT_ID", "TDM_ID", "CN_PART_NUMBER", "REVISION", "STATE", "PHASE",
                         "FILE_NAME"))
    linhas = {}
    for pn in (pn_antigo, pn_novo):
        r = banco.select("SELECT {} FROM {} WHERE CN_PART_NUMBER = '{}'".format(
            colunas, TABELA_DOCUMENTOS, pn.replace("'", "''")))
        linhas[pn] = [regras.LinhaDocumento.de_registro(x) for x in (r[1] if r else [])]
        escrever("PN {}: {} documento(s)".format(pn, len(linhas[pn])))
        for l in linhas[pn]:
            escrever("  classe {} | id {} | {} | rev {} | state {} | phase {} | {}".format(
                l.classe, l.id, l.tdm_id, l.rev, l.state, l.phase, l.arquivo))
    estudados = []
    for tipo in (TIPO_3D, TIPO_2D):
        velho = escolher(linhas[pn_antigo], pn_antigo, tipo, antigo=True)
        novo = escolher(linhas[pn_novo], pn_novo, tipo, antigo=False)
        escrever("")
        escrever("=== Profile Card {}: antigo {} -> novo {}".format(
            tipo, "id {} rev {}".format(velho.id, velho.rev) if velho else "NAO ACHEI",
            "id {} rev {}".format(novo.id, novo.rev) if novo else "NAO ACHEI"))
        if velho is None or novo is None:
            continue
        estudados += [velho.id, novo.id]
        tabelas = [TABELA_DOCUMENTOS]
        for classe in sorted({velho.classe, novo.classe}):
            tabela = _tabela_da_classe(meta, classe, escrever)
            if tabela and tabela.upper() not in [t.upper() for t in tabelas]:
                tabelas.append(tabela)
        for tabela in tabelas:
            r = banco.select("SELECT * FROM {} WHERE OBJECT_ID IN ({}, {})".format(tabela, velho.id, novo.id))
            if r is None:
                continue
            por_id = {x.get("OBJECT_ID", ""): x for x in r[1]}
            a, n = por_id.get(str(velho.id), {}), por_id.get(str(novo.id), {})
            escrever("--- tabela {} ({} coluna(s))".format(tabela, len(r[0])))
            if not a or not n:
                escrever("  linha do {} nao veio".format("antigo" if not a else "novo"))
            for texto in comparar(a, n, ids_antigos=(velho.id, velho.tdm_id)):
                escrever(texto)
    return estudados


def _tabela_da_classe(meta, classe: int, escrever) -> Optional[str]:
    try:
        return str(meta.SmClass(classe).TableName or "") or None
    except Exception as e:
        escrever("  MetaInfo.SmClass({}).TableName falhou: {}".format(classe, e))
        return None


# ---------------------------------------------------------------- 2. ligacoes

def tabelas_de_ligacao(banco: Banco, escrever) -> List[str]:
    """Tabelas do banco do SmarTeam com OBJECT_ID1 e OBJECT_ID2 (dicionario do Oracle, so leitura)."""
    r = banco.select("SELECT OWNER FROM ALL_TABLES WHERE TABLE_NAME = '{}'".format(TABELA_DOCUMENTOS))
    dono = r[1][0].get("OWNER") if r and r[1] else ""
    filtro = "OWNER = '{}' AND ".format(dono) if dono else ""
    r = banco.select("SELECT TABLE_NAME, COLUMN_NAME FROM ALL_TAB_COLUMNS WHERE {}COLUMN_NAME IN "
                     "('OBJECT_ID1', 'OBJECT_ID2')".format(filtro))
    if r is None:
        return []
    colunas: Dict[str, set] = {}
    for x in r[1]:
        colunas.setdefault(x.get("TABLE_NAME", ""), set()).add(x.get("COLUMN_NAME", ""))
    tabelas = sorted(t for t, c in colunas.items() if t and c >= {"OBJECT_ID1", "OBJECT_ID2"})
    escrever("Tabelas de ligacao (dono {}): {}".format(dono or "?", len(tabelas)))
    return tabelas[:MAX_TABELAS_LIGACAO]


def ligacoes(banco: Banco, ids: List[int], escrever) -> None:
    if not ids:
        escrever("Sem documentos para procurar ligacoes")
        return
    lista = ", ".join(str(int(i)) for i in ids)
    for tabela in tabelas_de_ligacao(banco, escrever):
        r = banco.select("SELECT * FROM {} WHERE (OBJECT_ID1 IN ({}) OR OBJECT_ID2 IN ({})) AND ROWNUM <= {}".format(
            tabela, lista, lista, MAX_LINHAS_LIGACAO))
        if r is None or not r[1]:
            continue
        escrever("--- {}: {} linha(s)".format(tabela, len(r[1])))
        for x in r[1]:
            escrever("  " + " | ".join("{}={}".format(c, v) for c, v in x.items() if v))


# ---------------------------------------------------------------- 3. API

def blocos_api(texto: str) -> List[Tuple[str, List[str]]]:
    """Divide a saida de diagnostico.api_com (detalhe) em (cabecalho, membros)."""
    blocos: List[Tuple[str, List[str]]] = []
    for linha in texto.splitlines():
        if linha.startswith(("interface ", "enum ")):
            blocos.append((linha, []))
        elif linha.startswith("    ") and blocos:
            blocos[-1][1].append(linha)
    return blocos


def extrair_api(texto: str, completa: bool = True) -> List[str]:
    """completa: bloco inteiro quando o nome do tipo e do assunto (copiar, check-in, vault...), senao so os
    membros do assunto. completa=False: so o que a rodada de 2026-11-30 nao trouxe: tipos de operacao,
    sequencia, ciclo de vida, estado, revisao, historico (inteiros) e membros com operation/sequence."""
    saida = []
    for cabecalho, membros in blocos_api(texto):
        nome = cabecalho.split(" - ")[0]
        if completa:
            inteiro = tem_assunto(nome) or nome.split()[-1] in ("ISmObject", "ISmObjectStore", "ISmSession")
            achados = [m for m in membros if tem_assunto(m.split(" - ")[0])]
        else:
            inteiro = bool(_ASSUNTO_NOVO.search(nome))
            achados = [m for m in membros if re.search(r"operation|sequence", m.split(" - ")[0], re.I)]
        if inteiro:
            saida.append(cabecalho)
            saida.extend(membros)
        elif achados:
            saida.append(cabecalho)
            saida.extend(achados)
    return saida


def api(raiz: Path, escrever, completa: bool = True) -> None:
    for nome in ARQUIVOS_API:
        arquivo = raiz / nome
        if not arquivo.is_file():
            escrever("{}: nao existe (rode antes: python -m ciclopn diagnostico --smarteam e "
                     "python -m ciclopn sonda-smarteam)".format(arquivo))
            continue
        trechos = extrair_api(arquivo.read_text(encoding="utf-8", errors="replace"), completa)
        escrever("--- {}: {} linha(s) do assunto".format(arquivo, len(trechos)))
        for linha in trechos:
            escrever(linha)


# ---------------------------------------------------------------- tabelas do assunto (operacoes, historico)

PALAVRAS_TABELA = ("OPER", "LIFE", "LC", "SEQ", "STATE", "HIST", "AUDIT", "LOG", "REV", "ACTION", "EVENT")
# Tabelas pequenas lidas inteiras (a rodada de 2026-12-01 cortou TDM_OPERATIONS em 30 linhas)
TABELAS_INTEIRAS = ("TDM_OPERATIONS", "TDM_UD_OPERATIONS", "TDM_OPER_MECHANISM", "TDM_OPER_STATE",
                    "TDM_SON_STATE_DEPEND", "TDM_DEF_SEQUENCES", "TDM_SEQUENCE_DEFINITION", "TDM_SEQUENCE_PATTERN",
                    "TDM_SEQUENCE_USAGE", "TDM_PART_STATE_TRANS", "TDM_PARTS_LC_SETUP")
MAX_LINHAS_INTEIRA = 300
IGNORAR_TABELAS = ("CONFLICT",)    # TDM_CONFLICT_LOG: XML enorme, sem nada do ciclo
MAX_VALOR = 150


def _dono(banco: Banco) -> str:
    r = banco.select("SELECT OWNER FROM ALL_TABLES WHERE TABLE_NAME = '{}'".format(TABELA_DOCUMENTOS))
    return r[1][0].get("OWNER", "") if r and r[1] else ""


def tabelas_do_assunto(banco: Banco, ids: List[int], escrever) -> None:
    """Tabelas cujo nome fala de operacao, ciclo de vida, sequencia, estado, historico. Com OBJECT_ID: as
    linhas do antigo e do novo. Sem: as primeiras linhas (listas de operacoes, sequencias)."""
    dono = _dono(banco)
    filtro = " OR ".join("TABLE_NAME LIKE '%{}%'".format(p) for p in PALAVRAS_TABELA)
    r = banco.select("SELECT TABLE_NAME, COLUMN_NAME FROM ALL_TAB_COLUMNS WHERE {}({})".format(
        "OWNER = '{}' AND ".format(dono) if dono else "", filtro))
    if r is None:
        return
    colunas: Dict[str, set] = {}
    for x in r[1]:
        colunas.setdefault(x.get("TABLE_NAME", ""), set()).add(x.get("COLUMN_NAME", ""))
    nomes = sorted(t for t in colunas if t and not any(i in t.upper() for i in IGNORAR_TABELAS))
    escrever("Tabelas do assunto (dono {}): {}".format(dono or "?", ", ".join(nomes) or "nenhuma"))
    lista = ", ".join(str(int(i)) for i in ids)
    for tabela in nomes[:MAX_TABELAS_ASSUNTO]:
        do_par = bool(ids) and "OBJECT_ID" in colunas[tabela]
        if do_par:
            sql = "SELECT * FROM {} WHERE OBJECT_ID IN ({}) AND ROWNUM <= {}".format(tabela, lista, MAX_LINHAS_ASSUNTO)
        else:
            limite = MAX_LINHAS_INTEIRA if tabela.upper() in TABELAS_INTEIRAS else MAX_LINHAS_ASSUNTO
            sql = "SELECT * FROM {} WHERE ROWNUM <= {}".format(tabela, limite)
        r = banco.select(sql)
        if r is None or not r[1]:
            continue
        escrever("--- {}: {} linha(s){}".format(tabela, len(r[1]), " do antigo/novo" if do_par else ""))
        for x in r[1]:
            escrever("  " + " | ".join("{}={}".format(c, _curto(v)) for c, v in x.items() if v))
    r = banco.select("SELECT TABLE_NAME FROM ALL_TABLES WHERE {}TABLE_NAME LIKE '%SCRIPT%'".format(
        "OWNER = '{}' AND ".format(dono) if dono else ""))
    if r is not None:
        escrever("Tabelas com SCRIPT no nome (so os nomes): {}".format(
            ", ".join(x.get("TABLE_NAME", "") for x in r[1]) or "nenhuma"))


def _curto(valor: str) -> str:
    valor = " ".join(str(valor).split())
    return valor if len(valor) <= MAX_VALOR else valor[:MAX_VALOR] + "..."


# ---------------------------------------------------------------- scripts da empresa (arquivos)

EXTENSOES_SCRIPT = (".ebs", ".bas", ".vbs", ".sbs", ".cls", ".vb", ".cs", ".js", ".py")
NOMES_INI = ("SMTEAM32.INI",)
_ASSUNTO_SCRIPT = re.compile(r"check.?in|check.?out|performlcoperation|lifecycle|life cycle|save.?as|designcopy|"
                             r"copyfiletovault|copyfilefromvault|newrelease|new release|\.insert|sequence|"
                             r"profile|unlock", re.I)
MAX_ARQUIVOS_VARRIDOS = 20000
MAX_SCRIPTS_LIDOS = 15
MAX_TRECHOS_POR_SCRIPT = 40
MAX_BYTES_SCRIPT = 512 * 1024


def _andar(raiz: Path, profundidade: int = 6):
    """os.walk limitado em profundidade e em quantidade de arquivos."""
    import os
    vistos = 0
    base = len(raiz.parts)
    for pasta, subpastas, arquivos in os.walk(str(raiz)):
        if len(Path(pasta).parts) - base >= profundidade:
            subpastas[:] = []
        for nome in arquivos:
            vistos += 1
            if vistos > MAX_ARQUIVOS_VARRIDOS:
                return
            yield Path(pasta) / nome


def pastas_de_script(raizes: List[Path], escrever) -> List[Path]:
    """Le o SMTEAM32.INI (configuracao da sessao do SmarTeam) e devolve as pastas citadas em linhas com 'script'."""
    pastas: List[Path] = []
    inis = []
    for raiz in raizes:
        if raiz.is_file() and raiz.name.upper() in NOMES_INI:
            inis.append(raiz)
        elif raiz.is_dir():
            inis += [a for a in _andar(raiz, 4) if a.name.upper() in NOMES_INI]
    for ini in inis[:5]:
        escrever("INI {}:".format(ini))
        try:
            linhas = ini.read_text(encoding="latin-1", errors="replace").splitlines()
        except OSError as e:
            escrever("  nao li: {}".format(e))
            continue
        for linha in [l for l in linhas if "script" in l.lower()][:40]:
            escrever("  " + linha.strip())
            if "=" in linha:
                caminho = Path(linha.split("=", 1)[1].strip().strip('"'))
                if caminho.is_dir() and caminho not in pastas:
                    pastas.append(caminho)
    return pastas


def scripts_da_empresa(raizes: List[Path], escrever) -> None:
    """Scripts do SmarTeam (ex.: "Check In Document", "Update Profile Card"): mostram como a empresa chama
    check-in, Save As e Profile Card pela API. So le arquivos; nao executa nada."""
    pastas = pastas_de_script(raizes, escrever) + [r for r in raizes if r.is_dir()]
    achados: List[Path] = []
    for pasta in pastas:
        for arquivo in _andar(pasta):
            if arquivo.suffix.lower() in EXTENSOES_SCRIPT and arquivo not in achados:
                achados.append(arquivo)
    escrever("Scripts achados: {} em {}".format(len(achados), ", ".join(str(p) for p in pastas) or "nenhuma pasta"))
    for arquivo in achados[:200]:
        escrever("  " + str(arquivo))
    # primeiro os que tem o assunto no nome, depois os que tem no conteudo
    ordem = sorted(achados, key=lambda a: (not _ASSUNTO_SCRIPT.search(a.name), str(a).lower()))
    lidos = 0
    for arquivo in ordem:
        if lidos >= MAX_SCRIPTS_LIDOS:
            break
        try:
            if arquivo.stat().st_size > MAX_BYTES_SCRIPT:
                continue
            linhas = arquivo.read_text(encoding="latin-1", errors="replace").splitlines()
        except OSError:
            continue
        indices = [i for i, l in enumerate(linhas) if _ASSUNTO_SCRIPT.search(l)]
        if not indices:
            continue
        lidos += 1
        escrever("--- script {} ({} linha(s), {} trecho(s) do assunto)".format(arquivo, len(linhas), len(indices)))
        mostradas = set()
        for i in indices[:MAX_TRECHOS_POR_SCRIPT]:
            for j in range(max(0, i - 2), min(len(linhas), i + 3)):
                if j not in mostradas:
                    mostradas.add(j)
                    escrever("  {:5d}: {}".format(j + 1, linhas[j].rstrip()[:200]))


# ---------------------------------------------------------------- par pelo CRF

def pares_da_crf(itens, smarteam) -> List[Tuple[int, str, str]]:
    """Linhas de reidentificacao da CRF cujo PN novo ja existe com 3D no SmarTeam (feitas a mao) e cujo PN
    antigo tem 3D Liberado. (linha, antigo, novo), na ordem da CRF. smarteam: SmarTeamReal (so leitura)."""
    from .modelos import REIDENTIFICACAO
    reid = [it for it in itens if it.pedido is not None and it.pedido.tipo == REIDENTIFICACAO]
    smarteam.carregar_pns([p for it in reid for p in (it.pedido.pn_antigo, it.pedido.pn_novo)])
    pares = []
    for it in reid:
        antigo, novo = it.pedido.pn_antigo, it.pedido.pn_novo
        if regras.do_tipo(smarteam.linhas_do_pn(novo), TIPO_3D) and \
                regras.liberado_mais_recente(smarteam.linhas_do_pn(antigo), TIPO_3D):
            pares.append((it.linha, antigo, novo))
    return pares


# ---------------------------------------------------------------- 4. registro do Windows

def progid_interessa(nome: str) -> bool:
    baixo = nome.lower()
    return "smar" in baixo or "smteam" in baixo or (baixo.startswith("sm") and "." in baixo)


def componentes_registrados(escrever) -> None:
    try:
        import winreg  # type: ignore
    except ImportError:
        escrever("Registro do Windows: nao e Windows")
        return
    nomes = set()
    # As duas vistas: componente so de 32 bits nao aparece para o Python de 64 ("Class not registered")
    for vista in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "", 0, winreg.KEY_READ | vista) as raiz:
            i = 0
            while True:
                try:
                    nome = winreg.EnumKey(raiz, i)
                except OSError:
                    break
                i += 1
                if progid_interessa(nome):
                    nomes.add(nome)
    nomes = sorted(nomes, key=str.lower)
    escrever("Componentes registrados: {} (mostro ate {})".format(len(nomes), MAX_PROGIDS))
    for nome in nomes[:MAX_PROGIDS]:
        clsid = (_ler_chave(winreg, nome + r"\CLSID", winreg.KEY_WOW64_64KEY) or
                 _ler_chave(winreg, nome + r"\CLSID", winreg.KEY_WOW64_32KEY))
        if not clsid:
            continue
        partes = []
        for rotulo, vista in (("64", winreg.KEY_WOW64_64KEY), ("32", winreg.KEY_WOW64_32KEY)):
            servidor = (_ler_chave(winreg, r"CLSID\{}\InprocServer32".format(clsid), vista) or
                        _ler_chave(winreg, r"CLSID\{}\LocalServer32".format(clsid), vista))
            partes.append("{} bits: {}".format(rotulo, servidor or "-"))
        escrever("  {} {} | {}".format(nome, clsid, " | ".join(partes)))


def _ler_chave(winreg, caminho: str, vista: int = 0) -> str:
    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, caminho, 0, winreg.KEY_READ | vista) as chave:
            return str(winreg.QueryValueEx(chave, "")[0] or "")
    except OSError:
        return ""


# ---------------------------------------------------------------- execucao

def executar(config: Config, pn_antigo: str = "", pn_novo: str = "", crf: str = "", store=None, meta=None,
             anotar: Optional[Callable[[str], None]] = None, registro: bool = False,
             api_completa: bool = False, itens=None, raizes_script: Optional[List[Path]] = None) -> Path:
    raiz = Path(str(config.raiz))
    saida: List[str] = []

    def escrever(texto: str) -> None:
        saida.append(texto)
        log.info("ESTUDO | %s", texto)
        if anotar is not None:
            anotar(texto)

    if store is None or meta is None:
        from .diagnostico import pegar_sessao
        from .smarteam_real import conectar_smarteam
        app, _, _ = conectar_smarteam(config)
        sessao, tentativas = pegar_sessao(app.Engine)
        if sessao is None:
            from .erros import ErroSmarTeam
            raise ErroSmarTeam("SmarTeam sem sessao (esta logado?): " + " | ".join(tentativas))
        store, meta = sessao.ObjectStore, sessao.MetaInfo
    banco = Banco(store, escrever)
    if crf or itens is not None:
        from .smarteam_real import ConsultaSQL, SmarTeamReal
        if itens is None:
            from .crf import ler_itens
            itens = ler_itens(crf, config)
        pares = pares_da_crf(itens, SmarTeamReal(config, ConsultaSQL(store)))
        escrever("CRF: {} linha(s) de reidentificacao ja feitas a mao (PN novo existe no SmarTeam)".format(len(pares)))
        for linha, antigo, novo in pares[:MAX_PARES]:
            escrever("  linha {}: {} -> {}".format(linha, antigo, novo))
        if not pares:
            escrever("Nenhuma: passe o par a mao (estudo-save-as PN_ANTIGO PN_NOVO)")
        elif not (pn_antigo and pn_novo):
            _, pn_antigo, pn_novo = pares[0]
    escrever("Estudo do Save As (so leitura): PN antigo {} -> PN novo {}".format(pn_antigo or "?", pn_novo or "?"))
    ids: List[int] = []
    if pn_antigo and pn_novo:
        escrever("")
        escrever("##### 1. Profile Card: o que o Save As feito a mao gravou")
        ids = profile_card(banco, meta, pn_antigo, pn_novo, escrever)
        escrever("")
        escrever("##### 2. Ligacoes do antigo e do novo (todas as tabelas com OBJECT_ID1/OBJECT_ID2)")
        ligacoes(banco, ids, escrever)
    escrever("")
    escrever("##### 3. API: {}".format("copiar, check-in/out, ciclo de vida, vault, apagar" if api_completa
                                      else "operacoes, sequencias, estados (o que faltou na rodada anterior)"))
    api(raiz, escrever, completa=api_completa)
    escrever("")
    escrever("##### 4. Tabelas de operacoes, ciclo de vida, sequencias e historico")
    tabelas_do_assunto(banco, ids, escrever)
    escrever("")
    escrever("##### 5. Scripts da empresa (Check In Document, Update Profile Card...)")
    if raizes_script is None:
        import os
        raizes_script = [Path(r"C:\SmarTeam"), Path(os.environ.get("WINDIR", r"C:\Windows")) / "SMTEAM32.INI"]
    scripts_da_empresa(raizes_script, escrever)
    if registro:
        escrever("")
        escrever("##### 6. Componentes do SmarTeam no Windows")
        componentes_registrados(escrever)
    arquivo = raiz / "estudo_save_as.txt"
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text("\n".join(saida) + "\n", encoding="utf-8")
    return arquivo
