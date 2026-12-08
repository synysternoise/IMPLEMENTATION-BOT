"""Tempos por montagem lidos do log (python -m ciclopn tempos). Log ficticio no formato do lote real de 2026-12-08."""
import tempfile
import unittest
from pathlib import Path

from ciclopn import tempos

LOG = """\
16:10:18 | INFO  | INICIO | comando: lote planilha.xlsx --real
16:10:23 | INFO  | CICLO | inicio | reidentificacao P-601 -> P-602
16:10:26 | INFO  | ROBO | menu SmarTeam > Save As...
16:10:42 | INFO  | ROBO | janela 'Configuration Manager': File Name = P-602, clicando Save
16:10:48 | INFO  | ROBO | caixa 'Error' antes do Profile Card: This part number already exists: P-601 (normal) | clicando OK
16:11:06 | INFO  | ROBO | Profile Card: movida de (-1920, -1) para (-1920, 65)
16:11:15 | INFO  | ROBO | Profile Card conferido: pn=P-602; clicando OK
16:11:20 | INFO  | ROBO | tempo: gravacao do Save As 60.2 s em 6 volta(s); janela SmarTeam Save NAO vista (titulo exato)
16:12:48 | INFO  | ROBO | depois do Save As: arvore do liberado igual a de antes
16:12:49 | INFO  | ROBO | documento novo conferido no CATIA (C:\\Work\\P-602.CATProduct)
16:12:49 | INFO  | ROBO | troca 1/2: P-11 -> P-12 pelo SmarTeam
16:13:30 | INFO  | ROBO | troca conferida no CATIA: A [1.1] agora P-12
16:13:31 | INFO  | ROBO | troca 2/2: P-21 -> P-22 pelo SmarTeam
16:14:30 | INFO  | ROBO | troca conferida no CATIA: B [1.1] agora P-22
16:14:33 | INFO  | ROBO | menu SmarTeam > Life Cycle > Check In
16:14:48 | INFO  | ROBO | janela 'Check In: CATIA Product': clicando OK (pelo Windows)
16:15:13 | INFO  | ROBO | depois do check-in: arvore do liberado igual a de antes
16:15:13 | INFO  | LOTE | nivel 1: P-601 -> P-602 | OK | P-602 rev NC.00
16:15:14 | INFO  | CICLO | inicio | reidentificacao P-701 -> P-702
16:15:18 | INFO  | ROBO | menu SmarTeam > Save As...
16:15:28 | INFO  | ROBO | janela 'Configuration Manager': File Name = P-702, clicando Save
16:15:50 | WARNING | ROBO | algo
16:16:00 | INFO  | LOTE | nivel 2: P-701 -> P-702 | ERRO | parou
"""


class TesteTempos(unittest.TestCase):
    def test_etapas_da_montagem_pela_hora_das_linhas(self):
        primeira = tempos.montagens(tempos.ler_linhas(LOG))[0]
        self.assertEqual((primeira["antigo"], primeira["novo"]), ("P-601", "P-602"))
        self.assertEqual(dict(tempos.etapas(primeira)), {
            "ciclo abre o liberado (antes do robo)": 3,
            "menu Save As ate clicar Save": 16,
            "Save ate o robo ver o Profile Card": 24,
            "preencher o Profile Card": 9,
            "OK da ficha ate gravacao e vigia": 93,
            "PN e ECCN no CATIA": 1,
            "troca(s) de componente": 101,          # ate a ULTIMA troca conferida
            "ate o menu Check In": 3,
            "menu Check In ate clicar o botao": 15,
            "check-in, espera de erro e vigia": 25,
            "conferencia final e resultado": 0})
        self.assertEqual(primeira["robo"], ["tempo: gravacao do Save As 60.2 s em 6 volta(s); janela SmarTeam Save "
                                            "NAO vista (titulo exato)"])

    def test_montagem_que_parou_mostra_so_o_que_achou(self):
        segunda = tempos.montagens(tempos.ler_linhas(LOG))[1]
        self.assertEqual(tempos.etapas(segunda), [("ciclo abre o liberado (antes do robo)", 4),
                                                  ("menu Save As ate clicar Save", 10),
                                                  ("conferencia final e resultado", 32)])

    def test_relatorio_tem_total_maior_etapa_e_media(self):
        texto = tempos.relatorio(LOG)
        self.assertIn("Montagem 1: P-601 -> P-602  (total 4:50)", texto)
        self.assertIn("troca(s) de componente", texto)
        self.assertIn("<-- maior", texto)
        self.assertIn("Media por etapa (2 montagens):", texto)
        self.assertIn("medido pelo robo:", texto)

    def test_virada_da_meia_noite(self):
        linhas = tempos.ler_linhas("23:59:50 | INFO  | CICLO | inicio | reidentificacao A -> B\n"
                                   "00:00:20 | INFO  | LOTE | nivel 1: A -> B | OK\n")
        self.assertEqual(linhas[1][0] - linhas[0][0], 30)

    def test_log_sem_montagem(self):
        self.assertIn("Nenhuma montagem", tempos.relatorio("10:00:00 | INFO  | INICIO | comando: tempos\n"))

    def test_executar_pega_o_log_mais_recente_com_montagem_e_grava_tempos_txt(self):
        with tempfile.TemporaryDirectory() as pasta:
            raiz = Path(pasta)
            (raiz / "logs").mkdir()
            antigo = raiz / "logs" / "CicloPN_20261208_161018.log"
            antigo.write_text(LOG, encoding="utf-8")
            atual = raiz / "logs" / "CicloPN_20261208_170000.log"   # o log do proprio comando tempos
            atual.write_text("17:00:00 | INFO  | INICIO | comando: tempos\n", encoding="utf-8")
            lido, texto = tempos.executar(raiz, log_atual=atual)
            self.assertEqual(lido, antigo)
            self.assertIn("Montagem 1: P-601 -> P-602", (raiz / "tempos.txt").read_text(encoding="utf-8"))
            self.assertIn("Montagem 2: P-701 -> P-702", texto)

    def test_sem_log_com_montagem(self):
        with tempfile.TemporaryDirectory() as pasta:
            (Path(pasta) / "logs").mkdir()
            with self.assertRaises(FileNotFoundError):
                tempos.executar(Path(pasta))


if __name__ == "__main__":
    unittest.main()
