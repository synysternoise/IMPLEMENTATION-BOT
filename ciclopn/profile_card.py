"""Profile Card do documento novo na reidentificacao (Save As no SmarTeam), sem COM: so a regra dos campos.

Base: estudo de 2026-12-01 (par reidentificado a mao) e decisoes do usuario no mesmo dia:
  - o Save As e feito no SmarTeam;
  - os codigos (Drawing Code, Project Code) sao os do PN afetado, nao o prefixo do PN novo;
  - ECCN do documento novo = EAR99 (CN_ECCN1/CN_ECCN2 = 9/6, como no PN reidentificado a mao);
  - ligar o documento novo ao workflow da CRF fica com o usuario, por enquanto.
Regra: parte dos campos do documento afetado (Liberado), troca o PN, apaga os campos de aprovacao e nao mexe nos
campos que o proprio SmarTeam preenche (ID, revisao, estado, arquivo, vault, datas, usuario).
"""
from typing import Dict, List, Tuple

from .config import Config

# O SmarTeam preenche (Save As, check-in, vault): o ciclo nao grava
CAMPOS_DO_SMARTEAM = (
    "OBJECT_ID", "CLASS_ID", "TDM_ID", "REVISION", "STATE", "PAR_REVISION", "CREATION_DATE", "MODIFICATION_DATE",
    "USER_OBJECT_ID", "USER_ID_MOD", "FILE_NAME", "DIRECTORY", "VAULT_OBJECT_ID", "TDM_FILE_ID", "TDM_FILE_VERSION",
    "TDM_CAD_DIRTYFLAG", "TDM_CAD_TIMESTAMP", "TDM_CAD_VERSION", "TDM_ORG_USER_ID", "TDM_ORG_CREATEDATE",
    "TDM_ORIGIN_ID", "EFFECTIVE_FROM", "EFFECTIVE_UNTIL", "CAD_REF_FILE_NAME", "CAD_REF_DIRECTORY", "UNDER_OPERATION",
    "TDM_SITE_ID", "TDM_SITE_ID_MOD", "TDM_SITE_ID_OWNER", "TDM_SF_SECURE_LVL", "CN_SHEET_NO", "CN_MASS1",
)
# Aprovacao do documento afetado: o novo nasce sem
CAMPOS_APAGADOS = (
    "APPROVAL_DATE", "TDM_APPROVED_BY", "CN_ATPNO",
    "CN_PREPARED_BY1", "CN_CHECKED_BY1", "CN_PREPARED_DATE1", "CN_CHECKED_DATE1",
    "CN_PREPARED2", "CN_CHECKED2", "CN_STRESS2", "CN_FLAMMABILITY2", "CN_PRODUCTION2", "CN_APPROVED2",
    "CN_PREPARED_DATE2", "CN_CHECKED_DATE2", "CN_STRESS_DATE2", "CN_FLAMMABILITY_DATE2", "CN_PRODUCTION_DATE2",
    "CN_APPROVED_DATE2",
)
CAMPOS_PN = ("CN_PART_NUMBER", "CN_BOM_PART_NUMBER")
# EAR99 (decisao do usuario, 2026-12-01); codigos da lista vistos no PN reidentificado a mao
ECCN_PADRAO = {"CN_ECCN1": "9", "CN_ECCN2": "6"}


def eccn(config: Config) -> Dict[str, str]:
    return {campo: config.get("PROFILE_" + campo, valor) for campo, valor in ECCN_PADRAO.items()}


def campos_do_novo(afetado: Dict[str, str], pn_novo: str, config: Config) -> Tuple[Dict[str, str], List[str]]:
    """(campos a gravar no documento novo, campos a deixar vazios). afetado = colunas do documento Liberado
    (TN_DOCUMENTATION e tabela da subclasse, como o SELECT * devolve)."""
    if not pn_novo.strip():
        raise ValueError("PN novo vazio")
    gravar: Dict[str, str] = {}
    for campo, valor in afetado.items():
        nome = campo.upper()
        if nome in CAMPOS_DO_SMARTEAM or nome in CAMPOS_APAGADOS or valor is None or str(valor) == "":
            continue
        gravar[nome] = str(valor)
    for campo in CAMPOS_PN:
        if campo == "CN_PART_NUMBER" or campo in {c.upper() for c in afetado}:
            gravar[campo] = pn_novo.strip()
    gravar.update(eccn(config))
    apagar = [c for c in CAMPOS_APAGADOS if str(afetado.get(c, "") or "") != ""]
    return gravar, apagar
