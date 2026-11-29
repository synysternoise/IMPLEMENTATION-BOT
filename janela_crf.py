"""Abre a janela para preencher a CRF com Description e Drawing Code do SmarTeam.

Uso:  python janela_crf.py        (ou no PyCharm: botao direito > Run 'janela_crf')
So le o SmarTeam. A CRF original nunca e alterada: a copia preenchida vai para C:\\CicloPN\\preencher_crf\\.
"""
import sys

from ciclopn.janela_crf import main

if __name__ == "__main__":
    sys.exit(main())
