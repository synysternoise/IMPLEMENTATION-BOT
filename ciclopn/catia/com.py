"""CATIA V5 de verdade, via pywin32 (COM).

Este modulo so roda no Windows com CATIA aberto e nao e coberto pelos testes automaticos.
Cada ponto que ainda precisa ser confirmado no CATIA real esta marcado com VALIDAR.

Decisoes de robustez:
  - DisplayFileAlerts = False: nenhuma janela de aviso trava a execucao sem ninguem olhando.
  - A posicao e lida via SystemService.Evaluate com um trecho VBScript, porque o pywin32
    nao consegue preencher o array de GetComponents diretamente (mesma tecnica da pycatia).
  - A troca de componente so atua nos filhos diretos da montagem. Se o PN estiver dentro de
    uma submontagem, para com erro: a submontagem tambem precisaria de nova versao.
"""
from pathlib import Path
from typing import Any, List, Optional, Sequence, Tuple

from ..config import Config
from ..modelos import Posicao, ResultadoDesenho, ResultadoSubstituicao
from .base import Catia, ErroCatia, posicao_confere

_VBS_LER_POSICAO = (
    "Function CATMain(oProduto)\n"
    "  Dim a(11)\n"
    "  oProduto.Position.GetComponents a\n"
    "  CATMain = a\n"
    "End Function\n"
)
_VBSCRIPT = 0   # catScriptLanguageVBScript

TIPOS_BIBLIOTECA = {
    "diretorio": 0,   # catScriptLibraryTypeDirectory: biblioteca = pasta, programa = arquivo .CATScript
    "catscript": 0,
    "documento": 1,   # catScriptLibraryTypeDocument
    "catvba": 2,      # catScriptLibraryTypeVBAProject: biblioteca = .catvba, programa = modulo
}


def conectar_catia() -> Any:
    try:
        import win32com.client  # type: ignore
    except ImportError:
        raise ErroCatia("pywin32 nao instalado (pip install pywin32)")
    try:
        return win32com.client.GetActiveObject("CATIA.Application")
    except Exception:
        pass
    try:
        return win32com.client.Dispatch("CATIA.Application")
    except Exception as e:
        raise ErroCatia("nao consegui conectar no CATIA: {}".format(e))


