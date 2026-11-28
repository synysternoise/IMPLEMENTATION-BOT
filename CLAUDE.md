# Projeto: Ciclo de PN — CATIA V5 + SmarTeam

Este arquivo dá o contexto para cada sessão do Claude Code neste repositório. Leia antes de agir.

## O que é

Macro VBA no CATIA V5 que faz sozinha o ciclo de troca de PN:
CRF → pesquisa no SmarTeam → 3D Liberado → Save As (reidentificação) ou New Release (revisão) →
substituir o PN e garantir a posição → check-in do 3D → 2D Liberado → Save As ou New Release →
trocar o link do 2D → macro existente da empresa → check-in do 2D.

- 3D e 2D partem **Liberados**: não há check-out no início.
- A liberação (Release) fica com o fluxo de aprovação, fora da macro.
- O usuário fala português. Responda em português, direto e sem jargão desnecessário.

Plano completo, painel de fases, decisões e diário de bordo:
https://claude.ai/artifact/U88BsJm3mpY6Ag4kxpEXmB
Se não conseguir abrir o plano por aqui, peça ao usuário para colar a parte que você precisa.

## Onde estamos

- Fase 0 (descoberta no PC do trabalho): testes prontos em `fase0/`, ainda não rodados.
- Fase 1 (fundação e simulador do SmarTeam): código em `fase1/`, **nunca compilado ainda**.
  Primeiro objetivo desta sessão: montar o projeto VBA no PC de casa e chegar a 29/29 no `TesteSimulador`.
- PC de casa: CATIA real (versão a confirmar), SmarTeam **simulado**. PC do trabalho: CATIA V5 R32 (a confirmar) e SmarTeam real.

## Regras do projeto (não negociáveis)

1. Uma fase só começa quando o critério de saída da anterior foi cumprido.
2. Nada roda no SmarTeam real nem em PNs de produção antes do piloto (Fase 9).
3. `MODO=SIMULADO` é o padrão. Nunca mude para `REAL` sem o usuário pedir explicitamente.
4. Todo passo grava log. Nada falha em silêncio. Erro para o ciclo e aciona o rollback.
5. Para rodar sem ninguém olhando: `SEM_MSGBOX=1` no `C:\CicloPN\config.txt`.
   Uma MsgBox ou um erro de VBA sem tratamento abre uma janela e trava tudo.
6. Quando não souber algo do ambiente, proponha um teste para descobrir. Não chute.
7. Mensagens de log e código VBA sem acentos (os arquivos de texto são lidos em ANSI).

## Estrutura

| Caminho | Conteúdo |
| --- | --- |
| `fase0/` | Testes de descoberta para o PC do trabalho (só leitura) |
| `fase1/*.bas` | Módulos VBA: modConfig, modLog, modSmarTeam (fachada), modSmarTeamSim, modTesteSim |
| `fase1/config.exemplo.txt` | Modelo do `C:\CicloPN\config.txt` |
| `ferramentas/rodar_macro.vbs` | Roda uma macro do `CicloPN.catvba` pelo terminal e mostra o log |

Fora do repositório, no PC: `C:\CicloPN\` com `config.txt`, `CicloPN.catvba`, `logs\` e `sim_vault\`.

## Como rodar as macros pelo terminal

Com o CATIA aberto e o projeto `C:\CicloPN\CicloPN.catvba` montado:

```
cscript //nologo ferramentas\rodar_macro.vbs modTesteSim TesteSimulador
```

A saída mostra o log da execução. Leia o log, não peça print ao usuário.

## Fluxo de mudança no código VBA

1. Edite o `.bas` no repositório.
2. Os módulos precisam ser reimportados no `CicloPN.catvba` (Alt+F11 > remover o módulo antigo >
   Arquivo > Importar). Enquanto isso não estiver automatizado, peça ao usuário para reimportar e diga quais módulos mudaram.
3. Rode os testes pelo `rodar_macro.vbs`.
4. Commit com mensagem clara em português, só quando o teste passar.
5. Avise o usuário para atualizar o diário de bordo do plano, ou entregue a linha pronta para colar.

## Arquitetura (resumo)

- `modSmarTeam` é a única porta para o SmarTeam. Toda função devolve True/False; o motivo do erro fica em `StUltimoErro` e no log.
- Documento = `Scripting.Dictionary` com ID, PN, REV, TIPO (3D/2D), ESTADO, ARQUIVO, LINK3D, ATUALIZADO.
- Estados: Novo, Checked-in, Checked-out, Liberado, Obsoleto.
- O simulador força falhas com `SIM_FALHAR_EM=<operacao>` para testar o rollback.
- Próximos módulos: modCRF, modCatia3D, modCatia2D, modMacro, modMain, modSmarTeamReal.
