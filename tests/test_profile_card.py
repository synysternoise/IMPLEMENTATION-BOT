"""Regra do Profile Card do documento novo (reidentificacao), com dados ficticios."""
import unittest

from ciclopn.config import Config
from ciclopn.profile_card import campos_do_novo

AFETADO = {
    "OBJECT_ID": "10", "CLASS_ID": "688", "TDM_ID": "PRD-1", "REVISION": "NC", "STATE": "3", "PHASE": "8",
    "CN_PART_NUMBER": "P-OLD", "CN_BOM_PART_NUMBER": "P-OLD", "TDM_DESCRIPTION": "SUPORTE",
    "CN_NOMENCLATURE": "SUPORTE", "CN_DRAWING_CODE1": "KL", "CN_PROJECT_CODE": "X12", "CN_PAC": "M1",
    "CN_ECCN1": "6", "CN_ECCN2": "5", "CN_ATPNO": "X12-1", "CN_PREPARED_BY1": "FULANO", "CN_APPROVED2": "CICLANO",
    "APPROVAL_DATE": "7/10/2023", "FILE_NAME": "P-OLD_10_688.CATProduct", "VAULT_OBJECT_ID": "1",
    "CAD_REF_FILE_NAME": "P-OLD.CATProduct", "CN_MASS1": "6.2", "CN_STRESS2": "",
}


class TesteProfileCard(unittest.TestCase):
    def test_copia_codigos_do_afetado_e_troca_o_pn(self):
        gravar, _ = campos_do_novo(AFETADO, "P-NEW", Config({}))
        self.assertEqual(gravar["CN_PART_NUMBER"], "P-NEW")
        self.assertEqual(gravar["CN_BOM_PART_NUMBER"], "P-NEW")
        for campo in ("TDM_DESCRIPTION", "CN_NOMENCLATURE", "CN_DRAWING_CODE1", "CN_PROJECT_CODE", "CN_PAC", "PHASE"):
            self.assertEqual(gravar[campo], AFETADO[campo], campo)

    def test_eccn_ear99_por_padrao_e_pelo_config(self):
        gravar, _ = campos_do_novo(AFETADO, "P-NEW", Config({}))
        self.assertEqual((gravar["CN_ECCN1"], gravar["CN_ECCN2"]), ("9", "6"))
        gravar, _ = campos_do_novo(AFETADO, "P-NEW", Config({"PROFILE_CN_ECCN1": "7"}))
        self.assertEqual(gravar["CN_ECCN1"], "7")

    def test_aprovacao_apagada_e_campos_do_smarteam_de_fora(self):
        gravar, apagar = campos_do_novo(AFETADO, "P-NEW", Config({}))
        self.assertEqual(set(apagar), {"CN_ATPNO", "CN_PREPARED_BY1", "CN_APPROVED2", "APPROVAL_DATE"})
        for campo in apagar + ["OBJECT_ID", "TDM_ID", "REVISION", "STATE", "FILE_NAME", "VAULT_OBJECT_ID",
                               "CAD_REF_FILE_NAME", "CN_MASS1", "CN_STRESS2"]:
            self.assertNotIn(campo, gravar)

    def test_peca_sem_bom_part_number_e_pn_vazio(self):
        peca = {k: v for k, v in AFETADO.items() if k != "CN_BOM_PART_NUMBER"}
        gravar, _ = campos_do_novo(peca, "P-NEW", Config({}))
        self.assertNotIn("CN_BOM_PART_NUMBER", gravar)
        with self.assertRaises(ValueError):
            campos_do_novo(AFETADO, " ", Config({}))


if __name__ == "__main__":
    unittest.main()
