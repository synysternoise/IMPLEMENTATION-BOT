' teste01_progids.vbs - lista componentes COM do SmarTeam/CATIA
' So le o registro do Windows. Nao altera nada.
' Uso: salvar numa pasta sua e dar dois cliques.
Option Explicit
Const HKCR = &H80000000
Dim reg, keys, k, lk, fso, saida, f, n
Set reg = GetObject("winmgmts:{impersonationLevel=impersonate}!\\.\root\default:StdRegProv")
reg.EnumKey HKCR, "", keys
Set fso = CreateObject("Scripting.FileSystemObject")
saida = fso.GetParentFolderName(WScript.ScriptFullName) & "\teste01_resultado.txt"
Set f = fso.CreateTextFile(saida, True)
n = 0
For Each k In keys
    lk = LCase(k)
    If InStr(lk, "smar") > 0 Or Left(lk, 2) = "sm" Or Left(lk, 3) = "cai" Or InStr(lk, "catia") > 0 Then
        f.WriteLine k
        n = n + 1
    End If
Next
f.Close
MsgBox n & " entradas encontradas." & vbCrLf & "Resultado em: " & saida
