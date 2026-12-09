"""CATIA V5 de verdade, via pywin32 (COM).

Este modulo so roda no Windows com CATIA aberto e nao e coberto pelos testes automaticos.
Pontos ainda nao confirmados no CATIA real ficam marcados com VALIDAR. Os ja confirmados no
R20 SP0 (PC de casa) dizem "R20" no comentario e precisam ser reconfirmados no R32 do trabalho.

Decisoes de robustez:
  - DisplayFileAlerts = False: nenhuma janela de aviso trava a execucao sem ninguem olhando.
  - A posicao e lida via SystemService.Evaluate com um trecho VBScript, porque o pywin32
    nao consegue preencher o array de GetComponents diretamente (mesma tecnica da pycatia).
  - A troca de componente so atua nos filhos diretos da montagem. Se o PN estiver dentro de
    uma submontagem, para com erro: a submontagem tambem precisaria de nova versao.
"""
import logging
import os
from pathlib import Path
from typing import Any, List, Optional, Sequence, Tuple

from ..config import Config
from ..modelos import Posicao, ResultadoDesenho, ResultadoSubstituicao
from .base import Catia, ErroCatia, ForaDoLugar, posicao_confere

log = logging.getLogger("ciclopn.catia")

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
        """Grava no mesmo arquivo e confere que o arquivo foi mesmo regravado.

        Confirmado no R20 SP0 (PC de casa): trocar Product.PartNumber ou fazer ReplaceComponent
        por automacao nao marca o documento como modificado (Saved continua True) e Save() nao
        grava nada, sem erro. SaveAs no mesmo caminho grava sempre.
        Document.ReadOnly existe no R20 e vale True para o arquivo somente leitura (Liberado).
        Reconfirmar as duas coisas no R32 do trabalho.
        """
        if documento.ReadOnly:
            raise ErroCatia("documento somente leitura, nao da para salvar: {}".format(documento.FullName))
        caminho = Path(str(documento.FullName))
        antes = _carimbo(caminho)
        try:
            documento.SaveAs(str(caminho))
        except Exception as e:
            raise ErroCatia("falha ao salvar {}: {}".format(caminho, e))
        depois = _carimbo(caminho)
        if depois is None or depois == antes:
            raise ErroCatia("o CATIA nao regravou {} (arquivo inalterado depois do SaveAs)".format(caminho))

    def fechar(self, documento: Any) -> None:
        try:
            documento.Close()
        except Exception:
            pass   # fechar e usado no rollback: nao pode derrubar o resto da limpeza

    def part_number(self, documento: Any) -> str:
        return str(documento.Product.PartNumber)

    def definir_part_number(self, documento: Any, novo_pn: str) -> None:
        # Lote real de 2026-12-08: depois do Save As o PN ja vem certo. Gravar o mesmo valor so marca o documento como
        # alterado (e o CATIA pode estar ocupado com a gravacao do SmarTeam): igual, nao mexe.
        try:
            if str(documento.Product.PartNumber).strip().upper() == novo_pn.strip().upper():
                return
        except Exception:
            pass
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

        self._conferir_sessao(Path(caminho_novo))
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

    def documento_novo_ativo(self, pn_novo: str, arquivo_liberado: Any) -> Any:
        """Depois do SmarTeam > Save As (2026-12-05): so devolve o documento ativo se ele for o novo. O liberado
        abre somente leitura e no arquivo copiado do vault; o novo e gravavel e tem o PN novo no nome do arquivo (File
        Name do Configuration Manager) ou no Part Number. Qualquer duvida: ErroCatia e nada e alterado."""
        try:
            doc = self.app.ActiveDocument
            nome = str(doc.FullName)
            somente_leitura = bool(getattr(doc, "ReadOnly", False))
        except Exception as e:
            raise ErroCatia("nao li o documento ativo depois do Save As: {}".format(e))
        if somente_leitura:
            raise ErroCatia("o documento ativo ({}) continua somente leitura: e o liberado, nada alterado".format(nome))
        if os.path.normcase(os.path.abspath(nome)) == os.path.normcase(os.path.abspath(str(arquivo_liberado))):
            raise ErroCatia("o documento ativo ainda e o arquivo do liberado ({}): nada alterado".format(nome))
        try:
            pn = str(doc.Product.PartNumber).strip()
        except Exception:
            pn = ""
        alvo = pn_novo.strip().upper()
        if alvo not in Path(nome).name.upper() and pn.upper() != alvo:
            raise ErroCatia("o documento ativo ({}, Part Number {}) nao e o {}: nada alterado".format(nome, pn, pn_novo))
        return doc

    def preparar_troca_pelo_smarteam(self, montagem: Any, pn_antigo: str) -> List[Tuple[str, Posicao]]:
        """Troca feita pelo robo nas telas do SmarTeam (espiao de 2026-12-05): seleciona a 1a instancia direta de
        pn_antigo e abre o Replace Component (o usuario responde "todas as instancias"). Devolve (instancia, posicao)
        de cada instancia antes da troca, para conferir_troca. VALIDAR no R32: nome do comando (CATIA em ingles,
        CATIA_COMANDO_REPLACE)."""
        raiz = montagem.Product
        diretos, em_sub = self._instancias(raiz, pn_antigo)
        if not diretos:
            if em_sub:
                raise ErroCatia("{} so aparece dentro de submontagem ({}): a submontagem tambem precisa de "
                                "nova versao (ainda nao suportado)".format(pn_antigo, ", ".join(em_sub)))
            raise ErroCatia("{} nao e componente de {}".format(pn_antigo, raiz.PartNumber))
        antes = [(str(f.Name), self.ler_posicao(f)) for f in diretos]
        try:
            montagem.Activate()
        except Exception:
            pass   # ja ativa
        selecao = montagem.Selection
        selecao.Clear()
        selecao.Add(diretos[0])
        comando = self.config.get("CATIA_COMANDO_REPLACE", "Replace Component") if self.config else "Replace Component"
        self.app.StartCommand(comando)
        return antes

    def conferir_troca(self, montagem: Any, pn_antigo: str, pn_novo: str, antes: List[Tuple[str, Posicao]],
                       tolerancia: float, previas: Optional[List[str]] = None) -> List[ResultadoSubstituicao]:
        """Depois do Replace pelo SmarTeam: o PN antigo saiu, o novo entrou no lugar de cada instancia (mesmo nome de
        instancia; senao, a primeira instancia nova ainda livre) e na mesma posicao (restaura se mudou). previas:
        nomes das instancias que ja existiam antes do Replace (2026-12-09: uma peca foi parar longe; uma instancia do
        PN novo que ja estava na montagem nunca e tomada pela trocada nem movida)."""
        raiz = montagem.Product
        sobrou, _ = self._instancias(raiz, pn_antigo)
        if sobrou:
            raise ErroCatia("depois do Replace ainda ha {} instancia(s) de {} na montagem".format(len(sobrou), pn_antigo))
        trocadas = {nome for nome, _ in antes}
        ja_havia = set(previas or []) - trocadas
        novos = [f for f in self._instancias(raiz, pn_novo)[0] if str(f.Name) not in ja_havia]
        if len(novos) < len(antes):
            raise ErroCatia("depois do Replace achei {} instancia(s) nova(s) de {} (esperava {})".format(
                len(novos), pn_novo, len(antes)))
        por_nome = {str(f.Name): f for f in novos}
        livres = [f for f in novos if str(f.Name) not in trocadas]
        resultados: List[ResultadoSubstituicao] = []
        for nome, pos_antes in antes:
            filho = por_nome.get(nome)
            if filho is None:
                if not livres:
                    raise ErroCatia("depois do Replace nao achei a instancia de {} que ficou no lugar de {}".format(
                        pn_novo, nome))
                filho = livres.pop(0)
            depois = self.ler_posicao(filho)
            restaurada = False
            if not posicao_confere(pos_antes, depois, tolerancia):
                self.definir_posicao(filho, pos_antes)
                depois = self.ler_posicao(filho)
                restaurada = True
            if not posicao_confere(pos_antes, depois, tolerancia):
                raise ErroCatia("posicao de {} nao confere depois da troca (diferenca {:.6f})".format(
                    nome, pos_antes.diferenca(depois)))
            resultados.append(ResultadoSubstituicao(str(filho.Name), str(raiz.PartNumber), pos_antes, depois, restaurada))
        return resultados

    def componentes_diretos(self, documento: Any) -> Optional[List[str]]:
        return [str(f.PartNumber) for f in _itens(documento.Product.Products)]

    def atualizar(self, documento: Any) -> bool:
        """Update da montagem, como o ciclo antigo fazia depois do ReplaceComponent. Usuario, 2026-12-09: depois da
        troca pelo SmarTeam a peca foi parar longe; o Replace interativo religa as restricoes de montagem na peca nova
        e o Update (o do CATIA ou o da gravacao do check-in) pode mover pecas. VALIDAR no R32."""
        documento.Product.Update()
        return True

    def restricoes_com(self, documento: Any, instancias: List[str]) -> List[str]:
        """Restricoes da raiz que citam alguma das instancias nos elementos (Reference.DisplayName), so para o log.
        Qualquer falha de leitura: lista vazia. VALIDAR no R32: Connections("CATIAConstraints"), GetConstraintElement."""
        saida: List[str] = []
        try:
            restricoes = _itens(documento.Product.Connections("CATIAConstraints"))
        except Exception:
            return saida
        for r in restricoes:
            elementos = []
            for i in (1, 2):
                try:
                    elementos.append(str(r.GetConstraintElement(i).DisplayName))
                except Exception:
                    break
            if any(n and n in e for n in instancias for e in elementos):
                try:
                    nome = str(r.Name)
                except Exception:
                    nome = "?"
                saida.append("{} ({})".format(nome, " / ".join(elementos)))
        return saida

    def posicoes_diretas(self, documento: Any) -> List[Tuple[str, str, Posicao]]:
        """(instancia, Part Number, posicao) de cada componente direto da raiz. So leitura."""
        raiz = documento.Product
        return [(str(f.Name), str(f.PartNumber), self.ler_posicao(f)) for f in _itens(raiz.Products)]

    def conferir_posicoes(self, documento: Any, esperadas: List[Tuple[str, str, Posicao]], tolerancia: float,
                          restaurar: bool) -> List[str]:
        """Cada componente direto continua na posicao esperada (pelo nome da instancia)? restaurar: devolve ao lugar
        o que saiu e confere; sem restaurar (depois do check-in) o que saiu vira ErroCatia. Instancia que sumiu: erro.
        Devolve uma linha por peca restaurada (lista vazia = tudo no lugar)."""
        atuais = {str(f.Name): f for f in _itens(documento.Product.Products)}
        textos: List[str] = []
        fora: List[str] = []
        for nome, pn, esperada in esperadas:
            filho = atuais.get(nome)
            if filho is None:
                raise ForaDoLugar("a instancia {} ({}) nao esta mais na montagem".format(nome, pn))
            agora = self.ler_posicao(filho)
            if posicao_confere(esperada, agora, tolerancia):
                continue
            diferenca = esperada.diferenca(agora)
            if not restaurar:
                fora.append("{} ({}) saiu da posicao (diferenca {:.3f})".format(nome, pn, diferenca))
                continue
            self.definir_posicao(filho, esperada)
            depois = self.ler_posicao(filho)
            if not posicao_confere(esperada, depois, tolerancia):
                raise ForaDoLugar("{} ({}) saiu da posicao (diferenca {:.3f}) e nao voltou ao restaurar (diferenca "
                                "{:.3f})".format(nome, pn, diferenca, esperada.diferenca(depois)))
            textos.append("{} ({}) tinha saido da posicao (diferenca {:.3f}): devolvida ao lugar".format(
                nome, pn, diferenca))
        if fora:
            raise ForaDoLugar("; ".join(fora))
        return textos

    def definir_parametros(self, documento: Any, regras: List[Tuple[str, str]]) -> List[str]:
        """Pedidos do usuario: ECCN dos parametros do 3D novo = EAR99 (2026-12-05) e CAGE_CODE = "CAGE CODE"
        (2026-12-08, foto do no Parameters da montagem: ECCN_Tech_Data, ECCN_Prod_Matl, CAGE_CODE, Signatories).
        regras: (texto no nome do parametro, valor). So os parametros da propria raiz (o no "Parameters" dela) e as
        propriedades do usuario; nunca os dos componentes. Uma linha por parametro (inclusive o que nao deu e o que foi
        ignorado) e uma por regra sem nenhum parametro. VALIDAR no R32: RootParameterSet/SubList em produto."""
        raiz = documento.Product
        feitos: List[str] = []
        vistos = set()
        achou = set()
        for nome_fonte, p, ignorar in self._parametros_da_raiz(raiz, feitos):
            try:
                nome = str(p.Name)
            except Exception:
                continue
            ultimo = nome.split("\\")[-1]
            regra = next(((f, v) for f, v in regras if f.strip() and f.strip().upper() in ultimo.upper()), None)
            if regra is None:
                continue
            if ignorar:
                feitos.append("{} ({}): ignorado ({})".format(nome, nome_fonte, ignorar))
                continue
            achou.add(regra[0])
            chave = ultimo.upper()
            if chave in vistos:
                continue
            vistos.add(chave)
            feitos.append(self._valorar(p, nome, nome_fonte, regra[1]))
        for filtro, _ in regras:
            if filtro not in achou:
                feitos.append("{}: nenhum parametro com esse nome na montagem (nada trocado)".format(filtro))
        return feitos

    def _parametros_da_raiz(self, raiz: Any, feitos: List[str]) -> List[Tuple[str, Any, str]]:
        """(fonte, parametro, motivo para ignorar). Parametros: 1o o conjunto "Parameters" da raiz (RootParameterSet,
        so os diretos e os dos subconjuntos dela); 2o SubList(raiz, False); 3o a lista inteira (que traz os dos
        componentes), so com o caminho da propria raiz: o resto vai como ignorado, para aparecer no log."""
        saida: List[Tuple[str, Any, str]] = []
        try:
            saida.extend(("propriedades", p, "") for p in _itens(raiz.ReferenceProduct.UserRefProperties))
        except Exception as e:
            feitos.append("propriedades: nao li ({})".format(e))
        try:
            conjunto = raiz.Parameters.RootParameterSet
            saida.extend(("parametros", p, "") for p in _parametros_do_conjunto(conjunto))
            log.info("CATIA | parametros da raiz pelo conjunto Parameters (RootParameterSet)")
            return saida
        except Exception as e:
            log.info("CATIA | RootParameterSet nao deu (%s); tento SubList", e)
        try:
            saida.extend(("parametros", p, "") for p in _itens(raiz.Parameters.SubList(raiz, False)))
            log.info("CATIA | parametros da raiz pelo SubList(raiz, False)")
            return saida
        except Exception as e:
            log.info("CATIA | SubList nao deu (%s); uso a lista inteira filtrada pelo caminho", e)
        filhos, da_raiz = set(), set()
        try:
            for f in _itens(raiz.Products):
                filhos.update({str(f.Name).upper(), str(f.PartNumber).upper()})
        except Exception:
            pass
        for atributo in ("Name", "PartNumber"):
            try:
                da_raiz.add(str(getattr(raiz, atributo)).upper())
            except Exception:
                pass
        try:
            todos = list(_itens(raiz.Parameters))
        except Exception as e:
            feitos.append("parametros: nao li ({})".format(e))
            return saida
        for p in todos:
            try:
                partes = str(p.Name).split("\\")
            except Exception:
                continue
            motivo = ""
            if any(parte.upper() in filhos for parte in partes[:-1]):
                motivo = "de um componente"
            elif len(partes) > 1 and partes[0].upper() not in da_raiz:
                motivo = "caminho de outro documento"
            saida.append(("parametros, lista inteira", p, motivo))
        return saida

    @staticmethod
    def _valorar(p: Any, nome: str, fonte: str, valor: str) -> str:
        antes = _texto_parametro(p)
        if antes.strip().upper() == valor.strip().upper():
            return "{} ({}): ja {}".format(nome, fonte, antes)
        try:
            try:
                p.ValuateFromString(valor)
            except Exception:
                p.Value = valor
            depois = _texto_parametro(p)
        except Exception as e:
            return "{} ({}): NAO TROQUEI ({} -> {}): {}".format(nome, fonte, antes, valor, e)
        if depois.strip().upper() != valor.strip().upper():
            return "{} ({}): NAO TROQUEI (ficou {}, queria {})".format(nome, fonte, depois, valor)
        return "{} ({}): {} -> {}".format(nome, fonte, antes, depois)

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
                        # Confirmado no R20 SP0: AddLink + ForceUpdate religa e mantem as cotas,
                        # tanto em vista criada ligada a Part quanto a Product. Reconfirmar no R32.
                        vista.GenerativeLinks.RemoveAllLinks()
                        vista.GenerativeLinks.AddLink(alvo)
                        vista.GenerativeBehavior.ForceUpdate()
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
            return documento.Part        # R20: Part funciona (ver religar_desenho); reconfirmar no R32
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

    def listar_componentes(self, montagem: Any) -> List[Tuple[str, str, Optional[str], int, Posicao]]:
        """(instancia, part number, arquivo, qtde de filhos, posicao) dos filhos diretos. Nao altera nada."""
        raiz = montagem.Product
        saida = []
        for i in range(1, raiz.Products.Count + 1):
            filho = raiz.Products.Item(i)
            saida.append((str(filho.Name), str(filho.PartNumber), self._arquivo_do_componente(filho),
                          int(filho.Products.Count), self.ler_posicao(filho)))
        return saida

    @staticmethod
    def _arquivo_do_componente(produto: Any) -> Optional[str]:
        try:
            return str(produto.ReferenceProduct.Parent.FullName)
        except Exception:
            return None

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

    def _conferir_sessao(self, caminho: Path) -> None:
        """ReplaceComponent usa o documento que ja estiver carregado no CATIA com o mesmo nome, nao o arquivo
        pedido. O usuario trabalha com centenas de documentos na sessao (e acabou de mexer no PN que entra): se ele
        estiver aberto de outra pasta ou modificado, a montagem levaria essa versao. Para com o que fazer."""
        nome = caminho.name.lower()
        for i in range(1, self.app.Documents.Count + 1):
            try:
                doc = self.app.Documents.Item(i)
                if str(doc.Name).lower() != nome:
                    continue
                cheio = str(doc.FullName)
                salvo = bool(doc.Saved)
            except Exception:
                continue
            if cheio.lower() != str(caminho).lower():
                raise ErroCatia("{} ja esta aberto no CATIA a partir de outra pasta ({}): feche-o no CATIA e rode de "
                                "novo (senao a troca usa essa versao e nao a do SmarTeam)".format(caminho.name, cheio))
            if not salvo:
                raise ErroCatia("{} esta aberto e modificado no CATIA: salve pelo SmarTeam ou feche sem salvar e rode "
                                "de novo".format(caminho.name))

    def na_sessao(self, caminho: Any) -> str:
        doc = self._ja_aberto(Path(caminho))
        if doc is None:
            return ""
        try:
            return "aberto" if bool(doc.Saved) else "aberto e modificado"
        except Exception:
            return "aberto"

    def modificados_na_arvore(self, documento: Any) -> List[str]:
        """Lote real de 2026-12-05: o CATIA avisou no Save As que o liberado estava modificado na sessao (robo deu
        Cancel). Lista os documentos da arvore com Saved False (raiz e componentes carregados), para saber qual. So
        leitura; componente nao carregado ou que nao responde fica de fora. VALIDAR no R32 se Saved acompanha o aviso."""
        saida = []
        for nome, doc in self._documentos_da_arvore(documento):
            try:
                if not bool(doc.Saved):
                    saida.append(nome)
            except Exception:
                pass
        return saida

    def fora_da_arvore(self, documento: Any) -> List[Tuple[str, bool]]:
        """Pedido do usuario (2026-12-09, "limpar o CATIA" antes de subir o 3D): documentos carregados na sessao que
        NAO sao da arvore do documento, com (caminho, modificado). Sao os que o SmarTeam pode querer salvar sem o
        ciclo pedir. So leitura: nada e fechado."""
        da_arvore = {nome.lower() for nome, _ in self._documentos_da_arvore(documento)}
        saida: List[Tuple[str, bool]] = []
        for i in range(1, self.app.Documents.Count + 1):
            try:
                doc = self.app.Documents.Item(i)
                nome = str(doc.FullName)
            except Exception:
                continue
            if nome.lower() in da_arvore:
                continue
            try:
                modificado = not bool(doc.Saved)
            except Exception:
                modificado = False
            saida.append((nome, modificado))
        return saida

    def _documentos_da_arvore(self, documento: Any) -> List[Tuple[str, Any]]:
        """(caminho, documento) da raiz e de cada componente carregado, uma vez por documento. Componente nao
        carregado ou que nao responde fica de fora."""
        vistos, saida = set(), []

        def novo(doc: Any) -> bool:
            try:
                nome = str(doc.FullName)
            except Exception:
                return False
            if nome.lower() in vistos:
                return False
            vistos.add(nome.lower())
            saida.append((nome, doc))
            return True

        novo(documento)
        try:
            pilha = [documento.Product]
        except Exception:
            return saida
        while pilha and len(vistos) < 5000:
            produto = pilha.pop()
            try:
                filhos = produto.Products
                total = int(filhos.Count)
            except Exception:
                continue
            for i in range(1, total + 1):
                try:
                    referencia = filhos.Item(i).ReferenceProduct
                    doc = referencia.Parent
                except Exception:
                    continue
                if novo(doc):
                    pilha.append(referencia)
        return saida

    def somente_leitura(self, documento: Any) -> bool:
        try:
            return bool(documento.ReadOnly)
        except Exception:
            return False

    def ativo(self) -> Any:
        """ActiveDocument; sem documento aberto o CATIA da erro: None."""
        try:
            if int(self.app.Documents.Count) == 0:
                return None
            return self.app.ActiveDocument
        except Exception:
            return None

    def caminho_do_documento(self, documento: Any) -> str:
        return str(documento.FullName)

    def legenda(self) -> str:
        try:
            return str(self.app.ActiveWindow.Caption)
        except Exception:
            return ""

    def _ja_aberto(self, caminho: Path) -> Any:
        alvo = os.path.normcase(os.path.abspath(str(caminho)))
        for i in range(1, self.app.Documents.Count + 1):
            doc = self.app.Documents.Item(i)
            try:
                if os.path.normcase(os.path.abspath(str(doc.FullName))) == alvo:
                    return doc
            except Exception:
                continue
        return None


def _itens(colecao: Any) -> List[Any]:
    return [colecao.Item(i) for i in range(1, int(colecao.Count) + 1)]


def _parametros_do_conjunto(conjunto: Any) -> List[Any]:
    """Parametros diretos do conjunto e dos subconjuntos dele (ex.: Signatories)."""
    saida = list(_itens(conjunto.DirectParameters))
    try:
        subs = _itens(conjunto.ParameterSets)
    except Exception:
        subs = []
    for sub in subs:
        saida.extend(_parametros_do_conjunto(sub))
    return saida


def _texto_parametro(p: Any) -> str:
    for ler in (lambda: p.ValueAsString(), lambda: p.Value):
        try:
            return str(ler())
        except Exception:
            continue
    return "?"


def _carimbo(caminho: Path) -> Optional[Tuple[int, int]]:
    """(hora de modificacao em ns, tamanho) do arquivo, ou None se ele nao existir."""
    try:
        info = caminho.stat()
    except OSError:
        return None
    return info.st_mtime_ns, info.st_size


def _mesmo_arquivo(a, b) -> bool:
    return str(Path(a)).lower() == str(Path(b)).lower()
