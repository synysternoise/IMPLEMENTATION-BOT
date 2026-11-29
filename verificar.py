"""Verificador do Ciclo de PN. Confere a copia dos arquivos, instala o que faltar e testa.

Uso:  python verificar.py        (ou no PyCharm: botao direito > Run 'verificar')

So leitura: nao cria, nao salva e nao envia nada no CATIA nem no SmarTeam. Nao roda o ciclo.
Pode rodar quantas vezes precisar. O resultado tambem fica em C:\\CicloPN\\relatorio_pc.txt.

Passo 1: diagnostico do CATIA/SmarTeam e leitura do CRF que estiver em C:\\CicloPN\\crf\\.
Passo 2 (agora): sonda do SmarTeam (so le): classes do banco e, para uma peca, uma montagem e um
desenho abertos no CATIA, o objeto do SmarTeam com atributos, revisoes e onde e usado.
Preencher a CRF (ensaio): para cada CRF em C:\\CicloPN\\crf\\, a Description e o Drawing Code do SmarTeam
de cada linha. Nao altera a CRF: grava uma planilha de conferencia em C:\\CicloPN\\preencher_crf\\.
"""
import hashlib
import os
import re
import subprocess
import sys
from datetime import datetime

AQUI = os.path.dirname(os.path.abspath(__file__))
PYTHON_MINIMO = (3, 9)
PIP_MINIMO = 24   # pip mais velho quebra no Python 3.12+ (pkgutil.ImpImporter); ensurepip traz um novo
BIBLIOTECAS = ("pywin32", "openpyxl")
IMPORTS = (
    ("pywin32", "import pythoncom, win32com.client"),
    ("openpyxl", "import openpyxl"),
)
GITHUB = "https://github.com/synysternoise/IMPLEMENTATION-BOT/blob/main/"
RAIZ = os.environ.get("CICLOPN_RAIZ", r"C:\CicloPN")
PASTA_CRF = os.path.join(RAIZ, "crf")
EXTENSOES_CRF = (".xlsx", ".xlsb", ".xlsm", ".xls")   # o CRF da empresa e .xlsb
PASTAS_IGNORADAS = {".venv", "venv", ".idea", ".git", "__pycache__"}

# Gerado com:  python verificar.py --manifesto
# arquivo: (linhas, assinatura)
MANIFESTO = {
    "ciclopn/__init__.py": (8, '495b95eaac194d17'),
    "ciclopn/__main__.py": (205, 'e9970113499e0d52'),
    "ciclopn/config.py": (61, '31d5b1a41e90a6f7'),
    "ciclopn/erros.py": (9, '6d852dcb97212dbb'),
    "ciclopn/log.py": (42, '1df1e58e0a14e862'),
    "ciclopn/modelos.py": (76, '79b0e505f4868c39'),
    "ciclopn/crf.py": (536, '11e2258660020917'),
    "ciclopn/diagnostico.py": (294, '83ec9a11c57d41d7'),
    "ciclopn/smarteam.py": (70, 'c5198315e23408c1'),
    "ciclopn/smarteam_real.py": (202, 'bdbbd1c66f977296'),
    "ciclopn/catia/__init__.py": (4, '1857e894dbfd6279'),
    "ciclopn/catia/base.py": (58, 'f7cfb7fabe2242ad'),
    "ciclopn/catia/com.py": (316, 'fcdf27c321b6508a'),
    "ciclopn/ciclo.py": (262, '4ed6ea3c6727e8a6'),
    "ciclopn/smarteam_regras.py": (132, 'e76b60eade71d2ce'),
    "ciclopn/sonda_smarteam.py": (536, '3909ce19120cb455'),
    "ciclopn/preencher_crf.py": (596, '20bc4ea8cd4ac6a8'),
    "ciclopn/janela_crf.py": (301, 'e43c73f0a7c36818'),
    "janela_crf.py": (11, '60385dbc430cc78e'),
}

REDE = re.compile(
    r"ProxyError|SSLError|CERTIFICATE_VERIFY_FAILED|ConnectTimeout|ConnectionError|Max retries|"
    r"getaddrinfo|Temporary failure|Proxy Authentication|No matching distribution|Could not find a version",
    re.I,
)
PERMISSAO = re.compile(r"Permission denied|Access is denied|Acesso negado|WinError 5\b", re.I)

