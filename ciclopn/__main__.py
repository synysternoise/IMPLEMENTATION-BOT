"""Linha de comando do Ciclo de PN.

    python -m ciclopn diagnostico [--smarteam]      Fase 0: ambiente, CATIA, SmarTeam
    python -m ciclopn crf <arquivo> [--detalhe] [--linha N]
                                                    Fase 2: le o CRF e mostra as linhas/o pedido
    python -m ciclopn cenario --pn PN1000 [...]     registra arquivos no vault simulado
    python -m ciclopn listar                        mostra o catalogo do vault simulado
    python -m ciclopn zerar --confirmar             apaga o vault simulado
    python -m ciclopn ciclo <crf> [--linha N] [--ensaio] [--real] [--so-3d]
                                                    Fase 8: ciclo completo (uma linha do CRF);
                                                    --ensaio --real valida no SmarTeam real, so lendo;
                                                    --real sem --ensaio GRAVA no SmarTeam real (so o 3D);
                                                    --real --preparar so arruma no CATIA (voce faz o Save As)
    python -m ciclopn sonda abrir|componentes|vistas <arquivo>
                                                    le um arquivo no CATIA real, sem alterar nada
    python -m ciclopn ordem-crf <crf>               ordem de implementacao: pecas primeiro, montagens depois
    python -m ciclopn consultar-pn PN [PN ...]      o que o ciclo ve do PN no SmarTeam real (so leitura)
    python -m ciclopn arvore-pn PN [PN ...]         documentos e vinculos (DOCUMEN_TREE) do PN direto no banco
                                                    (so leitura; grava <raiz>\\arvore_pn.txt)
    python -m ciclopn sonda-smarteam [arquivo ...]  le o SmarTeam real (classes, objeto, revisoes), sem alterar
    python -m ciclopn estudo-save-as --crf <arquivo> | PN_ANTIGO PN_NOVO
                                                    compara um Save As feito a mao (Profile Card, ligacoes,
                                                    operacoes); so leitura, grava estudo_save_as.txt na raiz
    python -m ciclopn copiar-pn PN [--catia]        Copy File do 3D e do 2D Liberados para <raiz>\\copia_teste
                                                    (nao grava no banco do SmarTeam)

    python -m ciclopn modelo-lote [arquivo.xlsx]    cria a planilha modelo do lote (PN afetado, novo, trocas, erro)
    python -m ciclopn lote <planilha.xlsx> [--ensaio] [--real] [--refazer]
                                                    varias montagens em sequencia; resultado e erro de cada uma
                                                    gravados na planilha (--ensaio --real so le; --real grava)
    python -m ciclopn janela                        janela para escolher a planilha e rodar o lote

    python -m ciclopn espiar [--minutos 20]         espiao de telas, so le: grava espiao.txt na raiz enquanto voce
                                                    faz o Save As, o Profile Card e o check-in a mao

Codigo de saida: 0 = ok, 1 = falhou.
"""
import argparse
import sys
from pathlib import Path

