# Ciclo de PN — CATIA V5 + SmarTeam

Automação do ciclo de troca de PN: leitura do CRF, pesquisa no SmarTeam, nova versão do 3D
(Save As na reidentificação, New Release na revisão), substituição do PN com posição garantida,
check-in, nova versão do 2D, troca de link, macro existente e check-in final.

Plano completo, status e decisões: documento "Plano de Implementação — Ciclo de Substituição de PN".

## Estrutura

| Pasta | Conteúdo |
| --- | --- |
| `fase0/` | Testes de descoberta. Só leem informação, não alteram nada |

## Fase 0 — como rodar

| Arquivo | Onde roda | Resultado |
| --- | --- | --- |
| `fase0/teste01_progids.vbs` | Fora do CATIA, dois cliques | `teste01_resultado.txt` na mesma pasta |
| `fase0/teste02_conexao.CATScript` | CATIA, com SmarTeam aberto e logado | `teste02_resultado.txt` em Documentos |
| `fase0/teste03_ambiente.CATScript` | CATIA, com uma montagem aberta pelo SmarTeam | `teste03_resultado.txt` em Documentos |

## Regras do projeto

- Nada roda em produção antes do piloto.
- Uma fase só começa quando o critério de saída da anterior foi cumprido.
- Os arquivos usam quebra de linha do Windows (CRLF), garantida pelo `.gitattributes`.
