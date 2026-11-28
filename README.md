# Ciclo de PN — CATIA V5 + SmarTeam

Automação do ciclo de troca de PN: leitura do CRF, pesquisa no SmarTeam, nova versão do 3D
(Save As na reidentificação, New Release na revisão), substituição do PN com posição garantida,
check-in, nova versão do 2D, troca de link, macro existente e check-in final.

Plano completo, status e decisões: documento "Plano de Implementação — Ciclo de Substituição de PN".

## Estrutura

| Pasta | Conteúdo |
| --- | --- |
| `fase0/` | Testes de descoberta no PC do trabalho. Só leem informação, não alteram nada |
| `fase1/` | Base do projeto (config, log), fachada do SmarTeam, simulador do SmarTeam e seus testes |

## Fase 0 — como rodar (PC do trabalho)

| Arquivo | Onde roda | Resultado |
| --- | --- | --- |
| `fase0/teste01_progids.vbs` | Fora do CATIA, dois cliques | `teste01_resultado.txt` na mesma pasta |
| `fase0/teste02_conexao.CATScript` | CATIA, com SmarTeam aberto e logado | `teste02_resultado.txt` em Documentos |
| `fase0/teste03_ambiente.CATScript` | CATIA, com uma montagem aberta pelo SmarTeam | `teste03_resultado.txt` em Documentos |

## Fase 1 — montar o projeto VBA (PC de casa)

O código vai num projeto VBA do CATIA (`CicloPN.catvba`). Os módulos estão em `.bas` para o Git
conseguir mostrar as diferenças entre versões.

1. Crie a pasta `C:\CicloPN` e copie `fase1/config.exemplo.txt` para `C:\CicloPN\config.txt`.
2. No CATIA: **Ferramentas > Macro > Macros > Bibliotecas de macros**. Em tipo, escolha
   **Projetos VBA** e crie a biblioteca `C:\CicloPN\CicloPN.catvba`.
3. Abra o editor VBA (**Alt+F11**). No projeto CicloPN, use **Arquivo > Importar arquivo** e importe,
   nesta ordem: `modConfig.bas`, `modLog.bas`, `modSmarTeam.bas`, `modSmarTeamSim.bas`, `modTesteSim.bas`.
4. Menu **Depurar > Compilar**. Se aparecer erro, me mande o print com a linha marcada.
5. Rode a macro `TesteSimulador`. Esperado: **29 passaram, 0 falharam**. O log fica em `C:\CicloPN\logs`.

### Criar um cenário real no vault simulado

1. No CATIA, faça uma peça simples e salve como `C:\CicloPN\sim_vault\files\PN1000_A.CATPart`.
2. Faça o desenho dessa peça e salve como `C:\CicloPN\sim_vault\files\PN1000_A.CATDrawing`.
3. Rode a macro `SimCriarCenario`. Ela registra os dois como Liberados, rev A, com o desenho ligado à peça.
4. Os arquivos ficam somente leitura, como um Liberado no SmarTeam.

### Simulado ou real

`MODO=SIMULADO` no `config.txt` usa o simulador. `MODO=REAL` vai usar o SmarTeam de verdade quando
esse módulo for escrito, depois da Fase 0. O resto do código não muda: tudo passa por `modSmarTeam`.
Sem `config.txt`, o padrão é SIMULADO, para nunca tocar o servidor real por engano.

## Regras do projeto

- Nada roda em produção antes do piloto.
- Uma fase só começa quando o critério de saída da anterior foi cumprido.
- Os arquivos usam quebra de linha do Windows (CRLF), garantida pelo `.gitattributes`.
