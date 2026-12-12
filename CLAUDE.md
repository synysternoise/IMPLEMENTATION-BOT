# Projeto: Ciclo de PN — CATIA V5 + SmarTeam (Python)

Este arquivo dá o contexto para cada sessão do Claude Code neste repositório. Leia antes de agir.

## O que é

Automação em Python (pywin32) do ciclo de troca de PN:
CRF → pesquisa no SmarTeam → 3D Liberado → Save As (reidentificação) ou New Release (revisão) →
troca do Part Number → (linha de montagem: troca dos componentes que a CRF muda, posição garantida) →
2D Liberado → Save As ou New Release → religar vistas → macro existente da empresa → check-ins (3D, 2D).
**A CRF manda** (usuário, 2026-11-29): o ciclo só cria revisão ou reidentifica os PNs que estão na CRF,
nada além. Montagem que usa o PN e não está na CRF não é tocada: só aviso. Ordem das linhas: `ordem-crf`.

- 3D e 2D partem **Liberados**: não há check-out no início.
- A liberação (Release) fica com o fluxo de aprovação, fora da automação.
- O usuário fala português. Responda em português, direto e sem jargão desnecessário.

Plano completo, painel de fases, decisões e diário de bordo:
https://claude.ai/artifact/U88BsJm3mpY6Ag4kxpEXmB
Se não conseguir abrir o plano por aqui, peça ao usuário para colar a parte que você precisa.

## Onde estamos

- Todas as fases têm código. Lógica testada com SmarTeam simulado e CATIA falso (`tests/`).
- **Validado no CATIA real do PC de casa (V5 R20 SP0) em 2026-11-29**, vault simulado: sondas,
  reidentificação (com montagem de 2 instâncias), revisão e rollback forçado no check-in.
  - Achado: no R20, trocar o Part Number ou fazer `ReplaceComponent` não marca o documento como
    modificado e `Save()` não grava nada, sem erro. `salvar()` agora usa `SaveAs` no mesmo caminho e
    confere que o arquivo mudou; o ciclo reabre o 3D novo e confere o PN gravado.
  - Os pontos confirmados dizem "R20" no comentário em `com.py`: reconfirmar no R32 do trabalho.
  - Instâncias trocadas mantêm o nome antigo (ex.: `PN1000.1` apontando para PN2000). Decidir se renomeia.
