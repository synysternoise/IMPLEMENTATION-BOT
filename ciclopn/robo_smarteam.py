"""Robo das telas do SmarTeam no CATIA: o mesmo caminho que o usuario faz a mao, com o login dele (o SmarTeam nao deixa
criar documento CATIA pela API: erro 00208). Roda depois do `ciclo --preparar`, com a montagem arrumada e aberta.

Telas (espiao de 2026-12-01):
  1. CATIA, menu SmarTeam > "Save As..." -> janela "Configuration Manager" (TfrmSaveAsDialog) -> botao "Save".
  2. Janela de erro do SmarTeam (ErrorForm, texto em txtLastError, botao btnOK): "Attribute ... is mandatory" e
     esperado (o Profile Card abre em seguida); qualquer outro erro para o robo. Tambem normal (foto de 2026-12-05):
     caixa "Error" com "This part number already exists: <PN afetado>"; o OK abre o Profile Card. Com outro PN, para.
  3. "Profile Card" (TfrmObjectAttribute): os campos nao tem nome na tela, so o valor. O robo acha:
       - Part Number: o campo cujo valor e o PN antigo;
       - Project Code: o campo logo depois do que mostra a versao do CATIA ("CATIAV5..."), preenchido so se vazio;
       - Drawing Code: o campo logo depois do Project Code (espiao de 2026-12-01: "CATIAV5R27", "H24", "SA";
         CN_DRAWING_CODE1 do par estudado = "SA"). Recebe o DRAWING CODE da planilha do lote; vazio nos dois (afetado
         e planilha), o SmarTeam recusa a ficha (teste real de 2026-12-05): a ficha fica aberta para o usuario;
       - ECCN Prod Matl (obrigatoria) e ECCN Doc: as 2 listas antes da Phase na ordem dos campos (teste de clique);
         o valor e escrito no campo de texto da lista, como o usuario fez.
     Digita, confere lendo de volta e so entao clica "OK". ECCN que nao entrar: a ficha fica aberta, o usuario
     escolhe e clica OK, e o robo espera a ficha fechar e segue (ROBO_ESPERA_USUARIO, padrao 300 s).
  3b. Depois do OK da ficha o SmarTeam grava a arvore (janela "SmarTeam Save", n/5). Teste de 2026-12-03: no meio dela
     veio a caixa "Error" com "This part number already exists: <PN do componente trocado>". 2026-12-08 (fotos): com
     PN que nao e o da montagem, o OK abre o Profile Card DO COMPONENTE (Revision -.000); o usuario aperta Esc nessa
     ficha e a gravacao segue. O robo faz igual (OK, Esc so na ficha com o PN do componente e o foco nela);
     ROBO_FICHA_COMPONENTE=PARAR para sem clicar. Outras caixas: anota o texto, clica OK e espera a gravacao acabar.
  4. CATIA, menu SmarTeam > Life Cycle > item com "Check In" -> janela "Check In: ..." -> botao que se chame
     "OK"/"Check In"/"Run". Se nao achar o botao pelo nome, para e pede o clique ao usuario.
  0. Antes do Save As, cada componente trocado entra pelo SmarTeam, como o usuario faz (espiao e fotos de 2026-12-05):
     o ciclo seleciona a instancia no CATIA e abre o Replace Component -> janela "File Selection" (disco) fechada
     -> janela "Browse" -> botao SmarTeam -> "Replace a Component" (TfrmOpenDialog) -> Find Object -> "Search Editor"
     -> busca "All Documents" -> Modify -> "Search by Attribute - All Documents": Part Number (campo de cima) -> Run
     -> na lista do resultado, a linha do CATIA Part (Class name da janela + 1 documento no banco) -> Ok -> "Impacts On Replace" OK.
     Trocado por arquivo (COM ReplaceComponent), o Save As do SmarTeam nao reconhecia o componente e tentava cria-lo
     de novo ("This part number already exists", testes 10 e 11); trocado pelo SmarTeam, o Save As passou sem a caixa.
     Passo que o robo nao conseguir: pede ao usuario na tela e segue sozinho quando ele fizer.
     No Copy File da troca pode vir o relatorio "Life Cycle and File Operations Report" (Continue/Cancel; foto de
     2026-12-05, Warning 00373 de peca de norma, frequente): o robo anota o texto e clica Continue, como o usuario.
     O mesmo relatorio no Save As, na gravacao ou no check-in (ainda nao visto ali): para, sem clicar, janela aberta.
Acha tudo pelo nome/valor/ordem, nunca por posicao fixa na tela. Cada passo espera a janela certa (tempo limite)
e grava log; nada e clicado as cegas. Clique de mouse (quando o clique pelo Windows nao da) so se, no ponto do clique,
a janela da frente for a do proprio controle; nada e clicado em janela bloqueada por outra; tecla so com o foco
conferido (2026-12-05: o clique no botao SmarTeam caiu na File Selection aberta por cima da Browse).
"""
import contextlib
import json
import logging
import re
import time
from pathlib import Path
from typing import Any, Callable, Iterable, List, Optional

from .config import Config
from .erros import ErroCicloPN

log = logging.getLogger("ciclopn.robo")

BOTOES_CHECK_IN = ("OK", "Check In", "CheckIn", "Run", "Apply")
# Gravacao do SmarTeam que falhou (foto de 2026-12-08: "Error during Save operation", botao OK, com "SmarTeam Save 4/5 -
# Updating links" de um componente da arvore ainda na tela).
SAVE_INTERROMPIDO = "SmarTeam Save Interrupted"
JANELAS_DO_CICLO = ("Save", "Configuration Manager", "Profile Card", "Error", "SmarTeam Save", SAVE_INTERROMPIDO)
# Relatorio do SmarTeam com avisos/erros de operacao de arquivo (foto de 2026-12-05: "Warning No: 00373 File '<peca de
# norma>.CATPart' of object ...", no Copy File do componente que entra na troca). Botoes Continue e Cancel.
RELATORIO_SMARTEAM = "Life Cycle and File Operations Report"

# Janelas que entram no robo_falha.txt. Lote real de 2026-12-08: a regra antiga (classe comecando com "T") pegou o
# Teams (TeamsWebView) e gravou conversas no arquivo, e deixou de fora a caixa "Error" (#32770) que importava.
# Janela de outro programa nao e listada nem pelo titulo (titulos do Outlook/Teams levam nomes de pessoas).
TITULOS_DO_REGISTRO = JANELAS_DO_CICLO + ("Impacts On Replace", "File Selection", "Browse", "Replace a Component",
                                          "Search Editor")
COMECOS_DO_REGISTRO = ("Check In", "Search by Attribute", RELATORIO_SMARTEAM, "CATIA V5")
CLASSES_DO_REGISTRO = ("Tfrm", "TSmarTeam", "TMDIChildForm", "THostMDIChild", "FrmSplashMovie")


# Programas que nunca entram no robo_falha.txt. Teste real de 2026-12-11: o Edge com a pagina do robo_smarteam.py no
# GitHub entrou pelo "smarteam" do titulo e o arquivo levou a pagina inteira.
PROGRAMAS_DE_FORA = ("msedge.exe", "chrome.exe", "firefox.exe", "iexplore.exe", "teams.exe", "ms-teams.exe",
                     "outlook.exe", "olk.exe", "explorer.exe", "pycharm64.exe", "code.exe", "winword.exe",
                     "excel.exe", "powerpnt.exe", "notepad.exe")
PROGRAMAS_DO_CICLO = ("smarteam.exe", "cnext.exe")   # os mesmos do espiao (PROCESSOS_DO_CICLO)


def janela_do_registro(titulo: str, classe: str, processo: str = "") -> bool:
    """A janela e do ciclo (CATIA, SmarTeam ou caixa que o robo trata) e entra no robo_falha.txt? processo: nome do .exe
    dono da janela (minusculo; "" se nao deu para ler). Janela de programa de fora nunca entra; de programa que nao e o
    CATIA nem o SmarTeam, so pelo titulo/classe exatos do ciclo (nao pelo "smarteam" no meio do titulo)."""
    titulo, classe, processo = (titulo or "").strip(), classe or "", (processo or "").strip().lower()
    if classe == "TfrmSmartFlowInbox":   # caixa de entrada do workflow: nao ajuda e pode trazer nomes
        return False
    if processo in PROGRAMAS_DE_FORA or classe.startswith(("Chrome_WidgetWin", "MozillaWindowClass")):
        return False
    exata = (titulo in TITULOS_DO_REGISTRO or titulo.startswith(COMECOS_DO_REGISTRO) or
             classe.startswith(CLASSES_DO_REGISTRO))
    if processo and processo not in PROGRAMAS_DO_CICLO:
        return exata
    return exata or "smarteam" in titulo.lower()


# Janelas de carga: enquanto uma delas estiver aberta o robo nao abre menu no CATIA (teste real de 2026-12-11: montagem
# aberta pelo SmarTeam, CATIA ainda em "Loading in progress", menu SmarTeam sem o "Save As...").
TITULOS_DE_CARGA = ("Loading in progress",)
COMECOS_DE_CARGA = ("Copy File",)   # "Copy File: CATIA Product" do SmarTeam (Open For / Copy File)


def janela_de_carga(titulo: str) -> bool:
    titulo = (titulo or "").strip()
    return titulo in TITULOS_DE_CARGA or titulo.startswith(COMECOS_DE_CARGA)


CLASSES_POR_EXTENSAO = {".CATPART": "CATIA Part", ".CATPRODUCT": "CATIA Product"}
CODIGOS_DAS_CLASSES = {"CATIA Part": 687, "CATIA Product": 688}   # CLASS_ID no banco


class ErroRobo(ErroCicloPN):
    pass


class TrocaRobo(object):
    """Um componente que o robo troca pelo SmarTeam. iniciar(): o ciclo seleciona a instancia no CATIA e abre o
    Replace Component; conferir(): o ciclo confere no CATIA (PN antigo saiu, novo entrou, posicao) e devolve o resumo
    (erro vira excecao)."""

    def __init__(self, de: str, para: str, classe: str, iniciar: Callable[[], None], conferir: Callable[[], str],
                 documentos: Optional[int] = None):
        self.de, self.para, self.classe, self.iniciar, self.conferir = de, para, classe, iniciar, conferir
        # Quantos documentos da classe tem o PN novo no banco (TDM_ID distintos): com 1 so, a linha e essa
        self.documentos = documentos


def classe_do_arquivo(arquivo: str) -> str:
    """Classe do SmarTeam pela extensao do arquivo ("" se nao souber: o robo nao escolhe a linha sozinho)."""
    import os
    return CLASSES_POR_EXTENSAO.get(os.path.splitext(arquivo or "")[1].upper(), "")


class JanelaBloqueada(ErroRobo):
    """O botao esta numa janela bloqueada por outra (modal) aberta na frente: o robo nao clica."""


class ParadaManual(ErroRobo):
    """O robo parou de proposito, deixando a tela pronta para o usuario terminar (nao e falha)."""


def pn_que_ja_existe(texto: str) -> str:
    """PN da caixa "This part number already exists: <PN>" do SmarTeam (maiusculo), ou vazio se o texto nao for esse."""
    achado = re.search(r"already exists:\s*(\S+)", texto or "", re.IGNORECASE)
    return achado.group(1).strip(".,;'\"").upper() if achado else ""


def escapar_teclas(texto: str) -> str:
    """type_keys do pywinauto trata + ^ % ~ ( ) { } como comandos."""
    return "".join("{" + c + "}" if c in "+^%~(){}[]" else c for c in texto)


def campos_do_profile_card(controles: List) -> List:
    """Controles editaveis da ficha, na ordem da tela (Edit e ComboBox de primeiro nivel do quadro de campos)."""
    return [c for c in controles if c.tipo in ("Edit", "ComboBox")]


def achar_campos(campos: List, pn_antigo: str, pn_novo: str, outros: Iterable[str] = ()) -> dict:
    """{'pn': controle, 'projeto': controle ou None, 'drawing': controle ou None, 'eccn': [controles]} a partir dos
    valores e da ordem: versao do CATIA, Project Code e Drawing Code em seguida. 'outros': PNs que a ficha tambem pode
    trazer no Part Number (o gravado no arquivo, diferente do PN do SmarTeam: lote real de 2026-12-09)."""
    aceitos = {p.strip().upper() for p in [pn_antigo, pn_novo] + list(outros) if p and p.strip()}
    pn = [c for c in campos if c.tipo == "Edit" and (c.valor or "").strip().upper() in aceitos]
    if len(pn) != 1:
        raise ErroRobo("Profile Card: achei {} campo(s) com o Part Number {} (esperado 1)".format(
            len(pn), " ou ".join(sorted(aceitos - {pn_novo.strip().upper()}))))
    projeto = drawing = None
    for i, c in enumerate(campos):
        if c.tipo == "Edit" and (c.valor or "").upper().startswith("CATIAV5"):
            if i + 1 < len(campos) and campos[i + 1].tipo == "Edit":
                projeto = campos[i + 1]
                if i + 2 < len(campos) and campos[i + 2].tipo == "Edit" and campos[i + 2].classe == "TNewMaskEdit" \
                        and campos[i + 2] is not pn[0]:
                    drawing = campos[i + 2]
            break
    return {"pn": pn[0], "projeto": projeto, "drawing": drawing, "eccn": achar_eccns(campos)}


FASES = ("PRODUCTION RELEASE", "PRELIMINARY DESIGN", "UNVALIDATED RELEASE")


def achar_eccns(campos: List) -> List:
    """Teste de clique do usuario (espiao de 2026-12-01, com a ficha preenchida a mao): no quadro de campos as listas
    (SMTLookupCombo) vem na ordem [ECCN Doc, ECCN Prod Matl, ..., Phase ("Production Release"), outra]. O usuario
    escreveu EAR99 na lista logo antes da Phase (ECCN Prod Matl, a obrigatoria do erro 00042) e o OK passou.
    Devolve [ECCN Prod Matl, ECCN Doc]: as listas antes da Phase, da mais perto para a mais longe. Sem a Phase
    reconhecida pelo valor, a mesma ordem pela posicao na lista: [2a, 1a]."""
    listas = [c for c in campos if c.tipo == "ComboBox" and c.classe == "SMTLookupCombo"]
    fase = [i for i, c in enumerate(listas) if (c.valor or "").strip().upper() in FASES]
    if fase:
        antes = listas[:fase[0]][::-1]
        if not antes:
            raise ErroRobo("Profile Card: nenhuma lista antes da Phase (esperava ECCN Prod Matl e ECCN Doc)")
        return antes[:2]
    if len(listas) < 2:
        raise ErroRobo("Profile Card: esperava pelo menos 2 listas (ECCN), achei {}".format(len(listas)))
    return [listas[1], listas[0]]


def descrever_listas(campos: List) -> str:
    """Resumo das listas (SMTLookupCombo) da ficha para o log: valor lido e posicao. 7o teste real: o robo achou
    so 1 ECCN (caiu na regra da ordem) e o log nao dizia por que."""
    listas = [c for c in campos if c.tipo == "ComboBox" and c.classe == "SMTLookupCombo"]
    partes = ["{}: valor {!r} posicao {}".format(i, c.valor or "", getattr(c, "retangulo", None))
              for i, c in enumerate(listas, 1)]
    return "{} lista(s) na ficha [{}]".format(len(listas), "; ".join(partes))


def codigo_de_projeto(pn_novo: str, config: Config) -> str:
    """Project Code quando o campo vem vazio: as N primeiras letras do PN (visto no espiao: H245212-519 -> H24)."""
    n = int(config.get("ROBO_PROJECT_CODE_LETRAS", "3"))
    return pn_novo.strip()[:n] if n > 0 else ""


