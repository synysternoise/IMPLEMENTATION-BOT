"""Simulador do SmarTeam, para desenvolver e testar em casa sem o servidor real.

Vault simulado (SIM_VAULT, padrao <raiz>/sim_vault):
    files/          arquivos CATIA, nome PN_REV.extensao (ex.: PN1000_A.CATPart)
    catalogo.json   um registro por documento

Regras reproduzidas do SmarTeam:
    - Liberado e Checked-in ficam somente leitura (atributo do arquivo).
    - New Release so a partir da revisao Liberada mais recente, e so se nao houver
      outra revisao em andamento do mesmo PN.
    - Save As exige PN novo que ainda nao exista; nasce na revisao inicial.
    - Check-in so de Novo ou Checked-out. Desenho sem link para 3D e recusado.
    - Descartar so Novo/Checked-out; Checked-in so com SIM_ADMIN=1; Liberado e Obsoleto nunca.
    - Liberar (operacao de admin) torna a revisao anterior Obsoleta se SIM_OBSOLETAR_ANTERIOR=1.

Falha forcada para testar rollback: SIM_FALHAR_EM=<operacao> no config
(pesquisar, achar_desenho, onde_usado, save_as, new_release, check_in, descartar).
"""
import json
import logging
import os
import re
import shutil
import stat
import sys
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

from .config import Config
from .erros import ErroSmarTeam
from .modelos import (CHECKED_IN, CHECKED_OUT, EM_TRABALHO, LIBERADO, NOVO, OBSOLETO, TIPO_2D, TIPO_3D,
                      Documento)
from .smarteam import SmarTeam

log = logging.getLogger("ciclopn.sim")

_PN_VALIDO = re.compile(r"^[A-Za-z0-9._-]{1,60}$")


REV_INICIAL_NC = "NC"   # revisao inicial no padrao da empresa (confirmado com o usuario em 2026-11-29)


def proxima_rev(rev: str, inicial: str = "A", pular: str = "IO") -> str:
    """NC -> A, A -> B (pulando as letras de 'pular'), 01 -> 02. Depois de Z devolve '' (esgotado)."""
    if not rev:
        return inicial
    if rev.upper() == REV_INICIAL_NC:
        letra = "A"
        while letra in pular.upper():
            letra = chr(ord(letra) + 1)
        return letra
    if rev.isdigit():
        return str(int(rev) + 1).zfill(len(rev))
    pular = pular.upper()
    letra = rev[-1].upper()
    while True:
        if letra >= "Z":
            return ""
        letra = chr(ord(letra) + 1)
        if letra not in pular:
            break
    return rev[:-1] + letra


def _chave_rev(rev: str) -> Tuple[int, str]:
    """Ordena revisoes: NC (inicial) antes de tudo; mais caracteres e maior (Z < AA); mesmo tamanho,
    ordem alfabetica."""
    if rev.upper() == REV_INICIAL_NC:
        return (0, "")
    return (len(rev), rev.upper())


def _agora() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def somente_leitura(caminho: Path) -> bool:
    return not (os.stat(caminho).st_mode & stat.S_IWRITE)


def _definir_somente_leitura(caminho: Path, ligar: bool) -> None:
    if caminho.exists():
        os.chmod(caminho, stat.S_IREAD if ligar else (stat.S_IREAD | stat.S_IWRITE))