TESTE_CATIA = """
import win32com.client
try:
    win32com.client.GetActiveObject("CATIA.Application")
    print("ABERTO")
except Exception:
    print("FECHADO")
"""

_saida = []   # tudo o que aparece na tela, para o relatorio


def mostrar(texto: str = "") -> None:
    print(texto, flush=True)
    _saida.append(texto)


def ok(texto: str) -> None:
    mostrar("[OK]    " + texto)


def erro(texto: str) -> None:
    mostrar("[ERRO]  " + texto)


def aviso(texto: str) -> None:
    mostrar("[AVISO] " + texto)


def assinatura(dados: bytes) -> tuple:
    """Linhas e assinatura do conteudo. Ignora o que o editor muda ao salvar, sem mudar o codigo."""
    if dados.startswith(b"\xef\xbb\xbf"):
        dados = dados[3:]
    linhas = [l.rstrip(b" \t\r") for l in dados.split(b"\n")]
    while linhas and not linhas[-1]:
        linhas.pop()
    return len(linhas), hashlib.sha256(b"\n".join(linhas)).hexdigest()[:16]


def rodar(args: list, timeout: int = 300) -> tuple:
    """Devolve (codigo de saida, texto). Nunca fica preso nem levanta excecao."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    try:
        r = subprocess.run(args, cwd=AQUI, env=env, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 124, "O teste nao terminou e foi interrompido."
    except OSError as exc:
        return 1, str(exc)
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")


def ultimas(texto: str, n: int = 6) -> str:
    linhas = [l for l in texto.strip().splitlines() if l.strip()]
    return "\n".join("        " + l for l in linhas[-n:])


def recuado(texto: str) -> str:
    """Saida de um comando, sem a hora do log, recuada para ler facil."""
    linhas = []
    for l in texto.strip().splitlines():
        l = re.sub(r"^\d\d:\d\d:\d\d \| [A-Z]+ +\| ", "", l)
        if l.strip() and not l.startswith("INICIO |"):
            linhas.append("        " + l)
    return "\n".join(linhas)


def procurar_em_outra_pasta(nome: str, relativo: str) -> str:
    for raiz, pastas, arquivos in os.walk(AQUI):
        pastas[:] = [p for p in pastas if p not in PASTAS_IGNORADAS]
        if nome in arquivos:
            achado = os.path.relpath(os.path.join(raiz, nome), AQUI).replace("\\", "/")
            if achado != relativo:
                return achado
    return ""


def conferir_python() -> bool:
    versao = ".".join(str(v) for v in sys.version_info[:3])
    if sys.version_info[:2] < PYTHON_MINIMO:
        erro("Python {} e antigo demais. Precisa de 3.9 ou mais novo.".format(versao))
        return False
    ok("Python {} ({})".format(versao, sys.executable))
    return True


def conferir_arquivos() -> list:
    """Devolve a lista do que esta errado, cada item com o arquivo e o que fazer."""
    problemas = []
    for relativo, (linhas, assinado) in MANIFESTO.items():
        caminho = os.path.join(AQUI, *relativo.split("/"))
        destino = relativo.replace("/", "\\")
        link = GITHUB + relativo
        if not os.path.isfile(caminho):
            outro = procurar_em_outra_pasta(os.path.basename(caminho), relativo)
            if outro:
                problemas.append("{}: esta em {}. Mova para a pasta certa.".format(destino, outro.replace("/", "\\")))
            else:
                problemas.append("{}: nao existe. Crie e cole de:\n        {}".format(destino, link))
            continue
        with open(caminho, "rb") as f:
            dados = f.read()
        try:
            dados.decode("utf-8")
        except UnicodeDecodeError:
            problemas.append("{}: salvo na codificacao errada. Salve como UTF-8.".format(destino))
            continue
        n, a = assinatura(dados)
        if n != linhas:
            problemas.append("{}: tem {} linhas e devia ter {}. Cole de novo de:\n        {}".format(
                destino, n, linhas, link))
        elif a != assinado:
            problemas.append("{}: o conteudo esta diferente. Cole de novo de:\n        {}".format(destino, link))
    return problemas


def biblioteca_falhando() -> dict:
    """Devolve {biblioteca: texto do erro} para o que nao carrega."""
    falhas = {}
    for nome, comando in IMPORTS:
        codigo, texto = rodar([sys.executable, "-c", comando], 120)
        if codigo != 0:
            falhas[nome] = texto
    return falhas


def preparar_pip() -> bool:
    """Um pip antigo quebra em Python novo. O proprio Python traz um novo, sem precisar de internet."""
    codigo, texto = rodar([sys.executable, "-m", "pip", "--version"], 120)
    achado = re.search(r"pip (\d+)", texto)
    if codigo == 0 and achado and int(achado.group(1)) >= PIP_MINIMO:
        return True
    mostrar("        Atualizando o pip...")
    codigo, texto = rodar([sys.executable, "-m", "ensurepip", "--upgrade"], 300)
    if codigo != 0:
        erro("Nao consegui atualizar o pip:")
        mostrar(ultimas(texto))
        return False
    return True


def instalar(bibliotecas: tuple) -> bool:
    if not preparar_pip():
        return False
    mostrar("        Instalando as bibliotecas...")
    args = [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
            "--retries", "2", "--timeout", "30"] + list(bibliotecas)
    codigo, texto = rodar(args, 1800)
    if codigo == 0:
        return True
    if REDE.search(texto):
        erro("A internet ou a rede da empresa bloqueou o download.")
        mostrar("        Peca a TI para liberar pypi.org e files.pythonhosted.org,")
        mostrar("        ou para instalar {} nesse Python.".format(" e ".join(bibliotecas)))
    elif PERMISSAO.search(texto):
        erro("O Windows nao deu permissao para instalar nessa pasta.")
    else:
        erro("A instalacao falhou:")
    mostrar(ultimas(texto))
    return False


def conferir_bibliotecas() -> bool:
    falhas = biblioteca_falhando()
    faltando = tuple(n for n, t in falhas.items() if "ModuleNotFoundError" in t)
    if faltando:
        aviso("Faltam bibliotecas: {}".format(", ".join(faltando)))
        if not instalar(faltando):
            return False
        falhas = biblioteca_falhando()
    if falhas:
        for nome, texto in falhas.items():
            erro("{} esta instalado, mas nao carrega:".format(nome))
            mostrar(ultimas(texto, 3))
            if "DLL load failed" in texto:
                mostrar("        Peca a TI para instalar o Microsoft Visual C++ Redistributable.")
        return False
    ok("Bibliotecas pywin32 e openpyxl carregam")
    return True


def catia_aberto() -> bool:
    _, texto = rodar([sys.executable, "-c", TESTE_CATIA], 60)
    return "ABERTO" in texto


def diagnostico() -> bool:
    """Versao do CATIA, documentos abertos e conexao com o SmarTeam. So com o CATIA ja aberto,
    para nao abrir o CATIA sozinho."""
    if not catia_aberto():
        aviso("CATIA fechado. Abra o CATIA (e o SmarTeam) e rode de novo para o diagnostico.")
        return False
    codigo, texto = rodar([sys.executable, "-m", "ciclopn", "diagnostico", "--smarteam"], 300)
    if codigo != 0:
        erro("O diagnostico falhou:")
        mostrar(ultimas(texto, 10))
        return False
    ok("Diagnostico do CATIA e do SmarTeam:")
    mostrar(recuado(texto))
    return True


def sonda_smarteam() -> bool:
    """Passo 2: le no SmarTeam as classes e os objetos dos arquivos abertos no CATIA. So leitura."""
    codigo, texto = rodar([sys.executable, "-m", "ciclopn", "sonda-smarteam"], 600)
    if codigo != 0:
        erro("A sonda do SmarTeam nao achou objeto (ou falhou):")
    else:
        ok("Sonda do SmarTeam:")
    mostrar(recuado(texto))
    return codigo == 0


def ler_crfs() -> bool:
    if not os.path.isdir(PASTA_CRF):
        aviso("A pasta {} nao existe. Crie, copie o Excel do CRF para la e rode de novo.".format(PASTA_CRF))
        return False
    crfs = sorted(f for f in os.listdir(PASTA_CRF)
                  if f.lower().endswith(EXTENSOES_CRF) and not f.startswith("~$"))
    if not crfs:
        aviso("Nenhum Excel em {}. Copie o CRF para la e rode de novo.".format(PASTA_CRF))
        return False
    tudo_certo = True
    for nome in crfs:
        codigo, texto = rodar([sys.executable, "-m", "ciclopn", "crf", os.path.join(PASTA_CRF, nome), "--detalhe"],
                              300)
        if codigo == 0:
            ok("CRF {}:".format(nome))
        else:
            tudo_certo = False
            erro("CRF {} nao foi lido:".format(nome))
        mostrar(recuado(sem_linhas_do_crf(texto) if codigo == 0 else texto))
    return tudo_certo


def preencher_crfs() -> bool:
    """Ensaio do preenchimento de cada CRF com dados do SmarTeam. So le o SmarTeam e a CRF."""
    if not os.path.isdir(PASTA_CRF):
        return False
    crfs = sorted(f for f in os.listdir(PASTA_CRF)
                  if f.lower().endswith(EXTENSOES_CRF) and not f.startswith("~$"))
    tudo_certo = bool(crfs)
    for nome in crfs:
        codigo, texto = rodar([sys.executable, "-m", "ciclopn", "preencher-crf", os.path.join(PASTA_CRF, nome)], 1200)
        if codigo == 0:
            ok("Preencher CRF {} (ensaio, a CRF nao foi alterada):".format(nome))
        else:
            tudo_certo = False
            erro("Preencher CRF {} teve problema:".format(nome))
        mostrar(recuado(sem_linhas_por_pn(texto)))
    return tudo_certo


def sem_linhas_por_pn(texto: str) -> str:
    """Tira do log do preencher-crf a linha de cada PN (ficam no log e na planilha de conferencia)."""
    return "\n".join(l for l in texto.splitlines() if not re.search(r"\| linha \d+: ", l))


def sem_linhas_do_crf(texto: str) -> str:
    """Tira a lista linha a linha do CRF (ja conferida no passo 1): fica o cabecalho e o resumo."""
    return "\n".join(l for l in texto.splitlines() if not re.match(r"\s*linha \d+:", l))


def gravar_relatorio() -> None:
    relatorio = os.path.join(RAIZ, "relatorio_pc.txt")
    try:
        os.makedirs(RAIZ, exist_ok=True)
        with open(relatorio, "w", encoding="utf-8") as f:
            f.write("\n".join(_saida) + "\n")
        print("\nRelatorio salvo em {}".format(relatorio), flush=True)
    except OSError as exc:
        print("\nNao consegui salvar o relatorio em {}: {}".format(relatorio, exc), flush=True)


def manifesto() -> None:
    """Imprime o bloco MANIFESTO a partir dos arquivos desta pasta."""
    for relativo in MANIFESTO:
        with open(os.path.join(AQUI, *relativo.split("/")), "rb") as f:
            print('    "{}": {},'.format(relativo, assinatura(f.read())))


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    if "--manifesto" in sys.argv:
        manifesto()
        return 0
    mostrar("\nVERIFICADOR DO CICLO DE PN - {:%Y-%m-%d %H:%M}\n".format(datetime.now()))
    if not conferir_python():
        gravar_relatorio()
        return 1
    problemas = conferir_arquivos()
    if problemas:
        erro("{} de {} arquivos com problema:".format(len(problemas), len(MANIFESTO)))
        for p in problemas:
            mostrar("      - " + p)
    else:
        ok("{} arquivos certos".format(len(MANIFESTO)))
    bibliotecas = conferir_bibliotecas()
    tudo_certo = not problemas and bibliotecas
    if tudo_certo:
        diag = diagnostico()
        sonda = sonda_smarteam() if diag else False
        crf = ler_crfs()
        preencher = preencher_crfs() if diag and crf else False
        tudo_certo = diag and sonda and crf and preencher
    mostrar()
    if tudo_certo:
        mostrar("TUDO CERTO. Mande uma foto desta tela (ou o relatorio).")
        codigo = 0
    else:
        mostrar("AINDA NAO ESTA PRONTO. Resolva os itens [ERRO] e [AVISO], rode de novo")
        mostrar("e, se continuar, mande uma foto desta tela.")
        codigo = 1
    gravar_relatorio()
    return codigo


if __name__ == "__main__":
    sys.exit(main())