class Robo(object):
    """Passos do robo sobre uma 'tela' (pywinauto de verdade ou falsa nos testes)."""

    def __init__(self, tela, config: Config, anotar: Callable[[str], None] = print,
                 checkin_feito: Optional[Callable[[], bool]] = None,
                 depois_do_save_as: Optional[Callable[[], str]] = None, vigiar: Optional[Callable[[], str]] = None,
                 drawing_code: str = "", drawing_code_afetado: Optional[str] = None, memoria: Optional[Any] = None,
                 pn_do_arquivo: str = "", posicoes: Optional[Callable[[str], str]] = None, project_code: str = ""):
        self.tela, self.config, self.anotar = tela, config, anotar
        # posicoes(momento): o ciclo confere a posicao de todas as pecas da montagem nova "antes do check-in" (devolve
        # ao lugar o que saiu) e "depois do check-in" (o que saiu e erro). Usuario, 2026-12-09: uma peca foi parar longe.
        self.posicoes = posicoes
        # Project Code da planilha do lote (usuario, 2026-12-09: "pode ser o da planilha"); vazio = regra antiga.
        self.project_code = (project_code or "").strip()
        # Part Number gravado no arquivo do liberado (lido pelo ciclo). A caixa "already exists" antes do Profile Card e
        # a ficha trazem esse nome, que pode diferir do PN do SmarTeam (lote real de 2026-12-09).
        self.pn_do_arquivo = (pn_do_arquivo or "").strip()
        # O que o robo aprendeu da tela e vale para as proximas execucoes (ex.: linha da busca no Search Editor).
        self.memoria = memoria if memoria is not None else MemoriaRobo(config)
        # Drawing Code: o da planilha do lote (vazio = fica o que a ficha trouxer) e o do afetado no banco (None = nao
        # lido), para conferir que o campo achado e mesmo o Drawing Code antes de escrever nele.
        self.drawing_code, self.drawing_code_afetado = (drawing_code or "").strip(), drawing_code_afetado
        # depois_do_save_as: confere que o documento ativo e o novo e poe PN e ECCN nele (ciclo). vigiar: texto do
        # alerta se a arvore do liberado mudou desde a foto de antes (lote), vazio se esta igual.
        self.depois_do_save_as, self.vigiar = depois_do_save_as, vigiar
        # Pergunta ao banco se o documento novo ja esta Checked In (STATE 1). Teste 11 real (2026-12-05): a janela do
        # check-in abre DENTRO do SmarTeam (filha da area de trabalho, sem titulo para o UIA), o robo nao a acha;
        # o usuario clica e o robo segue quando o banco mostrar o check-in feito.
        self.checkin_feito = checkin_feito
        self.espera = float(config.get("ROBO_ESPERA_SEGUNDOS", "60"))
        self.arquivo_tela = ""   # robo_falha.txt ja gravado nesta execucao (nao grava de novo)
        self.avisos: List[str] = []   # textos das caixas de erro fechadas durante a gravacao
        self.pns_da_montagem: set = set()   # PN afetado e PN novo da montagem em andamento (maiusculos)
        self.recriar_pendentes: set = set()   # componentes com OK na caixa "already exists" e ficha ainda nao fechada
        # Procura rapida no trecho Save As -> Profile Card (log real de 2026-12-08: menu -> Configuration Manager 10-16 s,
        # OK da caixa -> ficha 12-18 s): janela procurada por titulo/classe so pelo Windows (EnumWindows), sem a
        # varredura da automacao (UIA) em toda olhada. ROBO_PROCURA_RAPIDA=NAO volta ao jeito antigo.
        self.procura_rapida = (config.get("ROBO_PROCURA_RAPIDA", "SIM") or "SIM").strip().upper() != "NAO"
        if hasattr(tela, "intervalo_uia"):
            tela.intervalo_uia = float(config.get("ROBO_INTERVALO_UIA", "15"))
        if hasattr(tela, "espera_menu"):
            tela.espera_menu = float(config.get("ROBO_ESPERA_MENU", "10"))
        self._ficha_vista: Optional[float] = None   # quando o robo viu o Profile Card (so para o log de tempo)

    def _passo(self, texto: str) -> None:
        log.info("ROBO | %s", texto)
        self.anotar("  robo: " + texto)

    # ------------------------------------------------------------ 0. troca de componente pelo SmarTeam

    def trocar_componentes(self, trocas: List[TrocaRobo]) -> None:
        for i, troca in enumerate(trocas, 1):
            self._trocar(troca, i, len(trocas))

    def _limite_usuario(self) -> float:
        return float(self.config.get("ROBO_ESPERA_USUARIO", "300"))

    def _trocar(self, t: TrocaRobo, i: int, n: int) -> None:
        self._passo("troca {}/{}: {} -> {} pelo SmarTeam (Replace Component, como voce faz)".format(i, n, t.de, t.para))
        trazer = getattr(self.tela, "trazer_catia", None)
        if trazer is not None:
            trazer()
        try:
            self._no_catia(t.iniciar, "antes da troca {} -> {}".format(t.de, t.para))
        except Exception as e:
            raise ErroRobo("troca {} -> {}: nao consegui selecionar o componente e abrir o Replace Component no CATIA: "
                           "{}".format(t.de, t.para, e))
        browse = self._janela_browse(t)
        self._passo("janela Browse: clicando SmarTeam (procurar no banco)")
        self.tela.clicar(browse, "SmarTeamDocSelector", por_mensagem=True)
        dialogo = self.tela.esperar(classe="TfrmOpenDialog", titulo="Replace a Component", segundos=self.espera)
        self._buscar_pn(dialogo, t.para)
        self._escolher_linha(dialogo, t)
        self._impactos()
        self._passo("troca conferida no CATIA: {}".format(t.conferir()))

    def _janela_browse(self, t: TrocaRobo):
        """Depois do Replace Component o CATIA abre "File Selection" (arquivo do disco); o usuario fecha e aparece a
        janela "Browse" com o botao SmarTeam. Sem nada em ROBO_ESPERA_REPLACE s: pede o Replace ao usuario."""
        livre = getattr(self.tela, "livre", None)

        def procurar():
            selecao = self.tela.esperar(titulo="File Selection", segundos=0.5, obrigatoria=False)
            if selecao is not None:
                self._passo("janela File Selection (arquivo do disco): fechando, como voce faz, para usar o SmarTeam")
                self.tela.fechar_janela(selecao)
                if self.tela.aberta(selecao, 2):
                    self._passo("a File Selection nao fechou; tento de novo (nao clico na Browse com ela aberta)")
                return None
            browse = self.tela.esperar(titulo="Browse", segundos=0.5, obrigatoria=False)
            if browse is None or not self.tela.tem(browse, "SmarTeamDocSelector"):
                return None
            # 2026-12-05: a File Selection abriu por cima da Browse logo depois de a Browse aparecer, e o clique no
            # botao SmarTeam caiu na File Selection (pasta START_UP). A Browse so serve sem a File Selection na tela,
            # conferido de novo depois de 1 s, e sem janela bloqueando a Browse.
            self.tela.pausa(1)
            if self.tela.esperar(titulo="File Selection", segundos=0.5, obrigatoria=False) is not None:
                return None
            if livre is not None and not livre(browse):
                self._passo("a janela Browse esta bloqueada por outra janela; espero")
                return None
            return browse

        for _ in range(max(1, int(float(self.config.get("ROBO_ESPERA_REPLACE", "20"))))):
            achada = procurar()
            if achada is not None:
                return achada
        limite = self._limite_usuario()
        self._passo("FALTA VOCE: o Replace Component nao abriu. Na arvore do CATIA: botao direito em {} > Components > "
                    "Replace Component... Eu sigo sozinho quando a janela abrir (espero ate {:.0f} s).".format(t.de, limite))
        for _ in range(max(1, int(limite))):
            achada = procurar()
            if achada is not None:
                return achada
        raise ParadaManual("o Replace Component de {} nao abriu em {:.0f} s".format(t.de, limite))

    def _buscar_pn(self, dialogo, pn: str) -> None:
        self._passo("Replace a Component: Find Object")
        self.tela.clicar(dialogo, "Find Object", por_mensagem=True)
        self._buscar_no_editor(pn)

    def _buscar_no_editor(self, pn: str) -> None:
        """Search Editor (aberto pelo Find Object) -> busca All Documents -> Part Number -> Run."""
        editor = self.tela.esperar(classe="TfrmSearchEditor", titulo="Search Editor", segundos=self.espera)
        busca = self._abrir_busca(editor)
        edits = [c for c in self.tela.campos(busca)
                 if c.tipo == "Edit" and c.classe == "TNewMaskEdit" and getattr(c, "retangulo", None)]
        if not edits:
            raise ErroRobo("Search by Attribute sem campos de texto (esperava o Part Number em cima)")
        campo = min(edits, key=lambda c: (c.retangulo[1], c.retangulo[0]))   # Part Number e o campo de cima
        self.tela.digitar(campo, pn)
        lido = (self.tela.valor(campo) or "").strip()
        if lido.upper() != pn.strip().upper():
            raise ErroRobo("Search by Attribute: o Part Number ficou {!r} (esperado {}); nao cliquei Run".format(lido, pn))
        self._passo("Search by Attribute: Part Number = {}, clicando Run".format(lido))
        self.tela.clicar(busca, "Run", por_mensagem=True)
        for _ in range(max(1, int(self.espera))):
            if not self.tela.aberta(busca, 1):
                break
        else:
            raise ErroRobo("a busca do SmarTeam (Search by Attribute) nao fechou depois do Run")
        if self.tela.aberta(editor, 0.5) and self.tela.tem(editor, "Close"):
            self.tela.clicar(editor, "Close", por_mensagem=True)

    def _abrir_busca(self, editor):
        """Search Editor: a busca que o usuario usa ("All Documents", ROBO_BUSCA_SMARTEAM) aberta com Modify. A lista
        de buscas nao aparece para o robo: confere pelo titulo da janela que abre ("Search by Attribute - All
        Documents"). Se a selecionada for outra, fecha sem mudar nada e desce uma linha (tecla so com o foco conferido
        na lista). Nao achou: pede ao usuario."""
        alvo = self.config.get("ROBO_BUSCA_SMARTEAM", "All Documents")

        def nome_da_busca(janela) -> str:
            """O que vem depois de " - " no titulo ("Search by Attribute - All Documents" -> "ALL DOCUMENTS"), sem
            diferenca de espaco ou maiuscula; "" enquanto o SmarTeam nao completou o titulo."""
            texto = " ".join((self._titulo_atual(janela) or "").split())
            if " - " not in texto:
                return ""
            return texto.split(" - ", 1)[1].strip(" *.:").upper()

        def certo(janela) -> bool:
            if janela is None:
                return False
            # Testes reais de 2026-12-05: a busca certa foi fechada como "outra" (2 vezes, mesmo relendo o titulo por
            # 3 s). O titulo chega depois da janela: espera o titulo completo (ate ROBO_ESPERA_TITULO s) e so entao
            # decide; titulo completo de outra busca: decide na hora.
            for _ in range(max(1, int(float(self.config.get("ROBO_ESPERA_TITULO", "15")))) + 1):
                nome = nome_da_busca(janela)
                if nome:
                    return nome == " ".join(alvo.split()).upper()
                self.tela.pausa(1)
            return False

        def modificar():
            """(janela da busca ou None, e a certa?, clicou Modify?)"""
            if not self._habilitado(editor, "Modify"):
                self._passo("Search Editor: Modify desabilitado (nenhuma busca selecionada na lista)")
                return None, False, False
            self.tela.clicar(editor, "Modify", por_mensagem=True)
            janela = self.tela.esperar(classe="TfrmSearchDetails", segundos=10, obrigatoria=False)
            e_a_certa = certo(janela)
            self._passo("busca aberta: {!r} (procuro '{}')".format(
                self._titulo_atual(janela) if janela is not None else None, alvo))
            return janela, e_a_certa, True

        chave = "linha da busca " + " ".join(alvo.split()).upper()

        def ir_para(linha: int) -> bool:
            """1a linha da lista e depois 'linha' setas para baixo (tecla so com o foco conferido na lista)."""
            if not self._primeira_linha(editor, "Modify"):
                return False
            for _ in range(linha):
                if not self._descer(editor, "Modify"):
                    return False
            return True

        # Lote real de 2026-12-08 (foto): o robo abria as buscas uma por uma (All CATIA Documents duas vezes, Reporting
        # Tools...) ate chegar na All Documents, ~8 s cada. A lista nao aparece para o robo, mas a linha nao muda:
        # guarda a linha em que achou e, da proxima vez, vai direto nela. O titulo da janela continua conferido.
        lembrada = self.memoria.ler(chave)
        if isinstance(lembrada, int) and lembrada >= 0:
            if ir_para(lembrada):
                busca, e_a_certa, clicou = modificar()
                if e_a_certa:
                    self._passo("Search Editor: '{}' direto na linha {} (lembrada)".format(alvo, lembrada + 1))
                    return busca
                self._passo("Search Editor: a linha lembrada ({}) nao e mais '{}'; procuro de novo".format(
                    lembrada + 1, alvo))
                if busca is not None and not self._fechar_busca(busca):
                    busca, clicou = None, False   # nao fechou: cai no pedido ao usuario
                    lembrada = None
            primeira = None
        else:
            # Sem linha lembrada: 1o a que ja esta selecionada (o SmarTeam costuma lembrar a ultima usada).
            primeira = modificar()
            busca, e_a_certa, clicou = primeira
            if e_a_certa:
                return busca
        na_lista = False
        if primeira is None or (busca is None and not clicou) or (busca is not None and self._fechar_busca(busca)):
            na_lista = self._primeira_linha(editor, "Modify")
        if na_lista:
            for linha in range(int(self.config.get("ROBO_BUSCAS_MAX", "15"))):
                busca, e_a_certa, clicou = modificar()
                if e_a_certa:
                    self.memoria.gravar(chave, linha)
                    return busca
                if busca is None or not self._fechar_busca(busca):
                    break
                if not self._descer(editor, "Modify"):
                    break
        limite = self._limite_usuario()
        self._passo("FALTA VOCE: no Search Editor escolha '{}' e clique Modify (feche antes outra busca que estiver "
                    "aberta). Eu sigo sozinho (espero ate {:.0f} s).".format(alvo, limite))
        for _ in range(max(1, int(limite))):
            busca = self.tela.esperar(classe="TfrmSearchDetails", segundos=1, obrigatoria=False)
            if certo(busca):
                return busca
        raise ParadaManual("a busca '{}' nao foi aberta em {:.0f} s".format(alvo, limite))

    def _fechar_busca(self, busca) -> bool:
        if self.tela.tem(busca, "Close"):
            self.tela.clicar(busca, "Close", por_mensagem=True)
        return not self.tela.aberta(busca, 1)

    def _escolher_linha(self, dialogo, t: TrocaRobo) -> None:
        """Lista do resultado (TTDMGrid, nao aparece para o robo). Teste real de 2026-12-05 (foto): o Replace a Component
        ja vem filtrado pela classe do componente trocado ("Class name: CATIA Part") e com a 1a linha selecionada; o
        Show Profile Card abre a ficha numa janela do SmarTeam ("<ID>: Documents"), nao na janela que o robo esperava,
        e o robo voltava sem escolher. Agora: Class name = classe do componente, o banco tem 1 so documento dessa
        classe com o PN buscado e Ok habilitado -> Ok. Depois o CATIA confere a troca (PN novo na instancia, posicao).
        Qualquer duvida: pede ao usuario e segue quando ele clicar Ok.
        Lote real de 2026-12-10: a 1a linha era o desenho do mesmo PN ("Class name: CATIA Drawing"; a lista vem por ID
        e o desenho vem antes do part) e o robo pediu ao usuario. Agora desce linha a linha (ate ROBO_LINHAS_MAX),
        relendo o Class name, ate a classe do componente; nao chegou: pede ao usuario como antes."""
        desceu = False
        if t.classe and t.documentos == 1 and not self._classe_na_janela(dialogo, t):
            desceu = self._descer_ate_a_classe(dialogo, t)
        motivo = self._por_que_nao_escolho(dialogo, t, pode_subir=not desceu)
        if not motivo:
            self._passo("Replace a Component: Class name {}, 1 documento {} {} no banco, linha selecionada; clicando "
                        "Ok".format(t.classe, t.classe, t.para))
            self.tela.clicar(dialogo, "Ok", por_mensagem=True)
            return
        self._passo("nao escolho a linha sozinho: " + motivo)
        limite = self._limite_usuario()
        self._passo("FALTA VOCE: na janela Replace a Component clique na linha {} {} e em Ok. Eu sigo sozinho (espero "
                    "ate {:.0f} s).".format(t.classe or "do 3D", t.para, limite))
        for _ in range(max(1, int(limite))):
            if not self.tela.aberta(dialogo, 1):
                return
        raise ParadaManual("a linha de {} nao foi escolhida em {:.0f} s (Replace a Component aberto)".format(t.para, limite))

    def _classes_na_janela(self, dialogo) -> List[str]:
        ler = getattr(self.tela, "combos", None)
        return [(c.valor or "").strip() for c in ler(dialogo)] if ler is not None else []

    def _classe_na_janela(self, dialogo, t: TrocaRobo) -> bool:
        return t.classe.upper() in [v.upper() for v in self._classes_na_janela(dialogo)]

    def _descer_ate_a_classe(self, dialogo, t: TrocaRobo) -> bool:
        """Desce na lista do resultado uma linha por vez (tecla so com o foco conferido na lista) relendo o Class name.
        True se chegou na classe do componente. Nao clica nada."""
        antes = ", ".join(repr(v) for v in self._classes_na_janela(dialogo)) or "nenhuma"
        n = int(self.config.get("ROBO_LINHAS_MAX", "10"))
        for i in range(1, n + 1):
            if not self.tela.teclar_no_controle(dialogo, "TTDMGrid", "{DOWN}"):
                self._passo("Replace a Component: nao consegui descer na lista (foco nao ficou na lista)")
                return False
            if self._classe_na_janela(dialogo, t):
                self._passo("Replace a Component: Class name era {}; desci {} linha(s) ate {}".format(antes, i, t.classe))
                return True
        self._passo("Replace a Component: desci {} linhas e o Class name nao chegou em {} (era {})".format(
            n, t.classe, antes))
        return False

    def _por_que_nao_escolho(self, dialogo, t: TrocaRobo, pode_subir: bool = True) -> str:
        """'' se a linha selecionada e com certeza a do componente; senao o motivo (vai para o log).
        pode_subir=False: a linha ja foi escolhida descendo; nao volta para a 1a."""
        if not t.classe:
            return "classe do componente desconhecida (extensao do arquivo)"
        valores = self._classes_na_janela(dialogo)
        if t.classe.upper() not in [v.upper() for v in valores]:
            return "o Class name da janela nao e {} (listas lidas: {})".format(
                t.classe, ", ".join(repr(v) for v in valores) or "nenhuma")
        if t.documentos is None:
            return "o banco nao informou quantos documentos {} tem o PN {}".format(t.classe, t.para)
        if t.documentos != 1:
            return "o banco tem {} documentos {} com o PN {}: nao sei qual linha".format(t.documentos, t.classe, t.para)
        if not self._habilitado(dialogo, "Ok") and (not pode_subir or not self._primeira_linha(dialogo, "Ok")):
            return "Ok desabilitado (nenhuma linha selecionada)"
        return ""

    def _habilitado(self, janela, botao: str) -> bool:
        ver = getattr(self.tela, "habilitado", None)
        return True if ver is None else bool(ver(janela, botao))

    def _titulo_atual(self, janela) -> str:
        ler = getattr(self.tela, "titulo_atual", None)
        return ler(janela) if ler is not None else janela.titulo

    def _primeira_linha(self, janela, botao: str) -> bool:
        """Vai para a 1a linha da lista (TTDMGrid) e confere que o botao que depende da linha ficou habilitado.
        Teste real de 2026-12-05: depois de Ctrl+Home na lista, Modify e Show Profile Card ficaram desabilitados (o
        "falhou ()" do log e o ElementNotEnabled do pywinauto): Ctrl+Home tira a selecao. Agora seta para cima; se o
        botao continuar desabilitado, desce e volta uma linha. Tecla so com o foco conferido na lista."""
        n = int(self.config.get("ROBO_LINHAS_MAX", "10")) + int(self.config.get("ROBO_BUSCAS_MAX", "15"))
        if not self.tela.teclar_no_controle(janela, "TTDMGrid", "{UP %d}" % n):
            return False
        if self._habilitado(janela, botao):
            return True
        if (self.tela.teclar_no_controle(janela, "TTDMGrid", "{DOWN}") and
                self.tela.teclar_no_controle(janela, "TTDMGrid", "{UP}") and self._habilitado(janela, botao)):
            return True
        self._passo("{}: '{}' continua desabilitado depois de ir para a 1a linha pelo teclado".format(janela.titulo,
                                                                                                    botao))
        return False

    def _descer(self, janela, botao: str) -> bool:
        """Desce uma linha na lista e confere que o botao que depende da linha continua habilitado."""
        if not self.tela.teclar_no_controle(janela, "TTDMGrid", "{DOWN}"):
            return False
        if self._habilitado(janela, botao):
            return True
        self._passo("{}: '{}' ficou desabilitado depois de descer na lista".format(janela.titulo, botao))
        return False

    def _impactos(self) -> None:
        """Depois do Ok do Replace a Component: Copy File do componente que entra e a janela "Impacts On Replace" (OK =
        todas as instancias). No Copy File o SmarTeam pode mostrar o relatorio de operacoes (foto de 2026-12-05,
        frequente nas trocas: Warning 00373 de peca de norma); o usuario clica Continue e a troca segue. O robo faz
        igual, antes e logo depois do Impacts. A troca e conferida no CATIA em seguida (PN e posicao)."""
        for _ in range(max(1, int(self.espera * 2))):
            if self._relatorio_de_operacoes("no Copy File da troca", continuar=True):
                continue
            janela = self.tela.esperar(titulo="Impacts On Replace", segundos=0.5, obrigatoria=False)
            if janela is not None:
                self._passo("Impacts On Replace: OK (todas as instancias, como voce faz)")
                self._clicar_ate_fechar(janela, "OK")
                break
            self.tela.pausa(0.5)
        else:
            self._passo("a janela Impacts On Replace nao apareceu; confiro a troca no CATIA")
        for _ in range(max(1, int(float(self.config.get("ROBO_ESPERA_RELATORIO", "5"))))):
            if not self._relatorio_de_operacoes("depois do Impacts On Replace", continuar=True):
                self.tela.pausa(1)

    def _olhar(self, **kw):
        """Olhada do trecho Save As -> Profile Card. Com a procura rapida, janela procurada por titulo ou classe vai
        so pelo Windows (TelaPywinauto.esperar rapido=True); janela procurada pelo id da automacao (ErrorForm) segue
        como sempre, porque so a automacao a acha."""
        if self.procura_rapida and not kw.get("ident"):
            kw["rapido"] = True
        return self.tela.esperar(**kw)

    def _relatorio_de_operacoes(self, momento: str, continuar: bool, rapido: bool = False) -> bool:
        """Relatorio do SmarTeam (RELATORIO_SMARTEAM) na tela? Anota o texto e os controles no log. continuar=True (so na
        troca, onde o usuario clica Continue): clica Continue e devolve True. continuar=False (Save As, gravacao,
        check-in: ainda nao visto ali): para com a janela aberta para o usuario ver, sem clicar nada. rapido=True: so
        no trecho Save As -> Profile Card (_olhar)."""
        procurar = self._olhar if rapido else self.tela.esperar
        janela = procurar(titulo_comeca=RELATORIO_SMARTEAM, segundos=0.3, obrigatoria=False)
        if janela is None:
            return False
        try:
            texto = " | ".join(t for t in self.tela.textos(janela) if t.strip()) or "(texto da lista nao lido)"
        except Exception as e:   # so leitura para o log: nunca impede a decisao
            texto = "(nao li o texto: {})".format(e)
        self._registrar_janela(janela, "relatorio do SmarTeam " + momento)
        if not continuar:
            raise ErroRobo("o SmarTeam mostrou o relatorio de operacoes {} (janela deixada aberta para voce ver; me mande "
                           "uma foto): {}".format(momento, texto))
        if not self.tela.tem(janela, "Continue"):
            raise ErroRobo("relatorio do SmarTeam {} sem o botao Continue (janela deixada aberta): {}".format(
                momento, texto))
        self.avisos.append("relatorio {}: {}".format(momento, texto))
        self._passo("relatorio do SmarTeam {}: {} | clicando Continue (como voce faz)".format(momento, texto))
        self._clicar_ate_fechar(janela, "Continue")
        if self.tela.aberta(janela, 1) and self.tela.tem(janela, "Continue"):
            raise ErroRobo("o relatorio do SmarTeam {} nao fechou com Continue".format(momento))
        return True

    def _clicar_ate_fechar(self, janela, botao: str) -> None:
        """Clique pelo Windows e espera a janela fechar (ate 3 s). So se ela continuar aberta COM o botao: clique de
        mouse (conferido). Botao que sumiu = a janela fechou. Teste real de 2026-12-05: o OK pelo Windows fechou a caixa
        "Error" e abriu o Profile Card, mas o robo foi dar o 2o clique, nao achou o botao e parou com erro."""
        self.tela.clicar(janela, botao, por_mensagem=True)
        for _ in range(3):
            if not self.tela.aberta(janela, 1):
                return
        if not self.tela.tem(janela, botao):
            return
        try:
            self.tela.clicar(janela, botao)
        except ErroRobo:
            if self.tela.tem(janela, botao) and self.tela.aberta(janela, 0.5):
                raise

    # ------------------------------------------------------------ abrir o liberado pelo SmarTeam

    def abrir_liberado(self, pn: str, rev: str, classe: str) -> None:
        """Abre o liberado como o usuario faz (pedido de 2026-12-11; espiao da abertura do mesmo dia): no SmarTeam, Find
        Object -> Search Editor -> All Documents -> Part Number -> Run -> janela de resultado ("Documents") -> linha do
        documento (a ficha ao lado mostra o PN, a revisao e "Released") -> botao direito (Shift+F10 com o foco conferido
        na lista) -> File Operation > Open For > read-only -> janela "Copy File: <classe>" -> OK. Linha que nao e a
        certa: desce (ate ROBO_LINHAS_MAX). Copy File de outra classe (ex.: o desenho do mesmo PN): Cancel e desce.
        Nada e gravado no banco: e a abertura somente leitura do usuario. Qualquer passo que falhar: ErroRobo (o ciclo
        pede a abertura ao usuario, como antes)."""
        if not classe:
            raise ErroRobo("classe do documento desconhecida: nao sei qual linha abrir")
        principal = self.tela.esperar(classe="TSmarTeamMainForm", segundos=10, obrigatoria=False)
        if principal is None:
            raise ErroRobo("a janela principal do SmarTeam nao esta aberta")
        self.tela.trazer_para_frente(principal)
        botao = self.tela.nome_que_comeca(principal, "tbarbtnFindObject")
        if not botao:
            raise ErroRobo("botao Find Object (tbarbtnFindObject) nao encontrado na barra do SmarTeam")
        antes = set(self.tela.resultados(principal))
        self._passo("SmarTeam: Find Object para abrir {} rev {} ({}), como voce faz".format(pn, rev, classe))
        self.tela.clicar(principal, botao, por_mensagem=True)
        self._buscar_no_editor(pn)
        resultado = self._janela_de_resultado(principal, antes)
        self._abrir_da_lista(resultado, pn, rev, classe)

    def _janela_de_resultado(self, principal, antes: set):
        """Janela de resultado da busca: a filha nova da area de trabalho do SmarTeam depois do Run."""
        for _ in range(max(1, int(self.espera))):
            novas = [h for h in self.tela.resultados(principal) if h not in antes]
            if novas:
                janela = self.tela.janela_de_resultado(novas[-1])
                self._passo("resultado da busca: janela {!r}".format(janela.titulo))
                return janela
            self.tela.pausa(1)
        raise ErroRobo("depois do Run nao apareceu janela nova de resultado no SmarTeam em {:.0f} s".format(self.espera))

    def _linha_certa(self, campos: List, pn: str, rev: str) -> str:
        """"" se a ficha ao lado da lista (linha selecionada) for do PN, na revisao, Released e de documento CATIA;
        senao o que faltou."""
        maiusculos = {(c.valor or "").strip().upper() for c in campos}
        faltam = []
        if pn.strip().upper() not in maiusculos:
            faltam.append("PN " + pn)
        if rev and rev.strip().upper() not in maiusculos:
            faltam.append("revisao " + rev)
        if "RELEASED" not in maiusculos:
            faltam.append("State Released")
        if not any(v.startswith("CATIAV5") for v in maiusculos):
            faltam.append("versao do CATIA (documento CATIA)")
        return ", ".join(faltam)

    @staticmethod
    def _formato_da_ficha(campos: List) -> str:
        """Formato da ficha ao lado da lista: a sequencia dos tipos de campo, sem os valores. Cada classe do SmarTeam
        tem a sua ficha (espiao de 2026-12-11: a do CATIA Product e a do CATIA Part tem campos em ordem diferente), entao
        o formato diz se a linha e o 3D ou o desenho do mesmo PN antes de abrir."""
        import hashlib
        texto = "|".join("{}:{}".format(c.tipo, c.classe) for c in campos)
        return hashlib.md5(texto.encode("utf-8")).hexdigest()[:12]

    def _classes_do_formato(self, formato: str) -> List[str]:
        lido = self.memoria.ler("classe da ficha " + formato)
        return [str(c) for c in lido] if isinstance(lido, list) else []

    def _aprender_formato(self, formato: str, classe_lida: str) -> None:
        """Guarda na memoria do robo a classe que a Copy File mostrou para esse formato de ficha. Formato visto com
        mais de uma classe fica ambiguo: o robo volta a conferir pela Copy File."""
        classes = self._classes_do_formato(formato)
        if classe_lida and classe_lida not in classes:
            self.memoria.gravar("classe da ficha " + formato, classes + [classe_lida])
        formatos = self._formatos_da_classe(classe_lida)
        if classe_lida and formato not in formatos:
            self.memoria.gravar("formatos de ficha de " + classe_lida, formatos + [formato])

    def _formatos_da_classe(self, classe: str) -> List[str]:
        lido = self.memoria.ler("formatos de ficha de " + classe) if classe else None
        return [str(f) for f in lido] if isinstance(lido, list) else []

    def _pular_pela_memoria(self, formato: str, classe: str) -> str:
        """Classe de outra linha pela memoria (pula sem abrir), ou "" (confere pela Copy File). So pula se o formato
        so foi visto com outra classe E o robo ja conhece um formato diferente para a classe procurada: se o 3D e o 2D
        tiverem a mesma ficha, nunca pula o 3D por engano."""
        conhecidas = self._classes_do_formato(formato)
        formatos = self._formatos_da_classe(classe)
        if len(conhecidas) == 1 and conhecidas[0] != classe and formatos and formato not in formatos:
            return conhecidas[0]
        return ""

    def _abrir_da_lista(self, resultado, pn: str, rev: str, classe: str) -> None:
        """Na busca pelo PN vem o 3D e o desenho (2D) do mesmo PN (usuario, 2026-12-11), as vezes PDFs. A linha certa
        e a do PN, revisao e Released; o 3D e separado do desenho pelo formato da ficha (aprendido) ou, sem isso, pelo
        titulo da Copy File ("Copy File: CATIA Drawing" leva Cancel, nada e copiado) e o formato fica aprendido."""
        n = int(self.config.get("ROBO_LINHAS_MAX", "10"))
        vistos = []
        for linha in range(n + 1):
            if linha:
                if not self.tela.teclar_no_controle(resultado, "TTDMGrid", "{DOWN}"):
                    raise ErroRobo("o foco nao ficou na lista do resultado; nao desci")
                self.tela.pausa(1)
            try:
                campos = self.tela.campos(resultado)
            except ErroRobo as e:
                vistos.append("linha {}: ficha nao lida ({})".format(linha + 1, e))
                continue
            falta = self._linha_certa(campos, pn, rev)
            if falta:
                vistos.append("linha {}: falta {}".format(linha + 1, falta))
                continue
            formato = self._formato_da_ficha(campos)
            outra = self._pular_pela_memoria(formato, classe)
            if outra:
                self._passo("linha {}: ficha de {} (formato conhecido), nao e {}; desco".format(
                    linha + 1, outra, classe))
                vistos.append("linha {}: {}".format(linha + 1, outra))
                continue
            lida = self._open_for(resultado, classe)
            self._aprender_formato(formato, lida)
            if lida == classe:
                self._passo("{} rev {} ({}) aberto pelo SmarTeam (linha {} do resultado, Open For > read-only)".format(
                    pn, rev, classe, linha + 1))
                return
            vistos.append("linha {}: {}".format(linha + 1, lida or "Copy File de outra classe"))
        raise ErroRobo("nenhuma linha do resultado e {} rev {} {} Released ({})".format(
            pn, rev, classe, "; ".join(vistos)))

    def _open_for(self, resultado, classe: str) -> str:
        """Botao direito na linha selecionada -> File Operation > Open For > read-only -> Copy File. Devolve a classe
        do titulo da Copy File: = classe, OK clicado; outra, Cancel (nada copiado)."""
        if not self.tela.teclar_no_controle(resultado, "TTDMGrid", "+{F10}"):
            raise ErroRobo("o foco nao ficou na lista do resultado; nao abri o menu do botao direito")
        self.tela.menu_aberto(["File Operation", "Open For", "read"])
        copia = self.tela.esperar(titulo_comeca="Copy File", segundos=self.espera)
        # A Copy File abre procurando os filhos (FrmSplashMovie "Search Children for object ...") com OK desabilitado.
        for _ in range(max(1, int(float(self.config.get("ROBO_ESPERA_COPY_FILE", "300"))))):
            if self.tela.tem(copia, "OK") and self._habilitado(copia, "OK") and \
                    self.tela.esperar(ident="FrmSplashMovie", segundos=0.1, obrigatoria=False) is None:
                break
            self.tela.pausa(1)
        else:
            raise ErroRobo("a janela Copy File nao ficou pronta (OK habilitado); deixada aberta para voce")
        titulo = " ".join((self._titulo_atual(copia) or "").split())
        self._registrar_janela(copia, "Copy File da abertura")
        lida = titulo.split(":", 1)[1].strip() if ":" in titulo else ""
        if lida.upper() != classe.upper():
            self._passo("janela {!r}: nao e {}; Cancel (nada copiado) e vou para a proxima linha".format(titulo, classe))
            self.tela.clicar(copia, "Cancel", por_mensagem=True)
            if self.tela.aberta(copia, 3):
                raise ErroRobo("a janela {!r} nao fechou com Cancel; deixada aberta para voce".format(titulo))
            return lida
        self._passo("janela {!r}: OK (abre somente leitura no CATIA, como voce faz)".format(titulo))
        self.tela.clicar(copia, "OK", por_mensagem=True)
        for _ in range(max(1, int(float(self.config.get("ROBO_ESPERA_COPY_FILE", "300"))))):
            if not self.tela.aberta(copia, 1):
                return classe
        raise ErroRobo("a janela {!r} continua aberta depois do OK".format(titulo))

    # ------------------------------------------------------------ menu do CATIA

    def _menu_catia(self, caminho: List[str], momento: str) -> None:
        """Menu do CATIA so com o CATIA e o SmarTeam livres. Teste real de 2026-12-11: com a montagem aberta pelo
        SmarTeam (Open For), o ciclo achou o documento na frente enquanto o CATIA ainda mostrava "Loading in progress"
        (47/47) e o menu SmarTeam abriu sem o "Save As..." (ou nem abriu): o robo parou."""
        self._esperar_catia_livre(momento)
        self.tela.menu_catia(caminho)

    def _esperar_catia_livre(self, momento: str) -> None:
        """Espera sumirem as janelas de carga do CATIA ("Loading in progress") e de copia do SmarTeam ("Copy File: ...")
        ate ROBO_ESPERA_CARREGAR s (padrao 600) e da ROBO_FOLGA_CARREGAR s (padrao 3) de folga depois. Nao clica em
        nada: so olha. Passou do tempo: para (lote de noite: a montagem vira ERRO, nada gravado)."""
        carregando = getattr(self.tela, "carregando", None)
        if carregando is None:
            return
        limite = float(self.config.get("ROBO_ESPERA_CARREGAR", "600"))
        inicio = time.monotonic()
        vistas: List[str] = []
        while True:
            try:
                agora_vistas = list(carregando())
            except Exception as e:   # olhar nunca derruba o robo
                log.info("ROBO | nao consegui ver se o CATIA esta carregando: %s", e)
                agora_vistas = []
            if not agora_vistas:
                break
            if agora_vistas != vistas:
                self._passo("esperando o CATIA/SmarTeam terminar {} (janela aberta: {})".format(
                    momento, ", ".join(agora_vistas)))
                vistas = agora_vistas
            if time.monotonic() - inicio >= limite:
                raise ErroRobo("o CATIA/SmarTeam nao terminou de carregar em {:.0f} s {} (janela aberta: {}); nada "
                               "foi gravado".format(limite, momento, ", ".join(agora_vistas)))
            self.tela.pausa(1)
        if vistas:
            self._passo("CATIA/SmarTeam livres depois de {:.0f} s; sigo {}".format(time.monotonic() - inicio, momento))
            self.tela.pausa(float(self.config.get("ROBO_FOLGA_CARREGAR", "3")))

    # ------------------------------------------------------------ 1. Save As

    def save_as(self, pn_novo: str) -> None:
        """Save As antes de qualquer mudanca. Se o CATIA perguntar (janela "Save") se continua com documento modificado
        em modo somente leitura: OK, como o usuario faz (2026-12-08), com o texto da janela no log e so com a arvore do
        liberado vigiada (vigiar); sem vigia, ou ROBO_AVISO_SAVE_AS=CANCEL, Cancel e para. O campo File Name (ultimo
        SMTEdit da janela) pode vir vazio: recebe o PN novo."""
        self._passo("menu SmarTeam > Save As...")
        inicio = time.monotonic()
        self._menu_catia(["SmarTeam", "Save As..."], "antes do Save As")
        depois_do_menu = time.monotonic()
        janela = None
        oks_no_aviso = 0
        # Com a procura rapida cada volta leva ~2 s em vez de ~8 s: o numero de voltas sai de ROBO_ESPERA_SAVE_AS
        # (padrao 240 s, o que as 30 voltas lentas davam), para o robo nao desistir antes do que desistia.
        if self.procura_rapida:
            voltas = max(1, int(float(self.config.get("ROBO_ESPERA_SAVE_AS", "240")) / 2))
        else:
            voltas = max(1, int(self.espera / 2))
        for _ in range(voltas):
            self._relatorio_de_operacoes("no Save As", continuar=False, rapido=True)
            aviso = self._olhar(titulo="Save", segundos=1, obrigatoria=False)
            if aviso is not None:
                # Aviso "modified but in read-only mode". 2026-12-05: virou trava (Cancel), porque um Save As com o
                # liberado alterado tirou um componente da arvore dele. Lote real de 2026-12-08: apareceu sem nada
                # alterado pelo ciclo (montagens de baixo ja com Save As e check-in na mesma sessao); o usuario sempre
                # clica OK e da certo. Agora OK, com a arvore do liberado conferida logo depois do Save As (_vigiar).
                self._registrar_janela(aviso, "aviso do CATIA no Save As")
                if self._ok_no_aviso_do_save_as() and oks_no_aviso < 2 and self.tela.tem(aviso, "OK"):
                    oks_no_aviso += 1
                    self._passo("aviso do CATIA no Save As (documento somente leitura modificado): OK, como voce faz; "
                                "a arvore do liberado e conferida depois do Save As")
                    self.avisos.append("aviso do CATIA no Save As (somente leitura modificado): OK")
                    self.tela.clicar(aviso, "OK")
                    # A volta agora e rapida: espera este aviso fechar (ate 3 s) para nao conta-lo de novo como
                    # um 2o aviso (antes a volta lenta dava esse tempo sem querer).
                    for _ in range(3):
                        if not self.tela.aberta(aviso, 1):
                            break
                    continue
                if self.tela.tem(aviso, "Cancel"):
                    self.tela.clicar(aviso, "Cancel")
                motivo = ("sem a vigia da arvore do liberado" if self.vigiar is None and self._ok_configurado()
                          else "ROBO_AVISO_SAVE_AS=CANCEL" if not self._ok_configurado()
                          else "o aviso voltou depois de 2 OK")
                raise ErroRobo("o CATIA avisou que o documento liberado esta modificado na sessao: cliquei Cancel e "
                               "parei sem Save As (nada gravado; {})".format(motivo))
            janela = self._olhar(classe="TfrmSaveAsDialog", segundos=1, obrigatoria=False)
            if janela is not None:
                break
        if janela is None:
            raise ErroRobo("a janela Configuration Manager (Save As) nao abriu")
        log.info("ROBO | tempo: menu Save As %.1f s; Configuration Manager visto %.1f s depois do menu%s",
                 depois_do_menu - inicio, time.monotonic() - depois_do_menu,
                 " (procura rapida)" if self.procura_rapida else "")
        edits = self.tela.campos_classe(janela, "SMTEdit")
        if not edits:
            raise ErroRobo("Configuration Manager sem o campo File Name")
        nome = edits[-1]
        if (self.tela.valor(nome) or "").strip().upper() != pn_novo.strip().upper():
            try:
                self.tela.digitar(nome, pn_novo)
            except Exception as e:
                self._passo("File Name: digitar no campo falhou ({}), vou pelo teclado".format(e))
        if (self.tela.valor(nome) or "").strip().upper() != pn_novo.strip().upper():
            # 3o teste real: parou aqui. Ao abrir, o cursor ja esta no File Name (espiao): digita no foco.
            self._passo("File Name ainda {!r}: digitando pelo teclado no campo com o cursor".format(self.tela.valor(nome)))
            self.tela.digitar_no_foco(janela, pn_novo)
        lido = (self.tela.valor(nome) or "").strip()
        if lido.upper() != pn_novo.strip().upper():
            raise ErroRobo("File Name ficou {!r} (esperado {}); nao cliquei Save".format(lido, pn_novo))
        antes_do_registro = time.monotonic()
        self._registrar_janela(janela, "Configuration Manager antes do Save")
        log.info("ROBO | tempo: controles do Configuration Manager lidos para o log em %.1f s",
                 time.monotonic() - antes_do_registro)
        self._passo("janela '{}': File Name = {}, clicando Save".format(janela.titulo, lido))
        self.tela.clicar(janela, "Save")

    def _ok_configurado(self) -> bool:
        return (self.config.get("ROBO_AVISO_SAVE_AS", "OK") or "OK").strip().upper() != "CANCEL"

    def _ok_no_aviso_do_save_as(self) -> bool:
        """OK no aviso do CATIA so com a arvore do liberado vigiada: se o Save As mexer nela, o robo para logo depois."""
        return self._ok_configurado() and self.vigiar is not None

    def _registrar_janela(self, janela, motivo: str) -> None:
        """Grava no log todos os controles da janela (tipo, nome, classe, valor), sem clicar em nada. Teste de
        2026-12-03: o Save As tentou criar o componente trocado como documento novo; o que o Configuration Manager
        mostra para cada documento da arvore sai daqui."""
        descrever = getattr(self.tela, "descrever", None)
        if descrever is None:
            return
        try:
            linhas = descrever(janela)
        except Exception as e:   # so registro: nunca atrapalha o robo
            log.info("ROBO | %s: nao li os controles (%s)", motivo, e)
            return
        log.info("ROBO | %s: %d controle(s)", motivo, len(linhas))
        for linha in linhas:
            log.info("ROBO |     %s", linha)

    def esperar_gravacao(self, momento: str = "Save As") -> None:
        """Depois do OK do Profile Card: espera a janela "SmarTeam Save" acabar. Caixa "Error" que aparecer no meio
        tem o texto anotado em self.avisos e e fechada com OK, para nao travar; a de "This part number already exists"
        com um PN que nao e o da montagem leva OK e Esc na ficha do componente (_componente_recriado). Quem diz se a
        montagem ficou certa e a conferencia no banco (componentes da montagem nova)."""
        limite = float(self.config.get("ROBO_ESPERA_GRAVACAO", "600"))
        # Voltas seguidas sem a janela para dar a gravacao por terminada (cada volta ~2 s).
        voltas_quieto = max(3, int(float(self.config.get("ROBO_GRAVACAO_QUIETO", "6")) / 2))
        quieto, viu_gravacao = 0, False
        inicio = time.monotonic()
        for volta in range(max(1, int(limite / 2))):   # cada volta leva uns 2 s (duas consultas e uma pausa)
            self._relatorio_de_operacoes("na gravacao do " + momento, continuar=False)
            self._save_interrompido(momento)
            if self._aviso_de_somente_leitura(momento):
                quieto = 0
                continue
            if momento == "check-in" and self.tela.esperar(titulo_comeca="Check In", segundos=0.3,
                                                          obrigatoria=False) is not None:
                # Teste real de 2026-12-11: a janela do Check In abriu com a "SmarTeam Save" ainda na tela e o robo
                # ficou esperando a gravacao (o usuario clicou OK a mao). A janela do Check In = a gravacao acabou.
                log.info("ROBO | tempo: gravacao do %s %.1f s; janela do Check In aberta (sigo para ela)", momento,
                         time.monotonic() - inicio)
                return
            caixa = self.tela.esperar(titulo="Error", segundos=0.5, obrigatoria=False)
            if caixa is not None:
                self._caixa_na_gravacao(caixa)
                quieto = 0
                continue
            if self.recriar_pendentes:   # ficha do componente que abriu atrasada
                ficha = self.tela.esperar(titulo="Profile Card", segundos=0.3, obrigatoria=False)
                if ficha is not None:
                    self._fechar_ficha_do_componente(ficha)
                    quieto = 0
                    continue
            if self.tela.esperar(titulo="SmarTeam Save", segundos=0.5, obrigatoria=False) is not None:
                if not viu_gravacao:
                    self._passo("SmarTeam gravando (janela SmarTeam Save); esperando terminar")
                viu_gravacao, quieto = True, 0
                self.tela.pausa(1)
                continue
            quieto += 1
            if quieto >= (voltas_quieto if viu_gravacao else 3) and (viu_gravacao or volta >= 5):
                log.info("ROBO | tempo: gravacao do %s %.1f s em %d volta(s); janela SmarTeam Save %s", momento,
                         time.monotonic() - inicio, volta + 1, "vista" if viu_gravacao else "NAO vista (titulo exato)")
                return
            self.tela.pausa(1)
        raise ErroRobo("a gravacao do SmarTeam ({}, janela SmarTeam Save) nao terminou em {:.0f} s (ROBO_ESPERA_"
                       "GRAVACAO)".format(momento, limite))

    def _aviso_de_somente_leitura(self, momento: str) -> bool:
        """Caixa "Save" do CATIA no meio da gravacao do SmarTeam (foto do teste real de 2026-12-11, no check-in):
        "Some links or properties of the following read only document(s) are modified: <componentes> ... there will be
        no risk/impact of going on with the save operation ... Do you want to continue?" (OK/Cancel). A gravacao fica
        parada nela; o usuario clica OK. O robo clica OK so se: o texto for esse (somente leitura + modificado), nenhum
        PN da montagem (afetado, novo, o do arquivo) estiver na lista, e a arvore do liberado estiver vigiada (vigiar;
        ROBO_AVISO_SAVE_AS=CANCEL desliga). Senao para sem clicar, com a caixa aberta para o usuario. True = tratou."""
        aviso = self.tela.esperar(titulo="Save", segundos=0.3, obrigatoria=False)
        if aviso is None:
            return False
        try:
            texto = " ".join(t for t in self.tela.textos(aviso) if t and t.strip())
        except Exception as e:
            texto = ""
            log.info("ROBO | texto da caixa Save nao lido: %s", e)
        self._registrar_janela(aviso, "caixa Save do CATIA na gravacao do " + momento)
        simples = " ".join(texto.lower().split())
        da_montagem = sorted(p for p in self.pns_da_montagem
                             if re.search(r"(?<![A-Z0-9-])" + re.escape(p) + r"(?![A-Z0-9-])", texto.upper()))
        if "read only" not in simples or "modified" not in simples:
            motivo = "texto que nao reconheco ({!r})".format(texto[:300] or "nao lido")
        elif da_montagem:
            motivo = "a lista tem o PN da montagem ({})".format(", ".join(da_montagem))
        elif not self._ok_no_aviso_do_save_as():
            motivo = "sem a vigia da arvore do liberado (ou ROBO_AVISO_SAVE_AS=CANCEL)"
        elif not self.tela.tem(aviso, "OK"):
            motivo = "sem botao OK"
        else:
            motivo = ""
        if motivo:
            raise ErroRobo("o CATIA perguntou na gravacao do {} se continua com documentos somente leitura modificados: "
                           "{}. Nao cliquei; a caixa ficou aberta para voce".format(momento, motivo))
        self._aviso_save_vezes = getattr(self, "_aviso_save_vezes", 0) + 1
        if self._aviso_save_vezes > 3:
            raise ErroRobo("a caixa Save do CATIA voltou {} vezes na gravacao do {}; parei sem clicar".format(
                self._aviso_save_vezes, momento))
        self.avisos.append("caixa Save do CATIA na gravacao do {} (componentes somente leitura com links/propriedades "
                           "modificados): OK".format(momento))
        self._passo("caixa Save do CATIA na gravacao do {}: componentes somente leitura com links/propriedades "
                    "modificados (nao a montagem); OK, como voce faz; a arvore do liberado e conferida depois".format(
                        momento))
        self._clicar_ate_fechar(aviso, "OK")
        return True

    def _caixa_na_gravacao(self, caixa) -> None:
        """Caixa "Error" no meio da gravacao do SmarTeam (Save As ou check-in): controles no log; "already exists" de
        um componente leva OK e Esc na ficha dele (_componente_recriado); outra caixa leva OK e fica nos avisos."""
        texto = " ".join(self.tela.textos(caixa)).strip() or "(sem texto)"
        outro = pn_que_ja_existe(texto)
        if outro and outro not in self.pns_da_montagem:
            self._componente_recriado(caixa, outro, texto)
            return
        self._registrar_janela(caixa, "caixa Error na gravacao")
        self.avisos.append(texto)
        self._passo("caixa de erro durante a gravacao: {} | clicando OK".format(texto))
        if not self.tela.tem(caixa, "OK"):
            raise ErroRobo("caixa de erro sem botao OK durante a gravacao: {}".format(texto))
        self._clicar_ate_fechar(caixa, "OK")

    def _componente_recriado(self, caixa, pn: str, texto: str) -> None:
        """Lote real de 2026-12-08 (fotos, 2 montagens): na gravacao do Save As veio "This part number already exists:
        <componente da arvore que o ciclo nao muda>"; o OK abre o Profile Card DO COMPONENTE com Revision "-.000" (o
        SmarTeam querendo cria-lo de novo). O usuario (mesmo dia): "eu aperto esc, ela some e o processo continua
        tranquilamente". O robo faz igual: OK na caixa e Esc so na ficha conferida (_fechar_ficha_do_componente).
        ROBO_FICHA_COMPONENTE=PARAR: nao clica, deixa a caixa aberta e para."""
        self._registrar_janela(caixa, "caixa do componente que o SmarTeam quer recriar")
        if self.config.get("ROBO_FICHA_COMPONENTE", "ESC").strip().upper() == "PARAR":
            raise ErroRobo("o SmarTeam quer criar de novo o componente {} como documento novo ('{}'). "
                           "ROBO_FICHA_COMPONENTE=PARAR: nao cliquei OK, a caixa ficou aberta para voce".format(pn, texto))
        if not self.tela.tem(caixa, "OK"):
            raise ErroRobo("caixa de erro sem botao OK durante a gravacao: {}".format(texto))
        self.avisos.append(texto)
        self._passo("o SmarTeam quer recriar o componente {} ('{}'): OK na caixa e Esc na ficha dele, como o usuario "
                    "faz".format(pn, texto))
        self._clicar_ate_fechar(caixa, "OK")
        self.recriar_pendentes.add(pn)
        espera = float(self.config.get("ROBO_ESPERA_FICHA_COMPONENTE", "15"))
        ficha = self.tela.esperar(titulo="Profile Card", segundos=espera, obrigatoria=False)
        if ficha is None:
            self._passo("a ficha do componente {} nao abriu em {:.0f} s; sigo esperando a gravacao".format(pn, espera))
            return
        self._fechar_ficha_do_componente(ficha)

    def _fechar_ficha_do_componente(self, ficha) -> None:
        """Esc no Profile Card do componente que o SmarTeam quer recriar. So se a ficha tiver o PN desse componente e
        nenhum PN da montagem (a ficha da montagem nunca leva Esc), e so com o foco do teclado conferido nela. Qualquer
        duvida: para com a ficha aberta."""
        valores = {(c.valor or "").strip().upper() for c in self.tela.campos(ficha)}
        da_montagem = valores & self.pns_da_montagem
        pns = valores & self.recriar_pendentes
        if da_montagem or not pns:
            self._registrar_janela(ficha, "Profile Card inesperado na gravacao")
            raise ErroRobo("Profile Card na gravacao do Save As que nao e do componente que o SmarTeam quer recriar "
                           "({}): nao mexi, ficha deixada aberta para voce".format(
                               "tem o PN da montagem: " + ", ".join(sorted(da_montagem)) if da_montagem else
                               "sem o PN de " + ", ".join(sorted(self.recriar_pendentes))))
        pn = sorted(pns)[0]
        for _ in range(2):
            if not self.tela.teclar_na_janela(ficha, "{ESC}"):
                raise ErroRobo("ficha do componente {}: o foco do teclado nao ficou nela, nao apertei Esc (ficha "
                               "deixada aberta para voce)".format(pn))
            if not self.tela.aberta(ficha, 1):
                self.recriar_pendentes.discard(pn)
                self.avisos.append("Profile Card do componente {} fechado com Esc".format(pn))
                self._passo("Profile Card do componente {} fechado com Esc; a gravacao segue".format(pn))
                return
        raise ErroRobo("ficha do componente {} continua aberta depois de 2 Esc (deixada aberta para voce)".format(pn))

    def _save_interrompido(self, momento: str) -> None:
        """Janela "SmarTeam Save Interrupted" ("Error during Save operation"): a gravacao do SmarTeam falhou. O robo nao
        clica: grava os controles no log e para com a janela aberta (o lote para: janelas_pendentes)."""
        janela = self.tela.esperar(titulo=SAVE_INTERROMPIDO, segundos=0.3, obrigatoria=False)
        if janela is None:
            return
        texto = " ".join(self.tela.textos(janela)).strip() or "(sem texto)"
        self._registrar_janela(janela, SAVE_INTERROMPIDO)
        raise ErroRobo("o SmarTeam interrompeu a gravacao ({}): '{}'. Nao cliquei, a janela ficou aberta para voce. A "
                       "gravacao nao terminou: confira no SmarTeam o que foi criado".format(momento, texto))

    def _gravando(self) -> bool:
        return self.tela.esperar(titulo="SmarTeam Save", segundos=0.3, obrigatoria=False) is not None

    def _esperar_smarteam_livre(self, momento: str) -> None:
        """Lote real de 2026-12-08: a janela "SmarTeam Save" (com a caixa "This part number already exists" de um
        componente) estava na tela enquanto o ciclo mexia no CATIA, e o CATIA recusou ("The method PartNumber failed").
        Antes de mexer no CATIA: se o SmarTeam esta gravando, espera acabar (caixas Error tratadas como na gravacao)."""
        if not self._gravando():
            return
        self._passo("SmarTeam ainda gravando ({}): espero terminar antes de mexer no CATIA".format(momento))
        self.esperar_gravacao()

    def _no_catia(self, acao: Callable[[], Any], momento: str) -> Any:
        """Chamada ao CATIA com o SmarTeam livre. Se falhar e a gravacao do SmarTeam estiver na tela (o CATIA recusa
        enquanto o SmarTeam grava), espera a gravacao e tenta mais uma vez. Outra falha sobe como esta."""
        self._esperar_smarteam_livre(momento)
        try:
            return acao()
        except Exception as e:
            if not self._gravando():
                raise
            self._passo("o CATIA recusou ({}) com o SmarTeam gravando; espero a gravacao e tento de novo".format(e))
            self.esperar_gravacao()
            return acao()

    def tratar_erros(self, aceitar_obrigatorio: bool) -> None:
        """Fecha a janela de erro do SmarTeam se ela aparecer. 'is mandatory' e esperado antes do Profile Card."""
        erro = self.tela.esperar(ident="ErrorForm", segundos=float(self.config.get("ROBO_ESPERA_ERRO", "8")),
                                 obrigatoria=False)
        if erro is None:
            return
        texto = self.tela.texto(erro, "txtLastError")
        self._passo("janela de erro do SmarTeam: {}".format(texto.replace("\r\n", " ")))
        if aceitar_obrigatorio and "mandatory" in texto.lower():
            self.tela.clicar(erro, "btnOK")
            return
        raise ErroRobo("o SmarTeam mostrou erro (janela deixada aberta para voce ver): {}".format(texto))

    def ate_o_profile_card(self, pn_antigo: str) -> None:
        """Do Save do Configuration Manager ate o Profile Card abrir. No caminho podem vir, em qualquer ordem:
          - janela de erro do SmarTeam (ErrorForm) "Attribute ... is mandatory": esperada, OK (espiao de 01/12);
          - caixa "Error" com "This part number already exists: <PN afetado>": normal, o usuario clica OK e o Profile
            Card abre (foto de 2026-12-05; a ficha ainda traz o PN antigo).
        Qualquer outro erro (outro texto, ou "already exists" com outro PN) para o robo com a janela aberta."""
        inicio = time.monotonic()
        limite = inicio + self.espera
        voltas, olhada_erro = 0, 0.0   # para o log: quantas voltas e a olhada mais lenta da janela de erro
        while True:
            voltas += 1
            self._relatorio_de_operacoes("antes do Profile Card", continuar=False, rapido=True)
            antes = time.monotonic()
            erro = self.tela.esperar(ident="ErrorForm", segundos=0.5, obrigatoria=False)
            olhada_erro = max(olhada_erro, time.monotonic() - antes)
            if erro is not None:
                texto = self.tela.texto(erro, "txtLastError") or ""
                self._passo("janela de erro do SmarTeam: {}".format(texto.replace("\r\n", " ")))
                if "mandatory" not in texto.lower():
                    raise ErroRobo("o SmarTeam mostrou erro (janela deixada aberta para voce ver): {}".format(texto))
                self.tela.clicar(erro, "btnOK")
                # A volta agora e rapida: espera a janela de erro fechar (ate 3 s) para nao ve-la de novo enquanto
                # fecha (antes a volta lenta dava esse tempo sem querer).
                for _ in range(3):
                    if not self.tela.aberta(erro, 1):
                        break
                continue
            caixa = self._olhar(titulo="Error", segundos=0.5, obrigatoria=False)
            if caixa is not None:
                texto = " ".join(self.tela.textos(caixa)).strip() or "(sem texto)"
                pn = pn_que_ja_existe(texto)
                aceitos = {p.strip().upper() for p in (pn_antigo, self.pn_do_arquivo) if p and p.strip()}
                if pn not in aceitos or not self.tela.tem(caixa, "OK"):
                    raise ErroRobo("caixa de erro antes do Profile Card que nao e a esperada (deixada aberta para voce "
                                   "ver): {} (esperava o PN afetado {}{})".format(
                                       texto, pn_antigo, " ou o Part Number do arquivo " + self.pn_do_arquivo
                                       if self.pn_do_arquivo else ", e o Part Number do arquivo nao foi lido"))
                self._passo("caixa 'Error' antes do Profile Card: {} (normal, {}) | clicando OK".format(
                    texto, "o PN afetado" if pn == pn_antigo.strip().upper() else
                    "o Part Number gravado no arquivo do liberado"))
                self._clicar_ate_fechar(caixa, "OK")
                continue
            if self._olhar(titulo="Profile Card", segundos=0.5, obrigatoria=False) is not None:
                log.info("ROBO | tempo: Profile Card visto %.1f s depois do Save (%d volta(s); olhada mais lenta da "
                         "janela de erro %.1f s)%s", time.monotonic() - inicio, voltas, olhada_erro,
                         " (procura rapida)" if self.procura_rapida else "")
                self._ficha_vista = time.monotonic()
                return
            if time.monotonic() > limite:
                raise ErroRobo("o Profile Card nao abriu em {:.0f} s depois do Save As".format(self.espera))
            self.tela.pausa(1)

    def profile_card(self, pn_antigo: str, pn_novo: str) -> None:
        janela = self.tela.esperar(titulo="Profile Card", segundos=self.espera)
        # Teste 9 (2026-12-03): a ficha abriu atravessando os dois monitores, com o OK fora da tela.
        self._passo("Profile Card: " + (self.tela.trazer_para_tela(janela) or "posicao nao mudada"))
        campos = campos_do_profile_card(self.tela.campos(janela))
        lida = time.monotonic()
        alvo = achar_campos(campos, pn_antigo, pn_novo, [self.pn_do_arquivo])
        self.tela.digitar(alvo["pn"], pn_novo)
        vista = self._ficha_vista
        if vista is not None:
            log.info("ROBO | tempo: ficha lida %.1f s e PN escrito %.1f s depois de o robo ver a ficha", lida - vista,
                     time.monotonic() - vista)
        pendencias = []   # (pedido ao usuario no imperativo, no infinitivo)
        falta_projeto = self._preencher_project_code(alvo["projeto"], pn_novo)
        if falta_projeto:
            pendencias.append(falta_projeto)
        falta_drawing = self._preencher_drawing_code(alvo.get("drawing"))
        if falta_drawing:
            pendencias.append(falta_drawing)
        eccn = self.config.get("PROFILE_ECCN_TEXTO", "EAR99")
        if not any((c.valor or "").strip().upper() in FASES for c in campos if c.tipo == "ComboBox"):
            self._passo("Phase nao reconhecida pelo valor; ECCN pela ordem das listas: {}".format(
                descrever_listas(campos)))
        for lista in alvo["eccn"]:
            if (self.tela.valor(lista) or "").strip().upper() != eccn.upper():
                antes = len(getattr(self.tela, "motivos_lista", []))
                self.tela.digitar(lista, eccn, lista=True)
                for motivo in getattr(self.tela, "motivos_lista", [])[antes:]:
                    self._passo("lista ECCN: " + motivo)
        lido = {k: self.tela.valor(c) for k, c in alvo.items() if c is not None and k != "eccn"}
        for i, lista in enumerate(alvo["eccn"], 1):
            lido["eccn{}".format(i)] = self.tela.valor(lista)
        if (lido["pn"] or "").strip().upper() != pn_novo.strip().upper():
            raise ErroRobo("Profile Card: o Part Number ficou {!r} (esperado {}); nao cliquei OK".format(lido["pn"], pn_novo))
        faltam = [i for i in range(1, len(alvo["eccn"]) + 1)
                  if (lido["eccn{}".format(i)] or "").strip().upper() != eccn.upper()]
        if faltam:
            pendencias.insert(0, ("escolha {} na(s) ECCN ({} de {} que achei)".format(eccn, len(faltam), len(alvo["eccn"])),
                                  "escolher {} na(s) ECCN".format(eccn)))
        if pendencias:
            # 6o teste real: tecla mandada as cegas apagou o PN e o Esc fechou a ficha. Agora nada disso:
            # a ficha fica aberta, preenchida no que deu, o usuario termina e clica OK, e o robo segue.
            self._esperar_usuario(janela, alvo["eccn"], pendencias, pn_novo)
            return
        self._passo("Profile Card conferido: {}; clicando OK".format(
            ", ".join("{}={}".format(k, v) for k, v in sorted(lido.items()))))
        self._clicar_ok_ate_fechar(janela, alvo["pn"])

    def _preencher_project_code(self, campo, pn_novo: str):
        """Project Code: o da planilha (usuario, 2026-12-09: "pode ser o da planilha"), escrito se o campo vier
        diferente e conferido depois; sem ele, campo vazio recebe as N primeiras letras do PN novo (como o usuario fez
        a mao no espiao de 2026-12-01) e campo preenchido fica. Devolve o pedido ao usuario (imperativo, infinitivo) se
        nao deu, ou None."""
        quero = self.project_code
        onde = "no Project Code (campo logo depois da versao do CATIA)"
        if campo is None:
            self._passo("Project Code: nao achei o campo (logo depois da versao do CATIA)")
            return ("escreva {} {}".format(quero, onde), "escrever {} {}".format(quero, onde)) if quero else None
        atual = (self.tela.valor(campo) or "").strip()
        if not quero:
            if atual:
                self._passo("Project Code: {} (o que a ficha trouxe; planilha sem PROJECT CODE)".format(atual))
                return None
            quero = codigo_de_projeto(pn_novo, self.config)
            if not quero:
                return None
        elif atual.upper() == quero.upper():
            self._passo("Project Code: {} (igual a planilha)".format(atual))
            return None
        self.tela.digitar(campo, quero)
        lido = (self.tela.valor(campo) or "").strip()
        if lido.upper() != quero.upper():
            self._passo("Project Code: escrevi {} e o campo ficou {!r}".format(quero, lido))
            return "escreva {} {}".format(quero, onde), "escrever {} {}".format(quero, onde)
        self._passo("Project Code: {} ({}){}".format(quero, "planilha" if self.project_code else
                                                     "vazio na ficha: primeiras letras do PN novo",
                                                     ", era {}".format(atual) if atual else ""))
        return None

    def _preencher_drawing_code(self, campo):
        """Escreve o DRAWING CODE da planilha no campo logo abaixo do Project Code. Devolve o pedido ao usuario
        (imperativo, infinitivo) se nao deu, ou None. So escreve se o campo estiver vazio ou com o Drawing Code do
        afetado (o que o Save As copia): outro valor quer dizer que o campo achado pode nao ser o Drawing Code."""
        quero = self.drawing_code
        onde = "no Drawing Code (campo logo abaixo do Project Code)"
        if campo is None:
            self._passo("Drawing Code: nao achei o campo (logo abaixo do Project Code)")
            if quero:
                return "escreva {} {}".format(quero, onde), "escrever {} {}".format(quero, onde)
            return None
        atual = (self.tela.valor(campo) or "").strip()
        if not quero:
            if atual:
                self._passo("Drawing Code: {} (o do afetado; planilha sem DRAWING CODE)".format(atual))
                return None
            self._passo("Drawing Code vazio na ficha e na planilha (coluna DRAWING CODE)")
            return "escreva o Drawing Code {}".format(onde), "escrever o Drawing Code {}".format(onde)
        if atual.upper() == quero.upper():
            self._passo("Drawing Code: {} (igual a planilha)".format(atual))
            return None
        afetado = (self.drawing_code_afetado or "").strip()
        if atual and self.drawing_code_afetado is not None and atual.upper() != afetado.upper():
            self._passo("Drawing Code: o campo logo abaixo do Project Code mostra {!r} e o afetado tem {!r}: nao escrevi "
                        "(pode nao ser o campo certo)".format(atual, afetado))
            return "escreva {} {}".format(quero, onde), "escrever {} {}".format(quero, onde)
        self.tela.digitar(campo, quero)
        lido = (self.tela.valor(campo) or "").strip()
        if lido.upper() != quero.upper():
            self._passo("Drawing Code: escrevi {} e o campo ficou {!r}".format(quero, lido))
            return "escreva {} {}".format(quero, onde), "escrever {} {}".format(quero, onde)
        self._passo("Drawing Code: {} (planilha){}".format(quero, ", era {}".format(atual) if atual else ""))
        return None

    def _clicar_ok_ate_fechar(self, janela, campo_pn=None) -> None:
        """Testes 8 e 9 (2026-12-03): tres cliques no OK e a ficha continuou aberta. Causa nas fotos: a ficha
        atravessava os dois monitores e passava da borda de baixo; o OK ficava fora da tela e o clique de mouse
        (click_input, que move o mouse de verdade) caia no vazio. Agora: foco no Part Number (a lista ECCN que estava
        em edicao confirma o valor), clique por mensagem do Windows direto no botao (nao depende de o botao estar
        visivel nem de mouse), depois clique de mouse, depois mensagem de novo. Se a ficha nao fechar, espera o
        usuario clicar OK (ROBO_ESPERA_USUARIO) e segue."""
        if campo_pn is not None:
            try:
                self.tela.focar(campo_pn)
            except Exception as e:   # so ajuda a lista a confirmar; nao impede o OK
                log.info("ROBO | foco no Part Number falhou: %s", e)
        recusa = ""
        for tentativa, por_mensagem in enumerate((True, False, True), 1):
            try:
                self.tela.clicar(janela, "OK", por_mensagem=por_mensagem)
                recusado = False
            except ErroRobo as e:   # janela bloqueada ou coberta: o robo nao clicou
                self._passo("OK do Profile Card: {}".format(e))
                recusado = True
            if not recusado and not self.tela.aberta(janela, 3):
                return
            # Teste real de 2026-12-05: o OK foi recusado por campo obrigatorio vazio (Drawing Code) e a mensagem do
            # SmarTeam ficou na frente. Fecha a mensagem (so OK) e passa a ficha para o usuario, sem novo OK.
            erro = self.tela.esperar(ident="ErrorForm", segundos=2 if recusado else 1, obrigatoria=False)
            if erro is not None:
                recusa = (self.tela.texto(erro, "txtLastError") or "").replace("\r\n", " ").strip()
                self._passo("o SmarTeam recusou o OK do Profile Card: {} | fechando a mensagem".format(recusa))
                self.tela.clicar(erro, "btnOK")
                break
            if recusado:
                break
            self._passo("Profile Card continua aberto depois do OK ({}, tentativa {}); tentando de novo".format(
                "clique pelo Windows" if por_mensagem else "clique de mouse", tentativa))
        limite = float(self.config.get("ROBO_ESPERA_USUARIO", "300"))
        if recusa:
            try:
                self.arquivo_tela = self.tela.registrar_falha(
                    self.config, "Profile Card recusado pelo SmarTeam ({}); ficha deixada aberta para o usuario".format(
                        recusa)) or ""
            except Exception as e:   # o registro nunca atrapalha o ciclo
                log.warning("ROBO | nao consegui registrar a tela: %s", e)
            self._passo("FALTA VOCE: preencha no Profile Card o campo que o SmarTeam pediu ({}) e clique OK. Eu espero "
                        "ate {:.0f} s e sigo com o check-in. Para as proximas: coluna DRAWING CODE da planilha.".format(
                            recusa, limite))
        else:
            self._passo("FALTA VOCE: clique OK no Profile Card. Eu espero ate {:.0f} s e sigo com o check-in.".format(
                limite))
        for _ in range(max(1, int(limite / 0.5))):
            if not self.tela.aberta(janela, 0.5):
                self._passo("Profile Card fechado; seguindo para o check-in")
                return
        if recusa:
            raise ParadaManual("o SmarTeam recusou o Profile Card ({}) e ele continua aberto depois de {:.0f} s: "
                               "preencha o campo, clique OK e faca o check-in (SmarTeam > Life Cycle > Check In)".format(
                                   recusa, limite))
        raise ParadaManual("o Profile Card nao fechou com OK em {:.0f} s; clique OK e faca o check-in (SmarTeam > "
                           "Life Cycle > Check In)".format(limite))

    def _esperar_usuario(self, janela, listas: List, pendencias: List, pn_novo: str) -> None:
        """Pedido do usuario em 2026-12-02 ("preciso finalizar esse ciclo"): a ECCN que o robo nao conseguiu escolher
        nao para mais o ciclo. A ficha fica aberta; o usuario escolhe a(s) ECCN e clica OK; o robo espera a ficha
        fechar (tempo limite ROBO_ESPERA_USUARIO) e segue com o check-in. Sem tecla e sem clique do robo na ficha.
        pendencias: (pedido no imperativo, no infinitivo) de cada coisa que falta (ECCN, Drawing Code)."""
        limite = float(self.config.get("ROBO_ESPERA_USUARIO", "300"))
        passo = 0.5
        try:
            self.arquivo_tela = self.tela.registrar_falha(
                self.config, "falta {}; ficha deixada aberta para o usuario".format(
                    " e ".join(p[1] for p in pendencias))) or ""
        except Exception as e:   # o registro nunca atrapalha o ciclo
            log.warning("ROBO | nao consegui registrar a tela: %s", e)
        self._passo("FALTA VOCE: no Profile Card {} e clique OK. Eu espero ate {:.0f} s e continuo sozinho com o "
                    "check-in.".format(" e ".join(p[0] for p in pendencias), limite))
        ultimos = []
        for _ in range(max(1, int(limite / passo))):
            ultimos = [self.tela.valor(c) for c in listas]
            if not self.tela.aberta(janela, passo):
                self._passo("Profile Card fechado (ECCN lidas por ultimo: {}); seguindo para o check-in".format(
                    ", ".join(repr(v or "") for v in ultimos)))
                return
        raise ParadaManual("esperei {:.0f} s e o Profile Card continua aberto (Part Number {} e Project Code ja "
                           "preenchidos). Falta voce: {}, clicar OK e fazer o check-in (SmarTeam > Life Cycle > "
                           "Check In)".format(limite, pn_novo, ", ".join(p[1] for p in pendencias)))

    def check_in(self) -> None:
        self._esperar_smarteam_livre("antes do check-in")
        self._passo("menu SmarTeam > Life Cycle > Check In")
        inicio = time.monotonic()
        self._menu_catia(["SmarTeam", "Life Cycle", "Check In"], "antes do check-in")
        depois_do_menu = time.monotonic()
        espera = self.espera if self.checkin_feito is None else min(self.espera, 20.0)
        janela = self._esperar_janela_check_in(espera)
        log.info("ROBO | tempo: menu Check In %.1f s; janela do Check In %s %.1f s depois do menu",
                 depois_do_menu - inicio, "vista" if janela is not None else "NAO vista", time.monotonic() - depois_do_menu)
        if janela is None:
            self._check_in_pelo_usuario("a janela do Check In abriu dentro do SmarTeam e o robo nao consegue achar "
                                        "o botao dela")
            return
        # Teste de clique: a janela "Check In: CATIA Product" abre vazia (1 controle) e o conteudo vem depois.
        for _ in range(max(1, int(self.espera / 2))):
            for nome in BOTOES_CHECK_IN:
                if self.tela.tem(janela, nome):
                    # A janela do check-in fica dentro do SmarTeam, que pode estar atras do CATIA: clique pelo
                    # Windows primeiro; se a operacao nao comecar e a janela continuar aberta, clique de mouse.
                    self._passo("janela '{}': clicando {} (pelo Windows)".format(janela.titulo, nome))
                    clique = time.monotonic()
                    self.tela.clicar(janela, nome, por_mensagem=True)
                    if not self._esperar_fim_check_in() and self.tela.aberta(janela, 1) and self.tela.tem(janela, nome):
                        self._passo("check-in nao comecou; clicando {} com o mouse".format(nome))
                        self.tela.clicar(janela, nome)
                        self._esperar_fim_check_in()
                    log.info("ROBO | tempo: do clique no %s ate o robo seguir %.1f s", nome, time.monotonic() - clique)
                    return
            self.tela.pausa(2)
        if self.checkin_feito is not None:
            self._check_in_pelo_usuario("a janela '{}' abriu, mas nao achei o botao ({})".format(
                janela.titulo, "/".join(BOTOES_CHECK_IN)))
            return
        raise ErroRobo("janela '{}' aberta, mas nao achei o botao ({}): clique voce e me mande uma foto dessa "
                       "janela".format(janela.titulo, "/".join(BOTOES_CHECK_IN)))

    def _esperar_janela_check_in(self, espera: float):
        """Lote real de 2026-12-08 (robo_falha.txt): depois do menu Check In o SmarTeam primeiro GRAVA a montagem
        ("SmarTeam Save 1/5 - Saving objects") e uma caixa "Error" parou a gravacao no meio (9%, tempo restante
        congelado); a janela do Check In nunca abriu e o robo so olhava o banco ate o fim da espera. Agora, enquanto
        espera a janela, trata a gravacao como a do Save As (caixas, ficha do componente, Save Interrupted) e o tempo
        da gravacao nao conta para a espera da janela. Sem a janela: None (ou erro, se nao houver como conferir no
        banco)."""
        voltas = max(1, int(espera / 2))
        volta = 0
        while volta < voltas:
            volta += 1
            self._save_interrompido("check-in")
            janela = self.tela.esperar(titulo_comeca="Check In", segundos=2, obrigatoria=False)
            if janela is not None:
                return janela
            caixa = self.tela.esperar(titulo="Error", segundos=0.3, obrigatoria=False)
            salvar = caixa is None and self._aviso_de_somente_leitura("check-in")
            if caixa is not None or salvar or self._gravando():
                self._passo("o check-in comecou gravando no SmarTeam (janela SmarTeam Save); espero a gravacao "
                            "terminar e a janela do Check In abrir")
                if caixa is not None:
                    self._caixa_na_gravacao(caixa)
                self.esperar_gravacao("check-in")
                volta = 0
        if self.checkin_feito is None:
            raise ErroRobo("a janela esperada nao abriu em {:.0f} s (Check In)".format(espera))
        return None

    def _check_in_pelo_usuario(self, motivo: str) -> None:
        """O usuario clica no botao do check-in; o robo confere no banco (STATE Checked In) e segue sozinho."""
        if self.checkin_feito():
            self._passo("check-in ja feito (Checked In no banco)")
            return
        limite = float(self.config.get("ROBO_ESPERA_USUARIO", "300"))
        self._passo("FALTA VOCE: {}. Clique voce no botao do check-in na janela do SmarTeam; eu confiro no banco e "
                    "sigo sozinho (espero ate {:.0f} s).".format(motivo, limite))
        for _ in range(max(1, int(limite / 3))):
            self.tela.pausa(3)
            self._save_interrompido("check-in")
            caixa = self.tela.esperar(titulo="Error", segundos=0.3, obrigatoria=False)
            if caixa is not None or self._gravando():   # a gravacao do check-in parada numa caixa nao fica esperando
                if caixa is not None:
                    self._caixa_na_gravacao(caixa)
                self.esperar_gravacao("check-in")
            if self.checkin_feito():
                self._passo("check-in feito (Checked In no banco); seguindo")
                return
        raise ParadaManual("o check-in nao foi feito em {:.0f} s: faca SmarTeam > Life Cycle > Check In e clique o "
                           "botao do check-in".format(limite))

    def _esperar_fim_check_in(self) -> bool:
        """Teste de clique: durante o check-in o SmarTeam mostra a janela FrmSplashMovie ("The selected 'Check In'
        operation has already started ..."). Espera ela sumir antes de conferir o PN novo no banco."""
        if self.tela.esperar(ident="FrmSplashMovie", segundos=5, obrigatoria=False) is None:
            return False
        self._passo("check-in em andamento no SmarTeam; esperando terminar")
        for _ in range(max(1, int(self.espera))):
            self.tela.pausa(1)
            if self.tela.esperar(ident="FrmSplashMovie", segundos=0.1, obrigatoria=False) is None:
                return True
        self._passo("a janela do check-in continua aberta depois de {:.0f} s; sigo para a conferencia".format(self.espera))
        return True

    def executar(self, pn_antigo: str, pn_novo: str, conferir: Optional[Callable[[], str]] = None,
                 trocas: Optional[List[TrocaRobo]] = None) -> str:
        inicio = time.monotonic()
        try:
            return self._executar_e_tratar(pn_antigo, pn_novo, conferir, trocas)
        finally:
            log.info("ROBO | tempo: robo inteiro %.1f s", time.monotonic() - inicio)
            resumo = getattr(self.tela, "resumo_olhadas", None)
            if resumo is not None:
                try:
                    for linha in resumo():
                        log.info("ROBO | tempo das olhadas: %s", linha)
                except Exception as e:   # so log: nunca muda o resultado
                    log.info("ROBO | tempo das olhadas nao calculado: %s", e)

    def _executar_e_tratar(self, pn_antigo: str, pn_novo: str, conferir: Optional[Callable[[], str]] = None,
                           trocas: Optional[List[TrocaRobo]] = None) -> str:
        try:
            return self._executar(pn_antigo, pn_novo, conferir, trocas or [])
        except ParadaManual as e:
            # 7o teste real: a parada nao gravava a tela, e sem ela nao da para ver as listas da ficha.
            arquivo = self.arquivo_tela
            try:
                if not arquivo:
                    arquivo = self.tela.registrar_falha(self.config, "parada para o usuario: {}".format(e))
            except Exception as e2:
                log.warning("ROBO | nao consegui registrar a tela da parada: %s", e2)
            texto = str(e) + (" | tela gravada em {} (me mande esse arquivo)".format(arquivo) if arquivo else "")
            self._passo("PAREI PARA VOCE: {}".format(texto))
            return "parcial - " + texto
        except Exception as e:
            arquivo = ""
            try:
                arquivo = self.tela.registrar_falha(self.config, str(e))
            except Exception as e2:   # o registro nunca esconde o erro original
                log.warning("ROBO | nao consegui registrar a tela da falha: %s", e2)
            if arquivo:
                raise ErroRobo("{} | o que estava na tela foi gravado em {} (me mande esse arquivo)".format(e, arquivo))
            raise

    def _executar(self, pn_antigo: str, pn_novo: str, conferir: Optional[Callable[[], str]] = None,
                  trocas: Optional[List[TrocaRobo]] = None) -> str:
        """Ordem do usuario (2026-12-05), para rodar de noite: o Save As vem ANTES de qualquer mudanca (o documento
        novo nasce igual ao liberado); PN, ECCN e trocas so no documento novo, conferido; o check-in salva e sobe.
        A arvore do liberado e vigiada depois do Save As e depois do check-in."""
        self.pns_da_montagem = {p.strip().upper() for p in (pn_antigo, pn_novo, self.pn_do_arquivo) if p.strip()}
        self.recriar_pendentes = set()
        self._aviso_save_vezes = 0
        # "ROBO | tempo: <etapa>" no log de cada etapa (pedido do usuario, 2026-12-08: acompanhar os tempos); so log.
        with self._tempo("Save As (menu ate clicar Save)"):
            self.save_as(pn_novo)
        with self._tempo("Save ate o Profile Card"):
            self.ate_o_profile_card(pn_antigo)
        with self._tempo("Profile Card (preencher e OK)"):
            self.profile_card(pn_antigo, pn_novo)
        with self._tempo("gravacao do Save As"):
            self.esperar_gravacao()
        with self._tempo("espera de erro depois da gravacao"):
            self.tratar_erros(aceitar_obrigatorio=False)
        with self._tempo("vigia depois do Save As"):
            self._vigiar("depois do Save As")
        if self.depois_do_save_as is not None:
            with self._tempo("PN e ECCN no CATIA"):
                try:
                    self._passo(self._no_catia(self.depois_do_save_as, "depois do Save As"))
                except Exception as e:
                    raise ErroRobo("depois do Save As: {} (parei sem trocar nada)".format(e))
        with self._tempo("troca(s) de componente"):
            self.trocar_componentes(trocas or [])
        if self.posicoes is not None:
            with self._tempo("posicao das pecas antes do check-in"):
                try:
                    self._passo(self._no_catia(lambda: self.posicoes("antes do check-in"), "antes do check-in"))
                except Exception as e:
                    raise ErroRobo("antes do check-in: {} (parei sem check-in)".format(e))
        with self._tempo("check-in (menu ate o fim)"):
            self.check_in()
        with self._tempo("conferencias depois do check-in (janelas e espera de erro)"):
            self._save_interrompido("check-in")
            self._relatorio_de_operacoes("no check-in", continuar=False)
            self.tratar_erros(aceitar_obrigatorio=False)
        with self._tempo("vigia depois do check-in"):
            self._vigiar("depois do check-in")
        posicao = ""
        if self.posicoes is not None:
            with self._tempo("posicao das pecas depois do check-in"):
                try:
                    posicao = self._no_catia(lambda: self.posicoes("depois do check-in"), "depois do check-in")
                except Exception as e:
                    raise ErroRobo("depois do check-in: {}".format(e))
                self._passo(posicao)
        with self._tempo("conferencia final no banco"):
            final = conferir() if conferir is not None else ""
        if posicao:
            final += " | " + posicao
        if self.avisos:
            final += " | avisos do SmarTeam na gravacao: " + "; ".join(self.avisos)
        return final

    @contextlib.contextmanager
    def _tempo(self, etapa: str):
        """Mede a etapa e grava "ROBO | tempo: <etapa> X s" no log (tambem quando ela para com erro). So log."""
        inicio = time.monotonic()
        try:
            yield
        except BaseException:
            log.info("ROBO | tempo: %s %.1f s (parou nesta etapa)", etapa, time.monotonic() - inicio)
            raise
        log.info("ROBO | tempo: %s %.1f s", etapa, time.monotonic() - inicio)

    def _vigiar(self, momento: str) -> None:
        """Arvore do liberado igual a foto de antes? Se mudou, para na hora (ErroRobo)."""
        if self.vigiar is None:
            return
        alerta = self.vigiar()
        if alerta:
            raise ErroRobo("{}: {}".format(momento, alerta))
        self._passo("{}: arvore do liberado igual a de antes".format(momento))


