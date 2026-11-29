"""Regras do SmarTeam da empresa sobre as linhas da pesquisa por PN. Sem COM: so dados.

Base (sonda de 2026-11-29, SELECT em TN_DOCUMENTATION por CN_PART_NUMBER):
  - um PN traz uma linha por documento e revisao: classe 687 (CATIA Part), 688 (CATIA Product),
    684 (CATIA Drawing), 258 (Document: PDF/zip) e outras;
  - revisao liberada = so a letra ("NC", "A", "B"...), STATE 3;
  - iteracao = letra + ponto + numero ("NC.00", "NC.01", "C.000"), STATE 1. As iteracoes de uma
    revisao ja liberada ficam como historico; iteracao de uma revisao SEM linha liberada = em andamento;
  - TDM_ID e o mesmo em todas as revisoes do mesmo documento;
  - um PN pode ter varios desenhos (TDM_ID diferentes): o principal tem FILE_NAME comecando com o PN;
    os de ECN comecam com "ECN".
Os codigos de STATE ficam no config (SMARTEAM_STATE_LIBERADO), ate a tabela de estados confirmar.
"""
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional

from .modelos import CHECKED_IN, LIBERADO, TIPO_2D, TIPO_3D

CLASSES_3D = (687, 688)        # CATIA Part, CATIA Product
CLASSES_2D = (684,)            # CATIA Drawing
STATE_LIBERADO_PADRAO = "3"
STATE_CHECKED_IN_PADRAO = "1"
REVISAO_INICIAL = "NC"


@dataclass
class LinhaDocumento:
    classe: int
    id: int
    tdm_id: str
    pn: str
    rev: str
    state: str
    phase: str
    arquivo: str

    @classmethod
    def de_registro(cls, registro: Dict[str, object]) -> "LinhaDocumento":
        def texto(chave):
            valor = registro.get(chave)
            return "" if valor is None else str(valor).strip()
        return cls(classe=int(float(texto("CLASS_ID") or 0)), id=int(float(texto("OBJECT_ID") or 0)),
                   tdm_id=texto("TDM_ID"), pn=texto("CN_PART_NUMBER"), rev=texto("REVISION"),
                   state=texto("STATE"), phase=texto("PHASE"), arquivo=texto("FILE_NAME"))

    @property
    def tipo(self) -> Optional[str]:
        if self.classe in CLASSES_3D:
            return TIPO_3D
        if self.classe in CLASSES_2D:
            return TIPO_2D
        return None

    @property
    def iteracao(self) -> bool:
        return "." in self.rev

    @property
    def revisao_base(self) -> str:
        return self.rev.split(".")[0].strip().upper()


def chave_revisao(rev: str) -> tuple:
    """Ordem das revisoes: NC < A < B < ... < Z < AA < AB. Iteracao (C.000) fica logo antes da letra."""
    base = rev.split(".")[0].strip().upper()
    if base == REVISAO_INICIAL:
        return (0, 0, "")
    return (1, len(base), base)


def liberado(linha: LinhaDocumento, state_liberado: str = STATE_LIBERADO_PADRAO) -> bool:
    return not linha.iteracao and linha.state == state_liberado


def estado(linha: LinhaDocumento, state_liberado: str = STATE_LIBERADO_PADRAO) -> str:
    return LIBERADO if liberado(linha, state_liberado) else CHECKED_IN


def do_tipo(linhas: Iterable[LinhaDocumento], tipo: str) -> List[LinhaDocumento]:
    return [l for l in linhas if l.tipo == tipo]


def liberado_mais_recente(linhas: Iterable[LinhaDocumento], tipo: str,
                          state_liberado: str = STATE_LIBERADO_PADRAO) -> Optional[LinhaDocumento]:
    candidatos = [l for l in do_tipo(linhas, tipo) if liberado(l, state_liberado)]
    return max(candidatos, key=lambda l: chave_revisao(l.rev)) if candidatos else None