from .config import Config
from .erros import ErroCicloPN
from .log import configurar_log


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ciclopn", description="Ciclo de PN - CATIA V5 + SmarTeam")
    parser.add_argument("--raiz", help="pasta raiz do projeto (padrao C:\\CicloPN ou CICLOPN_RAIZ)")
    sub = parser.add_subparsers(dest="comando", required=True)

    p = sub.add_parser("diagnostico", help="Fase 0: verifica o ambiente (so leitura)")
    p.add_argument("--smarteam", action="store_true", help="tambem tenta conectar no SmarTeam")

    p = sub.add_parser("crf", help="Fase 2: le um CRF e mostra o pedido")
    p.add_argument("arquivo")
    p.add_argument("--detalhe", action="store_true", help="mostra onde achou o cabecalho e cada coluna")
    p.add_argument("--linha", type=int, help="linha do Excel (tabela Design Impact com varios PNs)")

    p = sub.add_parser("cenario", help="registra no vault simulado os arquivos salvos em files/")
    p.add_argument("--pn", required=True)
    p.add_argument("--rev", default="A")
    p.add_argument("--montagem", help="PN da montagem que usa a peca (arquivo MONTAGEM_REV.CATProduct)")
    p.add_argument("--rev-montagem", default="A")

    sub.add_parser("listar", help="mostra o catalogo do vault simulado")

    p = sub.add_parser("zerar", help="apaga o vault simulado")
    p.add_argument("--confirmar", action="store_true")

    p = sub.add_parser("ciclo", help="Fase 8: executa o ciclo completo a partir de um CRF")
    p.add_argument("crf")
    p.add_argument("--linha", type=int, help="linha do Excel (tabela Design Impact com varios PNs)")
    p.add_argument("--ensaio", action="store_true", help="so valida e mostra o plano, nao altera nada")
    p.add_argument("--real", action="store_true",
                   help="SmarTeam REAL sem mudar o MODO do config: com --ensaio so le; sem --ensaio GRAVA (so 3D)")
    p.add_argument("--so-3d", action="store_true", help="so o 3D: o desenho nao e tocado")
    p.add_argument("--trocar", action="append", default=[], metavar="X=Y",
                   help="troca o componente X pelo Y na montagem (pode repetir): o replace da description of change")
    p.add_argument("--robo", action="store_true",
                   help="com --preparar: o robo faz o Save As antes de qualquer mudanca, depois PN, ECCN e trocas "
                        "(pelo SmarTeam) no documento novo e o check-in; para se o liberado mudar")
    p.add_argument("--preparar", action="store_true",
                   help="deixa a montagem aberta no CATIA com PN e componentes trocados, sem salvar nem gravar; "
                        "voce faz SmarTeam > Save As e check-in")

    p = sub.add_parser("sonda", help="le um arquivo no CATIA real, sem alterar nada (valida as Fases 4 e 6)")
    p.add_argument("o_que", choices=["abrir", "componentes", "vistas"])
    p.add_argument("arquivo")

    p = sub.add_parser("ordem-crf", help="ordem de implementacao das linhas da CRF: pecas primeiro (so leitura)")
    p.add_argument("arquivo")

    p = sub.add_parser("consultar-pn", help="mostra o que o ciclo ve de um PN no SmarTeam real (so leitura)")
    p.add_argument("pns", nargs="+")

    p = sub.add_parser("arvore-pn", help="documentos e vinculos (DOCUMEN_TREE) do PN direto no banco (so leitura)")
    p.add_argument("pns", nargs="+")

    p = sub.add_parser("sonda-smarteam", help="le o SmarTeam real, sem alterar nada (Fase 0, passo 2)")
    p.add_argument("arquivos", nargs="*", help="arquivos de exemplo (padrao: abertos no CATIA a partir do Work)")

    p = sub.add_parser("estudo-save-as", help="estuda um Save As feito a mao no SmarTeam real (so leitura)")
    p.add_argument("pn_antigo", nargs="?", default="", help="PN Liberado que foi reidentificado a mao")
    p.add_argument("pn_novo", nargs="?", default="", help="PN novo criado a mao (Checked In NC.00)")
    p.add_argument("--crf", default="", help="acha na CRF uma linha ja reidentificada a mao")
    p.add_argument("--api", action="store_true", help="repete a API de copiar/check-in/vault (ja vista)")
    p.add_argument("--registro", action="store_true", help="repete os componentes do Windows (ja vistos)")

    p = sub.add_parser("copiar-pn", help="Copy File do 3D e 2D Liberados para uma pasta de teste")
    p.add_argument("pn")
    p.add_argument("--catia", action="store_true", help="abre o 3D copiado no CATIA, le o Part Number e fecha")

    p = sub.add_parser("modelo-lote", help="cria a planilha modelo do lote")
    p.add_argument("destino", nargs="?", default="", help="arquivo .xlsx (padrao lote_ciclopn.xlsx na raiz)")

    p = sub.add_parser("lote", help="roda varias montagens a partir da planilha do lote")
    p.add_argument("planilha")
    p.add_argument("--ensaio", action="store_true", help="so valida e mostra o plano, nao altera nada")
    p.add_argument("--real", action="store_true",
                   help="SmarTeam REAL: com --ensaio so le; sem --ensaio GRAVA (robo: Save As primeiro, depois trocas e check-in)")
    p.add_argument("--refazer", action="store_true", help="roda de novo as montagens que ja estao com STATUS OK")

    sub.add_parser("janela", help="janela (interface) para rodar o lote")

    p = sub.add_parser("tempos", help="tempo de cada etapa por montagem, lido de um log (so leitura)")
    p.add_argument("log", nargs="?", type=Path, help="arquivo de log (padrao: o mais recente com montagem)")

    p = sub.add_parser("espiar", help="espiao de telas (so le): grava as janelas do Save As/Profile Card/check-in")
    p.add_argument("--minutos", type=float, default=20.0)

    args = parser.parse_args(argv)
    config = Config.carregar(args.raiz)
    args.arquivo_log = configurar_log(config, "comando: {}".format(" ".join(sys.argv[1:] if argv is None else argv)))

    try:
        return _executar(args, config)
    except ErroCicloPN as e:
        print("ERRO: {}".format(e))
        return 1


