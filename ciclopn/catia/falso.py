"""CATIA falso, para testes automaticos sem CATIA.

Cada "arquivo CATIA" e um JSON:
  peca:     {"tipo": "part", "part_number": "PN1000"}
  montagem: {"tipo": "product", "part_number": "M500",
             "componentes": [{"instancia": "PN1000.1", "arquivo": "<caminho>",
                              "part_number": "PN1000", "posicao": [12 numeros],
                              "componentes": [...]}]}
  desenho:  {"tipo": "drawing", "vistas": [{"nome": "Frente", "link": "<caminho>", "cotas": 4}]}

Ele respeita o somente leitura (como o CATIA, nao salva por cima de um Liberado) e
permite simular defeitos: perder a posicao na troca, perder cotas, falhar a macro.
"""
import json
import os
import stat
from pathlib import Path
from typing import Any, Dict, List, Sequence

from ..modelos import Posicao, ResultadoDesenho, ResultadoSubstituicao
from .base import Catia, ErroCatia, ForaDoLugar, posicao_confere

POSICAO_ORIGEM = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0]


class DocumentoFalso:
    def __init__(self, caminho: Path, dados: Dict[str, Any]):
        self.caminho = caminho
        self.dados = dados
        self.aberto = True


def criar_peca(caminho: Path, part_number: str) -> None:
    _gravar(caminho, {"tipo": "part", "part_number": part_number})


def criar_montagem(caminho: Path, part_number: str, componentes: List[Dict[str, Any]]) -> None:
    _gravar(caminho, {"tipo": "product", "part_number": part_number, "componentes": componentes})


def criar_desenho(caminho: Path, vistas: List[Dict[str, Any]]) -> None:
    _gravar(caminho, {"tipo": "drawing", "vistas": vistas})


def ler(caminho: Path) -> Dict[str, Any]:
    return json.loads(Path(caminho).read_text(encoding="utf-8"))


def _gravar(caminho: Path, dados: Dict[str, Any]) -> None:
    Path(caminho).write_text(json.dumps(dados, indent=2), encoding="utf-8")


