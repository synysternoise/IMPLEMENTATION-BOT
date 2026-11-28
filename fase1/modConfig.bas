Attribute VB_Name = "modConfig"
Option Explicit
' ============================================================
' modConfig - configuracao do Ciclo de PN
' Le C:\CicloPN\config.txt no formato chave=valor.
' Linhas que comecam com # ou ' sao comentarios.
' Nenhum valor fixo deve ficar fora deste modulo e do config.txt.
' ============================================================

' Pasta raiz do projeto. Trocar aqui, num so lugar, se precisar.
Public Const PASTA_RAIZ As String = "C:\CicloPN"

Private mCfg As Object   ' Scripting.Dictionary com as chaves em MAIUSCULO

Public Function CfgArquivo() As String
    CfgArquivo = PASTA_RAIZ & "\config.txt"
End Function

' Le um valor do config. Se a chave nao existir, devolve o padrao.
Public Function Cfg(ByVal chave As String, Optional ByVal padrao As String = "") As String
    If mCfg Is Nothing Then CfgCarregar
    chave = UCase$(Trim$(chave))
    If mCfg.Exists(chave) Then
        Cfg = mCfg.Item(chave)
    Else
        Cfg = padrao
    End If
End Function

' Muda um valor so na memoria (usado pelos testes). Nao grava no arquivo.
Public Sub CfgDefinir(ByVal chave As String, ByVal valor As String)
    If mCfg Is Nothing Then CfgCarregar
    mCfg.Item(UCase$(Trim$(chave))) = valor
End Sub

' Descarta o que esta em memoria; a proxima leitura rele o arquivo.
Public Sub CfgRecarregar()
    Set mCfg = Nothing
End Sub

Private Sub CfgCarregar()
    Dim fso As Object, ts As Object, linha As String, p As Long
    Set mCfg = CreateObject("Scripting.Dictionary")
    Set fso = CreateObject("Scripting.FileSystemObject")
    If Not fso.FileExists(CfgArquivo()) Then Exit Sub
    Set ts = fso.OpenTextFile(CfgArquivo(), 1)
    Do While Not ts.AtEndOfStream
        linha = Trim$(ts.ReadLine)
        If Len(linha) > 0 Then
            If Left$(linha, 1) <> "#" And Left$(linha, 1) <> "'" Then
                p = InStr(linha, "=")
                If p > 1 Then
                    mCfg.Item(UCase$(Trim$(Left$(linha, p - 1)))) = Trim$(Mid$(linha, p + 1))
                End If
            End If
        End If
    Loop
    ts.Close
End Sub