class MemoriaRobo(object):
    """O que o robo aprende da tela entre execucoes, em <raiz>/robo_memoria.json (ex.: em que linha do Search Editor
    fica a busca "All Documents"). So grava se a pasta raiz existir; arquivo ruim ou sem acesso = memoria vazia (o
    robo procura como antes). Apagar o arquivo faz o robo reaprender."""

    def __init__(self, config: Config):
        self.arquivo = Path(str(getattr(config, "raiz", ""))) / "robo_memoria.json"
        self.dados: dict = {}
        try:
            if self.arquivo.is_file():
                self.dados = json.loads(self.arquivo.read_text(encoding="utf-8")) or {}
        except Exception as e:
            log.info("ROBO | memoria do robo ilegivel (%s): comeco sem", e)
            self.dados = {}

    def ler(self, chave: str) -> Any:
        return self.dados.get(chave) if isinstance(self.dados, dict) else None

    def gravar(self, chave: str, valor: Any) -> None:
        if not isinstance(self.dados, dict):
            self.dados = {}
        if self.dados.get(chave) == valor:
            return
        self.dados[chave] = valor
        try:
            if self.arquivo.parent.is_dir():
                self.arquivo.write_text(json.dumps(self.dados, ensure_ascii=False, indent=2), encoding="utf-8")
                log.info("ROBO | memoria: %s = %s (%s)", chave, valor, self.arquivo)
        except Exception as e:   # memoria e so atalho: nunca atrapalha o robo
            log.info("ROBO | nao gravei a memoria do robo (%s)", e)