def chave_recente(linha: LinhaDocumento) -> tuple:
    """Ordem por recencia, iteracoes incluidas: NC.00 < NC.06 < NC < A.000 < A < B.000 ..."""
    numero = linha.rev.split(".", 1)[1] if linha.iteracao else ""
    return (chave_revisao(linha.rev), 0 if linha.iteracao else 1, int(numero) if numero.isdigit() else 0, linha.id)


def mais_recente(linhas: Iterable[LinhaDocumento], tipo: str) -> Optional[LinhaDocumento]:
    """Documento mais recente do tipo, em qualquer estado (ex.: PN novo ainda em trabalho, NC.00)."""
    candidatos = do_tipo(linhas, tipo)
    return max(candidatos, key=chave_recente) if candidatos else None


def em_andamento(linhas: Iterable[LinhaDocumento], tipo: str, state_liberado: str = STATE_LIBERADO_PADRAO,
                 pn: Optional[str] = None) -> List[LinhaDocumento]:
    """Iteracoes posteriores a ultima revisao liberada do mesmo documento (TDM_ID), ou de documento que
    nunca foi liberado (ex.: D.000 com C liberado; NC.00 de PN novo). Iteracoes da revisao liberada ou de
    antes dela sao historico (dados reais: NC.00/NC.01 com A liberada; C.000 com C liberada).
    pn: no 2D, so o desenho principal (arquivo comeca com o PN); desenho de ECN aberto nao bloqueia."""
    linhas = do_tipo(linhas, tipo)
    if tipo == TIPO_2D and pn:
        linhas = [l for l in linhas if l.arquivo.upper().startswith(pn.strip().upper())]
    ultima = {}
    for l in linhas:
        if liberado(l, state_liberado):
            ultima[l.tdm_id] = max(ultima.get(l.tdm_id, chave_revisao(l.rev)), chave_revisao(l.rev))
    return [l for l in linhas
            if l.iteracao and (l.tdm_id not in ultima or chave_revisao(l.rev) > ultima[l.tdm_id])]


def desenho_principal(linhas: Iterable[LinhaDocumento], pn: str,
                      state_liberado: str = STATE_LIBERADO_PADRAO) -> Optional[LinhaDocumento]:
    """Desenho liberado mais recente cujo arquivo comeca com o PN (os de ECN comecam com "ECN").
    Regra provisoria: a ligacao desenho -> 3D no SmarTeam ainda vai ser confirmada pela sonda."""
    prefixo = pn.strip().upper()
    principais = [l for l in do_tipo(linhas, TIPO_2D)
                  if l.arquivo.upper().startswith(prefixo) and liberado(l, state_liberado)]
    return max(principais, key=lambda l: chave_revisao(l.rev)) if principais else None


def resumo(linhas: List[LinhaDocumento], pn: str, state_liberado: str = STATE_LIBERADO_PADRAO) -> List[str]:
    """Texto curto do que o ciclo entenderia deste PN (para o usuario conferir com a tela do SmarTeam)."""
    saida = []
    for tipo in (TIPO_3D, TIPO_2D):
        if tipo == TIPO_3D:
            atual = liberado_mais_recente(linhas, tipo, state_liberado)
        else:
            atual = desenho_principal(linhas, pn, state_liberado)
        andamento = em_andamento(linhas, tipo, state_liberado, pn=pn)
        saida.append("{} liberado mais recente: {} | em andamento: {}".format(
            tipo, "rev {} (id {}, {}, {})".format(atual.rev, atual.id, atual.tdm_id, atual.arquivo) if atual else "NENHUM",
            ", ".join("rev {} ({})".format(l.rev, l.tdm_id) for l in andamento) or "nada"))
    outros = sorted({l.tdm_id for l in do_tipo(linhas, TIPO_2D)} -
                    {d.tdm_id for d in [desenho_principal(linhas, pn, state_liberado)] if d})
    if outros:
        saida.append("outros desenhos do PN (ECN etc.): {}".format(", ".join(outros)))
    return saida
