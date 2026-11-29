"""Ordem de implementacao das linhas da CRF: pecas primarias primeiro, depois as montagens que as usam.

So leitura. Para cada linha que entra no ciclo, pega o 3D Liberado do PN afetado e os componentes
diretos dele no SmarTeam. Uma linha depende de outra quando o PN da outra e componente do seu 3D.
Nivel 1 = nao depende de nenhuma linha da CRF (peca primaria, ou montagem sem componente na CRF);
nivel N = 1 + o maior nivel das linhas de que depende. O ciclo exige essa ordem: a linha da montagem
troca o componente pelo PN novo, que so existe depois da linha da peca rodar.
"""
import csv
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from .config import Config
from .erros import ErroSmarTeam
from .modelos import REIDENTIFICACAO, TIPO_3D

log = logging.getLogger("ciclopn.ordem_crf")


@dataclass
class LinhaOrdem:
    linha: int
    pn_afetado: str
    pn_novo: str
    tipo: str
    nivel: Optional[int] = None                 # None = nao deu para saber (sem 3D Liberado, erro...)
    depende_de: List[int] = field(default_factory=list)   # linhas da CRF que sao componentes desta
    observacao: str = ""

    def texto(self) -> str:
        pedido = "{} -> {}".format(self.pn_afetado, self.pn_novo) if self.tipo == REIDENTIFICACAO \
            else "revisao de {}".format(self.pn_afetado)
        texto = "linha {}: {}".format(self.linha, pedido)
        if self.depende_de:
            texto += " | depois das linhas {}".format(", ".join(str(l) for l in self.depende_de))
        if self.observacao:
            texto += " | {}".format(self.observacao)
        return texto


def ordenar(itens, smarteam) -> List[LinhaOrdem]:
    """Linhas da CRF (crf.ItemCRF) com nivel e dependencias, na ordem de implementacao."""
    linhas = [LinhaOrdem(it.linha, it.pedido.pn_antigo, it.pedido.pn_novo, it.pedido.tipo)
              for it in itens if it.pedido is not None]
    por_pn: Dict[str, List[LinhaOrdem]] = {}
    for l in linhas:
        por_pn.setdefault(l.pn_afetado.strip().upper(), []).append(l)

    carregar = getattr(smarteam, "carregar_pns", None)
    if carregar is not None:
        carregar(list(por_pn))
    for l in linhas:
        try:
            doc3d = smarteam.pesquisar(l.pn_afetado, TIPO_3D)
        except ErroSmarTeam as e:
            l.observacao = "sem nivel: {}".format(e)
            continue
        try:
            componentes = smarteam.componentes(doc3d)
        except ErroSmarTeam as e:
            l.observacao = "sem nivel: nao li os componentes ({})".format(e)
            continue
        depende = set()
        for c in componentes:
            for outra in por_pn.get(c.pn.strip().upper(), []):
                if outra is not l:
                    depende.add(outra.linha)
        l.depende_de = sorted(depende)
        l.nivel = 0   # marca "tem 3D": o nivel de verdade sai abaixo

    por_linha = {l.linha: l for l in linhas}

    def nivel(l: LinhaOrdem, caminho: tuple) -> Optional[int]:
        if l.nivel is None:
            return None
        if l.nivel > 0:
            return l.nivel
        if l.linha in caminho:   # nao acontece numa estrutura de verdade; evita laco
            l.observacao = "dependencia circular com as linhas {}".format(", ".join(str(x) for x in caminho))
            return None
        niveis = [nivel(por_linha[d], caminho + (l.linha,)) for d in l.depende_de]
        if any(n is None for n in niveis):
            l.observacao = l.observacao or "depende de linha sem nivel"
        l.nivel = 1 + max([n for n in niveis if n is not None], default=0)
        return l.nivel

    for l in linhas:
        nivel(l, ())
    return sorted(linhas, key=lambda l: (l.nivel is None, l.nivel or 0, l.linha))


def gravar_csv(ordem: List[LinhaOrdem], arquivo: Path) -> Path:
    """CSV com ; (abre direto no Excel em portugues)."""
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    with open(str(arquivo), "w", encoding="utf-8-sig", newline="") as f:
        escrita = csv.writer(f, delimiter=";")
        escrita.writerow(["ordem", "nivel", "linha", "PN afetado", "PN novo", "tipo", "depois das linhas", "observacao"])
        for i, l in enumerate(ordem, 1):
            escrita.writerow([i, l.nivel if l.nivel is not None else "?", l.linha, l.pn_afetado,
                              l.pn_novo if l.tipo == REIDENTIFICACAO else "", l.tipo.lower(),
                              ", ".join(str(d) for d in l.depende_de), l.observacao])
    return arquivo


def relatorio(ordem: List[LinhaOrdem]) -> List[str]:
    saida = []
    niveis = sorted({l.nivel for l in ordem if l.nivel is not None})
    for n in niveis:
        grupo = [l for l in ordem if l.nivel == n]
        titulo = "pecas primarias / sem componente na CRF" if n == 1 else "montagens (depois do nivel {})".format(n - 1)
        saida.append("Nivel {} - {} ({} linha(s)):".format(n, titulo, len(grupo)))
        saida.extend("  " + l.texto() for l in grupo)
    sem = [l for l in ordem if l.nivel is None]
    if sem:
        saida.append("Sem nivel ({} linha(s)) - confira a mao:".format(len(sem)))
        saida.extend("  " + l.texto() for l in sem)
    return saida


def executar(config: Config, arquivo_crf, smarteam=None) -> int:
    from .crf import ler_itens
    from .smarteam_real import SmarTeamReal
    itens = ler_itens(arquivo_crf, config)
    log.info("ORDEM | etapa: %d linha(s) da CRF entram no ciclo", sum(1 for it in itens if it.pedido))
    st = smarteam or SmarTeamReal(config)
    ordem = ordenar(itens, st)
    for texto in relatorio(ordem):
        log.info("ORDEM | %s", texto)
    nome = "{}_ordem_{:%Y%m%d_%H%M%S}.csv".format(Path(str(arquivo_crf)).stem, datetime.now())
    destino = gravar_csv(ordem, Path(str(config.raiz)) / "ordem_crf" / nome)
    log.info("ORDEM | planilha da ordem (abre no Excel): %s", destino)
    return 0