def _executar(args, config: Config) -> int:
    if args.comando == "diagnostico":
        from .diagnostico import executar
        executar(config, testar_smarteam=args.smarteam)
        return 0

    if args.comando == "crf":
        from .crf import campos_encontrados, estrutura_tabela, ler_crf, ler_itens
        if args.detalhe:
            for texto in estrutura_tabela(args.arquivo, config):
                print(texto)
        itens = ler_itens(args.arquivo, config)
        if itens:
            print("Tabela Design Impact: {} linha(s) com PN".format(len(itens)))
            for item in itens:
                print("  " + item.resumo())
            validos = [it for it in itens if it.pedido is not None]
            from .modelos import REIDENTIFICACAO
            reid = sum(1 for it in validos if it.pedido.tipo == REIDENTIFICACAO)
            print("Resumo: {} reidentificacao(oes), {} revisao(oes), {} fora do ciclo".format(
                reid, len(validos) - reid, len(itens) - len(validos)))
            if args.linha is None and len(validos) != 1:
                print("{} linha(s) entram no ciclo. Rode o ciclo com --linha <numero>.".format(len(validos)))
                return 0 if validos else 1
        elif args.detalhe:
            for campo, valores in campos_encontrados(args.arquivo, config).items():
                print("{}: {}".format(campo, valores or "(nada)"))
        pedido = ler_crf(args.arquivo, config, linha=args.linha)
        print("Pedido: {} | PN antigo={} PN novo={} tipo={}".format(
            pedido.descricao(), pedido.pn_antigo, pedido.pn_novo, pedido.tipo))
        return 0

    if args.comando in ("cenario", "listar", "zerar"):
        from .smarteam_sim import SmarTeamSimulado
        sim = SmarTeamSimulado(config)
        if args.comando == "listar":
            docs = sim.listar()
            for d in docs:
                extra = " link3d={}".format(d.link3d) if d.link3d else ""
                extra += " componentes={}".format(d.componentes) if d.componentes else ""
                print("{} | {}{}".format(d.descricao(), d.arquivo, extra))
            print("{} documento(s) em {}".format(len(docs), sim.vault))
            return 0
        if args.comando == "zerar":
            if not args.confirmar:
                print("Isto apaga o vault simulado {}. Repita com --confirmar.".format(sim.vault))
                return 1
            sim.zerar()
            print("Vault simulado zerado: {}".format(sim.vault))
            return 0
        return _cenario(args, sim)

    if args.comando == "ciclo":
        from .catia.com import CatiaCOM
        from .ciclo import Ciclo
        from .crf import ler_crf_e_itens
        from .smarteam import criar_smarteam
        so_3d = args.so_3d or args.preparar
        if args.real and not args.ensaio and not so_3d:
            print("AVISO: no SmarTeam real so o 3D grava por enquanto: rodando com --so-3d")
            so_3d = True
        pedido, itens = ler_crf_e_itens(args.crf, config, linha=args.linha)
        catia = None if args.ensaio else CatiaCOM(config)   # o ensaio so valida, nao precisa do CATIA
        if args.real:
            from .smarteam_real import SmarTeamReal
            smarteam = SmarTeamReal(config)   # pedido explicito do usuario (2026-12-01): o MODO do config nao muda
        else:
            smarteam = criar_smarteam(config)
        trocas = {}
        for texto in args.trocar:
            if "=" not in texto or not texto.split("=", 1)[0].strip() or not texto.split("=", 1)[1].strip():
                print("ERRO: --trocar precisa ser PN_ANTIGO=PN_NOVO (ex.: --trocar H0001-23=H0001-25)")
                return 1
            antigo, novo = texto.split("=", 1)
            trocas[antigo.strip()] = novo.strip()
        from .lote import foto_do_liberado, liberado_mudou
        try:
            foto = foto_do_liberado(smarteam, pedido.pn_antigo) if (args.real and not args.ensaio) else None
        except Exception as e:
            print("ERRO: nao li a arvore do liberado {} ({}); nada foi feito".format(pedido.pn_antigo, e))
            return 1
        ciclo = Ciclo(config, smarteam, catia, crf_itens=itens, so_3d=so_3d, trocas_manuais=trocas,
                      trocas_pelo_robo=args.robo and args.preparar and args.real)
        if args.robo and args.preparar and args.real and not args.ensaio:
            from .lote import robo_abre
            if robo_abre(config):
                from .robo_smarteam import abrir_liberado, classe_do_arquivo
                ciclo.abrir_pelo_robo = lambda doc: abrir_liberado(config, doc.pn, doc.rev, classe_do_arquivo(doc.arquivo))
        resultado = ciclo.executar(pedido, ensaio=args.ensaio, preparar=args.preparar)
        for passo in resultado.passos:
            print("  " + passo)
        print(resultado.resumo())
        if resultado.sucesso and args.robo:
            if not (args.preparar and args.real):
                print("ERRO: --robo so vale junto com --real --preparar")
                return 1
            from .robo_smarteam import executar as robo
            final = robo(config, pedido.pn_antigo, pedido.pn_novo,
                         conferir=lambda: smarteam.conferir_novo(pedido.pn_novo, resultado.componentes_esperados,
                                                                 permitidos=resultado.componentes_permitidos),
                         checkin_feito=lambda: smarteam.check_in_feito(pedido.pn_novo),
                         trocas=resultado.trocas_robo, depois_do_save_as=resultado.depois_do_save_as,
                         vigiar=(lambda: liberado_mudou(smarteam, pedido.pn_antigo, foto)) if foto is not None else None,
                         pn_do_arquivo=resultado.pn_no_arquivo, posicoes=resultado.posicoes)
            if final.startswith("parcial"):
                print("ROBO PAROU PARA VOCE TERMINAR: " + final[len("parcial - "):])
            else:
                print("ROBO OK: " + final)
        if foto is not None:
            mudou = liberado_mudou(smarteam, pedido.pn_antigo, foto)
            if mudou:
                print(mudou)
                return 1
            print("arvore do liberado {} conferida: igual a de antes".format(pedido.pn_antigo))
        return 0 if resultado.sucesso else 1

    if args.comando == "sonda":
        return _sonda(args, config)

    if args.comando == "ordem-crf":
        from .ordem_crf import executar as ordem_crf
        return ordem_crf(config, args.arquivo)

    if args.comando == "arvore-pn":
        from .smarteam_real import SmarTeamReal
        st = SmarTeamReal(config)
        from datetime import datetime
        from .log import resumo_dos_logs
        linhas = []
        for pn in args.pns:
            linhas.extend(st.arvore_no_banco(pn, args.pns))
        linhas.extend(st.historico_no_banco([l.id for pn in args.pns for l in st.linhas_do_pn(pn)]))
        linhas.extend(resumo_dos_logs(config.raiz / "logs", datetime.now()))
        for texto in linhas:
            print(texto)
        arquivo = config.raiz / "arvore_pn.txt"
        try:
            arquivo.write_text("\n".join(linhas) + "\n", encoding="utf-8")
            print("gravado em {}".format(arquivo))
        except OSError as e:
            print("nao gravei {}: {}".format(arquivo, e))
        return 0

    if args.comando == "consultar-pn":
        from .smarteam_real import SmarTeamReal
        st = SmarTeamReal(config)
        for pn in args.pns:
            for texto in st.relatorio(pn):
                print(texto)
        return 0

    if args.comando == "sonda-smarteam":
        from .sonda_smarteam import executar as sondar_smarteam
        return 0 if sondar_smarteam(config, args.arquivos) else 1

    if args.comando == "estudo-save-as":
        from .estudo_save_as import executar as estudar
        if bool(args.pn_antigo) != bool(args.pn_novo):
            print("ERRO: passe os dois PNs (antigo e novo), --crf <arquivo> ou nada (so operacoes e scripts)")
            return 1
        arquivo = estudar(config, args.pn_antigo, args.pn_novo, crf=args.crf, registro=args.registro,
                          api_completa=args.api)
        print("Estudo gravado em {}. Me mande esse arquivo.".format(arquivo))
        return 0

    if args.comando == "modelo-lote":
        from .lote import criar_modelo
        destino = criar_modelo(args.destino or Path(str(config.raiz)) / "lote_ciclopn.xlsx")
        print("Planilha modelo criada: {}".format(destino))
        return 0

    if args.comando == "lote":
        from .lote import ERRO, ENSAIO_ERRO, PARCIAL, executar as lote
        contagem = lote(config, args.planilha, real=args.real, ensaio=args.ensaio, refazer=args.refazer)
        return 1 if any(contagem.get(k) for k in (ERRO, ENSAIO_ERRO, PARCIAL, "parado")) else 0

    if args.comando == "janela":
        from .janela import abrir
        abrir(config)
        return 0

    if args.comando == "tempos":
        from .tempos import executar as tempos
        try:
            lido, texto = tempos(Path(str(config.raiz)), args.log, getattr(args, "arquivo_log", None))
        except (FileNotFoundError, OSError) as e:
            print("ERRO: {}".format(e))
            return 1
        print(texto)
        print("\nGravado em {} (me mande esse arquivo ou cole o texto)".format(Path(str(config.raiz)) / "tempos.txt"))
        return 0

    if args.comando == "espiar":
        from .espiao import executar as espiar
        arquivo = espiar(config, minutos=args.minutos)
        print("Espiao terminou. Me mande o arquivo {}".format(arquivo))
        return 0

    if args.comando == "copiar-pn":
        from .copiar_pn import executar as copiar
        copiados = copiar(config, args.pn, abrir_catia=args.catia, anotar=print)
        print("Copy File OK: {} arquivo(s) em {}".format(len(copiados), copiados[0].parent))
        return 0

    return 1


