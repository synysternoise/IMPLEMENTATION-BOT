"""Fases 3 a 8 - O ciclo completo de troca de PN, com rollback.

Ordem:
  1. Validar tudo antes de criar qualquer coisa (PN Liberado, desenho, revisao em andamento,
     PN novo livre, montagens que usam o PN).
  2. 3D: Save As (reidentificacao) ou New Release (revisao); na reidentificacao, troca o
     Part Number dentro do arquivo.
  3. A CRF manda (usuario, 2026-11-29): o ciclo so cria revisao ou reidentifica os PNs que estao na
     CRF, nada alem. Montagem que usa o PN e nao esta na CRF nao e tocada: so vira aviso. Montagem que
     esta na CRF e trocada pela linha dela: no 3D novo da montagem, cada componente que a CRF muda
     (reidentificacao ou revisao) passa para o documento novo, com a posicao garantida. O documento
     novo precisa existir: a linha da peca roda antes ("reidentifico a peca, depois troco dentro da
     montagem e reidentifico a montagem"). A ordem sai do comando ordem-crf.
  4. 2D: Save As ou New Release, religar as vistas ao 3D novo, conferir cotas, rodar a macro
     existente.
  5. Check-ins, so no fim, na ordem 3D -> 2D. Enquanto nada subiu, o rollback
     consegue desfazer tudo sozinho.
Rollback: fecha o que estiver aberto sem salvar e descarta, do ultimo para o primeiro, o que
foi criado. O que ja tiver check-in e o SmarTeam nao deixar descartar vira "acao manual".
Modo ensaio: so valida e mostra o plano, nao cria nada.
"""
import logging
import re
import time
from dataclasses import dataclass, field
from pathlib import Path, PureWindowsPath
from typing import Any, Callable, Dict, List, Optional, Tuple

from .catia.base import Catia, ForaDoLugar, posicao_confere
from .config import Config
from .erros import ErroCicloPN, ErroSmarTeam
from .modelos import REIDENTIFICACAO, TIPO_2D, TIPO_3D, Documento, PedidoMudanca
from .smarteam import SmarTeam

log = logging.getLogger("ciclopn.ciclo")


def _resumo_lista(nomes: List[str], limite: int = 8) -> str:
    """Os primeiros nomes de arquivo (sem a pasta) e quantos sobraram."""
    curtos = [PureWindowsPath(str(n)).name for n in nomes]
    return ", ".join(curtos[:limite]) + (" (+{})".format(len(curtos) - limite) if len(curtos) > limite else "")


@dataclass
class ResultadoCiclo:
    sucesso: bool
    pedido: PedidoMudanca
    ensaio: bool = False
    erro: str = ""
    passos: List[str] = field(default_factory=list)
    acoes_manuais: List[str] = field(default_factory=list)
    novo3d: Optional[Documento] = None
    novo2d: Optional[Documento] = None
    montagens_fora_da_crf: List[Documento] = field(default_factory=list)   # usam o PN, nao foram tocadas
    componentes_esperados: Optional[List[str]] = None   # --preparar: PNs que a montagem nova deve ter no SmarTeam
    documento_aberto: Any = None                         # --preparar: montagem deixada aberta no CATIA
    pn_no_arquivo: str = ""                              # --preparar: Part Number gravado no arquivo do liberado
    trocas_robo: List[Any] = field(default_factory=list)  # --preparar com robo: componentes que o robo troca (TrocaRobo)
    depois_do_save_as: Any = None   # SmarTeam real: confere o documento novo e poe PN e ECCN nele (o robo chama)
    parar_lote: bool = False        # ninguem abriu a montagem pelo SmarTeam no tempo: o lote para (nada foi feito)
    posicoes: Any = None            # SmarTeam real: confere a posicao de todas as pecas antes/depois do check-in (robo)
    componentes_permitidos: List[str] = field(default_factory=list)   # no arquivo do CATIA e nao na arvore do banco
    avisos: List[str] = field(default_factory=list)   # vao para a observacao do lote

    def resumo(self) -> str:
        if self.ensaio:
            if self.sucesso:
                return "ENSAIO OK - nada foi alterado ({})".format(self.pedido.descricao())
            return "ENSAIO PAROU - nada foi alterado ({}) | motivo: {}".format(self.pedido.descricao(), self.erro)
        if self.sucesso:
            texto = "SUCESSO - {}".format(self.pedido.descricao())
            if self.montagens_fora_da_crf:
                texto += " | AVISO: {} montagem(ns) fora da CRF usam o PN antigo e nao foram alteradas".format(
                    len(self.montagens_fora_da_crf))
            return texto
        texto = "FALHOU - {} | {}".format(self.pedido.descricao(), self.erro)
        if self.acoes_manuais:
            texto += " | ACOES MANUAIS: " + "; ".join(self.acoes_manuais)
        return texto


ANTES_DO_CHECK_IN, DEPOIS_DO_CHECK_IN = "antes do check-in", "depois do check-in"


