Attribute VB_Name = "modLog"
Option Explicit
' ============================================================
' modLog - registro de cada passo em C:\CicloPN\logs
' Um arquivo por execucao: CicloPN_AAAAMMDD_HHMMSS.txt
' Formato da linha: hora | passo | texto
' Sem acentos nas mensagens, para o arquivo abrir certo em qualquer editor.
' ============================================================

Private mArquivo As String

Public Sub LogInicio(ByVal titulo As String)
    Dim pasta As String
    pasta = PASTA_RAIZ & "\logs"
    GarantirPasta pasta
    mArquivo = pasta & "\CicloPN_" & Format$(Now, "yyyymmdd_hhnnss") & ".txt"
    LogEscrever "INICIO", titulo
End Sub

Public Sub LogInfo(ByVal passo As String, ByVal texto As String)
    LogEscrever passo, texto
End Sub

Public Sub LogErro(ByVal passo As String, ByVal texto As String)
    LogEscrever passo, "ERRO: " & texto
End Sub

Public Sub LogFim(ByVal resultado As String)
    LogEscrever "FIM", resultado
End Sub

Public Function LogCaminho() As String
    LogCaminho = mArquivo
End Function

Private Sub LogEscrever(ByVal passo As String, ByVal texto As String)
    Dim fso As Object, ts As Object
    If mArquivo = "" Then LogInicio "(execucao sem titulo)"
    Set fso = CreateObject("Scripting.FileSystemObject")
    Set ts = fso.OpenTextFile(mArquivo, 8, True)   ' 8 = acrescentar no fim
    ts.WriteLine Format$(Now, "hh:nn:ss") & " | " & passo & " | " & texto
    ts.Close
End Sub

' Cria a pasta e as pastas-mae que faltarem.
Public Sub GarantirPasta(ByVal pasta As String)
    Dim fso As Object, mae As String
    Set fso = CreateObject("Scripting.FileSystemObject")
    If Right$(pasta, 1) = "\" Then pasta = Left$(pasta, Len(pasta) - 1)
    If fso.FolderExists(pasta) Then Exit Sub
    mae = fso.GetParentFolderName(pasta)
    If Len(mae) > 0 Then
        If Not fso.FolderExists(mae) Then GarantirPasta mae
    End If
    fso.CreateFolder pasta
End Sub
