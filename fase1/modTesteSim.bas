Attribute VB_Name = "modTesteSim"
Option Explicit
' ============================================================
' modTesteSim - testa as regras do simulador do SmarTeam
' Nao precisa de arquivos CATIA reais: usa arquivos ficticios.
' Usa um vault separado (sim_vault_teste), apagado e recriado a cada execucao,
' entao nao mexe no seu cenario em sim_vault.
' Resultado: uma linha PASSOU/FALHOU por regra no log em C:\CicloPN\logs.
' Esperado nesta versao: 29 passaram, 0 falharam.
' ============================================================

Private mOk As Long
Private mFalhas As Long

Public Sub TesteSimulador()
    Dim a3D As Object, a2D As Object, b3D As Object, b2D As Object, x As Object, doc As Object
    Dim fso As Object, tmp As String, ok As Boolean, emAnd As Boolean, caminhoX As String

    On Error GoTo Abortar
    mOk = 0
    mFalhas = 0
    CfgRecarregar
    CfgDefinir "MODO", "SIMULADO"
    CfgDefinir "SIM_VAULT", PASTA_RAIZ & "\sim_vault_teste"
    CfgDefinir "SIM_ADMIN", "0"
    CfgDefinir "SIM_FALHAR_EM", ""
    CfgDefinir "SIM_REV_INICIAL", "A"
    CfgDefinir "SIM_REV_PULAR", "IO"
    CfgDefinir "SIM_OBSOLETAR_ANTERIOR", "1"
    LogInicio "Teste do simulador do SmarTeam"
    Set fso = CreateObject("Scripting.FileSystemObject")

    ' 1. Cenario inicial: 3D e 2D Liberados na rev A
    Checar "zerar o vault de teste", SimZerar()
    tmp = PASTA_RAIZ & "\tmp"
    GarantirPasta tmp
    CriarArquivoFicticio tmp & "\peca.CATPart"
    CriarArquivoFicticio tmp & "\desenho.CATDrawing"
    Checar "registrar 3D T-100 rev A Liberado", SimRegistrar(tmp & "\peca.CATPart", "T-100", "A", "3D", "Liberado", "", a3D)
    Checar "registrar 2D T-100 rev A Liberado", SimRegistrar(tmp & "\desenho.CATDrawing", "T-100", "A", "2D", "Liberado", a3D.Item("ID"), a2D)

    ' 2. Pesquisa
    ok = StPesquisar("T-100", "3D", doc)
    If ok Then ok = (doc.Item("REV") = "A")
    Checar "pesquisar T-100 acha a rev A", ok
    Checar "pesquisar PN inexistente e recusado", Not StPesquisar("NAO-EXISTE", "3D", doc)
    ok = StAcharDesenho(a3D, doc)
    If ok Then ok = (doc.Item("ID") = a2D.Item("ID"))
    Checar "achar o desenho ligado ao 3D", ok

    ' 3. Liberado nao se edita
    Checar "check-in em Liberado e recusado", Not StCheckIn(a3D)

    ' 4. New Release (revisao)
    ok = StNewRelease(a3D, b3D)
    If ok Then ok = (b3D.Item("REV") = "B" And b3D.Item("ESTADO") = "Novo")
    Checar "New Release do 3D gera rev B Novo", ok
    ok = False
    If Not b3D Is Nothing Then ok = Not SomenteLeitura(SimCaminho(b3D))
    Checar "arquivo da rev B fica editavel", ok
    Checar "segundo New Release com revisao em andamento e recusado", Not StNewRelease(a3D, x)
    ok = StRevisaoEmAndamento("T-100", "3D", emAnd)
    Checar "revisao em andamento e detectada", ok And emAnd

    ' 5. Check-in da revisao
    ok = StCheckIn(b3D)
    If ok Then ok = (b3D.Item("ESTADO") = "Checked-in")
    Checar "check-in da rev B", ok
    Checar "arquivo da rev B fica somente leitura", SomenteLeitura(SimCaminho(b3D))
    Checar "descartar Checked-in sem admin e recusado", Not StDescartar(b3D)

    ' 6. Save As (reidentificacao)
    Set x = Nothing
    ok = StSaveAs(a3D, "T-200", x)
    If ok Then ok = (x.Item("PN") = "T-200" And x.Item("REV") = "A" And x.Item("ESTADO") = "Novo")
    Checar "Save As do 3D para T-200 rev A Novo", ok
    Checar "Save As para PN que ja existe e recusado", Not StSaveAs(a3D, "T-200", doc)
    Checar "Save As com PN invalido e recusado", Not StSaveAs(a3D, "T 300;X", doc)
    ok = False
    If Not x Is Nothing Then
        caminhoX = SimCaminho(x)
        ok = StDescartar(x)
        If ok Then ok = (x Is Nothing) And Not fso.FileExists(caminhoX)
    End If
    Checar "descartar o Save As apaga registro e arquivo", ok

    ' 7. Revisao do 2D e troca de link
    ok = StNewRelease(a2D, b2D)
    If ok Then ok = (b2D.Item("REV") = "B" And b2D.Item("LINK3D") = a3D.Item("ID"))
    Checar "New Release do 2D continua apontando para o 3D antigo", ok
    ok = False
    If Not b2D Is Nothing Then
        ok = StCheckIn(b2D, b3D.Item("ID"))
        If ok Then ok = (b2D.Item("LINK3D") = b3D.Item("ID"))
    End If
    Checar "check-in do 2D com link para o 3D novo", ok

    ' 8. Falha forcada (para testar rollback)
    CfgDefinir "SIM_FALHAR_EM", "SaveAs"
    Checar "falha forcada no Save As", Not StSaveAs(a3D, "T-400", doc)
    CfgDefinir "SIM_FALHAR_EM", ""

    ' 9. Liberacao (fluxo de aprovacao simulado)
    ok = SimLiberar(b3D)
    If ok Then ok = (b3D.Item("ESTADO") = "Liberado")
    Checar "liberar a rev B", ok
    ok = StPesquisar("T-100", "3D", doc)
    If ok Then ok = (doc.Item("REV") = "B")
    Checar "pesquisa passa a achar a rev B", ok
    Checar "rev A ficou Obsoleta", (SimEstado(a3D.Item("ID")) = "Obsoleto")

    ' 10. Esquema de revisao
    Checar "rev A -> B", (SimProximaRev("A") = "B")
    Checar "rev H -> J (pula I)", (SimProximaRev("H") = "J")
    Checar "rev N -> P (pula O)", (SimProximaRev("N") = "P")
    Checar "rev 01 -> 02", (SimProximaRev("01") = "02")
    Checar "rev Z esgota o esquema", (SimProximaRev("Z") = "")

    SimListar
    GoTo Resumo

