"""Relatorio JSON de cada montagem do lote (pedido do usuario, 2026-12-05): resultado_<PN NOVO>.json na pasta
"resultados" ao lado da planilha, com o que importa do passo do 3D (PN afetado e novo, revisoes, Drawing Code, ECCN,
trocas, componentes no SmarTeam, arvore do liberado, acoes manuais, etapas, erro).
So escreve o arquivo; nada e gravado no SmarTeam nem no CATIA. Uma rodada nova do mesmo PN substitui o arquivo."""
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

PASTA = "resultados"
STATUS_OK = ("OK", "ENSAIO OK")


def nome_do_arquivo(tarefa) -> str:
    base = (tarefa.pn_novo or "").strip() or "linha{}".format(tarefa.linhas[0] if tarefa.linhas else "")
    if getattr(tarefa, "revisao", False):   # PN NOVO = REVISION: varias linhas teriam o mesmo nome
        base = "{}_REVISION".format((tarefa.pn_afetado or "").strip() or base)
    seguro = "".join(c if c.isalnum() or c in "-_." else "_" for c in base)
    return "resultado_{}.json".format(seguro)


def etapas_limpas(linhas: List[str]) -> List[str]:
    """As linhas que o ciclo e o robo mostraram nesta montagem, sem recuo, sem o "robo: " e sem repeticao seguida."""
    saida = []
    for linha in linhas:
        texto = " ".join(str(linha).split())
        if texto.startswith("robo: "):
            texto = texto[len("robo: "):]
        if texto and (not saida or saida[-1] != texto):
            saida.append(texto)
    return saida


def montar(tarefa, status: str, texto: str, etapas: List[str], dados: Optional[Dict[str, Any]] = None,
           agora: Optional[datetime] = None) -> Dict[str, Any]:
    dados = dados or {}
    limpas = etapas_limpas(etapas)
    sucesso = status in STATUS_OK
    relatorio = {
        "data": (agora or datetime.now()).strftime("%Y-%m-%dT%H:%M:%S"),
        "nivel": tarefa.nivel,
        "linhas_da_planilha": list(tarefa.linhas),
        "pn_afetado": tarefa.pn_afetado,
        "revisao_liberada": dados.get("revisao_liberada", ""),
        "novo_pn": tarefa.pn_novo,
        "revisao_nova": dados.get("revisao_nova", ""),
        "id_smarteam": dados.get("id_smarteam"),
        "estado": dados.get("estado", ""),
        "drawing_code": dados.get("drawing_code", tarefa.drawing_code),
        "eccn": dados.get("eccn", ""),
        "trocas": [{"de": de, "para": para} for de, para in tarefa.trocas.items()],
        "componentes_no_smarteam": dados.get("componentes_no_smarteam", []),
        "arvore_do_liberado": dados.get("arvore_do_liberado", ""),
        "acoes_manuais": [e for e in limpas if "FALTA VOCE" in e],
        "etapas": limpas,
        "status": status,
        "sucesso": sucesso,
        "erro": "" if sucesso else texto,
        "observacao": texto if sucesso else "",
    }
    if dados.get("leitura_do_smarteam"):
        relatorio["leitura_do_smarteam"] = dados["leitura_do_smarteam"]
    return relatorio


def gravar(pasta: Path, tarefa, status: str, texto: str, etapas: List[str],
           dados: Optional[Dict[str, Any]] = None) -> Path:
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    destino = pasta / nome_do_arquivo(tarefa)
    conteudo = json.dumps(montar(tarefa, status, texto, etapas, dados), ensure_ascii=False, indent=2)
    destino.write_text(conteudo + "\n", encoding="utf-8")
    return destino


class Registro(object):
    """Repassa cada linha para quem mostra (terminal, janela) e guarda, para as etapas do relatorio."""

    def __init__(self, anotar):
        self.anotar = anotar
        self.linhas: List[str] = []

    def __call__(self, texto: str) -> None:
        self.linhas.append(texto)
        self.anotar(texto)