def _sonda(args, config: Config) -> int:
    from .catia.com import CatiaCOM
    catia = CatiaCOM(config)
    documento = catia.abrir(Path(args.arquivo))
    try:
        if args.o_que == "abrir":
            print("Aberto: {} | Part Number: {} | somente leitura: {}".format(
                documento.FullName, catia.part_number(documento), documento.ReadOnly))
        elif args.o_que == "componentes":
            for nome, pn, arquivo, filhos, pos in catia.listar_componentes(documento):
                print("{} | PN {} | arquivo {} | {} filho(s) | posicao {}".format(
                    nome, pn, arquivo or "(desconhecido)", filhos, ", ".join("{:.3f}".format(v) for v in pos.valores)))
        else:
            for folha, vista, ligado, cotas in catia.listar_vistas(documento):
                print("{} / {} | ligado a: {} | {} cota(s)".format(folha, vista, ligado or "(sem link 3D)", cotas))
    finally:
        catia.fechar(documento)
    return 0


def _cenario(args, sim) -> int:
    pasta = sim.pasta_arquivos
    peca = pasta / "{}_{}.CATPart".format(args.pn, args.rev)
    desenho = pasta / "{}_{}.CATDrawing".format(args.pn, args.rev)
    doc3d = sim.registrar(peca, args.pn, args.rev, "3D", "Liberado")
    print("3D registrado: {}".format(doc3d.descricao()))
    if desenho.exists():
        doc2d = sim.registrar(desenho, args.pn, args.rev, "2D", "Liberado", link3d=doc3d.id)
        print("2D registrado: {}".format(doc2d.descricao()))
    else:
        print("Sem desenho {} (opcional)".format(desenho.name))
    if args.montagem:
        arq = pasta / "{}_{}.CATProduct".format(args.montagem, args.rev_montagem)
        m = sim.registrar(arq, args.montagem, args.rev_montagem, "3D", "Liberado", componentes=[doc3d.id])
        print("Montagem registrada: {}".format(m.descricao()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