Abortar:
    mFalhas = mFalhas + 1
    LogErro "TESTE", "teste abortado na linha seguinte ao ultimo PASSOU: " & Err.Description

Resumo:
    LogFim mOk & " passaram, " & mFalhas & " falharam"
    CfgRecarregar
    If Cfg("SEM_MSGBOX", "0") <> "1" Then
        MsgBox mOk & " passaram, " & mFalhas & " falharam." & vbCrLf & "Log: " & LogCaminho()
    End If
End Sub

Private Sub Checar(ByVal nome As String, ByVal condicao As Boolean)
    If condicao Then
        mOk = mOk + 1
        LogInfo "TESTE", "PASSOU  " & nome
    Else
        mFalhas = mFalhas + 1
        LogErro "TESTE", "FALHOU  " & nome & " | ultimo erro: " & StUltimoErro
    End If
End Sub

Private Sub CriarArquivoFicticio(ByVal caminho As String)
    Dim fso As Object, ts As Object, f As Object
    Set fso = CreateObject("Scripting.FileSystemObject")
    If fso.FileExists(caminho) Then
        Set f = fso.GetFile(caminho)
        f.Attributes = (f.Attributes And 39) And (Not 1)
    End If
    Set ts = fso.CreateTextFile(caminho, True)
    ts.Write "arquivo ficticio para teste do simulador"
    ts.Close
End Sub

Private Function SomenteLeitura(ByVal caminho As String) As Boolean
    Dim fso As Object
    Set fso = CreateObject("Scripting.FileSystemObject")
    If fso.FileExists(caminho) Then SomenteLeitura = ((fso.GetFile(caminho).Attributes And 1) = 1)
End Function