- Próximo: Fase 0 no PC do trabalho (R32 + SmarTeam real) para escrever `smarteam_real.py`.
- PC de casa: CATIA V5 R20 SP0, Python 3.12, SmarTeam **simulado**.
- PC da empresa (diagnóstico de 2026-11-29): CATIA **V5 R32 SP5**, Python 3.13.5 em `.venv` (PyCharm
  2023.2; pip antigo precisou de `ensurepip --upgrade`). SmarTeam conecta por **`SmarTeam.Application`**
  (GetActiveObject); `SmApplic.SmApplication` não existe. `Engine` OK; `Engine.Sessions` é método
  (late binding), não coleção: ajustar no diagnóstico/sonda do SmarTeam (passo 2). Sem git: cópia à mão
  guiada pelo `verificar.py`.
  API do SmarTeam lida em 2026-11-29 (biblioteca SmApplic, 173 tipos; lista completa em
  `C:\CicloPN\smarteam_api.txt` no PC da empresa): `Engine.Sessions(0)` -> ISmSession
  (UserLoggedOn=True, SMTEAM32.INI) -> `ObjectStore` (ISmObjectStore: NewQuery, NewSimpleQuery,
  NewSearchObjectsByReferencedFile, RetrieveObject...) e `MetaInfo` (ISmMetaInfo: SmAllClasses,
  SmClassByName, StatesForClass). ISmObject: Value(Name), RetrieveAllRevisions, RetrieveParents,
  RetrieveChildren, RetrieveLastRevisionObject, RetrieveLockStatus. Check-out/check-in/Save As/New
  Release NAO estao na SmApplic: devem vir da integracao (GetIntegrationTools) ou de outro servico.
  Classes do banco (sonda de 2026-11-29, 539 classes): Documents=5 (TN_DOCUMENTATION, superclasse),
  CATIA Part=687 (TN_CATIA_PART), CATIA Product=688, CATIA Drawing=684, Parts/Items=376 (TN_ITEMS),
  links CATIA Reference=778, CATIA Design=779, Documents Tree=8, CATIA Instance Link=933.
  A busca pelo arquivo do Work (NewSearchObjectsByReferencedFile) NAO acha nada: o Work e copia local.
  **O SmarTeam abre janela modal de erro** em parametro invalido (NewQuery com Role "A" -> Error 02201
  "Invalid Role ... Expected null, Class Id or one of F S L"). Nada de chutar parametros na API.
  Ler `Attributes` de todas as 539 classes abriu uma janela por classe (ORA-00904 "VALUE_ORDER", banco
  Oracle): nunca varrer objetos em massa; so as classes do ciclo (5, 684, 687, 688).
  Suspeita forte (a confirmar pelo log): traduzir codigo de lista (GetSmLookUp/StatesForClass) abre a
  mesma janela, uma por atributo. A sonda nao traduz mais; mostra o codigo e "etapa: ..." no log.
  O usuario abre o Liberado pelo SmarTeam com **Copy File** (janela "Copy File: CATIA Product", copia do
  vault para o Work = ISmObject.CopyFileFromVault): e assim que o ciclo deve pegar 3D/2D sem check-out.
  Arvore mostra "<PN> <ID>" (ex.: SJ_CATPRD-..., SJ_CATPRT-..., STDCATPART-...); File Name = <PN>.<ext>.
  Pesquisa do usuario (fotos de 2026-11-29): Find object > Search Editor > "All Documents" (classe
  Documents), campo **Part Number**, opcao "Retrieve only last public revisions". Resultado: colunas
  Class, State, Part Number, Revision, Description (uma linha por CATProduct/CATDrawing do mesmo PN).
  Profile Card: Part Number, **Revision "NC.00"** (letra + iteracao; o CRF diz so "NC"), **State "Checked
  In"** com **Phase "Production Release"**, Drawing Code, Project Code, Catia Version CATIAV5R32.
  ID do objeto no formato SJ_CATPRD-<numero>. Botao direito: Life Cycle (check-out/in/New Release), Add As Copy
  (provavel Save As), File Operation > Open / Open For / Copy File. Open: read-only, for edit, temporary.
  **Liberado = State "Released"** (icone de check verde), Revision so a letra ("NC"), Phase Production
  Release, campo Minor Rev Maintenance (ex.: M1). Confirmado pelo usuario com um PN do CRF e o seu
  sucessor ja reidentificado a mao: o sucessor fica "Checked In" com Revision "NC.00". E assim que o
  documento novo deve ficar depois do Save As + check-in, antes da aprovacao.
  Atributos (classe Documents, tabela TN_DOCUMENTATION; as subclasses herdam): CN_PART_NUMBER (Part
  Number), REVISION, STATE (->lookup 16392), PHASE (->16393), TDM_ID (ID), FILE_NAME, DIRECTORY,
  PAR_REVISION, CN_NOMENCLATURE, TDM_DESCRIPTION. Identificador primario: TDM_ID + REVISION + TDM_SITE_ID.
  SELECT com CN_PART_NUMBER em TN_CATIA_PART da erro (a coluna fica em TN_DOCUMENTATION); o erro volta
  como excecao, sem janela. RetrieveObjectByPrimaryIdentity pede objeto COM, nao texto.
  SmLifeCycleManager, PerformLCOperations e SmClientServices: "Class not registered" pelo Python 64 bits
  (proxima tentativa: Engine.CreateObject, dentro do processo do SmarTeam). GetIntegrationTools devolve
  ISmIntegrationStore (SpecificIntegrationStore(nome), GetIntegrationRegistry). SmDesignCopy cria, mas sem
  informacao de tipo (objeto .NET).
  **Pesquisa por PN funciona** (log de 2026-11-29): `SELECT ... FROM TN_DOCUMENTATION WHERE CN_PART_NUMBER =
  '<PN>'` em NewSimpleQuery, registros lidos com Value(coluna, linha) [a confirmar no log], depois
  RetrieveObject(CLASS_ID, OBJECT_ID) sem janela. Um PN traz varias linhas: classe 258 (Document, PDFs),
  684 (CATIA Drawing, as vezes varios TDM_ID por PN: desenhos de ECN com FILE_NAME "ECN<PN><sufixo>_..."),
  687 (CATIA Part), uma linha por revisao. TDM_ID e o mesmo em todas as revisoes do documento.
  FILE_NAME no vault: "<PN>_<OBJECT_ID>_<CLASS_ID>.<ext>". Revisoes so com letra (NC, A, B, C) tem
  STATE=3; iteracoes (NC.00, NC.01, C.000) tem STATE=1 -> provavel 3 = Released, 1 = Checked In (a
  confirmar). PHASE 8 = provavel Production Release. **Ler os campos de um documento (AddAllAttributes,
  RetrieveAttributes, GetSmLookUp) abre janelas ORA-00904 em serie**: a sonda nao faz mais isso.
  Confirmado no relatorio de 2026-11-29 17:02 (sem janela): resultado do SELECT e ISmRecordList (RecordCount,
  HeaderCount, HeaderName(i), ValueAsString(coluna, linha)). Iteracoes antigas (NC.00..NC.06) continuam
  STATE=1 depois da liberacao: "em andamento" = iteracao de revisao sem linha liberada (smarteam_regras.py).
  Iteracao pode ter 2 ou 3 digitos (NC.00, C.000). Engine.CreateObject cria SmLifeCycleManager
  (ISmLifeCycleManager: CreateTaskForObject, CreateDefaultTaskGroup, LifeCycleOperation,
  GetLinksToSingleObject) e PerformLCOperations (.NET: PerformLCOperation(sessao, lista, operacao, log, ...)).
  Relatorio de 2026-11-29 17:11 (sem janela), so SQL direto:
  - Tabela STATE (classe 16392): 0 New, 1 Checked In, 2 Checked Out, 3 Released, 4 Obsolete (OBJECT_ID = codigo,
    TDM_NAME = nome). Tabela PHASE (16393): 1 Preliminary Design, 8 Production Release, 9 Unvalidated Release.
    Lista = tabela da classe (MetaInfo.SmClass(id).TableName) lida com SELECT *; tem coluna VALUE_ORDER.
  - Onde e usado: DOCUMEN_TREE (Documents Tree): PAR_OBJECT_ID/OBJECT_ID1 (CLASS_ID1) = montagem,
    SON_OBJECT_ID/OBJECT_ID2 (CLASS_ID2) = componente, CN_QUANTITY, CN_PL_SEQUENCE. Os pais apontam para a
    revisao liberada do componente (OBJECT_ID da revisao). Desenho aparece como filho de Folder (classe 20).
  - TDM_CAT_REF_LNK, TDM_CAT_DESIGN_LNK, TN_LINK_00007: OBJECT_ID1/2, CLASS_ID1/2; nenhuma linha com o 3D
    ou o desenho principal testados (ligacao desenho -> 3D ainda nao achada).
  - Drawing Code: CN_DRAWING_CODE (->lista classe 866) existe so nas subclasses (TN_CATIA_PART/PRODUCT/
    DRAWING), nao em TN_DOCUMENTATION (que tem CN_DRAWING_CODE1). Description = TDM_DESCRIPTION, Nomenclature =
    CN_NOMENCLATURE (em TN_DOCUMENTATION). Profile Card mostra "Drawing Code: IN".
  **Leituras do SmarTeam real implementadas** em `smarteam_real.py` (so SQL direto): pesquisar, achar_desenho
  (desenho principal pelo PN; ligacao desenho -> 3D no banco ainda nao achada), revisao_em_andamento
  (iteracao posterior a ultima liberada do mesmo TDM_ID; no 2D so o principal), existe_pn, onde_usado
  (DOCUMEN_TREE, so a revisao liberada mais recente de cada montagem). `python -m ciclopn ciclo <crf>
  --linha N --ensaio --real` valida no SmarTeam real sem mudar o MODO (as operacoes que gravam recusam).
  **Peca e montagem na mesma CRF** (usuario, 2026-11-29; vale para reidentificacao e revisao): "reidentifico a peca, depois troco dentro da montagem e
  reidentifico a montagem". O ciclo recebe todas as linhas da CRF: na linha da peca, montagem que tem linha
  propria nao ganha revisao; na linha da montagem, o 3D novo troca cada componente que a CRF reidentifica
  (PN novo precisa existir: senao para com "rode antes a linha N"). Ensaios reais de 2026-11-29: linha ja
  reidentificada para em "PN novo ja existe"; revisao com D em trabalho para em "revisao em andamento";
  onde-usado de uma peca deu a montagem que a propria CRF tambem reidentifica.
  Proximo: rodar o ensaio real (a linha ja reidentificada a mao tem que parar em "PN novo ja existe") e
  descobrir Copy File/Save As/New Release/check-in (SmLifeCycleManager, PerformLCOperations, sem chamar).
  **Primeira conquista pedida pelo usuario (2026-11-30)**: um PN de ponta a ponta no real: abrir o Liberado
  (Copy File), Save As, Profile Card, trocar o PN no CATIA, check-in. Passo 1 (so leitura):
  `python -m ciclopn estudo-save-as <PN antigo> <PN novo>` sobre um PN ja reidentificado a mao grava
  `<raiz>\estudo_save_as.txt`: colunas antigo x novo (o que o Profile Card/check-in gravaram), ligacoes do
  novo em todas as tabelas com OBJECT_ID1/2 (desenho -> 3D, rastro do original), trechos da API do assunto e
  componentes registrados nas vistas 32/64 bits. Com esse arquivo escreve-se o comando que grava.
  Rodada 1 do estudo (2026-11-30): o par dado nao existia (PN novo com 0 documentos), mas veio a API e o registro:
  - ISmObject: CopyFileFromVault(FileName, Directory) [= Copy File], CopyFileFromVaultEx(..., ShowErrMsgForRedLineFile),
    CopyFileToVault(FileName, Directory, VaultType) e MoveFileToVault (VaultTypeEnum: VltInWork=1, VltApprove=2,
    VltObsolete=3), Clone, Insert/InsertEx(Behavior), Update, Delete/DeleteEx, Value(Name) le e grava, SetDefaultValues,
    Lock/Unlock(OperationId), StartOperation/EndOperation/FailOperation (transacao), LinkToChild/NewLinkToChild.
  - ISmObjectStore: NewObject(ClassId), Sequences, NewHierLink, StartOperation/EndOperation/FailOperation.
    ISmRawMetaInfo.GetStateIdForNewObject(ClassId).
  - Ciclo de vida: ISmLifeCycleManager.LifeCycleOperation -> ISmLifeCycleOperation (Init(BaseOperation,
    LifeCycleOptions), BuildTree, Evaluate, FileEvaluate, Run(FileOperationsResult)); PerformLCOperations.
    PerformLCOperation(sessao, ObjList, LCoperation, Log, LogAttributeList). Falta saber o que e BaseOperation/LCoperation.
  - SmDesignCopy: Init(SmSession, ClassId, ObjectId), Run, GetCopiedObject (provavel Save As de arvore; pode abrir tela).
  - ISmIntegrationGUIStore.ObjectProfile abre o Profile Card (tela): o ciclo preenche os campos por Value, sem tela.
  - Registro: quase tudo do SmarTeam e so 32 bits (SmApplic.dll, SmartMassLifeCycleOperation.dll, PerformLCOperations);
    SmarTeam.Application e servidor fora do processo (SmarTeam.exe). Por isso o Python 64 bits recebe "Class not
    registered" ao criar direto e consegue pelo Engine.CreateObject (dentro do SmarTeam). SmDesignCopy tem 32 e 64.
  Relatorio do verificar de 2026-12-01: ISmMetaInfo tem AllOperations(OnlyExecutables), SmOperation(OperationId),
  SmOperationByName(OperationName), OperationsForClass(ClassId, OnlyExecutabls), OperationMechanismId: e por ai que
  se pega a operacao (ex.: check-in) para o ciclo de vida. Tabela de operacoes tem OPERATION_ID/OPERATION_DISPLAY
  (ex.: 16386 Design Copy). Classe 790 = CATIA Product de norma (TDM_ID SJ_STDCATPR-...), fora de CLASSES_3D.
  **Estudo de 2026-12-01 (par reidentificado a mao, montagem):** o Save As + check-in gravou TDM_ID novo (sequencia),
  REVISION NC.00, STATE 1, PHASE igual, PAR_REVISION vazio, FILE_NAME <PN>_<OID>_<CLS>, CAD_REF_FILE_NAME <PN>.<ext>,
  CAD_REF_DIRECTORY = Work do usuario, VAULT_OBJECT_ID de outro vault (trabalho), TDM_ORIGIN_ID = o proprio ID
  (nao aponta para o original), CN_BOM_PART_NUMBER = PN novo (TN_CATIA_PRODUCT), massa recalculada; apagou os
  campos de aprovacao (CN_PREPARED*/CHECKED*/STRESS*/FLAMMABILITY*/PRODUCTION*/APPROVED*, APPROVAL_DATE,
  TDM_APPROVED_BY) e CN_ATPNO. Manteve TDM_DESCRIPTION, CN_NOMENCLATURE, CN_DRAWING_CODE1, CN_PAC, CN_FEAT_ID.
  **Mudaram e falta saber a regra:** CN_PROJECT_CODE (ex.: codigo antigo -> prefixo do PN), CN_ECCN1/2,
  CN_TNF_CONFIGURABLE. Desenho: TN_CATIA_DRAWING.CN_SHEET_NO novo (sequencia de folha).
  - **Ligacao desenho -> 3D: TDM_CAT_DNSTR_LNK (classe 780)**, OBJECT_ID1 = desenho, OBJECT_ID2 = 3D, uma linha por
    iteracao do desenho. `achar_desenho` usa essa ligacao (cai na regra do PN se nao achar).
  - Documento novo ligado ao processo de workflow da CRF (TDM_SF_PROCS_CONT, OBJECT_ID1 = processo classe 718) e a
    um projeto (TN_LINK_00006, classe 854). DOCUMEN_TREE da montagem nova com STATE 1.
  - TDM_OPERATIONS: ADD 1, UPDATE 2, DELETE 3, REGISTRATION 4, CheckOut 5, CheckIn 6, Approve(Release) 7,
    NewRelease 8, Freeze(Obsolete) 9 (lista cortada em 30 linhas: falta ver 11..49, ex. 18). TDM_SON_STATE_DEPEND:
    check-in (6) exige filhos em STATE 1 ou 3. Operacoes da empresa (ScriptMaint): "Check In Document",
    "Update Profile Card (CCB Only)", "Unlock Object"; Design Copy = 16386. TDM_DEF_SEQUENCES: REVISION mascara a.9.9.
  **Decisoes do usuario (2026-12-01):** o Save As e feito **no SmarTeam** (nao pelo CATIA). Os codigos do Profile
  Card (Drawing Code, Project Code) sao **os do PN afetado** (o 197 do par estudado nao e regra). ECCN do novo =
  **EAR99** (CN_ECCN1/2 = 9/6). Ligar o documento novo ao workflow da CRF fica com o usuario por enquanto; ele quer
  depois um jeito de ligar esse workflow as CRFs (futuro). Regra em `ciclopn/profile_card.py` (campos_do_novo).
  Rodada 3: `estudo-save-as` sem argumentos le operacoes/sequencias inteiras e os scripts da empresa (SMTEAM32.INI ->
  pastas de script; trechos sobre check-in/lifecycle/Profile Card). Pergunta aberta ao usuario: como faz o Save As a
  mao (pelo CATIA ou pelo SmarTeam?) e a regra de Project Code/ECCN.
  Rodada 2: `estudo-save-as --crf <arquivo>` acha sozinho uma linha ja reidentificada a mao (PN novo existe) e le as
  tabelas de operacao/historico/sequencia; `copiar-pn <PN> [--catia]` faz o Copy File (3D e desenho Liberados) para
  `<raiz>\copia_teste\<data_hora>`, sem gravar no banco, e confere o Part Number no CATIA.
  **Gravacao no real liberada pelo usuario (2026-12-01): "grava". Primeiro alvo = Product (montagem), so o 3D.**
  Save As do usuario: menu SmarTeam > Save As dentro do CATIA, com a montagem aberta. Troca = "replace PN x por y"
  (as outras linhas da CRF). Comando: `python -m ciclopn ciclo <crf> --linha N --real --so-3d` (sem --ensaio GRAVA;
  o MODO do config nao muda). Implementado em `smarteam_real.py` (bloco "operacoes que gravam"): save_as so copia do
  vault para o Work (<PN novo>.<ext>) e garante a arvore no Work; o CATIA troca PN e componentes; check_in faz
  NewObject + Profile Card (campos_do_novo) + TDM_ID pela sequencia da classe (TDM_SEQUENCE_USAGE -> Sequences.
  ItemById) + InsertEx + vinculos DOCUMEN_TREE copiados da afetada (LinkToChild) + SmUtil.SmSessionUtil.CheckIn
  (achado no script da empresa PLMDB_CadBomExport.ebs). Metodo COM so e chamado se os parametros (lidos da
  informacao de tipo) tiverem valor conhecido pelo nome; senao para com a assinatura no log. Falha antes do
  check-in apaga o documento criado (Delete). A confirmar no primeiro teste real: assinaturas de LinkToChild e
  CheckIn, revisao que o check-in da (esperado NC.00), se o CATIA abre a montagem copiada com os filhos do Work, e se
  o arquivo copiado leva a identidade do original (integracao CATIA-SmarTeam). Revisao (New Release) e 2D: ainda nao.
  **1o teste real do completo (2026-12-01):** Copy File, CATIA (abrir, trocar PN, salvar, conferir) e rollback OK.
  Parou no Profile Card: o Data de um NewObject vem sem cabecalho; Data.ValueAsString(campo)=x da erro 08500
  "header does not exist in the record list" com janela por campo. Trocado por ISmObject.Value(Name)=x ("sets or adds
  a value"), parando na primeira falha; o TDM_ID so e pedido depois dos campos. Plano B: `ciclo --real --preparar`.
  **2o teste real (2026-12-01):** campos entraram por Value; InsertEx recusado pelo SmarTeam: erro 00208 "Unauthorized
  operation ... 'Add' operation on CATIA Product". O usuario nao tem permissao de Add pela API: documento CATIA so nasce
  pela integracao (SmarTeam > Save As no CATIA). Nao contornar permissao. Caminho de entrega: `--preparar` (o ciclo
  arruma a montagem no CATIA e mostra o Profile Card; o usuario faz Save As e check-in). Automatizar o Save As da
  integracao fica para depois (API da integracao ou a propria tela).
  **3o teste real (`--preparar`, 2026-12-01):** PN da montagem trocado no CATIA e Save As feito pelo usuario, mas o
  componente nao foi trocado: o "replace PN x por y" esta na coluna description of change da CRF (o leitor ainda nao
  le), nao em linha propria do componente. Paliativo: `--trocar X=Y` (repete). Proximo: ler a description of change.
  Feito no mesmo dia: o leitor le a coluna DESCRIPTION OF CHANGE (CRF_COL_MUDANCA) da linha da montagem; texto
  "Replace X by Y" (pode repetir) vira troca do componente X por Y (Liberado mais recente de Y). --trocar prevalece.
  **Teste real com a troca pela DESCRIPTION OF CHANGE: OK (usuario, 2026-12-01).** Proximo pedido: automatizar o
  SmarTeam > Save As da integracao, o Profile Card e o check-in pelas telas (o usuario nao sabe se a TI permite;
  alternativa limpa = pedir ao admin a permissao de Add pela API). Passo 1: `python -m ciclopn espiar` (ciclopn/
  espiao.py, pywinauto UIA, so leitura) grava espiao.txt com janelas, controles, foco e campos que mudaram enquanto o
  usuario faz tudo a mao. Nao grava teclas nem campo de senha.
  Espiao real (2026-12-01): SmarTeam > "Save As..." -> "Configuration Manager" (TfrmSaveAsDialog, botao Save) -> erro
  ErrorForm "Attribute 'ECCN Prod Matl' is mandatory" (btnOK) -> "Profile Card" (TfrmObjectAttribute; campos sem nome,
  ids = handles que mudam: achar por valor/ordem) -> usuario trocou o PN, digitou Project Code "H24" (3 letras do PN
  novo, campo vazio) e ECCN EAR99 (2a SMTLookupCombo) -> OK; Check In pelo menu Life Cycle -> janela "Check In: CATIA
  Product" (conteudo nao lido). Robo: `ciclo --real --preparar --robo` (ciclopn/robo_smarteam.py).
  Robo, 2o teste real: antes do Configuration Manager o CATIA abre "Save" (documento somente leitura modificado,
  OK/Cancel) e o File Name do Configuration Manager pode vir vazio: o robo clica OK e escreve o PN novo no File Name
  (ultimo SMTEdit). Janelas procuradas tambem por EnumWindows (as do CATIA nao aparecem no desktop UIA).
  Robo, 4o teste real: Save As, erro de obrigatorio, PN e Project Code OK; o ECCN Product (SMTLookupCombo) nao aceita
  texto digitado + Tab: precisa escolher o item. Agora tenta select(), abrir e clicar no ListItem, Alt+Seta + Enter.
  5o teste: faltou a 2a ECCN. Profile Card tem ECCN Product e ECCN Document (as duas EAR99, logo abaixo da Phase na
  mesma coluna): o robo acha a Phase pelo valor e pega as 2 listas abaixo dela (posicao relativa, nao fixa).
  6o teste: escolher na lista falhou (UIA "An event was unable to invoke any of the subscribers"); a tentativa por
  teclado escreveu no campo errado (apagou o PN) e o Esc fechou o Profile Card. Removidos teclado as cegas e Esc.
  Lista agora pela mensagem do Windows (ComboBoxWrapper win32 pelo handle; o Edit 1001 indica ComboBox padrao) e
  depois UIA select. Se nao entrar: ParadaManual, a ficha fica aberta preenchida e o usuario escolhe, OK e check-in.
  7o teste (2026-12-02): Save As, erro de obrigatorio, PN e Project Code H24 OK; parou com "ECCN (1 de 1)": achou
  so 1 lista (caiu na regra da ordem, Phase nao reconhecida ou campo sem posicao) e a escolha falhou sem dizer por
  que no terminal. Agora: o terminal mostra as listas lidas (valor e posicao) e o motivo de cada tentativa; a
  parada tambem grava robo_falha.txt; lista com valor vazio le o campo de dentro. Proximo: ler esse arquivo.
  Usuario (2026-12-02): "preciso finalizar esse ciclo". ECCN que o robo nao escolher nao para mais o ciclo: a
  ficha fica aberta, o usuario escolhe e clica OK, o robo espera a ficha fechar (ROBO_ESPERA_USUARIO, 300 s) e
  segue com o check-in. Proximo: ver a janela "Check In: CATIA Product" (botao) e o conferir do PN novo.
  Caminho limpo em paralelo: pedir ao admin do SmarTeam a permissao de Add pela API (check_in por API ja escrito).
  **Teste de clique relido em 2026-12-02 (espiao.txt de 2026-12-01, o arquivo se perdeu com o ambiente anterior):**
  - Listas do Profile Card na ordem UIA do SMTScrollBox: [ECCN Doc, ECCN Prod Matl, ..., Phase "Production Release",
    outra]. O usuario escreveu EAR99 so na lista logo antes da Phase (ECCN Prod Matl, a do erro 00042); a ECCN Doc
    ficou vazia e o OK passou. A regra de posicao na tela do 5o teste era palpite: removida.
  - Como o usuario fez: foco no Edit id 1001 de dentro da lista, escreveu, sem Tab, clicou OK. Nenhuma janela de
    lista aberta registrada. O robo agora faz igual (set_focus; se nao pegar, clique so dentro da area visivel do
    quadro) e so tecla com o foco conferido no Edit (handle do foco UIA, como o espiao). Depois tenta win32 e UIA.
  - O espiao leu a Phase com get_value/selected_text; o robo nao usava selected_text (provavel causa do 7o teste).
  - Check In: janela "Check In: CATIA Product" (TMDIChildForm) abre vazia e o conteudo vem depois; o check-in mostra
    FrmSplashMovie ("The selected 'Check In' operation has already started ... NC.00"). O robo espera o botao
    aparecer e a janela sumir antes de conferir. Nome do botao ainda nao visto (o espiao leu 1 controle).
  **Teste 8 real (2026-12-03): deu certo ate o Profile Card** (Save As, File Name, PN, Project Code, as duas ECCN EAR99).
  O OK clicado nao fechou a ficha e o menu Life Cycle nao abriu por causa dela. Agora o robo confere se a ficha fechou,
  clica OK de novo (ate 3) e, se nao fechar, espera o usuario clicar OK e segue com o check-in.
  Teste 9: 3 OKs e a ficha nao fechou. Causa (fotos): a ficha atravessa os dois monitores e passa da borda de baixo;
  o OK fica fora da tela e click_input (mouse de verdade) cai no vazio. Agora: ficha movida para a area util do monitor,
  foco no Part Number antes do OK (a lista ECCN em edicao confirma) e clique por mensagem do Windows no handle do botao
  (HwndWrapper.click, nao depende de tela nem de mouse; bom para rotina), alternando com o de mouse. Check-in idem.
  Teste 10 (2026-12-03, montagem com componente trocado): no meio da gravacao ("SmarTeam Save 1/5") veio a caixa
  "Error: This part number already exists: <PN do componente que entrou na troca>": o Save As do SmarTeam tentou criar
  de novo o componente trocado como documento novo (o ciclo so pede o Save As da montagem). Causa a confirmar: o
  robo agora grava no log os controles do Configuration Manager antes do Save, e `consultar-pn` mostra os CAD_REF_*
  (pasta/arquivo de referencia do CATIA) do 3D mais recente e dos componentes, para comparar com o Work. O robo
  espera a gravacao acabar, anota e fecha com OK a caixa "Error" e a conferencia final compara os componentes da
  montagem nova no banco (DOCUMEN_TREE) com os esperados (os da afetada com as trocas): se nao baterem, e erro.
  **Teste 11 real (2026-12-05, robo_falha.txt por foto):** mesmo com a caixa "part number already exists", o Save As
  criou a montagem nova (NC.00, State **New** no Profile Card do SmarTeam; titulo do CATIA ja com o ID SJ_CATPRD-...).
  Parou no check-in: "janela esperada nao abriu em 60 s (Check In)". O SmarTeam veio para a frente e a area de trabalho
  dele tinha uma filha (THostMDIChild/TMDIChildForm **sem titulo no UIA**) com a ficha do novo e um TTDMGrid: provavel
  janela do Check In, dentro do SmarTeam (nao e janela de topo; botoes TAdvGlowButton sem nome). Agora: sem a janela
  em 20 s (ou sem botao conhecido), o robo pede o clique ao usuario e confere no banco (`check_in_feito`: 3D mais
  recente com STATE 1) e segue; sem check-in em ROBO_ESPERA_USUARIO vira PARCIAL. A confirmar: se o check-in passa
  com a caixa de erro (o componente trocado no banco) e o nome/posicao do botao (espiao durante o clique).
  **Usuario (2026-12-05):** a troca e sempre para PN **ainda nao liberado** (o pacote e liberado depois); ele troca pelo
  Replace Component do CATIA. O PN trocado do teste estava em NC.01 (Checked In) no SmarTeam. Suspeita da caixa "part
  number already exists": o Work tinha copia velha do componente (o `_no_work` reaproveitava qualquer arquivo do Work)
  ou o CATIA ja tinha o PN carregado de outra pasta. Agora `caminho_troca` copia a revisao mais recente do vault,
  compara com o Work e, se diferente, guarda o do Work como `<PN>_antes_ciclo_<data>` e poe o do vault; o CatiaCOM
  para se o PN estiver aberto no CATIA de outra pasta ou modificado (ReplaceComponent usaria esse).
  Isso NAO resolveu. **Causa (ciclo manual com espiao e fotos, 2026-12-05):** o usuario troca pelo SmarTeam e o Save As
  passa sem a caixa. Caminho: botao direito na instancia > Components > Replace Component... -> "File Selection" (disco,
  #32770) fechada no X -> "Browse" (#32770, botao SmarTeamDocSelector) -> "Replace a Component" (TfrmOpenDialog;
  Find Object, Show Profile Card, Ok; lista TTDMGrid invisivel ao UIA, ordenada por ID: desenho antes do part) -> "Search
  Editor" (TfrmSearchEditor; lista TTDMGrid; busca "All Documents", botao Modify) -> "Search by Attribute - All
  Documents" (TfrmSearchDetails; Part Number = TNewMaskEdit de cima; Run) -> linha do CATIA Part -> Ok -> splash Copy
  File -> "Impacts On Replace" (#32770, Yes = todas as instancias, OK). Ele abre a montagem pelo SmarTeam (Open For,
  read-only, "Switch children to latest under copied objects", janela Copy File com OK TMDITaskButtom); o robo ainda
  abre do jeito antigo (ja reconhecido nos testes). Profile Card do Save As mostra Revision "-.000" (normal). Check In:
  janela de topo "Check In: CATIA Product" (TMDIChildForm), provavel botao OK TMDITaskButtom como a Copy File.
  Agora (`ciclo --preparar --robo` e lote): o ciclo nao troca por arquivo; o CatiaCOM seleciona a instancia e abre o
  Replace (StartCommand "Replace Component", CATIA_COMANDO_REPLACE) e o robo faz o resto; linha escolhida conferindo a
  classe no Show Profile Card; o CatiaCOM confere a troca (PN e posicao). Passo que falhar: pede ao usuario e segue.
  **ECCN nos parametros** (usuario, 2026-12-05: "precisam ser trocados"; nome do parametro nao visto): o ciclo grava
  EAR99 (PARAMETRO_ECCN_VALOR) em todo parametro/propriedade do 3D com ECCN no nome (sem os dos filhos) e loga cada um.
  **Ensaio real de 2026-12-05 (tarde):** a montagem dos testes parou com "componente da troca nao e componente direto":
  o banco (DOCUMEN_TREE da revisao liberada, leitura igual desde 01/12) so mostrou o outro componente, mas o arquivo
  liberado aberto no CATIA tem os dois. Nos testes da manha a mesma conferencia passou, e o PN novo criado de manha
  (robo e ciclo manual) nao aparece mais no banco. Gravacao do codigo por API: so documento novo (InsertEx, recusado
  em 01/12, nada criado); nenhuma chamada apaga ou altera vinculo de documento existente. Agora componentes() nao
  descarta vinculo em silencio (vinculos_ignorados) e `python -m ciclopn arvore-pn <PNs>` (so leitura, grava
  arvore_pn.txt) mostra cada documento do PN e cada vinculo da DOCUMEN_TREE com data/usuario. Aguardando o resultado.
  Foto do usuario (mesmo dia, aba Revision): a revisao liberada NC esta com "Modified by" = o usuario e "Last mod" de
  hoje. O programa (CopyFileFromVault do liberado em todo `--real` que abre o 3D) e o robo (telas do CATIA/SmarTeam)
  usam o login dele: o nome nao separa ferramenta de acao manual. O `arvore-pn` agora tambem le as tabelas de
  historico do banco (HIST/AUDIT/LOG com OBJECT_ID) e resume os logs do dia (hora de cada Copy File e passo do robo)
  para cruzar com a hora da alteracao.
  **Confirmado pelo usuario (aba Links, mesmo dia): a montagem LIBERADA perdeu o componente na arvore do SmarTeam.**
  Causa mais provavel: Save As do robo com o componente trocado por arquivo (testes 10/11): o que sumiu e justamente o
  componente trocado, que a integracao nao reconheceu ("part number already exists"); o Save As manual com troca pelo
  SmarTeam nao deixou rastro na arvore do liberado. A correcao do liberado e com o administrador, nunca pela ferramenta.
  **Travas (nao negociaveis):** (1) troca de componente por arquivo proibida no SmarTeam real (`SmarTeam.producao`,
  `Ciclo._bloquear_troca_por_arquivo`); (2) **Save As primeiro** (ideia do usuario, mesmo dia; o check-in salva e sobe):
  no real o ciclo so abre o liberado, sem alterar nada; o robo faz SmarTeam > Save As + Profile Card; so depois
  `depois_do_save_as` confere que o documento ativo e o novo (`CatiaCOM.documento_novo_ativo`: gravavel, PN novo no
  nome ou no Part Number, nao o arquivo do liberado) e poe PN e ECCN nele; as trocas pelo SmarTeam so com o documento
  novo conferido; check-in pelo robo. Aviso do CATIA "modified but in read-only mode" no Save As: **OK**
  (usuario, 2026-12-08: "e uma msg normal do smarteam, sempre clico em ok"; apareceu no lote sem nada alterado pelo
  ciclo), texto da janela no log, so com a vigia da arvore do liberado ligada; sem vigia ou ROBO_AVISO_SAVE_AS=CANCEL:
  Cancel e para. (3) foto da arvore do liberado antes e depois (lote e `ciclo --real`) e vigia
  dentro do robo depois do Save As e do check-in (`arvore_do_liberado`); se mudou, ERRO e o lote para. Para rodar de
  noite (pedido do usuario): passo que o robo nao faz espera ROBO_ESPERA_USUARIO e vira PARCIAL, e o lote para.
  **Lote (pedido do usuario, 2026-12-03): a CRF direto nao serve; planilha modelo** (`modelo-lote`, aba LOTE: NIVEL, PN AFETADO,
  PN NOVO, TROCAR DE (PN ANTES), TROCAR PARA (PN DEPOIS), STATUS, ERRO / OBSERVACAO, DATA). `lote <planilha> [--ensaio]
  [--real]` roda as montagens na ordem; erro pula para a proxima, pinta a linha e escreve o motivo; STATUS OK nao roda de
  novo. So para o lote inteiro se ficar janela do ciclo aberta. A planilha manda: so as trocas escritas nela
  (crf_itens=None). Interface: `python -m ciclopn janela` ou CicloPN.bat (tkinter, roda o lote em processo separado).
  **Coluna NIVEL** (usuario, mesmo dia: "a montagem acima depende dos niveis de baixo"): 1 = montagem mais de baixo; o
  lote roda o nivel 1 inteiro, depois o 2... (ordem da planilha dentro do nivel). Montagem que recebe o PN NOVO de outra
  do lote tem que ter nivel maior (senao erro de preenchimento); se a de baixo deu erro, a de cima nao roda ("depende
  de"). No ensaio, troca para PN que o nivel de baixo vai criar e conferida sem a existencia (componente que sai sim).
  **Coluna DRAWING CODE** (usuario, 2026-12-05: o Save As travou no Drawing Code do Profile Card): ultima coluna da aba
  LOTE (criada sozinha em planilha antiga), uma por montagem. No Profile Card o Drawing Code e o campo de texto logo
  depois do Project Code (espiao de 01/12: "CATIAV5R27", "H24", "SA"; = CN_DRAWING_CODE1 do afetado). Vazio na planilha =
  fica o do afetado; vazio nos dois = ENSAIO ERRO / ERRO "nao comecei". O robo so escreve se o campo estiver vazio ou com
  o do afetado; OK recusado pelo SmarTeam (ErrorForm depois do OK): fecha a mensagem e passa a ficha ao usuario.
  Antes do Profile Card (foto do usuario, mesmo dia, "e normal"): caixa "Error" "This part number already exists: <PN
  afetado>"; o OK abre o Profile Card. O robo (`ate_o_profile_card`) so clica OK se o PN da mensagem for o afetado.
  **Clique errado no Replace (usuario, mesmo dia, foto):** a Browse apareceu, a File Selection abriu por cima e o clique
  de mouse no botao SmarTeam (reserva do clique pelo Windows) caiu na pasta START_UP da File Selection. Agora: Browse so
  com a File Selection fechada (conferido de novo depois de 1 s) e livre; todo clique de mouse confere a janela no ponto
  (WindowFromPoint, mesma janela raiz do controle); nada em janela bloqueada (JanelaBloqueada); digitar confere o foco.
  Teste seguinte (mesmo dia): o OK pelo Windows fechou a caixa "Error" e abriu o Profile Card, mas o robo foi dar o 2o
  clique, nao achou o botao e parou. Agora `_clicar_ate_fechar`: 2o clique so com a janela aberta e o botao ainda la;
  `aberta` pelo handle (IsWindow/IsWindowVisible).
  Teste seguinte (mesmo dia): Save As ate a troca; o robo parou 2 vezes pedindo ao usuario (Search Editor e linha do
  resultado). Causa: Ctrl+Home na lista (TTDMGrid) tira a selecao e Modify / Show Profile Card ficam desabilitados (o
  "falhou ()" do log = ElementNotEnabled do pywinauto); e a 1a busca (provavel All Documents) foi fechada porque o titulo
  chega depois da janela. Agora: titulo relido pelo Windows por 3 s, botao conferido habilitado antes do clique, seta
  para cima no lugar de Ctrl+Home, linha ja selecionada lida sem teclar.
  **Primeiro ciclo completo no real (usuario, 2026-12-05):** Save As, Profile Card, troca e check-in deram certo; o
  usuario so clicou nos 2 pontos acima (antes da correcao). Meta: rodar sozinho, sem nenhum FALTA VOCE.
  **Ciclo completo sem nenhum clique do usuario (usuario, 2026-12-05).** Pedido seguinte: relatorio JSON por montagem
  (formato parecido com o de outra ferramenta da empresa: data, PNs, etapas, erro, sucesso) -> `ciclopn/relatorio.py`.
  2o ciclo (mesmo dia, foto): a busca certa ainda foi fechada 2 vezes (achou depois descendo a lista) e na linha o
  robo ia e voltava: Show Profile Card abre a ficha numa janela do SmarTeam ("<ID>: Documents"), nao num Profile Card.
  Agora: busca decidida so com o titulo completo (espera ate ROBO_ESPERA_TITULO=15 s, sem diferenca de espaco/maiuscula);
  linha: Replace a Component ja vem com "Class name: CATIA Part" e a 1a linha selecionada -> Ok se o Class name for a
  classe do componente e o banco tiver 1 so documento dessa classe com o PN (TDM_ID distintos); o CATIA confere a troca.
  **Lote real com varias montagens (2026-12-05): caiu em peca de norma (classe 791) com "/" no PN.** O ciclo copiava os
  filhos para o Work como <PN>.<ext>; o "/" virou pasta, o CopyFileFromVault falhou com janela modal no SmarTeam e as
  montagens deram ERRO. Agora: nome que o Windows nao aceita usa o CAD_REF_FILE_NAME do documento (se valido, mesma
  extensao); sem isso, ERRO da montagem sem chamar o SmarTeam (nada de janela). O Conferir (ensaio) ja acusa isso
  (`conferir_arvore`). Pecas de norma (SMARTEAM_CLASSES_NORMA, padrao 790,791) entram nos componentes esperados e na
  conferencia final (`componentes_norma`): a montagem nova tem que ter as mesmas. A confirmar: o CAD_REF_FILE_NAME da
  peca de norma com "/" e se o CATIA acha o arquivo por esse nome ao abrir a montagem.
  **Relatorio do SmarTeam na troca (foto do usuario, mesmo dia: "aparecem com frequencia nas trocas de pn"):** no Copy
  File do componente que entra vem "Life Cycle and File Operations Report" (Warning 00373 sobre arquivo de peca de
  norma; botoes Continue/Cancel); o usuario clica Continue. O robo agora faz igual (antes e logo depois do Impacts On
  Replace), anota o texto nos avisos e a troca e conferida no CATIA. Fora da troca (Save As, gravacao, check-in) o
  mesmo relatorio para o robo sem clicar e segura o lote (janelas_pendentes). Texto completo da linha: a confirmar
  pelo log (o robo grava os controles da janela).
  **Lote real seguinte (mesmo dia, 3 OK, 3 ERRO, 1 pulada):** montagem de nivel 7 parou na trava do Save As: o CATIA
  avisou "documento liberado modificado na sessao", o robo deu Cancel, nada gravado. Causa ainda nao sabida. Achado: a
  montagem que dava ERRO no robo ficava carregada no CATIA (so a OK era fechada) e podia sujar a sessao das proximas.
  Agora: depois de ERRO sem janela aberta, o lote anota os documentos modificados da arvore e fecha a montagem se ela
  ainda for o liberado (somente leitura); antes do Save As o ciclo anota se o liberado ja estava aberto na sessao e
  quais documentos da arvore estao modificados (`na_sessao`, `modificados_na_arvore`: Saved False). So log, nao bloqueia
  (VALIDAR no R32 se Saved acompanha o aviso). Hipotese a testar: o "Impacts On Replace" (OK = todas as instancias)
  troca o componente tambem em outros documentos carregados na sessao.
  **Lote real de 2026-12-08 (nivel 5, fotos):** Save As 10:52-10:55 ok, vigia ok; depois_do_save_as levou 3,5 min; na
  troca o CATIA recusou ("The method PartNumber failed", 0x8000FFFF) com a janela "SmarTeam Save 1/5" (montagem nova,
  ja com ID) e a caixa "This part number already exists: <componente da arvore>" na tela. O que disparou essa 2a
  gravacao (ou se e a 1a que voltou depois de sumir) ainda nao se sabe: pedir log de 10:55 a 10:59 e robo_falha.txt.
  Feito: o robo nao mexe no CATIA com "SmarTeam Save" na tela (`_esperar_smarteam_livre` antes do depois_do_save_as,
  de cada troca e do check-in; `_no_catia` espera e tenta de novo uma vez se o CATIA recusar com a gravacao na tela);
  ROBO_GRAVACAO_QUIETO (s sem a janela para dar a gravacao por terminada, padrao 6); PN igual nao e regravado; ECCN
  dos parametros pegava parametro de neto ("NAS514P832-5\ECCN_Prod_Matl"): com caminho, so se comeca pela raiz.
  Hipotese da caixa (do usuario): o SmarTeam acha que os filhos nao estao salvos nele; os filhos vem do Copy File
  para o Work e abrem pelo arquivo, nao pelo "Open For" do SmarTeam como o usuario faz. Usuario (mesmo dia): titulo do
  CATIA mostrava o caminho do Work; a mao a caixa nao costuma aparecer; "parece que desconectou, mas nao desconectou".
  Proximo: foto do titulo com a montagem aberta a mao pelo Open For e espiao do Open For (robo abrir como o usuario).
  **Parametros da montagem nova (usuario, 2026-12-08, foto do no Parameters):** ECCN_Tech_Data, ECCN_Prod_Matl, CAGE_CODE
  (=56135) e o subconjunto Signatories. Os ECCN que existirem = EAR99 (montagem sem eles fica sem); CAGE_CODE = o texto
  "CAGE CODE" (PARAMETRO_CAGE_VALOR/_FILTRO). `CatiaCOM.definir_parametros` le so o conjunto Parameters da raiz
  (RootParameterSet; senao SubList(raiz, False); senao a lista inteira com os de outro caminho como "ignorado" no log).
  VALIDAR no R32 qual dos tres o CATIA aceita e se o CAGE_CODE aceita texto (se for numerico: "NAO TROQUEI" no log).
  **Search Editor uma por uma (usuario, 2026-12-08, foto):** a lista tem All CATIA Documents (1), Reporting Tools (2),
  Parts Lists (3), All Documents (4)...; o robo abria cada uma (~8 s) ate a certa. Agora `MemoriaRobo`
  (<raiz>\robo_memoria.json, "linha da busca ALL DOCUMENTS" = 3, contada de 0) guarda a linha achada e o robo vai
  direto nela (titulo ainda conferido); se mudou, procura de novo e corrige. Apagar o arquivo = reaprender.
  Usuario: o check-in "esta demorando muito"; ver no log onde vai o tempo (horas das linhas) antes de mexer.
  **Tempo, log do lote de 2026-12-08 16:10 (3 montagens, ~4 min 50 s cada):** menu Save As -> Configuration Manager
  10-16 s; Save -> caixa 6-9 s; OK da caixa -> ficha 12-18 s; ficha preenchida 10-11 s; OK da ficha -> "arvore igual"
  ~90 s; troca ~100 s; check-in ~45 s. Leitura: toda olhada que NAO acha a janela varria pela automacao (UIA) todas
  as janelas abertas, e com SmarTeam/CATIA ocupados isso leva segundos (a gravacao faz so 6 voltas e levou ~70 s).
  Feito (so o trecho Save As -> Profile Card): `Robo._olhar` / `esperar(rapido=True)`: janela procurada por titulo
  ou classe so pelo Windows (EnumWindows ja olhava antes e acha as mesmas janelas de primeiro nivel); varredura UIA
  so a cada ROBO_INTERVALO_UIA s (15) por procura e, se ela achar o que o Windows nao achou, ATENCAO no log.
  ErrorForm (pelo id) varre sempre. Voltas do Save As por ROBO_ESPERA_SAVE_AS (240 s, o que as 30 voltas lentas
  davam); depois do OK no aviso "Save" e na janela de erro o robo espera ela fechar (a volta lenta dava esse tempo).
  ROBO_PROCURA_RAPIDA=NAO volta ao jeito antigo. Log "ROBO | tempo: ..." mede menu, Configuration Manager, ficha
  vista e PN escrito. Titulo da gravacao conferido nos robo_falha.txt de 2026-12-08/09: a janela chama exatamente
  "SmarTeam Save" (#32770); "SMARTEAM Save 1/5 - Saving objects" e um rotulo dentro dela. `esperar(titulo="SmarTeam
  Save")` acha. (A nota antiga dizia o contrario.) Ainda assim, medir antes de acelerar as voltas da gravacao.
  **Acompanhar tempos (usuario, mesmo dia: "vamos trackeando os tempos"):** o robo grava "ROBO | tempo: <etapa> X s"
  de cada etapa (Save As, ate a ficha, ficha, gravacao com voltas e se viu a janela, espera de erro, vigias, PN/ECCN no
  CATIA, trocas, check-in com menu/janela/clique, conferencia, robo inteiro) e, no fim, "tempo das olhadas" (procuras
  de janela que mais gastaram: vezes, total, mais lenta, varreduras da automacao). `python -m ciclopn tempos [log]`
  (ciclopn/tempos.py, so leitura) le o log mais recente com montagem e mostra/grava <raiz>\tempos.txt: etapas por
  montagem pela hora das linhas, a maior marcada, media do lote e as linhas do robo. Ciclo de melhoria: lote ->
  tempos.txt -> atacar a maior etapa com mudanca que nao muda decisao -> lote de novo.
  Velocidade (usuario, mesmo dia: "so se tiver muita certeza de que nao afeta o resto"): `TelaPywinauto.esperar` nao
  dorme mais 0,5 s depois da ultima olhada (mesmas olhadas, mesmo resultado; teste compara com o laco antigo). Ganho
  de ate 0,5 s por espera opcional (sao dezenas por montagem). NAO mexido sem medir no real: pausas depois de
  clique/tecla/menu, `aberta()` (a pausa dela da tempo a tela assentar), ROBO_ESPERA_ERRO (erro pode vir tarde).
  **Mesma caixa em outra montagem do lote (usuario, 2026-12-08 tarde, 3 fotos):** na gravacao do Save As o SmarTeam pediu
  para salvar componentes da arvore que o ciclo nao muda: caixa "already exists: <componente>" e, depois do OK, o Profile
  Card DO COMPONENTE com Revision "-.000" (documento novo; ECCN/Minor Rev vindos do arquivo); barra de status do CATIA
  "Loading data in document <Work>\<componente>.CATProduct"; titulo do CATIA depois do Save As = caminho do Work com "_"
  (C:_Users_..._Work_<PN novo>.CATProduct). Leitura: o SmarTeam nao reconhece como dele os arquivos que o ciclo abre
  do Work (o ciclo copia do vault com CopyFileFromVault para uma pasta temporaria e depois para o Work, e o CATIA abre
  pelo arquivo; `_no_work` tambem reaproveita qualquer arquivo que ja estava no Work). O usuario abre pelo Open For do
  SmarTeam. Usuario (mesmo dia): "quando abre essa ficha do componente e eu aperto esc, ela some e o processo continua
  tranquilamente". Feito (`_componente_recriado`): caixa com PN que nao e o da montagem -> controles no log, OK, e Esc
  na ficha do componente so se ela tiver o PN do componente e nenhum PN da montagem, com o foco do teclado conferido
  nela (`teclar_na_janela`); ficha atrasada tambem (ROBO_ESPERA_FICHA_COMPONENTE, 15 s, e depois no laco da gravacao);
  2 Esc sem fechar, sem foco ou ficha estranha: para com a ficha aberta. ROBO_FICHA_COMPONENTE=PARAR: nao clica e para.
  A conferencia final (componentes da montagem nova no banco) e a vigia do liberado continuam. Ideal ainda: abrir pelo
  Open For como o usuario (sem a caixa nem a ficha); falta o espiao. A confirmar: "copiado do vault para o Work" no log.
  **Esc nao bastou (usuario, mesmo dia, foto das 15:46: "o ciclo nao esta indo desse jeito"):** montagem do nivel de cima
  (titulo do CATIA ja do SmarTeam: PN, ID, NC.00, ou seja Save As feito); na tela "SmarTeam Save 4/5 - Updating links"
  de um componente de uma submontagem (com ID ja existente: o SmarTeam conhece, mas quer salva-lo) e a caixa "SmarTeam
  Save Interrupted / Error during Save operation" (OK). Feito: o robo para nessa janela sem clicar (`_save_interrompido`,
  na gravacao e depois do check-in) e ela segura o lote (JANELAS_DO_CICLO). Hipoteses, decidir pelo log antes de mexer:
  (a) componentes ja carregados e modificados na sessao do CATIA (montagens anteriores do lote ou trabalho do usuario):
  log "ATENCAO: ... ja modificado(s) na sessao do CATIA antes do Save As"; (b) "Impacts On Replace" = todas as instancias
  modificando outros documentos carregados; (c) abrir pelo arquivo do Work em vez do Open For.
  Usuario (mesmo dia): "quando eu clico em save pelo smarteam ele recupera o link com o smarteam e parece dar certo".
  Antes de o robo fazer SmarTeam > Save: saber o momento (depois do Save As / do Save Interrupted?), em qual documento,
  as janelas (espiao) e se o Save cria revisao/iteracao em componente fora da planilha (a CRF manda: nao pode).
  **Check-in parado numa caixa (robo_falha.txt, 2026-12-08):** depois do menu Check In o SmarTeam primeiro grava a
  montagem ("SmarTeam Save 1/5 - Saving objects", 9%, tempo restante congelado) e uma caixa "Error" (texto nao lido)
  parou a gravacao; a janela do Check In nao abriu e o robo so olhava o banco por 300 s. Agora, esperando a janela do
  Check In ou o usuario, o robo trata essa gravacao como a do Save As (caixa Error com controles no log, componente
  recriado OK+Esc, Save Interrupted para) e o tempo dela nao conta. O robo_falha.txt lista so janelas do ciclo
  (`janela_do_registro`): a regra antiga (classe com "T") gravou conversas do Teams e deixou de fora a caixa Error.
  A confirmar: texto da caixa Error do check-in (log) e se a gravacao do check-in passa de ROBO_ESPERA_GRAVACAO (600 s).
  **Revisao (New Release) no real: ainda nao existe** (so simulado; `smarteam_real.new_release` recusa; lote so faz
  reidentificacao). Usuario (2026-12-09): a revisao e pelo New Release; nela ou troca algum componente ou faz o
  Replace pelo mesmo PN e o SmarTeam "so atualiza a revisao" (componente passa para a revisao mais recente). Antes de
  escrever: espiao de um New Release a mao + estudo do banco (antes/depois). Pergunta aberta do usuario: usar o Desk
  do CATIA para "limpar" antes de subir o 3D. Resposta (mesmo dia): "limpar o CATIA" = a sessao; gostou de fechar o que
  esta carregado e nao e da montagem. Passo 1 feito (so log): `CatiaCOM.fora_da_arvore` e, antes do Save As, "sessao do
  CATIA: N documento(s) fora da arvore ...; ATENCAO: M modificado(s)" + lista completa no log. Passo 2 (fechar) so
  depois de o usuario ver as listas: fechar so documento NAO modificado e cuja arvore inteira nao tenha modificado
  (com DisplayFileAlerts=False o CATIA fecha sem perguntar: perderia trabalho), nunca o que e da montagem.
  **Revisao no lote (usuario, 2026-12-09, foto da planilha):** linha de New Release vem com **REVISION no PN NOVO**
  (como na CRF), com trocas de componente dentro dela. Antes o lote leria "REVISION" como PN novo (Save As com esse
  nome). Agora (`Tarefa.revisao`, PALAVRAS_REVISAO): a linha fica ERRO sem chamar ciclo nem robo, e a montagem de cima
  que troca esse PN (de ou para) depende dela e nao roda. Falta para automatizar: como o usuario faz o New Release a
  mao (menu, janelas, revisao/iteracao que nasce, check-out?) e como a montagem de cima escreve a troca do PN revisado.
  **Lote real de 2026-12-09 parou antes do Profile Card:** caixa "This part number already exists: <X>" com X diferente
  do PN AFETADO da planilha (regra "so o afetado" igual desde 05/12). Usuario: "essa caixa e normal, no profile card
  fica o nome do antigo". O nome e o Part Number gravado DENTRO do arquivo, que pode diferir do PN do SmarTeam. Agora
  o ciclo le esse Part Number ao abrir o liberado (`ResultadoCiclo.pn_no_arquivo`, ATENCAO no log se difere) e o robo
  (`pn_do_arquivo`) aceita na caixa e no campo Part Number da ficha o afetado OU esse; outro PN continua parando.
  **Check-in parado em "Updating links" (2026-12-09, montagem do lote):** SmarTeam Save 4/5 da montagem nova (ja com ID e
  NC.00) e caixa "Error during Save operation". Usuario: o SmarTeam quer salvar de novo PN que ja existe e o ciclo nao
  termina. Causa mais provavel (hipotese c): o ciclo abria o liberado e a arvore pelo arquivo copiado para o Work
  (CopyFileFromVault + `_no_work`, que tambem reaproveita arquivo velho do Work) e a integracao nao reconhece os
  componentes. **Agora no real o ciclo nao copia nem abre arquivo** (`Ciclo._abrir_pelo_usuario`, ABRIR_LIBERADO=USUARIO
  padrao; ARQUIVO = jeito antigo): FALTA VOCE "abra pelo SmarTeam, Open For > read-only" e espera (ABRIR_ESPERA 900 s,
  ABRIR_INTERVALO 2 s) o documento da frente ser o liberado (nome <PN>.<ext> ou CAD_REF_FILE_NAME, ou Part Number do PN)
  e somente leitura; aberto para edicao para; sem abrir no tempo: ERRO e o lote para (`parar_lote`). Log com o titulo da
  janela do CATIA (aberto pelo SmarTeam: "<PN> <ID> <rev> <descricao>"). Durante a espera o espiao grava
  `<raiz>\espiao_abertura.txt` so com janelas de SmarTeam.exe e CNEXT.exe (PROCESSOS_DO_CICLO; ABRIR_ESPIAO=NAO
  desliga): base para o robo abrir sozinho depois. A confirmar no real: ReadOnly True no Open For read-only (esperado:
  o aviso "modified but in read-only mode" aparece tambem no ciclo manual) e se o check-in passa sem a caixa.
  **Respostas do usuario (2026-12-09, lista de pendencias):** (1) Project Code "pode ser o da planilha": coluna
  PROJECT CODE no lote (ultima; criada em planilha antiga); o robo escreve e confere; vazio = o da ficha; ficha vazia = 3
  letras do PN novo (regra antiga). (2) Open For com "Switch children to latest under copied objects" marcado: os
  componentes vem na revisao mais recente (pratica dele; a conferencia final continua por PN). (5) A montagem que parou
  no check-in nao sera terminada: "posicionou a outra peca longe; antes voce garantia posicao". **Posicao garantida
  agora** (`Ciclo._posicoes_do_novo`, `CatiaCOM.posicoes_diretas/conferir_posicoes`, `ForaDoLugar`): foto da posicao
  de TODAS as pecas diretas logo depois do Save As; em cada troca a trocada fica no lugar da que saiu, a instancia do PN
  novo que ja existia nunca e tomada nem movida (`conferir_troca(previas=...)`) e as outras voltam se sairam; antes do
  check-in o que saiu volta (sem voltar: para sem check-in); depois do check-in o que saiu e ERRO (CATIA que nao responde
  vira ATENCAO no resultado). Causa da peca longe ainda nao sabida (sem o log): matriz certa com a peca modelada em outra
  origem nao e pega por esta conferencia; restricao (constraint) que move a peca no update sim (depois do check-in).
  **Usuario (mesmo dia, confirmado): a peca que foi longe E A PECA TROCADA** ("antes voce garantia 0.0000000 de
  distancia da peca antiga, agora a peca foi parar longe"). Nao confundir com o item 4 (liberado que perdeu
  componente na arvore em 05/12, erro da ferramenta, assunto do admin): nao tem relacao com isso. O ciclo antigo fazia Update depois do ReplaceComponent; o robo nao fazia nenhum, e o Replace interativo
  pelo SmarTeam religa as restricoes de montagem na peca nova (hipotese: o Update da gravacao do check-in puxou a
  peca). Agora (`_update_de_partida`, `_firmar_posicoes`, `CatiaCOM.atualizar/restricoes_com`): logo depois do
  Save As um Update de teste (moveu peca = liberado desatualizado: volta ao lugar e a montagem segue sem Update);
  depois de cada troca e antes do check-in: confere, Update, confere; o que o Update tirar volta, Update de novo,
  e se sair de novo PARA sem check-in (peca devolvida na tela, restricoes da peca no log). Depois do check-in so
  le. POSICAO_UPDATE=NAO desliga. VALIDAR no R32: Product.Update e Connections("CATIAConstraints").
  Respostas seguintes (mesmo dia): (11) 2D = outro robo, fora daqui. (13) nome da instancia no 3D = o mesmo do
  afetado: nao renomear. (4) o admin **nao** corrige o liberado que perdeu componente na arvore do SmarTeam: com a
  montagem aberta pelo SmarTeam, a troca de componente que existe no SmarTeam mas falta na DOCUMEN_TREE do liberado
  passa com ATENCAO e e conferida no arquivo aberto no CATIA antes de qualquer mudanca (`_conferir_arvore_do_arquivo`,
  `CatiaCOM.componentes_diretos`; nao esta no arquivo: para, nada feito). Diferenca arvore x arquivo vai para o log e
  a observacao do lote; componente so do arquivo (e que nao sai) passa na conferencia final (`conferir_novo(...,
  permitidos=)`, com ATENCAO). PN que sai e nem existe no SmarTeam continua parando como antes. Modo ARQUIVO: igual antes.
  **Lote real de 2026-12-10 (log da interface):** Open For pelo usuario OK (44 s, read-only), Save As/ficha/gravacao OK,
  Update de partida sem movimento, troca 1 parou em FALTA VOCE (Replace a Component com "Class name: CATIA Drawing":
  1a linha = desenho do mesmo PN); troca 2 sozinha. As duas trocas conferidas com diferenca 0.000000 na matriz,
  tambem depois do Update, e o usuario ainda viu a peca fora do lugar: a matriz da instancia e a mesma da antiga,
  entao o deslocamento provavel e da geometria da peca nova (modelada em outra origem), que a matriz nao pega.
  Perguntado ao usuario: o que fez a mao para posicionar e por que parou no check-in. Feito: com Class name de outra
  classe o robo desce linha a linha (ate ROBO_LINHAS_MAX) relendo o Class name ate a classe do componente, depois Ok.
  **Teste real de 2026-12-11:** o robo parou em "menu: item 'Save As...' nao encontrado" logo depois do Open For. O
  espiao da abertura mostra a janela "Copy File: CATIA Product" (OK do usuario) e depois "Loading in progress" (47/47)
  do CATIA: o ciclo achou a montagem na frente e o robo abriu o menu com o CATIA ainda carregando (titulo do CATIA na
  hora: "CATIA V5 - [PSN]", a entender). Agora: menu do CATIA so sem janela de carga ("Loading in progress", "Copy
  File...") ate ROBO_ESPERA_CARREGAR (600 s) + ROBO_FOLGA_CARREGAR (3 s); item esperado ate ROBO_ESPERA_MENU (10 s);
  menu que nao abriu e clicado de novo; sem o item, fecha o menu (clique na barra, sem Esc) e o erro lista os itens
  que o menu tinha. robo_falha.txt: o Edge com a pagina do robo_smarteam.py entrou pelo "smarteam" do titulo; agora
  janela de navegador/Teams/Outlook (processo ou classe) nunca entra. Testes nao usam mais a raiz real (C:\CicloPN):
  liam e gravavam a memoria do robo de verdade (robo_memoria.json).
  **Lote real seguinte (2026-12-11, fotos):** Save As, troca e posicao OK; no check-in, com a "SmarTeam Save" na tela,
  o CATIA abriu a caixa "Save" ("Some links or properties of the following read only document(s) are modified: <so
  componentes e pecas de norma> ... no risk/impact ... continue?") e a gravacao parou; o usuario clicou OK nela e no
  Check In. Agora o robo clica OK nessa caixa so com o texto reconhecido, sem PN da montagem na lista e com a vigia do
  liberado (senao para sem clicar), e sai da espera da gravacao quando a janela do Check In abre.
  **Robo abre o liberado (pedido do usuario, mesmo dia):** ABRIR_LIBERADO=ROBO (padrao; USUARIO = so o usuario):
  SmarTeam > Find Object (tbarbtnFindObject) > busca All Documents > Part Number > Run > janela nova de resultado
  (THostMDIChild "Documents") > linha cuja ficha ao lado tem PN, revisao, Released e CATIAV5 > Shift+F10 com o foco
  conferido na lista > File Operation > Open For > read... > "Copy File: <classe>" (outra classe: Cancel e desce) > OK.
  Falhou: o ciclo pede ao usuario como antes. A CONFIRMAR no real: Find Object da barra abre o Search Editor; resultado
  em janela nova; Shift+F10 abre o menu da linha; nomes dos itens; a ficha ao lado e a da linha selecionada; opcao
  "Switch children to latest" da Copy File (o robo usa o padrao da janela).
  Usuario (mesmo dia): a busca pelo PN pode trazer o 3D e o desenho (2D) do mesmo PN. O robo separa pelo titulo da
  Copy File (outra classe: Cancel, nada copiado) e aprende o formato da ficha de cada classe (sequencia dos tipos de
  campo, robo_memoria.json): da 2a vez pula o desenho sem abrir. So pula se ja conhecer um formato diferente para a
  classe procurada (2D e 3D com a mesma ficha: confere sempre pela Copy File).
  Arquivos abertos pelo SmarTeam ficam em `%USERPROFILE%\SmarTeam\Work\<PN>.<ext>` (sem a revisão no
  nome do arquivo). O usuário trabalha com o CATIA carregado (centenas de documentos na sessão).
- **Preencher a CRF** (Description e Drawing Code do SmarTeam) virou ferramenta separada em 2026-11-29:
  **Investigation Wizard**, repo `synysternoise/INVESTIGATION-WIZARD`, dados em `C:\InvestigationWizard`.
  O que se descobrir do SmarTeam la (ex.: chave das subclasses, lista 866) vale aqui tambem.
- PC do trabalho: CATIA V5 R32 (a confirmar), SmarTeam real. `smarteam_real.py` depende da Fase 0 lá.
- CRF: Excel, aba **Design Impact**, visto por foto em 2026-11-29. Tabela com uma linha por PN:
  `AFFECTED P/N`, `P/N REVISION AFFECTED`, `NEW P/N OR REVISION`, `P/N NEW REVISION`, `P/N DESCRIPTION`
  (cabeçalho na linha 8, dados a partir da 9). Não tem coluna de tipo: o tipo sai da linha. Um CRF tem
  vários PNs: o ciclo roda uma linha por vez (`--linha`). Afetado `N/A` = criação de PN, fora do ciclo.
  O arquivo tem rótulo de sensibilidade "Reserved": se o openpyxl não abrir, o leitor usa o Excel (COM).
  "NC" = revisão inicial (confirmado pelo usuário); no simulador NC -> A e NC é a mais antiga.
  CRF real lido em 2026-11-29: arquivo **.xlsb** (lido pelo Excel), ~500 linhas. Revisão vem escrita como
  `REVISION` em NEW P/N OR REVISION, com a letra nova em P/N NEW REVISION (C -> D). Há linhas de outros
  tipos de documento (acabamento, relatório de peso, manuais, nós de workflow): só entram no ciclo se o
  SmarTeam achar 3D Liberado. Documentação (prefixos CF-, CDR, E55-, CDPA) fica fora pelo leitor
  (`CRF_IGNORAR_PREFIXOS`, decidido pelo usuário).
  Falta: rodar `crf <arquivo> --detalhe` no CRF real e confirmar; ver como o SmarTeam real numera após NC.
  **Nunca** versionar CRF real nem PNs reais no repositório (testes usam PNs fictícios).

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
| `ciclopn/diagnostico.py` | Fase 0 (inclui a API do SmarTeam em `<raiz>\smarteam_api.txt`) |
| `ciclopn/ordem_crf.py` | Ordem de implementacao da CRF (`ordem-crf`): pecas primeiro, montagens por nivel, so leitura |
| `ciclopn/smarteam_regras.py` | Regras sobre as linhas da pesquisa por PN (liberado, iteracao, desenho principal), sem COM |
| `ciclopn/profile_card.py` | Campos do Profile Card do documento novo na reidentificacao (copia do afetado, PN novo, aprovacao apagada, EAR99) |
| `ciclopn/lote.py` | Lote pela planilha modelo: le as montagens, roda o ciclo + robo, grava STATUS/ERRO e pinta a linha |
| `ciclopn/tempos.py` | Tempo de cada etapa por montagem lido do log (`tempos`), grava `<raiz>\tempos.txt` |
| `ciclopn/relatorio.py` | Relatorio JSON de cada montagem do lote: `resultados\resultado_<PN NOVO>.json` ao lado da planilha |
| `ciclopn/janela.py` | Janela (tkinter) do lote: escolher planilha, conferir ou executar, acompanhar; CicloPN.bat abre |
| `ciclopn/sonda_smarteam.py` | Sonda do SmarTeam real, so leitura (`python -m ciclopn sonda-smarteam`) |
| `ciclopn/__main__.py` | Linha de comando (`python -m ciclopn ...`) |
| `tests/` | Testes `unittest`, rodam sem CATIA |
| `verificar.py` | PC da empresa (sem git, cópia à mão): confere os arquivos pelo MANIFESTO, instala bibliotecas, diagnóstico e CRF; gera `relatorio_pc.txt` |

## Fluxo de trabalho

1. Mudança de código → teste em `tests/` → `python -m unittest discover -s tests -t .`
2. Mudança que toca o CATIA real → validar com sonda ou ciclo no vault simulado, ler o log.
3. Commit em português, só com a suíte verde. Push para `main`.
4. Entregue ao usuário a linha pronta para o diário de bordo do plano.
5. Toda entrega para o PC da empresa: atualize o MANIFESTO do `verificar.py` com os arquivos do passo
   (`python verificar.py --manifesto`) e passe ao usuário a lista do que copiar. O usuário copia à mão.
