' rodar_macro.vbs - roda uma macro do projeto VBA CicloPN.catvba no CATIA aberto
' e mostra no terminal o log mais recente de C:\CicloPN\logs.
'
' Uso:  cscript //nologo ferramentas\rodar_macro.vbs <Modulo> <Macro>
' Ex.:  cscript //nologo ferramentas\rodar_macro.vbs modTesteSim TesteSimulador
'
' Requisitos:
'   - CATIA aberto.
'   - SEM_MSGBOX=1 em C:\CicloPN\config.txt (uma MsgBox trava a execucao sem ninguem olhando).
' Codigos de saida: 0 ok, 2 uso errado, 3 CATIA fechado, 4 erro ao executar.
Option Explicit

Const CATVBA = "C:\CicloPN\CicloPN.catvba"
Const PASTA_LOGS = "C:\CicloPN\logs"
Const LIB_VBA = 2   ' catScriptLibraryTypeVBAProject

Dim args, catia, modulo, macro, inicio, fso, f, recente, ts

Set args = WScript.Arguments
If args.Count < 2 Then
    WScript.Echo "Uso: cscript //nologo rodar_macro.vbs <Modulo> <Macro>"
    WScript.Quit 2
End If
modulo = args(0)
macro = args(1)

Set catia = Nothing
On Error Resume Next
Set catia = GetObject(, "CATIA.Application")
If Err.Number <> 0 Or catia Is Nothing Then
    WScript.Echo "ERRO: CATIA nao esta aberto (" & Err.Description & ")"
    WScript.Quit 3
End If
Err.Clear

inicio = Now
catia.SystemService.ExecuteScript CATVBA, LIB_VBA, modulo, macro, Array()
If Err.Number <> 0 Then
    WScript.Echo "ERRO ao executar " & modulo & "." & macro & ": " & Err.Number & " - " & Err.Description
    WScript.Quit 4
End If
On Error GoTo 0

WScript.Echo "OK: " & modulo & "." & macro & " executada em " & DateDiff("s", inicio, Now) & " s"

' Mostra o log mais recente.
Set fso = CreateObject("Scripting.FileSystemObject")
Set recente = Nothing
If fso.FolderExists(PASTA_LOGS) Then
    For Each f In fso.GetFolder(PASTA_LOGS).Files
        If recente Is Nothing Then
            Set recente = f
        ElseIf f.DateLastModified > recente.DateLastModified Then
            Set recente = f
        End If
    Next
End If
If recente Is Nothing Then
    WScript.Echo "(nenhum log encontrado em " & PASTA_LOGS & ")"
Else
    WScript.Echo "----- " & recente.Path & " -----"
    Set ts = recente.OpenAsTextStream(1)
    If Not ts.AtEndOfStream Then WScript.Echo ts.ReadAll
    ts.Close
End If
WScript.Quit 0