class CatiaFalso(Catia):
    def __init__(self, perder_posicao: bool = False, perder_cotas: bool = False,
                 falhar_macro: bool = False, falhar_em: str = "", salvar_sem_gravar: bool = False):
        self.perder_posicao = perder_posicao
        self.perder_cotas = perder_cotas
        self.falhar_macro = falhar_macro
        self.salvar_sem_gravar = salvar_sem_gravar   # imita o Save() do R20: nao grava e nao avisa
        self.falhar_em = falhar_em          # nome de um metodo para falhar de proposito
        self.abertos: List[DocumentoFalso] = []
        self.macros_executadas: List[Dict[str, Any]] = []

    def _talvez_falhar(self, metodo: str) -> None:
        if self.falhar_em == metodo:
            raise ErroCatia("falha forcada no CATIA falso: {}".format(metodo))

    def abrir(self, caminho: Path) -> DocumentoFalso:
        self._talvez_falhar("abrir")
        caminho = Path(caminho)
        if not caminho.exists():
            raise ErroCatia("arquivo nao encontrado: {}".format(caminho))
        for aberto in self.abertos:   # como o CATIA: arquivo ja aberto devolve o mesmo documento
            if aberto.caminho == caminho:
                return aberto
        doc = DocumentoFalso(caminho, ler(caminho))
        self.abertos.append(doc)
        return doc

    def salvar(self, documento: DocumentoFalso) -> None:
        self._talvez_falhar("salvar")
        if not (os.stat(documento.caminho).st_mode & stat.S_IWRITE):
            raise ErroCatia("arquivo somente leitura, o CATIA nao salva: {}".format(documento.caminho))
        if self.salvar_sem_gravar:
            return
        _gravar(documento.caminho, documento.dados)

    def fechar(self, documento: DocumentoFalso) -> None:
        documento.aberto = False
        if documento in self.abertos:
            self.abertos.remove(documento)

    def part_number(self, documento: DocumentoFalso) -> str:
        return documento.dados["part_number"]

    def componentes_diretos(self, documento: DocumentoFalso) -> List[str]:
        return [c["part_number"] for c in documento.dados.get("componentes", [])]

    def posicoes_diretas(self, documento: DocumentoFalso) -> List[Any]:
        return [(c["instancia"], c["part_number"], Posicao(list(c["posicao"])))
                for c in documento.dados.get("componentes", [])]

    def conferir_posicoes(self, documento: DocumentoFalso, esperadas: List[Any], tolerancia: float,
                          restaurar: bool) -> List[str]:
        atuais = {c["instancia"]: c for c in documento.dados.get("componentes", [])}
        textos, fora = [], []
        for nome, pn, esperada in esperadas:
            comp = atuais.get(nome)
            if comp is None:
                raise ForaDoLugar("a instancia {} ({}) nao esta mais na montagem".format(nome, pn))
            agora = Posicao(list(comp["posicao"]))
            if posicao_confere(esperada, agora, tolerancia):
                continue
            if not restaurar:
                fora.append("{} ({}) saiu da posicao (diferenca {:.3f})".format(nome, pn, esperada.diferenca(agora)))
                continue
            comp["posicao"] = list(esperada.valores)
            textos.append("{} ({}) tinha saido da posicao (diferenca {:.3f}): devolvida ao lugar".format(
                nome, pn, esperada.diferenca(agora)))
        if fora:
            raise ForaDoLugar("; ".join(fora))
        return textos

    def atualizar(self, documento: DocumentoFalso) -> bool:
        """Imita o Update com restricao de montagem: dados["restricoes"] = {instancia: posicao} leva a instancia para
        essa posicao em todo Update (a restricao puxa a peca)."""
        self._talvez_falhar("atualizar")
        puxar = documento.dados.get("restricoes", {})
        for c in documento.dados.get("componentes", []):
            if c["instancia"] in puxar:
                c["posicao"] = list(puxar[c["instancia"]])
        return True

    def restricoes_com(self, documento: DocumentoFalso, instancias: List[str]) -> List[str]:
        return ["Restricao de {}".format(n) for n in instancias if n in documento.dados.get("restricoes", {})]

    def ativo(self) -> Any:
        """Como o CATIA: o ultimo documento aberto fica na frente."""
        return self.abertos[-1] if self.abertos else None

    def somente_leitura(self, documento: DocumentoFalso) -> bool:
        try:
            return not (os.stat(documento.caminho).st_mode & stat.S_IWRITE)
        except OSError:
            return False

    def definir_part_number(self, documento: DocumentoFalso, novo_pn: str) -> None:
        self._talvez_falhar("definir_part_number")
        documento.dados["part_number"] = novo_pn

    def substituir_componente(self, montagem: DocumentoFalso, pn_antigo: str, caminho_novo: Path,
                              tolerancia: float) -> List[ResultadoSubstituicao]:
        self._talvez_falhar("substituir_componente")
        if montagem.dados.get("tipo") != "product":
            raise ErroCatia("{} nao e uma montagem".format(montagem.caminho.name))
        novo_pn = ler(Path(caminho_novo))["part_number"]
        resultados: List[ResultadoSubstituicao] = []
        for comp in montagem.dados["componentes"]:
            if comp["part_number"] != pn_antigo:
                continue
            antes = Posicao(list(comp["posicao"]))
            comp["arquivo"] = str(caminho_novo)
            comp["part_number"] = novo_pn
            if self.perder_posicao:
                comp["posicao"] = list(POSICAO_ORIGEM)   # o que o CATIA pode fazer numa troca
            depois = Posicao(list(comp["posicao"]))
            restaurada = False
            if not posicao_confere(antes, depois, tolerancia):
                comp["posicao"] = list(antes.valores)
                depois = Posicao(list(comp["posicao"]))
                restaurada = True
            resultados.append(ResultadoSubstituicao(comp["instancia"], montagem.dados["part_number"],
                                                    antes, depois, restaurada))
        if not resultados:
            if _existe_em_sub(montagem.dados["componentes"], pn_antigo):
                raise ErroCatia("{} so aparece dentro de submontagem de {}: a submontagem tambem precisa de "
                                "nova versao (ainda nao suportado)".format(pn_antigo, montagem.dados["part_number"]))
            raise ErroCatia("{} nao e componente de {}".format(pn_antigo, montagem.dados["part_number"]))
        return resultados

    def religar_desenho(self, desenho: DocumentoFalso, caminho_antigo: Path, caminho_novo: Path) -> ResultadoDesenho:
        self._talvez_falhar("religar_desenho")
        self.abrir(caminho_novo)   # como o CatiaCOM: abre o 3D novo para ligar as vistas
        vistas = desenho.dados["vistas"]
        cotas_antes = sum(v.get("cotas", 0) for v in vistas)
        religadas = 0
        for v in vistas:
            if Path(v["link"]) == Path(caminho_antigo):
                v["link"] = str(caminho_novo)
                religadas += 1
                if self.perder_cotas and v.get("cotas", 0) > 0:
                    v["cotas"] -= 1
        cotas_depois = sum(v.get("cotas", 0) for v in vistas)
        ainda = [v["nome"] for v in vistas if Path(v["link"]) == Path(caminho_antigo)]
        return ResultadoDesenho(len(vistas), religadas, cotas_antes, cotas_depois, ainda)

    def executar_macro(self, biblioteca: str, tipo: str, programa: str, funcao: str,
                       parametros: Sequence[Any]) -> Any:
        if self.falhar_macro:
            raise ErroCatia("macro falhou (simulado)")
        self.macros_executadas.append({"biblioteca": biblioteca, "tipo": tipo, "programa": programa,
                                       "funcao": funcao, "parametros": list(parametros)})
        return None


def _existe_em_sub(componentes: List[Dict[str, Any]], pn: str) -> bool:
    for c in componentes:
        for sub in c.get("componentes", []):
            if sub.get("part_number") == pn or _existe_em_sub([sub], pn):
                return True
    return False
