"""Tempos de cada montagem a partir de um log do ciclo/lote (so leitura): `python -m ciclopn tempos [log]`.

Pedido do usuario (2026-12-08): acompanhar os tempos e ver o que pode melhorar. Corta o log em montagens (linha
"CICLO | inicio"), acha as linhas que marcam cada etapa e calcula quanto cada etapa levou pela hora das linhas.
Junta tambem as linhas "ROBO | tempo: ..." que o robo grava. Grava <raiz>/tempos.txt e devolve o texto."""
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple

LINHA = re.compile(r"^(\d\d):(\d\d):(\d\d) \| \w+\s*\| (.*)$")
INICIO = re.compile(r"CICLO \| inicio \| \S+ (\S+) -> (\S+)")

# (marca, texto da etapa que TERMINA nesta marca, expressao). Ordem do ciclo; a etapa vai da marca anterior achada
# ate esta. "ultima": usa a ultima linha que bate (varias trocas), senao a primeira.
MARCAS: List[Tuple[str, str, str, bool]] = [
    ("save_as", "ciclo abre o liberado (antes do robo)", r"ROBO \| menu SmarTeam > Save As", False),
    ("save", "menu Save As ate clicar Save", r"ROBO \| janela .*clicando Save$", False),
    ("ficha", "Save ate o robo ver o Profile Card", r"ROBO \| Profile Card: ", False),
    ("ficha_ok", "preencher o Profile Card", r"ROBO \| (Profile Card conferido|Profile Card fechado)", False),
    ("gravado", "OK da ficha ate gravacao e vigia", r"ROBO \| depois do Save As: arvore", False),
    ("catia", "PN e ECCN no CATIA", r"ROBO \| documento novo conferido", False),
    ("troca", "troca(s) de componente", r"ROBO \| troca conferida no CATIA", True),
    ("checkin", "ate o menu Check In", r"ROBO \| menu SmarTeam > Life Cycle > Check In", False),
    ("checkin_ok", "menu Check In ate clicar o botao", r"ROBO \| janela 'Check In.*clicando", False),
    ("checkin_fim", "check-in, espera de erro e vigia", r"ROBO \| depois do check-in: arvore", False),
    ("fim", "conferencia final e resultado", r"LOTE \| nivel|CICLO \| (ERRO|PARCIAL)|LOTE \| .*\| (ERRO|PARCIAL)", False),
]
_MARCAS = [(m, t, re.compile(e), u) for m, t, e, u in MARCAS]


def _segundos(h: str, m: str, s: str) -> int:
    return int(h) * 3600 + int(m) * 60 + int(s)


def ler_linhas(texto: str) -> List[Tuple[int, str]]:
    """(segundos desde o comeco do dia, mensagem). Passou da meia-noite: soma um dia."""
    saida, anterior, dia = [], None, 0
    for bruta in texto.splitlines():
        m = LINHA.match(bruta.strip())
        if not m:
            continue
        t = _segundos(*m.groups()[:3])
        if anterior is not None and t + dia < anterior - 3600:   # voltou mais de 1 h: virou o dia
            dia += 86400
        anterior = t + dia
        saida.append((t + dia, m.group(4)))
    return saida


def montagens(linhas: List[Tuple[int, str]]) -> List[Dict]:
    """Uma entrada por "CICLO | inicio": PNs, hora de inicio e de fim, marcas achadas e linhas "ROBO | tempo:"."""
    saida: List[Dict] = []
    atual: Optional[Dict] = None
    for t, msg in linhas:
        m = INICIO.search(msg)
        if m:
            atual = {"antigo": m.group(1), "novo": m.group(2), "inicio": t, "fim": t, "marcas": {}, "robo": []}
            saida.append(atual)
            continue
        if atual is None:
            continue
        atual["fim"] = t
        if "ROBO | tempo" in msg:
            atual["robo"].append(msg.split("ROBO | ", 1)[1])
        for marca, _, expr, ultima in _MARCAS:
            if expr.search(msg) and (ultima or marca not in atual["marcas"]):
                atual["marcas"][marca] = t
    return saida


def etapas(montagem: Dict) -> List[Tuple[str, int]]:
    """(etapa, segundos) entre marcas consecutivas achadas, comecando no inicio da montagem."""
    saida, anterior = [], montagem["inicio"]
    for marca, texto, _, _ in _MARCAS:
        t = montagem["marcas"].get(marca)
        if t is None:
            continue
        saida.append((texto, t - anterior))
        anterior = t
    return saida


def _mmss(segundos: float) -> str:
    segundos = int(round(segundos))
    return "{}:{:02d}".format(segundos // 60, segundos % 60) if segundos >= 60 else "{} s".format(segundos)


def relatorio(texto_do_log: str) -> str:
    lista = montagens(ler_linhas(texto_do_log))
    if not lista:
        return "Nenhuma montagem no log (linha 'CICLO | inicio' nao encontrada)."
    partes, soma, quantas = [], {}, {}
    for i, mont in enumerate(lista, 1):
        total = mont["fim"] - mont["inicio"]
        partes.append("Montagem {}: {} -> {}  (total {})".format(i, mont["antigo"], mont["novo"], _mmss(total)))
        for texto, seg in etapas(mont):
            partes.append("  {:<42} {:>7}{}".format(texto, _mmss(seg), "  <-- maior" if total and seg >= 0.25 * total
                                                     else ""))
            soma[texto] = soma.get(texto, 0) + seg
            quantas[texto] = quantas.get(texto, 0) + 1
        if mont["robo"]:
            partes.append("  medido pelo robo:")
            partes.extend("    " + r for r in mont["robo"])
        partes.append("")
    if len(lista) > 1:
        partes.append("Media por etapa ({} montagens):".format(len(lista)))
        for _, texto, _, _ in _MARCAS:
            if texto in soma:
                partes.append("  {:<42} {:>7}".format(texto, _mmss(soma[texto] / quantas[texto])))
    return "\n".join(partes)


def log_mais_recente(pasta: Path, ignorar: Optional[Path] = None) -> Optional[Path]:
    """Log mais novo da pasta que tenha montagem (o proprio comando tempos abre um log novo, que fica de fora)."""
    candidatos = sorted(pasta.glob("CicloPN_*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
    for arquivo in candidatos:
        if ignorar is not None and arquivo.resolve() == ignorar.resolve():
            continue
        try:
            if "CICLO | inicio" in arquivo.read_text(encoding="utf-8", errors="replace"):
                return arquivo
        except OSError:
            continue
    return None


def executar(raiz: Path, arquivo: Optional[Path] = None, log_atual: Optional[Path] = None) -> Tuple[Path, str]:
    """Le o log (o dado ou o mais recente com montagem), grava <raiz>/tempos.txt e devolve (arquivo lido, texto)."""
    if arquivo is None:
        arquivo = log_mais_recente(Path(raiz) / "logs", ignorar=log_atual)
        if arquivo is None:
            raise FileNotFoundError("nenhum log com montagem em {}".format(Path(raiz) / "logs"))
    texto = "Tempos do log {}\n\n{}".format(arquivo, relatorio(Path(arquivo).read_text(encoding="utf-8",
                                                                                      errors="replace")))
    destino = Path(raiz) / "tempos.txt"
    try:
        destino.write_text(texto, encoding="utf-8")
    except OSError:
        pass   # sem gravar o arquivo, o texto ainda sai no terminal
    return Path(arquivo), texto