class Ciclo:
    dormir = time.sleep        # trocados nos testes
    relogio = time.monotonic

    def __init__(self, config: Config, smarteam: SmarTeam, catia: Optional[Catia], crf_itens: Optional[list] = None,
                 so_3d: bool = False, trocas_manuais: Optional[Dict[str, str]] = None,
                 trocas_pelo_robo: bool = False):
        """crf_itens: todas as linhas da CRF (crf.ItemCRF), para saber o que mais a CRF muda.
        trocas_manuais: PN do componente -> PN que entra no lugar (--trocar). Somam-se as da DESCRIPTION OF CHANGE
        da linha da montagem na CRF ("Replace X by Y"); --trocar prevalece. O PN que entra precisa existir no SmarTeam (o Liberado mais recente,
        ou o mais recente se ainda nao liberou).
        so_3d: so o 3D (Save As, troca de componentes, check-in); o desenho fica para depois (SmarTeam real,
        pedido do usuario em 2026-12-01: primeiro o Product de ponta a ponta).
        trocas_pelo_robo (--preparar com o robo): o componente nao e trocado por arquivo; o robo troca pelas telas do
        SmarTeam (Replace Component > SmarTeam), como o usuario faz. Trocado por arquivo, o Save As do SmarTeam nao
        reconhece o componente e tenta cria-lo de novo ("part number already exists", testes 10 e 11 reais)."""
        self.config = config
        self.trocas_pelo_robo = trocas_pelo_robo
        # abrir_pelo_robo(doc3d): o robo abre o liberado pelo SmarTeam (Open For > read-only), como o usuario (pedido de
        # 2026-12-11). None ou erro: o ciclo pede a abertura ao usuario e espera, como antes.
        self.abrir_pelo_robo: Optional[Callable[[Documento], None]] = None
        self.so_3d = so_3d
        self.trocas_manuais = {k.strip().upper(): v.strip() for k, v in (trocas_manuais or {}).items()}
        self.trocas_da_descricao: Dict[str, Tuple[Dict[str, str], int]] = {}   # montagem -> (X -> Y, linha)
        for item in crf_itens or []:
            trocas = getattr(item, "trocas", {})
            if item.pedido is not None and trocas:
                self.trocas_da_descricao.setdefault(item.pedido.pn_antigo.strip().upper(), (
                    {k.strip().upper(): v.strip() for k, v in trocas.items()}, item.linha))
        self.st = smarteam
        self.catia = catia
        self.pns_na_crf: Dict[str, int] = {}                      # PN afetado -> linha
        self.trocas_da_crf: Dict[str, Tuple[str, int, str]] = {}  # PN afetado -> (PN novo, linha, tipo)
        for item in crf_itens or []:
            if item.pedido is None:
                continue
            chave = item.pedido.pn_antigo.strip().upper()
            self.pns_na_crf.setdefault(chave, item.linha)
            pn_novo = item.pedido.pn_novo.strip() if item.pedido.tipo == REIDENTIFICACAO else item.pedido.pn_antigo.strip()
            self.trocas_da_crf.setdefault(chave, (pn_novo, item.linha, item.pedido.tipo))
        self._criados: List[Documento] = []        # na ordem em que foram criados
        self._com_checkin: List[int] = []          # IDs que ja subiram
        self._abertos: List[Any] = []
        self._resultado: Optional[ResultadoCiclo] = None

    # ------------------------------------------------------------ entrada

    def executar(self, pedido: PedidoMudanca, ensaio: bool = False, preparar: bool = False) -> ResultadoCiclo:
        """preparar: deixa a montagem Liberada aberta no CATIA com o Part Number novo e os componentes da CRF
        trocados na posicao, SEM salvar e sem gravar no SmarTeam; o usuario faz SmarTeam > Save As e o check-in
        como faz a mao (plano B, 2026-12-01). O Profile Card sugerido sai nos passos."""
        self._criados, self._com_checkin, self._abertos = [], [], []
        self._trocas_no_arquivo: Dict[str, str] = {}   # PN que sai -> PN que entra, conferidos so no arquivo do CATIA
        self._resultado = ResultadoCiclo(sucesso=False, pedido=pedido, ensaio=ensaio)
        log.info("CICLO | inicio | %s%s", pedido.descricao(), " | ENSAIO" if ensaio else "")
        try:
            plano = self._validar(pedido)
            if ensaio:
                self._resultado.sucesso = True
                log.info("CICLO | ensaio concluido, nada foi alterado")
                return self._resultado
            if self.catia is None:
                raise ErroCicloPN("CATIA nao conectado: so o modo ensaio roda sem CATIA")
            if preparar:
                self._preparar(pedido, plano)
            else:
                self._executar_plano(pedido, plano)
            self._resultado.sucesso = True
            log.info("CICLO | %s", self._resultado.resumo())
        except Exception as e:   # qualquer falha (inclusive do COM) precisa acionar o rollback
            self._resultado.erro = str(e) if isinstance(e, ErroCicloPN) else "{}: {}".format(type(e).__name__, e)
            log.error("CICLO | falhou: %s", self._resultado.erro)
            if self._criados or self._abertos or self._com_checkin:
                self._rollback()
            else:
                log.info("ROLLBACK | nada foi criado nem aberto: nada a desfazer")
            log.error("CICLO | %s", self._resultado.resumo())
        return self._resultado

    # ------------------------------------------------------------ 1. validacao

    def _validar(self, pedido: PedidoMudanca) -> dict:
        doc3d = self.st.pesquisar(pedido.pn_antigo, TIPO_3D)
        self._passo("3D Liberado encontrado: {}".format(doc3d.descricao()))

        doc2d = None
        tipos = (TIPO_3D,) if self.so_3d else (TIPO_3D, TIPO_2D)
        if self.so_3d:
            self._passo("so o 3D: o desenho nao e tocado nesta execucao")
        else:
            try:
                doc2d = self.st.achar_desenho(doc3d)
                self._passo("2D Liberado encontrado: {}".format(doc2d.descricao()))
            except ErroSmarTeam:
                if self.config.get_bool("CICLO_EXIGE_DESENHO", True):
                    raise
                self._passo("sem desenho Liberado (CICLO_EXIGE_DESENHO=0, segue sem 2D)")

        for tipo in tipos:
            if self.st.revisao_em_andamento(pedido.pn_antigo, tipo):
                raise ErroCicloPN("{} ({}) ja tem revisao em andamento; termine ou cancele antes".format(
                    pedido.pn_antigo, tipo))
        if pedido.tipo == REIDENTIFICACAO:
            for tipo in tipos:
                if self.st.existe_pn(pedido.pn_novo, tipo):
                    raise ErroCicloPN("PN novo {} ({}) ja existe no SmarTeam".format(pedido.pn_novo, tipo))

        # A CRF manda: montagem que usa o PN so e trocada pela linha dela; fora da CRF, so aviso
        for m in self.st.onde_usado(doc3d):
            linha = self.pns_na_crf.get(m.pn.strip().upper())
            if linha is not None:
                self._passo("montagem {} esta na CRF (linha {}): a linha dela troca o componente".format(m.pn, linha))
            else:
                self._resultado.montagens_fora_da_crf.append(m)
        if self._resultado.montagens_fora_da_crf:
            self._passo("AVISO: {} montagem(ns) usam {} e NAO estao na CRF; nao serao alteradas (a CRF manda): "
                        "{}".format(len(self._resultado.montagens_fora_da_crf), pedido.pn_antigo,
                                    ", ".join("{} rev {}".format(m.pn, m.rev) for m in self._resultado.montagens_fora_da_crf)))

        # Ensaio no SmarTeam real: os arquivos da arvore tem nome que serve no Work (peca de norma com "/" no PN
        # derrubou o lote de 2026-12-05 na hora de executar). Ao executar, a copia confere de novo. Com a montagem
        # aberta pelo SmarTeam (2026-12-09) o ciclo nao copia nada: quem poe os arquivos no Work e o SmarTeam.
        arvore = getattr(self.st, "conferir_arvore", None)
        if self._resultado.ensaio and arvore is not None and not self._abrir_pelo_usuario():
            texto = arvore(doc3d)
            if texto:
                self._passo(texto)
        return {"doc3d": doc3d, "doc2d": doc2d, "trocas": self._trocas_dentro_da_montagem(pedido, doc3d)}

    def _trocas_dentro_da_montagem(self, pedido: PedidoMudanca, doc3d: Documento) -> List[Tuple[Documento, Documento]]:
        """Componentes desta montagem que a CRF muda: (documento antigo, documento novo). O documento novo
        precisa existir (a linha da peca ja rodou): PN novo na reidentificacao, revisao nova na revisao."""
        da_descricao, linha_desc = self.trocas_da_descricao.get(pedido.pn_antigo.strip().upper(), ({}, 0))
        explicitas = {k: (v, "DESCRIPTION OF CHANGE, linha {}".format(linha_desc)) for k, v in da_descricao.items()}
        explicitas.update({k: (v, "--trocar") for k, v in self.trocas_manuais.items()})
        if not self.trocas_da_crf and not explicitas:
            return []
        trocas, vistos = [], set()
        componentes = self.st.componentes(doc3d)
        faltam = sorted(set(explicitas) - {c.pn.strip().upper() for c in componentes})
        if faltam and self._abrir_pelo_usuario():
            # Usuario, 2026-12-09: a montagem liberada que perdeu o componente na arvore do SmarTeam (05/12) nao vai ser
            # corrigida. O arquivo dela no CATIA tem o componente; o Save As grava a arvore do arquivo. A troca do que
            # falta no banco e conferida no arquivo aberto, antes de qualquer mudanca (_conferir_arvore_do_arquivo).
            # PN que sai e nem existe no SmarTeam continua parando aqui, com os vinculos ignorados (erro de digitacao).
            sem_documento = []
            for chave in faltam:
                pn_novo, origem = explicitas[chave]
                antigo = self._documento_3d(chave)
                if antigo is None:
                    sem_documento.append(chave)
                    continue
                novo = self._documento_que_entra(pn_novo, origem)
                self._trocas_no_arquivo[chave] = novo.pn.strip()
                aviso = ("ATENCAO: {} nao esta na arvore de {} no SmarTeam (arvore do liberado incompleta); a troca por "
                         "{} e conferida no arquivo aberto no CATIA, antes de qualquer mudanca".format(
                             antigo.pn, doc3d.pn, novo.pn))
                self._passo(aviso)
                self._resultado.avisos.append(aviso)
                trocas.append((antigo, novo))
                vistos.add(chave)
            faltam = sem_documento
        if faltam:
            ignorados = self.st.vinculos_ignorados(doc3d)
            raise ErroCicloPN("troca pedida ({}): {} nao e componente direto de {} (componentes no banco: {}){}".format(
                "; ".join(sorted({explicitas[f][1] for f in faltam})), ", ".join(faltam), doc3d.pn,
                ", ".join(sorted({c.pn for c in componentes})) or "nenhum",
                ("; vinculos que o ciclo nao reconheceu: " + "; ".join(ignorados) if ignorados else "") +
                "; arvore no banco: python -m ciclopn arvore-pn {} {}".format(doc3d.pn, " ".join(faltam))))
        for comp in componentes:
            chave = comp.pn.strip().upper()
            if chave in vistos or chave == pedido.pn_antigo.strip().upper():
                continue
            if chave in explicitas:
                vistos.add(chave)
                pn_novo, origem = explicitas[chave]
                novo = self._documento_que_entra(pn_novo, origem)
                trocas.append((comp, novo))
                self._passo("componente {} sera trocado por {} rev {} ({})".format(comp.pn, novo.pn, novo.rev, origem))
                continue
            if chave not in self.trocas_da_crf:
                continue
            vistos.add(chave)
            pn_novo, linha, tipo = self.trocas_da_crf[chave]
            if tipo == REIDENTIFICACAO and not self.st.existe_pn(pn_novo, TIPO_3D):
                raise ErroCicloPN("a montagem usa {}, que a CRF reidentifica para {} (linha {}), mas {} ainda nao "
                                  "existe: rode antes a linha {}".format(comp.pn, pn_novo, linha, pn_novo, linha))
            if tipo != REIDENTIFICACAO and not self.st.revisao_em_andamento(pn_novo, TIPO_3D):
                raise ErroCicloPN("a montagem usa {}, que a CRF revisa (linha {}), mas a revisao nova ainda nao "
                                  "existe: rode antes a linha {}".format(comp.pn, linha, linha))
            novo = self.st.mais_recente(pn_novo, TIPO_3D)
            trocas.append((comp, novo))
            self._passo("componente {} sera trocado por {} rev {} na montagem nova".format(comp.pn, novo.pn, novo.rev))
        return trocas

    def _documento_que_entra(self, pn_novo: str, origem: str) -> Documento:
        if not self.st.existe_pn(pn_novo, TIPO_3D):
            raise ErroCicloPN("troca pedida ({}): {} nao existe no SmarTeam (3D)".format(origem, pn_novo))
        try:
            return self.st.pesquisar(pn_novo, TIPO_3D)
        except ErroSmarTeam:
            return self.st.mais_recente(pn_novo, TIPO_3D)

    def _documento_3d(self, pn: str) -> Optional[Documento]:
        """Liberado mais recente do PN, ou o mais recente; nenhum documento 3D: None."""
        for buscar in (lambda: self.st.pesquisar(pn, TIPO_3D), lambda: self.st.mais_recente(pn, TIPO_3D)):
            try:
                return buscar()
            except ErroSmarTeam:
                continue
        return None

    def _conferir_arvore_do_arquivo(self, documento: Any, doc3d: Documento, plano: dict) -> None:
        """SmarTeam real, com o liberado aberto e antes de qualquer mudanca: compara os componentes diretos do arquivo
        no CATIA com a arvore do liberado no banco. Diferenca vai para o log (o Save As grava a do arquivo); componente
        so do arquivo passa na conferencia final (componentes_permitidos); troca de componente que o banco nao tem so
        segue se ele estiver no arquivo."""
        try:
            no_arquivo, motivo = self.catia.componentes_diretos(documento), "o CATIA nao informa"
        except Exception as e:   # leitura que falha nao para o ciclo, a nao ser que uma troca dependa dela
            no_arquivo, motivo = None, "{}: {}".format(type(e).__name__, e)
        if no_arquivo is None:
            if self._trocas_no_arquivo:
                raise ErroCicloPN("nao consegui ler os componentes do arquivo no CATIA ({}) para conferir a troca de "
                                  "{}: nada foi feito".format(motivo, ", ".join(sorted(self._trocas_no_arquivo))))
            self._passo("ATENCAO: componentes do arquivo no CATIA nao lidos ({}): arvore do SmarTeam nao comparada"
                        .format(motivo))
            return
        arquivo = {p.strip().upper() for p in no_arquivo if p.strip()}
        norma = getattr(self.st, "componentes_norma", None)
        banco = {c.pn.strip().upper() for c in list(self.st.componentes(doc3d)) +
                 (norma(doc3d) if norma is not None else [])}
        nao_achados = sorted(set(self._trocas_no_arquivo) - arquivo)
        if nao_achados:
            raise ErroCicloPN("troca pedida: {} nao e componente direto de {} nem na arvore do SmarTeam nem no arquivo "
                              "aberto no CATIA (componentes no arquivo: {}): nada foi feito".format(
                                  ", ".join(nao_achados), doc3d.pn, ", ".join(sorted(arquivo)) or "nenhum"))
        so_no_arquivo = sorted(arquivo - banco - {doc3d.pn.strip().upper()})
        so_no_banco = sorted(banco - arquivo)
        if so_no_arquivo or so_no_banco:
            aviso = ("ATENCAO: a arvore de {} no SmarTeam difere do arquivo aberto no CATIA (o Save As grava a do "
                     "arquivo){}{}".format(doc3d.pn, "; so no arquivo: " + ", ".join(so_no_arquivo) if so_no_arquivo
                                           else "", "; so no SmarTeam: " + ", ".join(so_no_banco) if so_no_banco else ""))
            self._passo(aviso)
            self._resultado.avisos.append(aviso)
        saem = {a.pn.strip().upper() for a, _ in plano.get("trocas") or []}
        self._resultado.componentes_permitidos = [p for p in so_no_arquivo if p not in saem]

    # ------------------------------------------------------------ 2 a 5. execucao

    def _executar_plano(self, pedido: PedidoMudanca, plano: dict) -> None:
        doc3d: Documento = plano["doc3d"]
        doc2d: Optional[Documento] = plano["doc2d"]
        reid = pedido.tipo == REIDENTIFICACAO

        # 2. 3D
        novo3d = self.st.save_as(doc3d, pedido.pn_novo) if reid else self.st.new_release(doc3d)
        self._criado(novo3d, "3D")
        if reid:
            documento = self._abrir(self.st.caminho(novo3d))
            self.catia.definir_part_number(documento, pedido.pn_novo)
            self.catia.salvar(documento)
            self._fechar(documento)
            self._conferir_part_number(novo3d, pedido.pn_novo)
            self._passo("Part Number do 3D novo trocado para {} (conferido no arquivo)".format(pedido.pn_novo))

        tolerancia = float(self.config.get("POSICAO_TOLERANCIA", "0.001"))
        componentes_3d = None
        if plano.get("trocas"):
            # 3. Esta linha e de uma montagem: troca, no 3D novo, os componentes que a CRF muda
            documento = self._abrir(self.st.caminho(novo3d))
            for antigo, novo in plano["trocas"]:
                self._bloquear_troca_por_arquivo()
                trocas = self.catia.substituir_componente(documento, antigo.pn, self._arquivo_da_troca(novo), tolerancia)
                if not trocas:
                    raise ErroCicloPN("{} nao foi achado no arquivo da montagem {}".format(antigo.pn, novo3d.pn))
                for t in trocas:
                    self._passo("montagem nova {}: {} trocado por {}, posicao {} (diferenca {:.6f})".format(
                        novo3d.pn, t.instancia, novo.pn, "restaurada" if t.restaurada else "mantida",
                        t.posicao_antes.diferenca(t.posicao_depois)))
            self.catia.salvar(documento)
            self._fechar(documento)
            antigos = {a.id for a, _ in plano["trocas"]}
            novo3d.trocas = {a.id: n.id for a, n in plano["trocas"]}
            componentes_3d = [c for c in novo3d.componentes if c not in antigos] + [n.id for _, n in plano["trocas"]]

        # 4. 2D
        novo2d = None
        if doc2d is not None:
            novo2d = self.st.save_as(doc2d, pedido.pn_novo) if reid else self.st.new_release(doc2d)
            self._criado(novo2d, "2D")
            desenho = self._abrir(self.st.caminho(novo2d))
            # O 3D novo fica aberto pelo ciclo ate o desenho ser salvo (religar e macro usam), e o
            # ciclo fecha. Antes, religar_desenho abria por conta propria e o arquivo ficava no CATIA.
            alvo3d = self._abrir(self.st.caminho(novo3d))
            r = self.catia.religar_desenho(desenho, self.st.caminho(doc3d), self.st.caminho(novo3d))
            self._passo("2D: {} de {} vista(s) religadas, cotas {} -> {}".format(
                r.vistas_religadas, r.vistas_total, r.cotas_antes, r.cotas_depois))
            if r.vistas_ainda_no_antigo:
                raise ErroCicloPN("vistas ainda apontando para o 3D antigo: {}".format(
                    ", ".join(r.vistas_ainda_no_antigo)))
            if r.cotas_depois != r.cotas_antes and not self.config.get_bool("DESENHO_ACEITA_COTAS_DIFERENTES"):
                raise ErroCicloPN("quantidade de cotas mudou de {} para {} ao religar o desenho".format(
                    r.cotas_antes, r.cotas_depois))
            self._rodar_macro()
            self.catia.salvar(desenho)
            self._fechar(desenho)
            self._fechar(alvo3d)

        # 5. Check-ins, so no fim
        novo3d = self._checkin(novo3d, componentes=componentes_3d)
        if novo2d is not None:
            novo2d = self._checkin(novo2d, link3d=novo3d.id)

        self._resultado.novo3d = novo3d
        self._resultado.novo2d = novo2d

    def _bloquear_troca_por_arquivo(self) -> None:
        """SmarTeam real: componente trocado por arquivo (ReplaceComponent do COM) nao e reconhecido pela integracao, e
        num teste de 2026-12-05 o Save As que veio depois tirou o componente da arvore da montagem LIBERADA. Proibido:
        no real a troca e so pelo SmarTeam (robo do lote ou o usuario)."""
        if getattr(self.st, "producao", False):
            raise ErroCicloPN("troca de componente por arquivo proibida no SmarTeam real (tirou o componente do "
                              "liberado em 05/12): troque pelo SmarTeam (lote Executar ou --preparar --robo)")

    def _arquivo_da_troca(self, novo: Documento) -> Path:
        """SmarTeam real: o arquivo do Work conferido com a revisao do vault (caminho_troca). Simulador: caminho."""
        conferido = getattr(self.st, "caminho_troca", None)
        return conferido(novo) if conferido is not None else self.st.caminho(novo)

    def _abrir_pelo_usuario(self) -> bool:
        """SmarTeam real (2026-12-09): a montagem e aberta pelo SmarTeam (Open For, read-only), como o usuario faz, e
        nao pelo arquivo copiado para o Work. Aberta pelo arquivo, a integracao nao reconhece os componentes: no Save
        As e no check-in o SmarTeam tenta grava-los de novo ("part number already exists", ficha de componente com
        Revision -.000) e a gravacao para em "Updating links" (Save Interrupted). ABRIR_LIBERADO=ARQUIVO volta ao
        jeito antigo."""
        if not getattr(self.st, "producao", False):
            return False
        return self.config.get("ABRIR_LIBERADO", "USUARIO").strip().upper() != "ARQUIVO"

    def _preparar(self, pedido: PedidoMudanca, plano: dict) -> None:
        doc3d: Documento = plano["doc3d"]
        if self._abrir_pelo_usuario():
            documento = self._esperar_liberado(doc3d)
            arquivo = Path(self.catia.caminho_do_documento(documento))
            antes = ""
        else:
            arquivo = self.st.caminho(doc3d)
            antes = self.catia.na_sessao(arquivo)
            documento = self._abrir(arquivo)
        # Lote real de 2026-12-09: a caixa "This part number already exists" antes do Profile Card (e a propria ficha)
        # traz o Part Number gravado no arquivo, que pode ser diferente do PN do SmarTeam. So leitura.
        try:
            self._resultado.pn_no_arquivo = str(self.catia.part_number(documento) or "").strip()
        except Exception as e:
            log.warning("CICLO | Part Number do arquivo %s nao lido: %s", arquivo.name, e)
        if self._resultado.pn_no_arquivo and self._resultado.pn_no_arquivo.upper() != doc3d.pn.strip().upper():
            self._passo("ATENCAO: o Part Number gravado no arquivo de {} e {} (diferente do PN do SmarTeam); o Profile "
                        "Card do Save As vem com ele e o robo troca pelo PN novo".format(
                            doc3d.pn, self._resultado.pn_no_arquivo))
        # Lote real de 2026-12-05: no Save As o CATIA avisou que o liberado estava modificado na sessao (o robo deu
        # Cancel, nada gravado). Fica no log, antes do Save As, se ele ja estava aberto e o que esta modificado.
        if antes:
            self._passo("ATENCAO: {} ja estava {} no CATIA antes do ciclo (o ciclo usa o da sessao)".format(
                arquivo.name, antes))
        modificados = self.catia.modificados_na_arvore(documento)
        if modificados:
            self._passo("ATENCAO: {} documento(s) da arvore de {} ja modificado(s) na sessao do CATIA antes do Save As "
                        "(o CATIA vai avisar no Save As): {}".format(len(modificados), doc3d.pn, _resumo_lista(modificados)))
        if getattr(self.st, "producao", False):
            self._conferir_arvore_do_arquivo(documento, doc3d, plano)
        # "Limpar o CATIA" (usuario, 2026-12-09): primeiro so medir o que esta carregado fora da montagem; fechar
        # documento so depois de o usuario ver essas listas (ele trabalha com centenas de documentos carregados).
        fora = self.catia.fora_da_arvore(documento)
        if fora:
            mexidos = [nome for nome, modificado in fora if modificado]
            self._passo("sessao do CATIA: {} documento(s) carregado(s) fora da arvore de {}{}".format(
                len(fora), doc3d.pn, "; ATENCAO: {} modificado(s), que o SmarTeam pode querer salvar junto: {}".format(
                    len(mexidos), _resumo_lista(mexidos)) if mexidos else " (nenhum modificado)"))
            log.info("CICLO | fora da arvore de %s: %s", doc3d.pn, "; ".join(
                "{}{}".format(nome, " (MODIFICADO)" if modificado else "") for nome, modificado in fora))
        tolerancia = float(self.config.get("POSICAO_TOLERANCIA", "0.001"))
        # SmarTeam real (2026-12-05): nada muda no documento antes do Save As. Aberto, ele e o Liberado; um Save As
        # com o liberado alterado na sessao (componente trocado por arquivo) tirou o componente da arvore do liberado.
        # Ordem do usuario: Save As primeiro (o documento novo nasce igual ao liberado), depois PN, ECCN e trocas no
        # documento novo, e o check-in salva e sobe.
        adiar = self.trocas_pelo_robo or getattr(self.st, "producao", False)
        estado: Dict[str, Any] = {"doc": None}
        for antigo, novo in plano.get("trocas") or []:
            if self.trocas_pelo_robo:
                self._resultado.trocas_robo.append(self._troca_pelo_robo(estado, antigo, novo, tolerancia))
                self._passo("{}: {} sera trocado por {} rev {} pelo robo, no documento novo, depois do Save As "
                            "(Replace Component pelo SmarTeam)".format(doc3d.pn, antigo.pn, novo.pn, novo.rev))
                continue
            if adiar:
                self._resultado.acoes_manuais.append("depois do Save As, troque {} por {} pelo SmarTeam (Replace "
                                                     "Component)".format(antigo.pn, novo.pn))
                continue
            self._bloquear_troca_por_arquivo()
            for t in self.catia.substituir_componente(documento, antigo.pn, self._arquivo_da_troca(novo), tolerancia):
                self._passo("{}: {} trocado por {} rev {}, posicao {} (diferenca {:.6f})".format(
                    doc3d.pn, t.instancia, novo.pn, novo.rev, "restaurada" if t.restaurada else "mantida",
                    t.posicao_antes.diferenca(t.posicao_depois)))
        if pedido.tipo == REIDENTIFICACAO:
            if adiar:
                self._resultado.depois_do_save_as = self._depois_do_save_as(estado, arquivo, pedido.pn_novo,
                                                                            tolerancia)
                self._resultado.posicoes = self._posicoes_do_novo(estado, tolerancia)
                self._passo("{} aberto sem nenhuma alteracao: PN, ECCN e trocas so no documento novo, depois do "
                            "Save As".format(doc3d.pn))
            else:
                for texto in self._pn_e_eccn(documento, pedido.pn_novo):
                    self._passo(texto)
        # Componentes que a montagem nova tem que ter no SmarTeam depois do Save As e do check-in: os da afetada com
        # as trocas feitas. A conferencia no banco usa isto (teste de 2026-12-03: o Save As tentou recriar o trocado).
        # Pecas de norma (SmarTeam real) entram tambem: a montagem nova tem que ter as mesmas (lote de 2026-12-05).
        trocados = {a.pn.strip().upper(): n.pn.strip() for a, n in plano.get("trocas") or []}
        norma = getattr(self.st, "componentes_norma", None)
        esperados = []
        for comp in list(self.st.componentes(doc3d)) + (norma(doc3d) if norma is not None else []):
            pn = trocados.get(comp.pn.strip().upper(), comp.pn.strip())
            if pn.upper() not in {e.upper() for e in esperados}:
                esperados.append(pn)
        for pn in self._trocas_no_arquivo.values():   # entra no lugar de componente que o banco do liberado nao tem
            if pn.upper() not in {e.upper() for e in esperados}:
                esperados.append(pn)
        self._resultado.componentes_esperados = esperados
        self._resultado.documento_aberto = documento
        sugerido = getattr(self.st, "profile_card_sugerido", None)
        if sugerido is not None and pedido.tipo == REIDENTIFICACAO:
            for campo, valor in sugerido(doc3d, pedido.pn_novo):
                self._passo("Profile Card | {}: {}".format(campo, valor))
        self._abertos.remove(documento)   # fica aberto para o usuario
        self._passo("PRONTO: a montagem esta aberta no CATIA. Agora SmarTeam > Save As (antes de qualquer mudanca), "
                    "depois as trocas, e o check-in")

    def _esperar_liberado(self, doc3d: Documento) -> Any:
        """Pede ao usuario para abrir a montagem pelo SmarTeam e espera ela ficar na frente no CATIA: arquivo
        <PN>.<ext> (ou o nome de referencia do SmarTeam) ou o Part Number do PN, aberta somente leitura. Nada e
        aberto, copiado nem alterado pelo ciclo. Sem a montagem no tempo (ABRIR_ESPERA): para e o lote para."""
        extensao = Path(doc3d.arquivo).suffix.lower()
        nomes = {(doc3d.pn.strip() + extensao).lower()}
        referencia = getattr(self.st, "nome_de_referencia", None)
        if referencia is not None:
            try:
                nome = (referencia(doc3d) or "").strip()
                if nome:
                    nomes.add(nome.lower())
            except Exception as e:
                log.warning("CICLO | nome de referencia de %s nao lido: %s", doc3d.pn, e)
        limite = float(self.config.get("ABRIR_ESPERA", "900"))
        intervalo = float(self.config.get("ABRIR_INTERVALO", "2"))
        ja_na_frente = self._liberado_na_frente(doc3d, nomes, extensao)
        if ja_na_frente is not None:
            self._abertos.append(ja_na_frente)
            self._passo("{} ja estava aberta e na frente no CATIA ({}), somente leitura; titulo: {}".format(
                doc3d.pn, self.catia.caminho_do_documento(ja_na_frente), self.catia.legenda() or "(nao lido)"))
            return ja_na_frente
        pelo_robo = False
        if self.abrir_pelo_robo is not None:
            self._passo("abrindo {} rev {} pelo SmarTeam (Open For > read-only), como voce faz".format(
                doc3d.pn, doc3d.rev))
            try:
                self.abrir_pelo_robo(doc3d)
                pelo_robo = True
            except Exception as e:
                self._passo("o robo nao abriu {} pelo SmarTeam ({}); fica com voce".format(doc3d.pn, e))
        if pelo_robo:
            log.info("CICLO | esperando %s aparecer na frente no CATIA (aberta pelo robo, ate %.0f min)", doc3d.pn,
                     limite / 60)
        else:
            log.warning("CICLO | FALTA VOCE: no SmarTeam, abra %s rev %s como voce faz a mao: botao direito > File "
                        "Operation > Open For > read-only. Eu espero ate %.0f min e sigo sozinho quando ela estiver na "
                        "frente no CATIA (nao mexa em nada dela)", doc3d.pn, doc3d.rev, limite / 60)
        espiao, fechar_espiao = self._espiao_da_abertura() if not pelo_robo else (None, lambda: None)
        inicio = proximo_aviso = self.relogio()
        try:
            while True:
                if espiao is not None:
                    try:
                        espiao.passo()
                    except Exception as e:   # o espiao nunca derruba o ciclo
                        log.info("CICLO | espiao da abertura: %s", e)
                documento = self._liberado_na_frente(doc3d, nomes, extensao)
                if documento is not None:
                    break
                agora = self.relogio()
                if agora - inicio >= limite:
                    self._resultado.parar_lote = True
                    raise ErroCicloPN("nao comecei: {} nao foi aberta pelo SmarTeam em {:.0f} s (ABRIR_ESPERA); nada "
                                      "foi feito. Lote parado".format(doc3d.pn, limite))
                if agora >= proximo_aviso + 60:
                    proximo_aviso = agora
                    if pelo_robo:
                        log.info("CICLO | %s aberta pelo robo: esperando o CATIA mostrar, %.0f s de %.0f", doc3d.pn,
                                 agora - inicio, limite)
                    else:
                        log.warning("CICLO | FALTA VOCE: ainda esperando %s aberta pelo SmarTeam (Open For > "
                                    "read-only), %.0f s de %.0f", doc3d.pn, agora - inicio, limite)
                self.dormir(intervalo)
        finally:
            fechar_espiao()
        self._abertos.append(documento)
        self._passo("{} aberta pelo SmarTeam em {:.0f} s: {}, somente leitura; titulo no CATIA: {}".format(
            doc3d.pn, self.relogio() - inicio, self.catia.caminho_do_documento(documento),
            self.catia.legenda() or "(nao lido)"))
        return documento

    def _liberado_na_frente(self, doc3d: Documento, nomes: set, extensao: str) -> Any:
        """O documento da frente no CATIA, se for o liberado de doc3d; None se ainda nao. Aberto para edicao para
        (o ciclo so parte do liberado aberto somente leitura)."""
        documento = self.catia.ativo()
        if documento is None:
            return None
        try:
            caminho = self.catia.caminho_do_documento(documento)
        except Exception:
            return None
        nome = re.split(r"[\\/]", caminho)[-1].lower()
        if not nome.endswith(extensao):
            return None
        try:
            pn = str(self.catia.part_number(documento) or "").strip().upper()
        except Exception:
            pn = ""
        if nome not in nomes and pn != doc3d.pn.strip().upper():
            return None
        if not self.catia.somente_leitura(documento):
            raise ErroCicloPN("{} esta aberta no CATIA ({}) mas NAO somente leitura: o ciclo so parte do liberado "
                              "aberto read-only. Feche-a sem salvar (se fez check-out, desfaca no SmarTeam) e abra pelo "
                              "SmarTeam com Open For > read-only".format(doc3d.pn, caminho))
        return documento

    def _espiao_da_abertura(self):
        """Enquanto o usuario abre a montagem, grava em <raiz>\\espiao_abertura.txt as janelas do SmarTeam e do CATIA
        (so desses programas; nada de outros, como Teams ou Outlook), para depois o robo abrir sozinho. So leitura.
        ABRIR_ESPIAO=NAO desliga. Sem pywinauto (testes): nada."""
        if self.config.get("ABRIR_ESPIAO", "SIM").strip().upper() in ("NAO", "N", "0", "FALSE"):
            return None, lambda: None
        try:
            from .espiao import Espiao, FonteTela, PROCESSOS_DO_CICLO
            fonte = FonteTela(processos=PROCESSOS_DO_CICLO)
            arquivo = Path(str(self.config.raiz)) / "espiao_abertura.txt"
            saida = open(str(arquivo), "w", encoding="utf-8")
        except Exception as e:
            log.info("CICLO | espiao da abertura desligado: %s", e)
            return None, lambda: None

        def escrever(texto: str) -> None:
            saida.write(texto + "\n")
            saida.flush()

        escrever("Espiao da abertura (so SmarTeam e CATIA, so leitura) - {}".format(time.strftime("%Y-%m-%d %H:%M:%S")))
        log.info("CICLO | espiao da abertura ligado: %s", arquivo)
        return Espiao(fonte, escrever), saida.close

    def _pn_e_eccn(self, documento: Any, pn_novo: str) -> List[str]:
        self.catia.definir_part_number(documento, pn_novo)
        textos = ["Part Number no CATIA: {}".format(pn_novo)]
        # Pedidos do usuario: os ECCN dos parametros do 3D novo = EAR99, o mesmo do Profile Card (2026-12-05; a
        # montagem que nao tem, fica sem); CAGE_CODE = o texto "CAGE CODE" no lugar do numero (2026-12-08).
        eccn = self.config.get("PARAMETRO_ECCN_VALOR", self.config.get("PROFILE_ECCN_TEXTO", "EAR99"))
        regras = [(self.config.get("PARAMETRO_ECCN_FILTRO", "ECCN"), eccn)]
        cage = self.config.get("PARAMETRO_CAGE_VALOR", "CAGE CODE")
        if cage.strip():
            regras.append((self.config.get("PARAMETRO_CAGE_FILTRO", "CAGE_CODE"), cage))
        feitos = self.catia.definir_parametros(documento, regras)
        textos.extend("parametro no CATIA: {}".format(f) for f in feitos)
        if not feitos:
            textos.append("parametro no CATIA: nenhum parametro de ECCN ou CAGE_CODE na montagem (nada trocado)")
        return textos

    def _depois_do_save_as(self, estado: Dict[str, Any], arquivo_liberado: Path, pn_novo: str, tolerancia: float):
        """O robo chama depois do Save As: so altera se o documento ativo for o novo (gravavel, com o PN novo, e nao
        o arquivo do liberado). Nada e alterado antes dessa conferencia."""
        def feito() -> str:
            novo = self.catia.documento_novo_ativo(pn_novo, arquivo_liberado)
            estado["doc"] = novo
            self._resultado.documento_aberto = novo
            textos = ["documento novo conferido no CATIA ({})".format(getattr(novo, "FullName", pn_novo))]
            # Posicao garantida (usuario, 2026-12-09: uma peca foi parar longe): foto da posicao de todas as pecas
            # diretas logo depois do Save As (= a do liberado), antes de qualquer mudanca. Sem a foto, nada e mudado.
            estado["posicoes"] = self.catia.posicoes_diretas(novo)
            textos.append("posicao de {} peca(s) da montagem guardada (a do liberado)".format(len(estado["posicoes"])))
            textos.append(self._update_de_partida(estado, novo, tolerancia))
            textos.extend(self._pn_e_eccn(novo, pn_novo))
            for texto in textos:
                log.info("CICLO | %s", texto)
            return "; ".join(textos)
        return feito

    def _update_de_partida(self, estado: Dict[str, Any], doc: Any, tolerancia: float) -> str:
        """Logo depois do Save As, antes de qualquer mudanca: o Update do CATIA move alguma peca da montagem igual ao
        liberado? Nao: dai em diante a posicao e conferida tambem depois de um Update (restricao religada pela troca
        que puxa peca aparece antes do check-in). Sim (liberado gravado sem atualizar): as pecas voltam ao lugar do
        liberado e a posicao e conferida sem Update nesta montagem (senao toda conferencia acusaria). POSICAO_UPDATE=NAO
        desliga."""
        estado["update"] = False
        if self.config.get("POSICAO_UPDATE", "SIM").strip().upper() in ("NAO", "N", "0", "FALSE"):
            return "posicao conferida sem Update do CATIA (POSICAO_UPDATE=NAO)"
        try:
            if not self.catia.atualizar(doc):
                return "posicao conferida sem Update (este CATIA nao faz Update)"
        except Exception as e:
            return "ATENCAO: o Update da montagem no CATIA falhou logo depois do Save As ({}): posicao conferida sem " \
                   "Update".format(e)
        movidas = self.catia.conferir_posicoes(doc, estado["posicoes"], tolerancia, restaurar=True)
        if movidas:
            return ("ATENCAO: o liberado nao estava atualizado: o Update do CATIA moveu {} peca(s) ({}); devolvidas ao "
                    "lugar do liberado; nesta montagem a posicao e conferida sem Update".format(
                        len(movidas), "; ".join(movidas)))
        estado["update"] = True
        return "Update do CATIA conferido logo depois do Save As: nenhuma peca saiu do lugar"

    def _firmar_posicoes(self, estado: Dict[str, Any], doc: Any, esperadas: List[Any], tolerancia: float) -> List[str]:
        """Toda peca na posicao esperada e que continua la depois do Update do CATIA. Usuario, 2026-12-09: depois da
        troca pelo SmarTeam a peca foi parar longe ("antes voce garantia 0.000000"). O Replace interativo religa as
        restricoes de montagem na peca nova e o Update pode puxar pecas; o check-in grava o que estiver na tela.
        Devolvido ao lugar, se o Update tira de novo: ForaDoLugar (devolvida ao lugar na tela e sem check-in).
        Devolve uma linha por peca que precisou voltar."""
        textos = list(self.catia.conferir_posicoes(doc, esperadas, tolerancia, restaurar=True))
        if not estado.get("update"):
            return textos
        try:
            self.catia.atualizar(doc)
        except Exception as e:
            return textos + ["o Update da montagem no CATIA falhou ({}): posicao conferida sem Update".format(e)]
        puxadas = self.catia.conferir_posicoes(doc, esperadas, tolerancia, restaurar=True)
        if not puxadas:
            return textos
        self.catia.atualizar(doc)
        atuais = {nome: pos for nome, _, pos in self.catia.posicoes_diretas(doc)}
        fora = [(nome, pn, esperada.diferenca(atuais[nome])) for nome, pn, esperada in esperadas
                if nome in atuais and not posicao_confere(esperada, atuais[nome], tolerancia)]
        if fora:
            self.catia.conferir_posicoes(doc, esperadas, tolerancia, restaurar=True)   # na tela, no lugar certo
            restricoes = self.catia.restricoes_com(doc, [nome for nome, _, _ in fora])
            raise ForaDoLugar("o Update do CATIA tira {} do lugar de novo depois de devolvida (restricao de montagem "
                              "puxando a peca{}); devolvi ao lugar na tela".format(
                                  ", ".join("{} ({}, diferenca {:.3f})".format(n, pn, d) for n, pn, d in fora),
                                  ": " + "; ".join(restricoes) if restricoes else ""))
        return textos + ["o Update tirou do lugar e voltou ao devolver: " + t for t in puxadas]

    def _posicoes_do_novo(self, estado: Dict[str, Any], tolerancia: float):
        """O robo chama antes e depois do check-in: toda peca direta da montagem nova na posicao guardada (a do
        liberado; a trocada no lugar da que saiu). Antes do check-in devolve ao lugar o que saiu; depois do check-in o
        que saiu e erro (o check-in ja gravou)."""
        def conferir(momento: str) -> str:
            doc, esperadas = estado.get("doc"), estado.get("posicoes")
            if doc is None or esperadas is None:
                raise ErroCicloPN("posicao nao conferida {}: documento novo sem a foto das posicoes".format(momento))
            restaurar = momento == ANTES_DO_CHECK_IN
            try:
                if restaurar:
                    voltaram = self._firmar_posicoes(estado, doc, esperadas, tolerancia)
                else:
                    voltaram = self.catia.conferir_posicoes(doc, esperadas, tolerancia, restaurar=False)
            except ForaDoLugar as e:
                raise ErroCicloPN("posicao {}: {}{}".format(momento, e, "" if restaurar else
                                                          " (o check-in ja foi feito: corrija a posicao a mao)"))
            except Exception as e:   # o CATIA nao respondeu: antes do check-in para; depois, aviso para conferir
                if restaurar:
                    raise ErroCicloPN("posicao {} nao conferida (CATIA: {}): parei".format(momento, e))
                texto = "ATENCAO: posicao {} nao conferida (CATIA: {}): confira no CATIA".format(momento, e)
                log.warning("CICLO | %s", texto)
                return texto
            texto = "posicao {}: {} peca(s) no lugar{}".format(momento, len(esperadas), "".join(
                "; ATENCAO: " + t for t in voltaram))
            log.info("CICLO | %s", texto)
            return texto
        return conferir

    def _troca_pelo_robo(self, estado: Dict[str, Any], antigo: Documento, novo: Documento, tolerancia: float):
        from .robo_smarteam import TrocaRobo, classe_do_arquivo
        guardado = {}

        def documento() -> Any:
            if estado.get("doc") is None:
                raise ErroCicloPN("documento novo nao conferido depois do Save As: nao troco nada (seria no liberado)")
            return estado["doc"]

        def iniciar() -> None:
            doc = documento()   # antes de tudo: sem documento novo conferido, nada e chamado no CATIA
            todas = estado.get("posicoes")
            guardado["todas"] = list(todas) if todas is not None else self.catia.posicoes_diretas(doc)
            guardado["antes"] = self.catia.preparar_troca_pelo_smarteam(doc, antigo.pn)

        def conferir() -> str:
            doc = documento()
            todas = guardado.get("todas") or []
            feitas = self.catia.conferir_troca(doc, antigo.pn, novo.pn, guardado.get("antes", []), tolerancia,
                                               previas=[nome for nome, _, _ in todas])
            textos = ["{} agora {}, posicao {} (diferenca {:.6f})".format(
                t.instancia, novo.pn, "restaurada" if t.restaurada else "mantida",
                t.posicao_antes.diferenca(t.posicao_depois)) for t in feitas]
            # As outras pecas nao podem ter saido do lugar com o Replace (2026-12-09): volta o que saiu. A trocada
            # fica no lugar da que saiu. E tudo tem que ficar no lugar depois do Update do CATIA (restricao religada).
            trocadas = {nome for nome, _ in guardado.get("antes", [])}
            esperadas = [x for x in todas if x[0] not in trocadas] + [
                (t.instancia, novo.pn, t.posicao_antes) for t in feitas]
            try:
                firmadas = self._firmar_posicoes(estado, doc, esperadas, tolerancia)
            except ForaDoLugar as e:
                raise ErroCicloPN("troca {} -> {}: {} (parei sem check-in)".format(antigo.pn, novo.pn, e))
            textos.extend("ATENCAO: " + t for t in firmadas)
            if estado.get("update"):
                textos.append("posicao conferida depois do Update do CATIA")
            estado["posicoes"] = esperadas   # conferido: e a posicao esperada daqui em diante
            return "; ".join(textos)

        classe = classe_do_arquivo(novo.arquivo)
        return TrocaRobo(antigo.pn, novo.pn, classe, iniciar, conferir, documentos=self._documentos_da_classe(novo.pn, classe))

    def _documentos_da_classe(self, pn: str, classe: str) -> Optional[int]:
        """Quantos documentos (TDM_ID distintos) da classe tem o PN no banco. O robo so escolhe sozinho a linha do
        Replace a Component com 1 so. None se o SmarTeam (simulado) nao tem as linhas do banco ou a leitura falhar."""
        from .robo_smarteam import CODIGOS_DAS_CLASSES
        linhas = getattr(self.st, "linhas_do_pn", None)
        codigo = CODIGOS_DAS_CLASSES.get(classe)
        if linhas is None or codigo is None:
            return None
        try:
            return len({l.tdm_id for l in linhas(pn) if l.classe == codigo})
        except Exception as e:
            log.warning("CICLO | documentos %s de %s no banco nao lidos: %s", classe, pn, e)
            return None

    def _rodar_macro(self) -> None:
        biblioteca = self.config.get("MACRO_BIBLIOTECA", "")
        if not biblioteca:
            self._passo("macro existente: nao configurada (MACRO_BIBLIOTECA vazio), pulando")
            return
        self.catia.executar_macro(biblioteca, self.config.get("MACRO_TIPO", "catscript"),
                                  self.config.get("MACRO_PROGRAMA", ""), self.config.get("MACRO_FUNCAO", "CATMain"),
                                  [])
        self._passo("macro existente executada: {}".format(self.config.get("MACRO_PROGRAMA", biblioteca)))

    # ------------------------------------------------------------ rollback

    def _rollback(self) -> None:
        log.warning("ROLLBACK | inicio")
        for documento in list(self._abertos):
            if self.catia is not None:
                self.catia.fechar(documento)
        self._abertos = []
        for doc in reversed(self._criados):
            try:
                self.st.descartar(doc)
                log.warning("ROLLBACK | descartado %s", doc.descricao())
            except Exception as e:
                acao = "descartar {} {} rev {} no SmarTeam (com o admin): {}".format(doc.tipo, doc.pn, doc.rev, e)
                self._resultado.acoes_manuais.append(acao)
                log.error("ROLLBACK | ACAO MANUAL: %s", acao)
        log.warning("ROLLBACK | fim")

    # ------------------------------------------------------------ apoio

    def _criado(self, doc: Documento, papel: str) -> None:
        self._criados.append(doc)
        self._passo("{} criado: {}".format(papel, doc.descricao()))

    def _checkin(self, doc: Documento, link3d: Optional[int] = None,
                 componentes: Optional[List[int]] = None) -> Documento:
        atualizado = self.st.check_in(doc, link3d=link3d, componentes=componentes)
        self._com_checkin.append(doc.id)
        self._passo("check-in: {}".format(atualizado.descricao()))
        return atualizado

    def _conferir_part_number(self, doc: Documento, esperado: str) -> None:
        """Reabre o arquivo e confere o Part Number gravado. No R20, Save() deixava de gravar a troca
        sem dar erro; esta conferencia garante que um defeito assim nunca passa como sucesso."""
        documento = self._abrir(self.st.caminho(doc))
        gravado = self.catia.part_number(documento)
        self._fechar(documento)
        if gravado != esperado:
            raise ErroCicloPN("o arquivo {} ficou com Part Number {} (esperado {}): a troca nao foi gravada".format(
                doc.arquivo, gravado, esperado))

    def _abrir(self, caminho) -> Any:
        documento = self.catia.abrir(caminho)
        self._abertos.append(documento)
        return documento

    def _fechar(self, documento: Any) -> None:
        self.catia.fechar(documento)
        if documento in self._abertos:
            self._abertos.remove(documento)

    def _passo(self, texto: str) -> None:
        self._resultado.passos.append(texto)
        log.info("CICLO | %s", texto)
