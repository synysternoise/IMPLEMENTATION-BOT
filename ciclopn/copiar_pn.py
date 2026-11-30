"""Copy File do SmarTeam real: copia o 3D e o desenho Liberados do vault para uma pasta de teste.

Comando: python -m ciclopn copiar-pn <PN> [--catia]

Primeiro passo da primeira conquista (abrir o PN, Save As, Profile Card, check-in). E o "Copy File" que o
usuario faz a mao: ISmObject.CopyFileFromVault(FileName, Directory), visto na API da empresa em 2026-11-30.
Nao grava nada no banco do SmarTeam (nao faz check-out, nao trava o objeto). So cria arquivo no disco, numa
pasta nova a cada execucao (<raiz>\\copia_teste\\<data_hora>), para nao sobrescrever a pasta Work nem abrir
pergunta de "substituir arquivo".
Com --catia: abre o 3D copiado no CATIA, le o Part Number e fecha (nao salva).
Risco conhecido: o objeto vindo do RetrieveObject pode ter de ler campos para achar o arquivo no vault, e ler
campos ja abriu janela ORA-00904. Cada passo escreve "etapa: ..." no log antes; se abrir janela, feche-a.
"""
import logging
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Optional

from . import smarteam_regras as regras
from .config import Config
from .erros import ErroSmarTeam
from .modelos import TIPO_2D, TIPO_3D

log = logging.getLogger("ciclopn.copiar_pn")


def nome_no_work(linha: regras.LinhaDocumento) -> str:
    """Nome que o Copy File usa na pasta Work: <PN>.<ext> (sem revisao). A extensao vem do FILE_NAME do vault
    (<PN>_<OBJECT_ID>_<CLASS_ID>.<ext>)."""
    extensao = Path(linha.arquivo).suffix
    if not extensao:
        raise ErroSmarTeam("documento {} sem extensao no FILE_NAME ({})".format(linha.id, linha.arquivo))
    return linha.pn.strip() + extensao


def executar(config: Config, pn: str, store=None, consulta=None, abrir_catia: bool = False, catia=None,
             anotar: Optional[Callable[[str], None]] = None, pasta: Optional[Path] = None) -> List[Path]:
    def escrever(texto: str) -> None:
        log.info("COPIAR | %s", texto)
        if anotar is not None:
            anotar(texto)

    from .smarteam_real import ConsultaSQL, SmarTeamReal, conectar_object_store
    if store is None:
        store = conectar_object_store(config)
    st = SmarTeamReal(config, consulta or ConsultaSQL(store))
    linhas = st.linhas_do_pn(pn)
    escolhidos = [(TIPO_3D, regras.liberado_mais_recente(linhas, TIPO_3D, st.state_liberado)),
                  (TIPO_2D, regras.desenho_principal(linhas, pn, st.state_liberado))]
    if escolhidos[0][1] is None:
        raise ErroSmarTeam("PN {} nao tem 3D Liberado no SmarTeam".format(pn))
    if pasta is None:
        pasta = Path(str(config.raiz)) / "copia_teste" / datetime.now().strftime("%Y%m%d_%H%M%S")
    pasta.mkdir(parents=True, exist_ok=True)
    copiados = []
    for tipo, linha in escolhidos:
        if linha is None:
            escrever("{}: PN {} sem desenho principal Liberado, pulei".format(tipo, pn))
            continue
        nome = nome_no_work(linha)
        escrever("etapa: {} RetrieveObject({}, {}) rev {}".format(tipo, linha.classe, linha.id, linha.rev))
        try:
            obj = store.RetrieveObject(linha.classe, linha.id)
        except Exception as e:
            raise ErroSmarTeam("RetrieveObject({}, {}) falhou: {}".format(linha.classe, linha.id, e))
        escrever("etapa: {} CopyFileFromVault({}, {})".format(tipo, nome, pasta))
        try:
            retorno = obj.CopyFileFromVault(nome, str(pasta))
        except Exception as e:
            raise ErroSmarTeam("CopyFileFromVault de {} rev {} falhou: {}".format(pn, linha.rev, e))
        arquivo = pasta / nome
        if not arquivo.is_file() or arquivo.stat().st_size == 0:
            na_pasta = ", ".join(sorted(p.name for p in pasta.iterdir())) or "vazia"
            raise ErroSmarTeam("CopyFileFromVault devolveu {!r}, mas {} nao apareceu (pasta: {})".format(
                retorno, arquivo, na_pasta))
        escrever("{} rev {} copiado: {} ({} bytes, retorno {!r})".format(tipo, linha.rev, arquivo,
                                                                          arquivo.stat().st_size, retorno))
        copiados.append(arquivo)
    if abrir_catia:
        _conferir_no_catia(config, copiados[0], pn, catia, escrever)
    return copiados


def _conferir_no_catia(config: Config, arquivo: Path, pn: str, catia, escrever) -> None:
    from .catia.com import CatiaCOM
    catia = catia or CatiaCOM(config)
    escrever("etapa: CATIA abre {}".format(arquivo))
    documento = catia.abrir(arquivo)
    try:
        lido = catia.part_number(documento)
        escrever("CATIA: Part Number {} | somente leitura: {}".format(lido, getattr(documento, "ReadOnly", "?")))
        if lido.strip().upper() != pn.strip().upper():
            escrever("ATENCAO: Part Number no arquivo ({}) diferente do PN pedido ({})".format(lido, pn))
    finally:
        catia.fechar(documento)