class CatiaCOM(Catia):
    def __init__(self, config: Optional[Config] = None, app: Any = None):
        self.config = config
        self.app = app if app is not None else conectar_catia()
        try:
            self.app.DisplayFileAlerts = False
        except Exception:
            pass

    # ------------------------------------------------------------ documentos

    def abrir(self, caminho: Path) -> Any:
        caminho = Path(caminho)
        if not caminho.exists():
            raise ErroCatia("arquivo nao encontrado: {}".format(caminho))
        aberto = self._ja_aberto(caminho)
        if aberto is not None:
            return aberto
        try:
            return self.app.Documents.Open(str(caminho))
        except Exception as e:
            raise ErroCatia("CATIA nao abriu {}: {}".format(caminho, e))

    def salvar(self, documento: Any) -> None:
        if documento.ReadOnly:   # VALIDAR: propriedade Document.ReadOnly na versao da empresa
            raise ErroCatia("documento somente leitura, nao da para salvar: {}".format(documento.FullName))
        try:
            documento.Save()
        except Exception as e:
            raise ErroCatia("falha ao salvar {}: {}".format(documento.FullName, e))

    def fechar(self, documento: Any) -> None:
        try:
            documento.Close()
        except Exception:
            pass   # fechar e usado no rollback: nao pode derrubar o resto da limpeza

    def part_number(self, documento: Any) -> str:
        return str(documento.Product.PartNumber)

    def definir_part_number(self, documento: Any, novo_pn: str) -> None:
        try:
            documento.Product.PartNumber = novo_pn
        except Exception as e:
            raise ErroCatia("nao consegui trocar o Part Number para {}: {}".format(novo_pn, e))

    # ------------------------------------------------------------ montagem (Fase 4)

    def ler_posicao(self, produto: Any) -> Posicao:
        try:
            valores = self.app.SystemService.Evaluate(_VBS_LER_POSICAO, _VBSCRIPT, "CATMain", [produto])
        except Exception as e:
            raise ErroCatia("nao consegui ler a posicao de {}: {}".format(produto.Name, e))
        return Posicao([float(v) for v in valores])

    def definir_posicao(self, produto: Any, posicao: Posicao) -> None:
        produto.Position.SetComponents(tuple(posicao.valores))

    def substituir_componente(self, montagem: Any, pn_antigo: str, caminho_novo: Path,
                              tolerancia: float) -> List[ResultadoSubstituicao]:
        raiz = montagem.Product
        diretos, em_sub = self._instancias(raiz, pn_antigo)
        if not diretos:
            if em_sub:
                raise ErroCatia("{} so aparece dentro de submontagem ({}): a submontagem tambem precisa de "
                                "nova versao (ainda nao suportado)".format(pn_antigo, ", ".join(em_sub)))
            raise ErroCatia("{} nao e componente de {}".format(pn_antigo, raiz.PartNumber))

        resultados: List[ResultadoSubstituicao] = []
        for filho in diretos:   # a lista foi montada antes: trocar nao atrapalha a iteracao
            nome = str(filho.Name)
            antes = self.ler_posicao(filho)
            try:
                novo = raiz.Products.ReplaceComponent(filho, str(caminho_novo), False)
            except Exception as e:
                raise ErroCatia("ReplaceComponent falhou em {}: {}".format(nome, e))
            depois = self.ler_posicao(novo)
            restaurada = False
            if not posicao_confere(antes, depois, tolerancia):
                self.definir_posicao(novo, antes)
                depois = self.ler_posicao(novo)
                restaurada = True
            if not posicao_confere(antes, depois, tolerancia):
                raise ErroCatia("posicao de {} nao confere depois da troca (diferenca {:.6f})".format(
                    nome, antes.diferenca(depois)))
            resultados.append(ResultadoSubstituicao(nome, str(raiz.PartNumber), antes, depois, restaurada))
        try:
            raiz.Update()
        except Exception as e:
            raise ErroCatia("montagem nao atualizou depois da troca: {}".format(e))
        return resultados

    def _instancias(self, raiz: Any, pn: str) -> Tuple[List[Any], List[str]]:
        diretos: List[Any] = []
        em_sub: List[str] = []
        for i in range(1, raiz.Products.Count + 1):
            filho = raiz.Products.Item(i)
            if str(filho.PartNumber) == pn:
                diretos.append(filho)
            elif filho.Products.Count > 0 and self._contem(filho, pn):
                em_sub.append(str(filho.PartNumber))
        return diretos, em_sub

    def _contem(self, produto: Any, pn: str) -> bool:
        for i in range(1, produto.Products.Count + 1):
            filho = produto.Products.Item(i)
            if str(filho.PartNumber) == pn or (filho.Products.Count > 0 and self._contem(filho, pn)):
                return True
        return False

    # ------------------------------------------------------------ desenho (Fase 6)

    def religar_desenho(self, desenho: Any, caminho_antigo: Path, caminho_novo: Path) -> ResultadoDesenho:
        alvo_doc = self.abrir(caminho_novo)
        alvo = self._objeto_para_link(alvo_doc)
        total = religadas = cotas_antes = cotas_depois = 0
        ainda: List[str] = []
        for s in range(1, desenho.Sheets.Count + 1):
            folha = desenho.Sheets.Item(s)
            for v in range(1, folha.Views.Count + 1):
                vista = folha.Views.Item(v)
                ligado = self._documento_da_vista(vista)
                if ligado is None:
                    continue   # vista sem link 3D (fundo, esboco, detalhe 2D)
                total += 1
                cotas_antes += self._contar_cotas(vista)
                if _mesmo_arquivo(ligado, caminho_antigo):
                    try:
                        vista.GenerativeLinks.RemoveAllLinks()
                        vista.GenerativeLinks.AddLink(alvo)        # VALIDAR na versao da empresa
                        vista.GenerativeBehavior.ForceUpdate()      # VALIDAR: Update x ForceUpdate
                    except Exception as e:
                        raise ErroCatia("nao consegui religar a vista {}: {}".format(vista.Name, e))
                    religadas += 1
        try:
            desenho.Update()
        except Exception as e:
            raise ErroCatia("desenho nao atualizou: {}".format(e))
        for s in range(1, desenho.Sheets.Count + 1):
            folha = desenho.Sheets.Item(s)
            for v in range(1, folha.Views.Count + 1):
                vista = folha.Views.Item(v)
                ligado = self._documento_da_vista(vista)
                if ligado is None:
                    continue
                cotas_depois += self._contar_cotas(vista)
                if _mesmo_arquivo(ligado, caminho_antigo):
                    ainda.append(str(vista.Name))
        return ResultadoDesenho(total, religadas, cotas_antes, cotas_depois, ainda)

    def _objeto_para_link(self, documento: Any) -> Any:
        nome = str(documento.Name).lower()
        if nome.endswith(".catpart"):
            return documento.Part        # VALIDAR: Part ou Product para vistas de peca
        return documento.Product

    def _documento_da_vista(self, vista: Any) -> Optional[str]:
        """Caminho do documento 3D da vista, ou None se a vista nao tiver link."""
        try:
            objeto = vista.GenerativeLinks.FirstLink()
        except Exception:
            return None
        if objeto is None:
            return None
        for _ in range(12):   # sobe pelos pais ate achar o documento
            try:
                return str(objeto.FullName)
            except Exception:
                pass
            try:
                objeto = objeto.Parent
            except Exception:
                return None
        return None

    @staticmethod
    def _contar_cotas(vista: Any) -> int:
        try:
            return int(vista.Dimensions.Count)
        except Exception:
            return 0

    # ------------------------------------------------------------ sondas so de leitura (validacao no CATIA real)

    def listar_componentes(self, montagem: Any) -> List[Tuple[str, str, int, Posicao]]:
        """(instancia, part number, qtde de filhos, posicao) dos filhos diretos. Nao altera nada."""
        raiz = montagem.Product
        saida = []
        for i in range(1, raiz.Products.Count + 1):
            filho = raiz.Products.Item(i)
            saida.append((str(filho.Name), str(filho.PartNumber), int(filho.Products.Count), self.ler_posicao(filho)))
        return saida

    def listar_vistas(self, desenho: Any) -> List[Tuple[str, str, Optional[str], int]]:
        """(folha, vista, documento 3D ligado, qtde de cotas). Nao altera nada."""
        saida = []
        for s in range(1, desenho.Sheets.Count + 1):
            folha = desenho.Sheets.Item(s)
            for v in range(1, folha.Views.Count + 1):
                vista = folha.Views.Item(v)
                saida.append((str(folha.Name), str(vista.Name), self._documento_da_vista(vista),
                              self._contar_cotas(vista)))
        return saida

    # ------------------------------------------------------------ macro (Fase 7)

    def executar_macro(self, biblioteca: str, tipo: str, programa: str, funcao: str,
                       parametros: Sequence[Any]) -> Any:
        codigo = TIPOS_BIBLIOTECA.get(tipo.lower())
        if codigo is None:
            raise ErroCatia("MACRO_TIPO invalido: {} (use catscript, catvba ou documento)".format(tipo))
        try:
            return self.app.SystemService.ExecuteScript(biblioteca, codigo, programa, funcao, list(parametros))
        except Exception as e:
            raise ErroCatia("macro {} ({}) falhou: {}".format(programa, funcao, e))

    # ------------------------------------------------------------ apoio

    def _ja_aberto(self, caminho: Path) -> Any:
        alvo = str(caminho).lower()
        for i in range(1, self.app.Documents.Count + 1):
            doc = self.app.Documents.Item(i)
            try:
                if str(doc.FullName).lower() == alvo:
                    return doc
            except Exception:
                continue
        return None


def _mesmo_arquivo(a, b) -> bool:
    return str(Path(a)).lower() == str(Path(b)).lower()
