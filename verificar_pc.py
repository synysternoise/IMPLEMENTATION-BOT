"""Verificacao do PC (so leitura). No PyCharm: botao direito neste arquivo > Run 'verificar_pc'.

O que faz, nesta ordem, sem alterar nada no CATIA nem no SmarTeam:
  1. Ambiente: versao do Python e pacotes instalados (openpyxl, pywin32).
  2. Testes automaticos do projeto.
  3. Diagnostico: versao do CATIA, documentos abertos e conexao com o SmarTeam (so conecta).
  4. Leitura de cada CRF (.xlsx/.xlsm/.xls) que estiver em C:\\CicloPN\\crf\\ (--detalhe).

Tudo aparece na tela e fica em C:\\CicloPN\\relatorio_pc.txt.
NAO roda o ciclo: nada e criado, salvo ou enviado.

Opcoes (Run > Edit Configurations > Parameters): --raiz <pasta>  --pasta-crf <pasta>  --sem-catia
"""
import argparse
import contextlib
import io
import sys
import traceback
import unittest
from datetime import datetime
from pathlib import Path
from typing import Callable, List

PASTA_CODIGO = Path(__file__).resolve().parent
if str(PASTA_CODIGO) not in sys.path:
    sys.path.insert(0, str(PASTA_CODIGO))

EXTENSOES_CRF = (".xlsx", ".xlsm", ".xls")


def _capturar(funcao: Callable[[], object]) -> str:
    """Roda a funcao e devolve tudo o que ela escreveu (inclusive erro inesperado)."""
    saida = io.StringIO()
    with contextlib.redirect_stdout(saida), contextlib.redirect_stderr(saida):
        try:
            retorno = funcao()
            if retorno not in (None, 0):
                print("(codigo de saida {})".format(retorno))
        except SystemExit as e:
            print("(saiu com codigo {})".format(e.code))
        except Exception:
            print("ERRO INESPERADO:")
            traceback.print_exc()
    return saida.getvalue().rstrip()


def _ambiente() -> None:
    import platform
    import struct
    print("Python {} ({} bits) | {}".format(platform.python_version(), struct.calcsize("P") * 8, sys.executable))
    print("Sistema: {}".format(platform.platform()))
    for modulo, instalar in (("openpyxl", "openpyxl"), ("win32com.client", "pywin32")):
        try:
            mod = __import__(modulo, fromlist=["x"])
            print("{}: OK {}".format(instalar, getattr(mod, "__version__", "")).rstrip())
        except ImportError:
            print("{}: NAO INSTALADO (pip install {})".format(instalar, instalar))
    if sys.version_info < (3, 9):
        print("ATENCAO: o projeto precisa do Python 3.9 ou mais novo")


def _testes() -> int:
    suite = unittest.defaultTestLoader.discover(str(PASTA_CODIGO / "tests"), top_level_dir=str(PASTA_CODIGO))
    resultado = unittest.TextTestRunner(stream=sys.stdout, verbosity=1).run(suite)
    return 0 if resultado.wasSuccessful() else 1


def _main(argumentos: List[str]) -> int:
    from ciclopn.__main__ import main
    return main(argumentos)


def verificar(raiz: Path, pasta_crf: Path, com_catia: bool = True, rodar_testes: bool = True) -> str:
    secoes = [("1. AMBIENTE", _ambiente)]
    if rodar_testes:
        secoes.append(("2. TESTES AUTOMATICOS", _testes))
    if com_catia:
        secoes.append(("3. DIAGNOSTICO (CATIA e SmarTeam, so leitura)",
                       lambda: _main(["--raiz", str(raiz), "diagnostico", "--smarteam"])))
    crfs = sorted(p for p in pasta_crf.glob("*") if p.suffix.lower() in EXTENSOES_CRF) if pasta_crf.is_dir() else []
    if not crfs:
        secoes.append(("4. CRF", lambda: print("Nenhum CRF em {}. Copie o arquivo do CRF para la e rode de novo."
                                              .format(pasta_crf))))
    for i, crf in enumerate(crfs, start=1):
        secoes.append(("4.{} CRF {}".format(i, crf.name),
                       lambda crf=crf: _main(["--raiz", str(raiz), "crf", str(crf), "--detalhe"])))

    partes = ["VERIFICACAO DO PC - Ciclo de PN - {:%Y-%m-%d %H:%M}".format(datetime.now()),
              "Codigo em: {}".format(PASTA_CODIGO)]
    for titulo, funcao in secoes:
        print("\n== {} ...".format(titulo), flush=True)
        texto = _capturar(funcao)
        print(texto, flush=True)
        partes.append("\n== {}\n{}".format(titulo, texto))
    relatorio = "\n".join(partes) + "\n"
    raiz.mkdir(parents=True, exist_ok=True)
    (raiz / "relatorio_pc.txt").write_text(relatorio, encoding="utf-8")
    return relatorio


def principal(argv=None) -> int:
    from ciclopn.config import RAIZ_PADRAO
    parser = argparse.ArgumentParser(description="Verificacao do PC (so leitura)")
    parser.add_argument("--raiz", default=str(RAIZ_PADRAO))
    parser.add_argument("--pasta-crf", help="padrao: <raiz>\\crf")
    parser.add_argument("--sem-catia", action="store_true", help="pula o diagnostico do CATIA/SmarTeam")
    args = parser.parse_args(argv)
    raiz = Path(args.raiz)
    pasta_crf = Path(args.pasta_crf) if args.pasta_crf else raiz / "crf"
    verificar(raiz, pasta_crf, com_catia=not args.sem_catia)
    print("\nRelatorio salvo em {}".format(raiz / "relatorio_pc.txt"))
    return 0


if __name__ == "__main__":
    sys.exit(principal())
