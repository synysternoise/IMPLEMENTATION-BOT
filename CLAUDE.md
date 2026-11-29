# Projeto: Ciclo de PN — CATIA V5 + SmarTeam (Python)

Este arquivo dá o contexto para cada sessão do Claude Code neste repositório. Leia antes de agir.

## O que é

Automação em Python (pywin32) do ciclo de troca de PN:
CRF → pesquisa no SmarTeam → 3D Liberado → Save As (reidentificação) ou New Release (revisão) →
troca do Part Number → montagens que usam o PN (posição garantida) → 2D Liberado → Save As ou
New Release → religar vistas → macro existente da empresa → check-ins (3D, montagens, 2D).

- 3D e 2D partem **Liberados**: não há check-out no início.
- A liberação (Release) fica com o fluxo de aprovação, fora da automação.
- O usuário fala português. Responda em português, direto e sem jargão desnecessário.

Plano completo, painel de fases, decisões e diário de bordo:
https://claude.ai/artifact/U88BsJm3mpY6Ag4kxpEXmB
Se não conseguir abrir o plano por aqui, peça ao usuário para colar a parte que você precisa.

## Onde estamos

- Todas as fases têm código. Lógica testada com SmarTeam simulado e CATIA falso (`tests/`).
- **Nunca rodou no CATIA real.** Primeira tarefa no PC de casa:
  1. `python -m unittest discover -s tests -t .` (tudo OK)
  2. `python -m ciclopn diagnostico`
  3. Montar o cenário (README) e usar as sondas: `sonda abrir`, `sonda componentes`, `sonda vistas`.
  4. Corrigir o que estiver marcado `VALIDAR` em `ciclopn/catia/com.py` conforme o CATIA responder.
  5. `ciclo crf.txt --ensaio`, depois o ciclo real no vault simulado.
- PC de casa: CATIA real (versão a confirmar), SmarTeam **simulado**.
- PC do trabalho: CATIA V5 R32 (a confirmar), SmarTeam real. `smarteam_real.py` depende da Fase 0 lá.
- CRF: é um Excel e os PNs ficam na aba **Design Impact** (padrão do leitor, `CRF_ABA`). A disposição
  das colunas ainda não foi vista: o leitor procura por rótulos configuráveis (`CRF_ROTULO_*`) e recusa
  tabela com mais de um PN. Quando chegar um CRF real, rode `python -m ciclopn crf <arquivo> --detalhe`.

## Regras do projeto (não negociáveis)

1. Uma fase só avança quando o critério de saída da anterior foi cumprido.
2. Nada roda no SmarTeam real nem em PN de produção antes do piloto (Fase 9).
3. `MODO=SIMULADO` é o padrão. Nunca mude para `REAL` sem o usuário pedir explicitamente.
4. Todo passo grava log. Nada falha em silêncio. Erro para o ciclo e aciona o rollback.
5. Nenhuma janela pode travar a execução sem ninguém olhando: `DisplayFileAlerts = False` no CATIA,
   nada de `input()` ou caixas de diálogo no fluxo.
6. Quando não souber algo do ambiente, use uma sonda ou proponha um teste. Não chute.
7. Toda mudança de lógica vem com teste em `tests/`. Rode a suíte inteira antes de cada commit.
8. Compatível com Python 3.9: nada de `match`, `X | Y` em tipos, nem outras sintaxes 3.10+.

## Estrutura

| Caminho | Conteúdo |
| --- | --- |
| `ciclopn/config.py` | Config em `C:\CicloPN\config.txt` (ou `CICLOPN_RAIZ`) |
| `ciclopn/log.py` | Log por execução em `<raiz>\logs` |
| `ciclopn/modelos.py` | Documento, PedidoMudanca, Posicao, resultados |
| `ciclopn/smarteam.py` | Fachada (interface) + `criar_smarteam` pelo MODO |
| `ciclopn/smarteam_sim.py` | Simulador (vault em pasta + `catalogo.json`) |
| `ciclopn/smarteam_real.py` | SmarTeam real: só conexão; operações dependem da Fase 0 |
| `ciclopn/crf.py` | Leitor do CRF (xlsx, csv, docx, pdf, txt) por rótulos |
| `ciclopn/catia/base.py` | Interface do CATIA usada pelo ciclo |
| `ciclopn/catia/com.py` | CATIA real via pywin32 (pontos `VALIDAR`) + sondas só de leitura |
| `ciclopn/catia/falso.py` | CATIA falso (arquivos JSON) para os testes |
| `ciclopn/ciclo.py` | Orquestrador das Fases 3 a 8, com rollback e modo ensaio |
| `ciclopn/diagnostico.py` | Fase 0 |
| `ciclopn/__main__.py` | Linha de comando (`python -m ciclopn ...`) |
| `tests/` | Testes `unittest`, rodam sem CATIA |

## Fluxo de trabalho

1. Mudança de código → teste em `tests/` → `python -m unittest discover -s tests -t .`
2. Mudança que toca o CATIA real → validar com sonda ou ciclo no vault simulado, ler o log.
3. Commit em português, só com a suíte verde. Push para `main`.
4. Entregue ao usuário a linha pronta para o diário de bordo do plano.