def _processo_da_janela(hwnd: int) -> str:
    """Nome do .exe dono da janela (minusculo); "" se nao der."""
    try:
        import win32process  # type: ignore
        from .espiao import _nome_do_processo
        return _nome_do_processo(win32process.GetWindowThreadProcessId(hwnd)[1])
    except Exception:
        return ""


class ControleTela(object):
    def __init__(self, tipo, classe, valor, wrapper=None, retangulo=None):
        self.tipo, self.classe, self.valor, self.wrapper = tipo, classe, valor, wrapper
        self.retangulo = retangulo   # (esquerda, topo) na tela, so para posicao relativa entre campos


class JanelaTela(object):
    def __init__(self, titulo, wrapper=None):
        self.titulo, self.wrapper = titulo, wrapper


class TelaPywinauto(object):
    """A tela de verdade (pywinauto, backend UIA). Acha por nome/id/classe; clica no controle achado."""

    def __init__(self):
        try:
            from pywinauto import Desktop  # type: ignore
        except ImportError as e:
            raise ErroRobo("falta biblioteca: {} (python -m pip install pywinauto)".format(e))
        self.desktop = Desktop(backend="uia")
        self.motivos_lista = []   # por que a escolha na lista falhou (o robo mostra no terminal)

    def _catia(self):
        """Janela principal do CATIA. 1o teste real: desktop.windows() nao a devolveu; agora procura pelo
        Windows (EnumWindows) por titulo com "CATIA V5" ou classe CATDlgDocument, e restaura se minimizada."""
        import win32con  # type: ignore
        import win32gui  # type: ignore
        achadas, vistas = [], []

        def ver(hwnd, _):
            titulo = win32gui.GetWindowText(hwnd)
            classe = win32gui.GetClassName(hwnd)
            if win32gui.IsWindowVisible(hwnd) and titulo:
                vistas.append("{!r} ({})".format(titulo, classe))
            if "CATIA V5" in titulo or classe.startswith("CATDlgDocument"):
                achadas.append(hwnd)
            return True

        win32gui.EnumWindows(ver, None)
        if not achadas:
            raise ErroRobo("janela do CATIA nao encontrada. Janelas abertas: {}".format("; ".join(vistas[:40])))
        hwnd = achadas[0]
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        return self.desktop.window(handle=hwnd).wrapper_object()

    espera_menu = 10.0   # s esperando o item aparecer no menu aberto (o CATIA ocupado demora a abrir o menu)

    def carregando(self) -> List[str]:
        """Titulos das janelas de carga abertas (janela_de_carga), pelo Windows; vazio = CATIA e SmarTeam livres."""
        import win32gui  # type: ignore
        achadas: List[str] = []

        def ver(hwnd, _):
            if win32gui.IsWindowVisible(hwnd):
                titulo = win32gui.GetWindowText(hwnd).strip()
                if janela_de_carga(titulo) and titulo not in achadas:
                    achadas.append(titulo)
            return True

        win32gui.EnumWindows(ver, None)
        return achadas

    def menu_catia(self, caminho: List[str]) -> None:
        """Abre o menu do CATIA item a item. O item de baixo e esperado ate espera_menu s. Se o 1o menu nao abriu
        (nenhum menu aberto), fecha e tenta mais uma vez. Sem o item: fecha o menu aberto e para dizendo os itens que
        o menu tinha (teste real de 2026-12-11: "Save As..." nao encontrado, sem saber o que havia no menu)."""
        catia = self._catia()
        catia.set_focus()
        primeiro = atual = None
        for i, nome in enumerate(caminho):
            if i == 0:
                item = self._achar_item(catia, nome, False)
            else:
                item = self._esperar_item(nome)
                if item is None and i == 1 and not self._itens_abertos():
                    log.info("ROBO | menu '%s' nao abriu (CATIA ocupado?): tento de novo", caminho[0])
                    self._fechar_menu(primeiro)
                    time.sleep(2)
                    primeiro = self._achar_item(catia, caminho[0], False)
                    if primeiro is not None:
                        self._clique_de_mouse(primeiro, "menu '{}'".format(caminho[0]))
                        item = self._esperar_item(nome)
            if item is None:
                vistos = self._itens_abertos()
                self._fechar_menu(primeiro)
                raise ErroRobo("menu: item '{}' nao encontrado ({}); {}".format(
                    nome, " > ".join(caminho), "itens no menu aberto: " + ", ".join(vistos) if vistos else
                    "nenhum menu aberto (o CATIA nao abriu o menu)"))
            self._clique_de_mouse(item, "menu '{}'".format(nome))
            if i == 0:
                primeiro = item
            atual = item
            time.sleep(0.8)
        return atual

    def menu_aberto(self, caminho: List[str]) -> None:
        """Menu de botao direito ja aberto (SmarTeam): clica item a item (nome igual ou comecando com o texto, sem
        maiuscula). Sem o item: fecha o menu (Esc so com o menu aberto, que fica com o teclado) e para com os itens."""
        for nome in caminho:
            item = self._esperar_item(nome, com_catia=False)
            if item is None:
                vistos = self._itens_abertos(com_catia=False)
                for _ in range(3):
                    if not self._itens_abertos(com_catia=False):
                        break
                    self._teclar("{ESC}")
                    time.sleep(0.5)
                raise ErroRobo("menu do botao direito: item '{}' nao encontrado ({}); {}".format(
                    nome, " > ".join(caminho), "itens: " + ", ".join(vistos) if vistos else "nenhum menu aberto"))
            self._clique_de_mouse(item, "menu '{}'".format(nome))
            time.sleep(0.8)

    def nome_que_comeca(self, janela, prefixo: str) -> str:
        for el in janela.wrapper.descendants():
            nome = str(el.element_info.name or "")
            if nome.startswith(prefixo):
                return nome
        return ""

    def trazer_para_frente(self, janela) -> None:
        try:
            janela.wrapper.set_focus()
            time.sleep(0.5)
        except Exception as e:
            log.info("ROBO | nao trouxe %r para a frente: %s", janela.titulo, e)

    def resultados(self, principal) -> List[int]:
        """Handles das janelas filhas da area de trabalho do SmarTeam (THostMDIChild): resultados de busca, fichas."""
        import win32gui  # type: ignore
        hwnd = int(principal.wrapper.element_info.handle or 0)
        achadas: List[int] = []

        def ver(h, _):
            if win32gui.GetClassName(h) == "THostMDIChild":
                achadas.append(h)
            return True

        if hwnd:
            try:
                win32gui.EnumChildWindows(hwnd, ver, None)
            except Exception:
                pass
        return achadas

    def janela_de_resultado(self, hwnd: int):
        import win32gui  # type: ignore
        return JanelaTela(win32gui.GetWindowText(hwnd), self.desktop.window(handle=hwnd).wrapper_object())

    def _esperar_item(self, nome: str, com_catia: bool = True):
        fim = time.monotonic() + self.espera_menu
        while True:
            item = self._achar_item(None, nome, True, com_catia)
            if item is not None or time.monotonic() >= fim:
                return item
            time.sleep(0.5)

    def _itens_abertos(self, com_catia: bool = True) -> List[str]:
        """Nomes dos itens dos menus abertos agora (janelas de menu #32768 e menus do CATIA fora da barra)."""
        nomes: List[str] = []
        fontes = [w for w in self.desktop.windows(visible_only=True) if w.element_info.class_name == "#32768"]
        if com_catia:
            try:
                fontes.append(self._catia())
            except ErroRobo:
                pass
        for fonte in fontes:
            try:
                itens = fonte.descendants(control_type="MenuItem")
            except Exception:
                continue
            for it in itens:
                try:
                    pai = it.element_info.parent
                    if pai is not None and pai.control_type == "MenuBar":
                        continue   # barra de menus do CATIA (Start, SmarTeam, File...): nao e menu aberto
                    texto = str(it.element_info.name or "").replace("&", "").strip()
                except Exception:
                    continue
                if texto and texto not in nomes:
                    nomes.append(texto)
        return nomes

    def _fechar_menu(self, primeiro) -> None:
        """Fecha o menu aberto clicando de novo no item da barra (sem Esc as cegas). So se houver menu aberto."""
        if primeiro is None or not self._itens_abertos():
            return
        try:
            self._clique_de_mouse(primeiro, "menu (fechar)")
            time.sleep(0.5)
        except Exception as e:
            log.info("ROBO | nao fechei o menu aberto: %s", e)

    def _achar_item(self, catia, nome: str, em_menu_aberto: bool, com_catia: bool = True):
        alvo = nome.replace("...", "").strip().lower()
        fontes = [catia] if catia is not None else [w for w in self.desktop.windows(visible_only=True)
                                                    if w.element_info.class_name == "#32768"]
        if catia is None and com_catia:
            fontes.append(self._catia())
        for fonte in fontes:
            try:
                itens = fonte.descendants(control_type="MenuItem")
            except Exception:
                continue
            for it in itens:
                texto = str(it.element_info.name or "").replace("&", "").replace("...", "").strip().lower()
                if texto == alvo or (em_menu_aberto and texto.startswith(alvo)):
                    return it
        return None

    # Procura rapida (log real de 2026-12-08): toda olhada sem achar varria pela automacao (UIA) todas as janelas
    # abertas, e com o SmarTeam/CATIA ocupados cada varredura levava segundos. Para janela procurada por titulo ou
    # classe, a varredura repete o que o Windows (EnumWindows, feito antes e instantaneo) ja olhou: as janelas de
    # primeiro nivel da automacao sao as mesmas janelas do Windows, com o mesmo titulo e a mesma classe. Com
    # rapido=True a varredura so roda a cada intervalo_uia s para a mesma procura (seguro extra; 0 = sempre) e,
    # se um dia ela achar o que o Windows nao achou, o log avisa. Procura pelo id (ident) varre sempre.
    intervalo_uia = 15.0

    def _varrer_automacao(self, rapido: bool, chave) -> bool:
        if not rapido or self.intervalo_uia <= 0:
            return True
        ultimas = self.__dict__.setdefault("_ultima_varredura", {})
        agora = time.monotonic()
        if chave not in ultimas:
            ultimas[chave] = agora
            return False
        if agora - ultimas[chave] >= self.intervalo_uia:
            ultimas[chave] = agora
            return True
        return False

    def esperar(self, classe: str = "", titulo: str = "", titulo_comeca: str = "", ident: str = "",
                segundos: float = 60, obrigatoria: bool = True, rapido: bool = False):
        """Espera a janela. Guarda quanto tempo cada procura levou (resumo_olhadas, so para o log)."""
        inicio = time.monotonic()
        nome = ident or classe or titulo or titulo_comeca
        achou = False
        try:
            achada = self._esperar(classe, titulo, titulo_comeca, ident, segundos, obrigatoria, rapido, nome)
            achou = achada is not None
            return achada
        finally:
            conta = self.__dict__.setdefault("_olhadas", {}).setdefault(nome, [0, 0.0, 0.0, 0, 0])
            gasto = time.monotonic() - inicio
            conta[0] += 1
            conta[1] += gasto
            conta[2] = max(conta[2], gasto)
            conta[4] += 1 if achou else 0

    def resumo_olhadas(self) -> List[str]:
        """Procuras de janela desde o ultimo resumo, da que mais gastou tempo para a que menos (no maximo 10), e zera."""
        olhadas = self.__dict__.pop("_olhadas", {})
        linhas = []
        for nome, (vezes, total, maior, varreduras, achadas) in sorted(olhadas.items(), key=lambda i: -i[1][1])[:10]:
            linhas.append("{}: {} procura(s), {:.1f} s no total, a mais lenta {:.1f} s, achada {} vez(es), {} "
                          "varredura(s) da automacao".format(nome, vezes, total, maior, achadas, varreduras))
        return linhas

    def _esperar(self, classe: str, titulo: str, titulo_comeca: str, ident: str, segundos: float, obrigatoria: bool,
                 rapido: bool, nome: str):
        fim = time.monotonic() + segundos
        while time.monotonic() < fim:
            achada = self._pelo_windows(classe, titulo, titulo_comeca)
            if achada is not None:
                return achada
            varrer = self._varrer_automacao(rapido and not ident, (classe, titulo, titulo_comeca))
            if varrer:
                self.__dict__.setdefault("_olhadas", {}).setdefault(nome, [0, 0.0, 0.0, 0, 0])[3] += 1
            for w in (self.desktop.windows(visible_only=True) if varrer else []):
                info = w.element_info
                nome = str(info.name or "")
                if ((classe and info.class_name == classe) or (titulo and nome == titulo) or
                        (titulo_comeca and nome.startswith(titulo_comeca)) or
                        (ident and str(info.automation_id or "") == ident)):
                    if not ident:
                        log.warning("ROBO | ATENCAO: janela %r (classe %s) achada so pela automacao, nao pelo Windows "
                                    "(me avise: a procura rapida depende disso)", nome, info.class_name)
                    return JanelaTela(nome, w)
                if ident:   # janela de erro pode vir como filha de outra janela
                    try:
                        for f in w.children():
                            if str(f.element_info.automation_id or "") == ident:
                                return JanelaTela(str(f.element_info.name or ""), f)
                    except Exception:
                        pass
            # Pedido do usuario (2026-12-08): reagir mais rapido sem mudar decisao. Se a proxima olhada ja cairia
            # depois do prazo, a pausa de 0,5 s nao leva a mais nenhuma olhada (o laco terminaria sem olhar): sai
            # agora. Mesmas olhadas e mesmo resultado; so some a espera morta do fim (toda espera opcional).
            if time.monotonic() + 0.5 >= fim:
                break
            time.sleep(0.5)
        if obrigatoria:
            raise ErroRobo("a janela esperada nao abriu em {:.0f} s ({})".format(
                segundos, classe or titulo or titulo_comeca or ident))
        return None

    def _pelo_windows(self, classe: str, titulo: str, titulo_comeca: str):
        """Janelas de primeiro nivel pelo Windows (EnumWindows): pega tambem as que pertencem ao CATIA, que o
        desktop do UIA mostra so como filhas."""
        if not (classe or titulo or titulo_comeca):
            return None
        import win32gui  # type: ignore
        achadas = []

        def ver(hwnd, _):
            if not win32gui.IsWindowVisible(hwnd):
                return True
            nome, cls = win32gui.GetWindowText(hwnd), win32gui.GetClassName(hwnd)
            if (classe and cls == classe) or (titulo and nome == titulo) or (titulo_comeca and nome.startswith(titulo_comeca)):
                achadas.append((hwnd, nome))
            return True

        win32gui.EnumWindows(ver, None)
        if not achadas and titulo_comeca:
            # Teste 11: a janela do check-in pode ficar dentro do SmarTeam (filha da area de trabalho).
            def filha(hwnd, _):
                nome = win32gui.GetWindowText(hwnd)
                if nome.startswith(titulo_comeca) and win32gui.IsWindowVisible(hwnd):
                    achadas.append((hwnd, nome))
                return True

            def principal(hwnd, _):
                if win32gui.GetClassName(hwnd) == "TSmarTeamMainForm":
                    try:
                        win32gui.EnumChildWindows(hwnd, filha, None)
                    except Exception:
                        pass
                return True

            win32gui.EnumWindows(principal, None)
        if not achadas:
            return None
        hwnd, nome = achadas[0]
        return JanelaTela(nome, self.desktop.window(handle=hwnd).wrapper_object())

    def digitar_no_foco(self, janela, texto: str) -> None:
        from pywinauto.keyboard import send_keys  # type: ignore
        try:
            janela.wrapper.set_focus()
        except Exception:
            pass
        time.sleep(0.5)
        foco, dono = self._foco_handle(), self._handle_de(janela.wrapper)
        if not foco or not dono or self._raiz(foco) != self._raiz(dono):
            raise ErroRobo("o foco do teclado nao esta na janela '{}' (esta em '{}'): nao digitei".format(
                janela.titulo, self._titulo(foco)))
        send_keys("^a{BACKSPACE}" + escapar_teclas(texto), with_spaces=True)
        time.sleep(0.5)

    def teclar_na_janela(self, janela, teclas: str) -> bool:
        """Tecla so com o foco do teclado conferido dentro da janela (ex.: Esc na ficha do componente). Sem o foco
        nela: nao tecla nada e devolve False."""
        try:
            janela.wrapper.set_focus()
        except Exception as e:
            log.info("ROBO | set_focus em %s falhou: %s", janela.titulo, e)
        time.sleep(0.5)
        foco, dono = self._foco_handle(), self._handle_de(janela.wrapper)
        if not foco or not dono or self._raiz(foco) != self._raiz(dono):
            log.info("ROBO | foco fora da janela %s (esta em %s): nao teclei %s", janela.titulo, self._titulo(foco), teclas)
            return False
        self._teclar(teclas)
        return True

    def registrar_falha(self, config: Config, motivo: str) -> str:
        """Grava <raiz>/robo_falha.txt com o motivo e os controles das janelas do ciclo (janela_do_registro); as de outros
        programas nao entram, nem pelo titulo."""
        import win32gui  # type: ignore
        from pathlib import Path
        linhas = ["Robo parou: " + motivo, ""]
        janelas = []

        def ver(hwnd, _):
            if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd):
                janelas.append((hwnd, win32gui.GetWindowText(hwnd), win32gui.GetClassName(hwnd)))
            return True

        win32gui.EnumWindows(ver, None)
        frente = win32gui.GetForegroundWindow()
        outras = 0
        for hwnd, titulo, cls in janelas:
            if not janela_do_registro(titulo, cls, _processo_da_janela(hwnd)):
                outras += 1
                if hwnd == frente:
                    linhas.append("NA FRENTE: janela de outro programa (classe {}), nao listada".format(cls))
                continue
            linhas.append("JANELA {!r} classe {}{}".format(titulo, cls, " (NA FRENTE)" if hwnd == frente else ""))
            if titulo.startswith("CATIA V5"):
                continue
            try:
                for el in self.desktop.window(handle=hwnd).wrapper_object().descendants()[:300]:
                    info = el.element_info
                    linhas.append("    {} {!r} id={} classe={} valor={!r}".format(
                        info.control_type, info.name, info.automation_id, info.class_name, self._ler(el)))
            except Exception as e:
                linhas.append("    (nao li os controles: {})".format(e))
        linhas.append("")
        linhas.append("{} janela(s) de outros programas nao listada(s)".format(outras))
        arquivo = Path(str(config.raiz)) / "robo_falha.txt"
        arquivo.write_text("\n".join(linhas), encoding="utf-8")
        return str(arquivo)

    def pausa(self, segundos: float) -> None:
        time.sleep(segundos)

    def trazer_catia(self) -> None:
        try:
            self._catia().set_focus()
            time.sleep(0.5)
        except Exception as e:   # so ajuda o comando a abrir na janela certa
            log.info("ROBO | nao trouxe o CATIA para a frente: %s", e)

    def fechar_janela(self, janela) -> None:
        """Fecha como o X da janela (WM_CLOSE), o que o usuario faz na File Selection."""
        import win32con  # type: ignore
        import win32gui  # type: ignore
        hwnd = int(janela.wrapper.element_info.handle or 0)
        if not hwnd:
            raise ErroRobo("janela '{}' sem handle do Windows".format(janela.titulo))
        win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)
        time.sleep(1.0)

    def teclar_no_controle(self, janela, classe: str, teclas: str) -> bool:
        """Poe o foco no primeiro controle da classe e so tecla se o foco conferido estiver nele (nunca as cegas)."""
        alvo = next((el for el in janela.wrapper.descendants() if el.element_info.class_name == classe), None)
        if alvo is None:
            log.info("ROBO | %s nao encontrado na janela %s: nao teclei", classe, janela.titulo)
            return False
        hwnd = int(alvo.element_info.handle or 0)
        try:
            alvo.set_focus()
            time.sleep(0.4)
        except Exception as e:
            log.info("ROBO | foco em %s falhou: %s", classe, e)
        if not hwnd or self._foco_handle() != hwnd:
            log.info("ROBO | o foco nao ficou em %s (janela %s): nao teclei", classe, janela.titulo)
            return False
        self._teclar(teclas)
        return True

    def aberta(self, janela, segundos: float = 0.5) -> bool:
        """Espera 'segundos' e diz se a janela ainda esta aberta. Pelo handle do Windows quando tem (IsWindow e
        IsWindowVisible: a caixa fechada some na hora); senao pela automacao (janela fechada da erro: False)."""
        time.sleep(segundos)
        try:
            hwnd = int(janela.wrapper.element_info.handle or 0)
        except Exception:
            hwnd = 0
        if hwnd:
            try:
                import win32gui  # type: ignore
                return bool(win32gui.IsWindow(hwnd) and win32gui.IsWindowVisible(hwnd))
            except Exception:
                return False
        try:
            return bool(janela.wrapper.is_visible())
        except Exception:
            return False

    def combos(self, janela) -> List[ControleTela]:
        """Listas (ComboBox) da janela com o valor mostrado (ex.: "Class name" do Replace a Component)."""
        saida = []
        for el in janela.wrapper.descendants():
            info = el.element_info
            if str(info.control_type or "") == "ComboBox":
                saida.append(ControleTela("ComboBox", str(info.class_name or ""), self._ler(el), el))
        return saida

    def campos_classe(self, janela, classe: str) -> List[ControleTela]:
        saida = []
        for el in janela.wrapper.descendants():
            info = el.element_info
            if info.class_name == classe:
                saida.append(ControleTela(str(info.control_type or ""), classe, self._ler(el), el))
        return saida

    def _por_nome(self, janela, nome: str):
        for el in janela.wrapper.descendants():
            info = el.element_info
            if str(info.name or "").replace("&", "") == nome or str(info.automation_id or "") == nome:
                return el
        return None

    def tem(self, janela, nome: str) -> bool:
        return self._por_nome(janela, nome) is not None

    def habilitado(self, janela, nome: str) -> bool:
        """O botao existe e aceita clique? Pelo handle (IsWindowEnabled), o mesmo que o pywinauto confere antes do
        clique pelo Windows (ElementNotEnabled, sem texto: o "falhou ()" do log de 2026-12-05)."""
        el = self._por_nome(janela, nome)
        if el is None:
            return False
        try:
            hwnd = int(el.element_info.handle or 0)
            if hwnd:
                import win32gui  # type: ignore
                return bool(win32gui.IsWindowEnabled(hwnd) and win32gui.IsWindowVisible(hwnd))
            return bool(el.is_enabled())
        except Exception:
            return True   # nao deu para ler: o clique confere de novo

    def titulo_atual(self, janela) -> str:
        """Titulo lido agora pelo Windows (o SmarTeam pode completar o titulo depois que a janela aparece)."""
        try:
            hwnd = int(janela.wrapper.element_info.handle or 0)
            if hwnd:
                import win32gui  # type: ignore
                janela.titulo = win32gui.GetWindowText(hwnd) or janela.titulo
        except Exception:
            pass
        return janela.titulo

    def clicar(self, janela, nome: str, por_mensagem: bool = False) -> None:
        el = self._por_nome(janela, nome)
        if el is None:
            raise ErroRobo("botao '{}' nao encontrado na janela '{}'".format(nome, janela.titulo))
        dono = self._handle_de(el)
        if dono and not self._habilitada(dono):
            raise JanelaBloqueada("nao cliquei em '{}': a janela '{}' esta bloqueada por outra janela aberta na frente "
                                  "({})".format(nome, janela.titulo, self._titulo(self._janela_ativa())))
        if por_mensagem:
            try:
                self._clicar_por_mensagem(el)
                time.sleep(1.0)
                return
            except Exception as e:
                log.info("ROBO | clique pelo Windows em %s falhou (%s %s); clique de mouse", nome, type(e).__name__, e)
        self._clique_de_mouse(el, "'{}' da janela '{}'".format(nome, janela.titulo))
        time.sleep(1.0)

    # --- clique de mouse e teclado so conferidos (2026-12-05: clique de mouse no botao SmarTeam da Browse caiu na
    # pasta START_UP da File Selection, que estava por cima; o robo nao conferia o que havia no ponto do clique)

    @staticmethod
    def _raiz(hwnd: int) -> int:
        import win32con  # type: ignore
        import win32gui  # type: ignore
        return int(win32gui.GetAncestor(hwnd, win32con.GA_ROOT) or 0) if hwnd else 0

    @staticmethod
    def _janela_no_ponto(x: int, y: int) -> int:
        import win32gui  # type: ignore
        return int(win32gui.WindowFromPoint((x, y)) or 0)

    @staticmethod
    def _habilitada(hwnd: int) -> bool:
        """A janela de primeiro nivel do controle aceita clique? Com uma janela modal aberta na frente, nao."""
        import win32con  # type: ignore
        import win32gui  # type: ignore
        return bool(win32gui.IsWindowEnabled(win32gui.GetAncestor(hwnd, win32con.GA_ROOT)))

    @staticmethod
    def _janela_ativa() -> int:
        import win32gui  # type: ignore
        return int(win32gui.GetForegroundWindow() or 0)

    def _titulo(self, hwnd: int) -> str:
        try:
            import win32gui  # type: ignore
            return win32gui.GetWindowText(self._raiz(hwnd)) or "sem titulo"
        except Exception:
            return "?"

    @staticmethod
    def _handle_de(el) -> int:
        """Handle do Windows do controle ou, se ele nao tem (item de menu, botao desenhado), do primeiro pai que tem."""
        atual = el
        for _ in range(40):
            if atual is None:
                return 0
            h = int(getattr(atual.element_info, "handle", 0) or 0)
            if h:
                return h
            try:
                atual = atual.parent()
            except Exception:
                return 0
        return 0

    def _clique_de_mouse(self, el, nome: str) -> None:
        """Clique de mouse de verdade so se, no ponto do clique, a janela da frente for a do proprio controle. Se outra
        janela estiver por cima, nao clica (o clique cairia nela)."""
        r = el.rectangle()
        x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
        dono, no_ponto = self._handle_de(el), self._janela_no_ponto(x, y)
        if not dono or not no_ponto or self._raiz(no_ponto) != self._raiz(dono):
            raise ErroRobo("nao cliquei em {}: no lugar dele na tela esta a janela '{}' (o clique cairia nela)".format(
                nome, self._titulo(no_ponto)))
        el.click_input()

    @staticmethod
    def _clicar_por_mensagem(el) -> None:
        """Clique mandado ao botao pelo Windows (WM_LBUTTONDOWN/UP no handle dele, pywinauto win32 click()): nao move
        o mouse e funciona com o botao fora da tela ou atras de outra janela. Os botoes do SmarTeam (TAdvGlowButton)
        tem handle proprio (o espiao mostra o id = handle)."""
        from pywinauto.controls.hwndwrapper import HwndWrapper  # type: ignore
        hwnd = int(el.element_info.handle or 0)
        if not hwnd:
            raise ErroRobo("botao sem handle do Windows")
        botao = HwndWrapper(hwnd)
        r = botao.client_rect()
        try:
            tela = el.rectangle()
            log.info("ROBO | clique pelo Windows: botao em (%s, %s)-(%s, %s) na tela", tela.left, tela.top,
                     tela.right, tela.bottom)
        except Exception:
            pass
        botao.click(coords=(max(1, r.width() // 2), max(1, r.height() // 2)))

    def focar(self, controle) -> None:
        controle.wrapper.set_focus()
        time.sleep(0.5)

    def trazer_para_tela(self, janela) -> str:
        """Poe a janela inteira dentro da area util do monitor onde ela esta (ou do principal), sem mudar o tamanho.
        Devolve o que fez, para o log."""
        import win32api  # type: ignore
        import win32con  # type: ignore
        import win32gui  # type: ignore
        hwnd = int(janela.wrapper.element_info.handle or 0)
        if not hwnd:
            return "sem handle"
        esq, topo, dir_, baixo = win32gui.GetWindowRect(hwnd)
        monitor = win32api.MonitorFromWindow(hwnd, win32con.MONITOR_DEFAULTTOPRIMARY)
        a_esq, a_topo, a_dir, a_baixo = win32api.GetMonitorInfo(monitor)["Work"]
        dentro = esq >= a_esq and topo >= a_topo and dir_ <= a_dir and baixo <= a_baixo
        if dentro:
            return "ja dentro da tela ({}, {})-({}, {})".format(esq, topo, dir_, baixo)
        largura, altura = dir_ - esq, baixo - topo
        novo_esq = min(max(esq, a_esq), max(a_esq, a_dir - largura))
        novo_topo = a_topo if altura >= a_baixo - a_topo else min(max(topo, a_topo), a_baixo - altura)
        win32gui.SetWindowPos(hwnd, 0, novo_esq, novo_topo, 0, 0,
                              win32con.SWP_NOSIZE | win32con.SWP_NOZORDER | win32con.SWP_NOACTIVATE)
        time.sleep(0.5)
        aviso = " (mais alta que a tela: o OK pode continuar fora, o clique pelo Windows cobre)" \
            if altura > a_baixo - a_topo else ""
        return "movida de ({}, {}) para ({}, {}), tamanho {}x{}, area util ({}, {})-({}, {}){}".format(
            esq, topo, novo_esq, novo_topo, largura, altura, a_esq, a_topo, a_dir, a_baixo, aviso)

    def texto(self, janela, ident: str) -> str:
        el = self._por_nome(janela, ident)
        return self._ler(el) if el is not None else ""

    def textos(self, janela) -> List[str]:
        """Textos fixos da janela (caixa de mensagem: o texto do erro), sem o dos botoes."""
        saida = []
        for el in janela.wrapper.descendants():
            info = el.element_info
            if str(info.control_type or "") in ("Text", "Edit", "Document"):
                texto = (self._ler(el) or str(info.name or "")).strip()
                if texto and texto not in saida:
                    saida.append(texto)
        return saida

    def descrever(self, janela, limite: int = 400) -> List[str]:
        """Controles da janela para o log: tipo, nome, id, classe, valor e posicao."""
        saida = []
        for el in janela.wrapper.descendants()[:limite]:
            info = el.element_info
            try:
                r = el.rectangle()
                pos = "({}, {})-({}, {})".format(r.left, r.top, r.right, r.bottom)
            except Exception:
                pos = "?"
            saida.append("{} {!r} id={} classe={} valor={!r} {}".format(
                info.control_type, info.name, info.automation_id, info.class_name, self._ler(el), pos))
        return saida

    def janelas_pendentes(self) -> List[str]:
        """Janelas do ciclo ainda abertas (Save As, Profile Card, erro, check-in, gravacao): com alguma delas o lote
        nao pode seguir para a proxima linha."""
        import win32gui  # type: ignore
        achadas = []

        def ver(hwnd, _):
            if win32gui.IsWindowVisible(hwnd):
                titulo, cls = win32gui.GetWindowText(hwnd), win32gui.GetClassName(hwnd)
                if (titulo in JANELAS_DO_CICLO or titulo.startswith(("Check In", RELATORIO_SMARTEAM)) or
                        cls in ("TfrmSaveAsDialog", "TfrmObjectAttribute")):
                    achadas.append(titulo or cls)
            return True

        win32gui.EnumWindows(ver, None)
        return achadas

    def livre(self, janela) -> bool:
        """A janela aceita clique (nao esta bloqueada por uma janela modal aberta na frente)?"""
        dono = self._handle_de(janela.wrapper)
        return bool(dono) and self._habilitada(dono)

    def campos(self, janela) -> List[ControleTela]:
        caixa = None
        for el in janela.wrapper.descendants():
            if el.element_info.class_name == "SMTScrollBox":
                caixa = el
                break
        if caixa is None:
            raise ErroRobo("janela {!r} sem o quadro de campos (SMTScrollBox)".format(janela.titulo))
        saida = []
        for el in caixa.children():
            info = el.element_info
            try:
                r = el.rectangle()
                retangulo = (r.left, r.top)
            except Exception:
                retangulo = None
            saida.append(ControleTela(str(info.control_type or ""), str(info.class_name or ""), self._ler(el), el,
                                      retangulo))
        return saida

    @staticmethod
    def _ler(el) -> str:
        # Mesma ordem do espiao, que leu a Phase "Production Release" no teste de clique (o robo nao usava
        # selected_text e, no 7o teste, nao reconheceu a Phase).
        valor = ""
        for metodo in ("get_value", "selected_text", "window_text"):
            try:
                v = getattr(el, metodo)()
                if v is not None and str(v).strip():
                    valor = str(v)
                    break
            except Exception:
                continue
        if not valor.strip():
            # A lista do SmarTeam pode mostrar o valor so no campo de texto de dentro (id 1001): le o filho.
            try:
                if str(el.element_info.control_type or "") == "ComboBox":
                    for filho in el.children():
                        texto = filho.window_text()
                        if texto and texto.strip():
                            return str(texto)
            except Exception:
                pass
        return valor

    def valor(self, controle) -> str:
        return self._ler(controle.wrapper)

    def digitar(self, controle, texto: str, lista: bool = False) -> None:
        if lista:
            self.escolher_na_lista(controle, texto)
            return
        alvo = controle.wrapper
        self._clique_de_mouse(alvo, "campo de texto")
        campo = int(alvo.element_info.handle or 0)
        if campo and self._foco_handle() != campo:
            time.sleep(0.5)
            if self._foco_handle() != campo:
                raise ErroRobo("depois do clique o foco nao ficou no campo: nao digitei")
        alvo.type_keys("^a{BACKSPACE}" + escapar_teclas(texto), with_spaces=True)
        time.sleep(0.5)

    @staticmethod
    def _foco_handle() -> int:
        """Handle do controle com o foco do teclado (o mesmo jeito do espiao, que viu o foco no Edit 1001)."""
        from pywinauto.uia_defines import IUIA  # type: ignore
        from pywinauto.uia_element_info import UIAElementInfo  # type: ignore
        return int(UIAElementInfo(IUIA().iuia.GetFocusedElement()).handle or 0)

    @staticmethod
    def _teclar(teclas: str) -> None:
        from pywinauto.keyboard import send_keys  # type: ignore
        send_keys(teclas, with_spaces=True)
        time.sleep(0.5)

    @staticmethod
    def _campo_da_lista(combo):
        for filho in combo.children():
            if str(filho.element_info.control_type or "") == "Edit":
                return filho
        raise ErroRobo("lista sem o campo de texto (Edit 1001)")

    def _pos_foco_no_campo(self, combo, campo, alvo_hwnd: int) -> bool:
        """Poe o foco no campo de texto da lista: primeiro sem mouse (set_focus); se nao der, clica nele, mas so se
        o centro do campo estiver dentro da area visivel do quadro de campos (nunca clica fora: OK/Cancel)."""
        try:
            campo.set_focus()
            time.sleep(0.4)
            if self._foco_handle() == alvo_hwnd:
                return True
        except Exception as e:
            log.info("ROBO | lista: set_focus falhou: %s", e)
        r, q = campo.rectangle(), combo.parent().rectangle()
        x, y = (r.left + r.right) // 2, (r.top + r.bottom) // 2
        if not (q.left < x < q.right and q.top < y < q.bottom):
            self.motivos_lista.append("campo da lista fora da area visivel da ficha: nao cliquei")
            return False
        try:
            self._clique_de_mouse(campo, "campo da lista")
        except ErroRobo as e:
            self.motivos_lista.append(str(e))
            return False
        time.sleep(0.4)
        return self._foco_handle() == alvo_hwnd

    def escolher_na_lista(self, controle, texto: str) -> None:
        """Lista do SmarTeam (SMTLookupCombo). 1o: como o usuario fez no teste de clique (espiao de 2026-12-01):
        entra no campo de texto da lista (Edit id 1001), escreve o valor e deixa assim (sem Tab; o OK da ficha
        confirma). So tecla depois de conferir que o foco esta nesse campo (6o teste real: tecla sem conferir o foco
        apagou o PN). 2o: mensagem do Windows (ComboBox win32). 3o: selecao da automacao (UIA). Nunca Esc (fechou a
        ficha). Se nada der, deixa como esta: o robo confere e espera o usuario."""
        combo = controle.wrapper
        alvo = texto.strip().upper()

        def certo() -> bool:
            return (self._ler(combo) or "").strip().upper() == alvo

        def como_o_usuario():
            campo = self._campo_da_lista(combo)
            alvo_hwnd = int(campo.element_info.handle or 0)
            if not alvo_hwnd:
                raise ErroRobo("campo de texto da lista sem handle")
            if not self._pos_foco_no_campo(combo, campo, alvo_hwnd):
                raise ErroRobo("o foco nao ficou no campo da lista: nao teclei nada")
            self._teclar("{END}+{HOME}{BACKSPACE}" + escapar_teclas(texto))
            if self._foco_handle() != alvo_hwnd:
                log.warning("ROBO | lista: depois de escrever, o foco saiu do campo da lista")

        def pelo_windows():
            from pywinauto.controls.win32_controls import ComboBoxWrapper  # type: ignore
            hwnd = int(combo.element_info.handle or 0)
            if not hwnd:
                raise ErroRobo("lista sem handle do Windows")
            caixa = ComboBoxWrapper(hwnd)
            itens = [str(i) for i in caixa.item_texts()]
            achado = next((i for i in itens if i.strip().upper() == alvo), None)
            if achado is None:
                raise ErroRobo("{} nao esta na lista ({})".format(texto, ", ".join(itens[:30])))
            caixa.select(achado)

        def pela_automacao():
            combo.select(texto)

        for tentativa in (como_o_usuario, pelo_windows, pela_automacao):
            try:
                tentativa()
            except Exception as e:
                log.info("ROBO | lista: %s falhou: %s", tentativa.__name__, e)
                self.motivos_lista.append("{} falhou: {}".format(tentativa.__name__, e))
            time.sleep(0.8)
            if certo():
                log.info("ROBO | lista: %s escolhido por %s", texto, tentativa.__name__)
                return
            self.motivos_lista.append("{}: a lista ficou {!r}".format(tentativa.__name__, self._ler(combo)))

def executar(config: Config, pn_antigo: str, pn_novo: str, conferir=None, tela=None,
             anotar: Callable[[str], None] = print, checkin_feito: Optional[Callable[[], bool]] = None,
             trocas: Optional[List[TrocaRobo]] = None, depois_do_save_as: Optional[Callable[[], str]] = None,
             vigiar: Optional[Callable[[], str]] = None, drawing_code: str = "",
             drawing_code_afetado: Optional[str] = None, pn_do_arquivo: str = "",
             posicoes: Optional[Callable[[str], str]] = None, project_code: str = "") -> str:
    return Robo(tela or TelaPywinauto(), config, anotar, checkin_feito=checkin_feito,
                depois_do_save_as=depois_do_save_as, vigiar=vigiar, drawing_code=drawing_code,
                drawing_code_afetado=drawing_code_afetado, pn_do_arquivo=pn_do_arquivo, posicoes=posicoes,
                project_code=project_code).executar(pn_antigo, pn_novo, conferir, trocas)


def abrir_liberado(config: Config, pn: str, rev: str, classe: str, tela=None,
                   anotar: Callable[[str], None] = print) -> None:
    """O robo abre o liberado pelo SmarTeam (Open For > read-only), como o usuario. Erro = o ciclo pede ao usuario."""
    Robo(tela or TelaPywinauto(), config, anotar).abrir_liberado(pn, rev, classe)


def janelas_pendentes(tela=None) -> List[str]:
    """Titulos das janelas do ciclo ainda abertas na tela (vazio = tela limpa para a proxima linha do lote)."""
    return (tela or TelaPywinauto()).janelas_pendentes()
