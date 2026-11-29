# Ciclo de PN — CATIA V5 + SmarTeam (Python)

Automação do ciclo de troca de PN: leitura do CRF, pesquisa no SmarTeam, nova versão do 3D
(Save As na reidentificação, New Release na revisão), troca do Part Number, atualização das
montagens com posição garantida, nova versão do 2D, troca de link, macro existente e check-ins.

Plano completo, status e decisões: documento "Plano de Implementação — Ciclo de Substituição de PN".

## Como está o código

| Fase | Módulo | Testado aqui (sem CATIA) | Falta validar no PC |
| --- | --- | --- | --- |
| 0 Diagnóstico | `ciclopn/diagnostico.py` | Parte que não depende do Windows | Rodar no PC de casa e no do trabalho |
| 1 Base e simulador | `config.py`, `log.py`, `smarteam*.py` | Sim | — |
| 2 CRF | `crf.py` | Sim (txt, csv, xlsx, docx, pdf); no Excel lê a aba Design Impact | Um CRF real da empresa |
| 3 a 8 Ciclo e rollback | `ciclo.py` | Sim, com CATIA falso | Validado no R20 (casa); falta o R32 |
| 4 Montagem e posição | `catia/com.py` | Lógica sim, `salvar` sim | Validado no R20 (casa); falta o R32 |
| 6 Desenho e links | `catia/com.py` | Lógica sim | Validado no R20 (casa); falta o R32 |
| 7 Macro existente | `catia/com.py` | Lógica sim, COM não | Configurar e rodar a macro |
| SmarTeam real | `smarteam_real.py` | — | Depende da Fase 0 |

No código, os pontos que só o CATIA real confirma estão marcados com `VALIDAR`.

## Instalação

Precisa do Python 3.9 ou mais novo.

```
git clone https://github.com/synysternoise/IMPLEMENTATION-BOT
cd IMPLEMENTATION-BOT
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Para CRF em Word ou PDF: `pip install -r requirements-opcional.txt`.

Crie a pasta `C:\CicloPN` e copie `config.exemplo.txt` para `C:\CicloPN\config.txt`.
Para usar outra pasta, defina a variável de ambiente `CICLOPN_RAIZ` ou use `--raiz`.

## PC sem git (ex.: PC da empresa)

O código é copiado à mão, arquivo por arquivo, e o `verificar.py` confere se a cópia ficou certa.

1. Crie a pasta do código (ex.: `C:\CicloPN\codigo`) e copie para ela o `verificar.py`.
2. Rode `python verificar.py` (no PyCharm: botão direito > Run). Ele lista cada arquivo que falta, com
   o link do GitHub de onde colar, e avisa se algum foi colado errado ou está na pasta errada.
3. Repita até aparecer `[OK] N arquivos certos`. Ele instala pywin32 e openpyxl se faltarem.
4. Copie o Excel do CRF para `C:\CicloPN\crf\` e deixe o CATIA aberto. O `verificar.py` faz o
   diagnóstico e lê o CRF, só leitura, e grava `C:\CicloPNelatorio_pc.txt`.

A cada mudança de código, o `verificar.py` é atualizado (`python verificar.py --manifesto` gera a lista).

## Testes automáticos

```
python -m unittest discover -s tests -t .
```

Rodam sem CATIA e sem SmarTeam. Esperado: todos OK.

## Comandos

| Comando | O que faz | Altera algo? |
| --- | --- | --- |
| `python -m ciclopn diagnostico [--smarteam]` | Fase 0: Python, pywin32, versão do CATIA, documentos abertos, nomes de automação do SmarTeam | Não |
| `python -m ciclopn crf <arquivo> [--detalhe] [--linha N]` | Lê o CRF e lista as linhas da tabela Design Impact. `--detalhe` mostra onde achou o cabeçalho e cada coluna | Não |
| `python janela_crf.py` | Janela: escolher a CRF, pesquisar no SmarTeam (só leitura), conferir a tabela e gerar uma cópia preenchida em `C:\CicloPN\preencher_crf\` (a CRF original não muda) | Só a cópia |
| `python -m ciclopn preencher-crf <arquivo>` | Para cada linha da CRF, pesquisa o PN no SmarTeam (só SELECT) e mostra a Description e o Drawing Code. Ensaio: não altera a CRF, grava uma planilha de conferência em `C:\CicloPN\preencher_crf\` | Não |
| `python -m ciclopn sonda abrir <arquivo>` | Abre no CATIA e mostra o Part Number | Não |
| `python -m ciclopn sonda componentes <montagem>` | Lista os componentes e as posições | Não |
| `python -m ciclopn sonda vistas <desenho>` | Lista as vistas, a que 3D cada uma aponta e as cotas | Não |
| `python -m ciclopn cenario --pn PN1000 [--montagem M500]` | Registra no vault simulado os arquivos salvos em `files\` | Vault simulado |
| `python -m ciclopn listar` | Mostra o catálogo do vault simulado | Não |
| `python -m ciclopn zerar --confirmar` | Apaga o vault simulado | Vault simulado |
| `python -m ciclopn ciclo <crf> [--linha N] --ensaio` | Valida tudo e mostra o plano, sem CATIA | Não |
| `python -m ciclopn ciclo <crf> [--linha N]` | Ciclo completo de uma linha do CRF | Sim |

Cada execução grava um log em `C:\CicloPN\logs`.

## Montar um cenário no PC de casa

1. No CATIA, faça uma peça e salve como `C:\CicloPN\sim_vault\files\PN1000_A.CATPart`.
2. Faça o desenho dessa peça e salve como `C:\CicloPN\sim_vault\files\PN1000_A.CATDrawing`.
3. Opcional: faça uma montagem com essa peça (duas instâncias em posições diferentes) e salve como
   `C:\CicloPN\sim_vault\files\M500_A.CATProduct`.
4. Rode `python -m ciclopn cenario --pn PN1000 --montagem M500`. Os arquivos ficam somente leitura,
   como um Liberado no SmarTeam.
5. Escreva um CRF de teste (`crf.txt`):
   ```
   PN antigo: PN1000
   PN novo: PN2000
   Tipo de mudança: Reidentificação
   ```
6. `python -m ciclopn ciclo crf.txt --ensaio`, depois `python -m ciclopn ciclo crf.txt`.

## Como o ciclo funciona

1. Valida tudo antes de criar qualquer coisa: PN Liberado, desenho, revisão em andamento, PN novo livre, montagens.
2. 3D novo (Save As ou New Release). Na reidentificação, troca o Part Number dentro do arquivo.
3. Montagens que usam o PN: nova revisão, troca do componente, posição conferida e restaurada se mudar.
4. 2D novo, vistas religadas ao 3D novo, cotas conferidas, macro existente.
5. Check-ins só no fim, na ordem 3D, montagens, 2D.

Se algo falhar, o rollback fecha os arquivos sem salvar e descarta o que foi criado. O que já tiver
subido e o SmarTeam não deixar descartar aparece como **ação manual** no fim do log.

## Regras do projeto

- Nada roda no SmarTeam real nem em PN de produção antes do piloto.
- `MODO=SIMULADO` é o padrão. Sem `config.txt`, também é simulado.
- Uma fase só começa quando o critério de saída da anterior foi cumprido.