class SmarTeamSimulado(SmarTeam):
    def __init__(self, config: Config):
        self.config = config
        self.vault = Path(config.get("SIM_VAULT", str(config.raiz / "sim_vault")))
        self.pasta_arquivos = self.vault / "files"
        self.arquivo_catalogo = self.vault / "catalogo.json"
        self.pasta_arquivos.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------ consultas

    def pesquisar(self, pn: str, tipo: str) -> Documento:
        self._falha_forcada("pesquisar")
        _, docs = self._carregar()
        do_pn = [d for d in docs if d.pn.upper() == pn.upper() and d.tipo == tipo]
        if not do_pn:
            raise self._erro("pesquisar", "{} ({}) nao existe".format(pn, tipo))
        liberados = [d for d in do_pn if d.estado == LIBERADO]
        if not liberados:
            raise self._erro("pesquisar", "{} ({}) nao tem revisao Liberada".format(pn, tipo))
        doc = max(liberados, key=lambda d: _chave_rev(d.rev))
        log.info("SIM pesquisar | %s", doc.descricao())
        return doc

    def achar_desenho(self, doc3d: Documento) -> Documento:
        self._falha_forcada("achar_desenho")
        _, docs = self._carregar()
        desenhos = [d for d in docs if d.tipo == TIPO_2D and d.link3d == doc3d.id and d.estado == LIBERADO]
        if not desenhos:
            raise self._erro("achar_desenho", "nenhum desenho Liberado ligado a {}".format(doc3d.descricao()))
        doc = max(desenhos, key=lambda d: _chave_rev(d.rev))
        log.info("SIM achar_desenho | %s -> %s", doc3d.descricao(), doc.descricao())
        return doc

    def onde_usado(self, doc3d: Documento) -> List[Documento]:
        self._falha_forcada("onde_usado")
        _, docs = self._carregar()
        mais_recentes = {}
        for d in docs:
            if d.tipo == TIPO_3D and d.estado == LIBERADO and doc3d.id in d.componentes:
                atual = mais_recentes.get(d.pn.upper())
                if atual is None or _chave_rev(d.rev) > _chave_rev(atual.rev):
                    mais_recentes[d.pn.upper()] = d
        resultado = sorted(mais_recentes.values(), key=lambda d: d.pn)
        log.info("SIM onde_usado | %s usado em %d montagem(ns)", doc3d.descricao(), len(resultado))
        return resultado

    def componentes(self, montagem: Documento) -> List[Documento]:
        _, docs = self._carregar()
        por_id = {d.id: d for d in docs}
        return [por_id[i] for i in montagem.componentes if i in por_id]

    def mais_recente(self, pn: str, tipo: str) -> Documento:
        _, docs = self._carregar()
        do_pn = [d for d in docs if d.pn.upper() == pn.upper() and d.tipo == tipo]
        if not do_pn:
            raise self._erro("mais_recente", "{} ({}) nao existe".format(pn, tipo))
        return max(do_pn, key=lambda d: (_chave_rev(d.rev), d.id))

    def revisao_em_andamento(self, pn: str, tipo: str) -> bool:
        _, docs = self._carregar()
        return any(d.pn.upper() == pn.upper() and d.tipo == tipo and d.estado in EM_TRABALHO for d in docs)

    def existe_pn(self, pn: str, tipo: str) -> bool:
        _, docs = self._carregar()
        return any(d.pn.upper() == pn.upper() and d.tipo == tipo for d in docs)

    def caminho(self, doc: Documento) -> Path:
        return self.pasta_arquivos / doc.arquivo

    def estado(self, doc_id: int) -> str:
        _, docs = self._carregar()
        for d in docs:
            if d.id == doc_id:
                return d.estado
        return ""

    def listar(self) -> List[Documento]:
        _, docs = self._carregar()
        return docs

    # ------------------------------------------------------------ operacoes

    def save_as(self, doc: Documento, novo_pn: str) -> Documento:
        self._falha_forcada("save_as")
        if not _PN_VALIDO.match(novo_pn or ""):
            raise self._erro("save_as", "PN invalido: [{}] (use letras, numeros, - _ .)".format(novo_pn))
        proximo_id, docs = self._carregar()
        orig = self._por_id(docs, doc.id, "save_as")
        if any(d.pn.upper() == novo_pn.upper() and d.tipo == orig.tipo for d in docs):
            raise self._erro("save_as", "PN {} ({}) ja existe".format(novo_pn, orig.tipo))
        rev = self.config.get("SIM_REV_INICIAL", "A")
        novo = self._copiar(orig, novo_pn, rev, proximo_id, "save_as")
        docs.append(novo)
        self._salvar(proximo_id + 1, docs)
        log.info("SIM save_as | %s -> %s", orig.descricao(), novo.descricao())
        return novo

    def new_release(self, doc: Documento) -> Documento:
        self._falha_forcada("new_release")
        proximo_id, docs = self._carregar()
        orig = self._por_id(docs, doc.id, "new_release")
        if orig.estado != LIBERADO:
            raise self._erro("new_release", "so e permitido a partir de Liberado; {} esta {}".format(
                orig.pn, orig.estado))
        for d in docs:
            if d.pn.upper() == orig.pn.upper() and d.tipo == orig.tipo:
                if d.estado in EM_TRABALHO:
                    raise self._erro("new_release", "ja existe revisao em andamento: {}".format(d.descricao()))
                if _chave_rev(d.rev) > _chave_rev(orig.rev):
                    raise self._erro("new_release", "rev {} nao e a mais recente (existe rev {})".format(
                        orig.rev, d.rev))
        rev = proxima_rev(orig.rev, self.config.get("SIM_REV_INICIAL", "A"), self.config.get("SIM_REV_PULAR", "IO"))
        if not rev:
            raise self._erro("new_release", "esquema de revisao esgotado depois da rev {}".format(orig.rev))
        novo = self._copiar(orig, orig.pn, rev, proximo_id, "new_release")
        docs.append(novo)
        self._salvar(proximo_id + 1, docs)
        log.info("SIM new_release | %s -> %s", orig.descricao(), novo.descricao())
        return novo

    def check_in(self, doc: Documento, link3d: Optional[int] = None,
                 componentes: Optional[List[int]] = None) -> Documento:
        self._falha_forcada("check_in")
        proximo_id, docs = self._carregar()
        reg = self._por_id(docs, doc.id, "check_in")
        if reg.estado not in (NOVO, CHECKED_OUT):
            raise self._erro("check_in", "check-in so de Novo ou Checked-out; {} esta {}".format(
                reg.pn, reg.estado))
        if not self.caminho(reg).exists():
            raise self._erro("check_in", "arquivo nao encontrado: {}".format(self.caminho(reg)))
        if link3d is not None:
            alvo = next((d for d in docs if d.id == link3d), None)
            if alvo is None:
                raise self._erro("check_in", "link para 3D ID {} que nao existe".format(link3d))
            if alvo.tipo != TIPO_3D:
                raise self._erro("check_in", "ID {} nao e um 3D".format(link3d))
            reg.link3d = link3d
        if componentes is not None:
            ids = {d.id for d in docs}
            faltando = [c for c in componentes if c not in ids]
            if faltando:
                raise self._erro("check_in", "componentes que nao existem: {}".format(faltando))
            reg.componentes = list(componentes)
        if reg.tipo == TIPO_2D and reg.link3d is None:
            raise self._erro("check_in", "desenho sem link para um 3D")
        reg.estado = CHECKED_IN
        reg.atualizado = _agora()
        self._salvar(proximo_id, docs)
        _definir_somente_leitura(self.caminho(reg), True)
        log.info("SIM check_in | %s link3d=%s", reg.descricao(), reg.link3d)
        return reg

    def descartar(self, doc: Documento) -> None:
        self._falha_forcada("descartar")
        proximo_id, docs = self._carregar()
        reg = self._por_id(docs, doc.id, "descartar")
        if reg.estado in (LIBERADO, OBSOLETO):
            raise self._erro("descartar", "documento {} nunca e descartado".format(reg.estado))
        if reg.estado == CHECKED_IN and not self.config.get_bool("SIM_ADMIN"):
            raise self._erro("descartar", "descartar documento Checked-in exige o admin (SIM_ADMIN=1)")
        arquivo = self.caminho(reg)
        if arquivo.exists():
            _definir_somente_leitura(arquivo, False)
            try:
                arquivo.unlink()
            except OSError as e:
                raise self._erro("descartar", "nao consegui apagar {} (feche o arquivo no CATIA): {}".format(
                    arquivo, e))
        docs = [d for d in docs if d.id != reg.id]
        self._salvar(proximo_id, docs)
        log.info("SIM descartar | %s descartado", reg.descricao())

    # ------------------------------------------------------------ admin (cenarios e testes)

    def registrar(self, arquivo_origem, pn: str, rev: str, tipo: str, estado: str,
                  link3d: Optional[int] = None, componentes: Optional[List[int]] = None) -> Documento:
        """Registra um arquivo no vault. Se ele ja estiver em files/ como PN_REV.ext, registra no lugar."""
        if not _PN_VALIDO.match(pn or ""):
            raise self._erro("registrar", "PN invalido: [{}]".format(pn))
        origem = Path(arquivo_origem)
        if not origem.exists():
            raise self._erro("registrar", "arquivo nao encontrado: {}".format(origem))
        proximo_id, docs = self._carregar()
        if any(d.pn.upper() == pn.upper() and d.rev == rev and d.tipo == tipo for d in docs):
            raise self._erro("registrar", "ja existe {} rev {} ({})".format(pn, rev, tipo))
        nome = "{}_{}{}".format(pn, rev, origem.suffix)
        destino = self.pasta_arquivos / nome
        if origem.resolve() != destino.resolve():
            if destino.exists():
                raise self._erro("registrar", "arquivo ja existe no vault: {}".format(destino))
            shutil.copy2(origem, destino)
        novo = Documento(proximo_id, pn, rev, tipo, estado, nome, link3d, _agora(), list(componentes or []))
        docs.append(novo)
        self._salvar(proximo_id + 1, docs)
        _definir_somente_leitura(destino, estado not in (NOVO, CHECKED_OUT))
        log.info("SIM registrar | %s", novo.descricao())
        return novo

    def liberar(self, doc: Documento) -> Documento:
        """Libera uma revisao Checked-in (no real, isso e o fluxo de aprovacao)."""
        proximo_id, docs = self._carregar()
        reg = self._por_id(docs, doc.id, "liberar")
        if reg.estado != CHECKED_IN:
            raise self._erro("liberar", "so libera Checked-in; {} esta {}".format(reg.pn, reg.estado))
        if self.config.get_bool("SIM_OBSOLETAR_ANTERIOR", True):
            for d in docs:
                if d.pn.upper() == reg.pn.upper() and d.tipo == reg.tipo and d.estado == LIBERADO:
                    d.estado = OBSOLETO
                    d.atualizado = _agora()
                    log.info("SIM liberar | %s -> Obsoleto", d.descricao())
        reg.estado = LIBERADO
        reg.atualizado = _agora()
        self._salvar(proximo_id, docs)
        _definir_somente_leitura(self.caminho(reg), True)
        log.info("SIM liberar | %s", reg.descricao())
        return reg

    def zerar(self) -> None:
        """Apaga o vault simulado inteiro. Por seguranca, so pastas com 'sim_vault' no nome."""
        if "sim_vault" not in self.vault.name.lower():
            raise self._erro("zerar", "por seguranca so apago pastas com sim_vault no nome: {}".format(self.vault))
        if self.vault.exists():
            def _forcar(funcao, caminho, _info):
                os.chmod(caminho, stat.S_IREAD | stat.S_IWRITE)
                funcao(caminho)
            if sys.version_info >= (3, 12):
                shutil.rmtree(self.vault, onexc=_forcar)
            else:
                shutil.rmtree(self.vault, onerror=_forcar)
        self.pasta_arquivos.mkdir(parents=True, exist_ok=True)
        log.info("SIM zerar | %s", self.vault)

    # ------------------------------------------------------------ interno

    def _copiar(self, orig: Documento, pn: str, rev: str, novo_id: int, operacao: str) -> Documento:
        origem = self.caminho(orig)
        if not origem.exists():
            raise self._erro(operacao, "arquivo de origem nao encontrado: {}".format(origem))
        nome = "{}_{}{}".format(pn, rev, Path(orig.arquivo).suffix)
        destino = self.pasta_arquivos / nome
        if destino.exists():
            raise self._erro(operacao, "arquivo ja existe no vault: {}".format(destino))
        shutil.copy2(origem, destino)
        _definir_somente_leitura(destino, False)   # a copia herda o somente leitura do Liberado
        return Documento(novo_id, pn, rev, orig.tipo, NOVO, nome, orig.link3d, _agora(), list(orig.componentes))

    def _carregar(self) -> Tuple[int, List[Documento]]:
        if not self.arquivo_catalogo.exists():
            return 1, []
        dados = json.loads(self.arquivo_catalogo.read_text(encoding="utf-8"))
        docs = [Documento(**d) for d in dados.get("documentos", [])]
        return int(dados.get("proximo_id", 1)), docs

    def _salvar(self, proximo_id: int, docs: List[Documento]) -> None:
        conteudo = {"proximo_id": proximo_id, "documentos": [d.__dict__ for d in docs]}
        temporario = self.arquivo_catalogo.with_suffix(".tmp")
        temporario.write_text(json.dumps(conteudo, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(temporario, self.arquivo_catalogo)   # troca atomica: o catalogo nunca fica pela metade

    def _por_id(self, docs: List[Documento], doc_id: int, operacao: str) -> Documento:
        for d in docs:
            if d.id == doc_id:
                return d
        raise self._erro(operacao, "documento ID {} nao existe".format(doc_id))

    def _falha_forcada(self, operacao: str) -> None:
        if self.config.get("SIM_FALHAR_EM", "").lower() == operacao.lower():
            raise self._erro(operacao, "falha forcada pelo config (SIM_FALHAR_EM)")

    def _erro(self, operacao: str, mensagem: str) -> ErroSmarTeam:
        log.error("SIM %s | %s", operacao, mensagem)
        return ErroSmarTeam("{}: {}".format(operacao, mensagem))
