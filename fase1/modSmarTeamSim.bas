Attribute VB_Name = "modSmarTeamSim"
Option Explicit
' ============================================================
' modSmarTeamSim - simulador do SmarTeam para desenvolver em casa
'
' Vault simulado: pasta SIM_VAULT (padrao C:\CicloPN\sim_vault)
'   files\         arquivos CATIA, nome PN_REV.extensao (ex.: PN1000_A.CATPart)
'   catalogo.csv   um documento por linha (separador ;)
'
' Regras reproduzidas do SmarTeam:
'   - Liberado e Checked-in sao somente leitura (atributo do arquivo).
'   - New Release so a partir da revisao Liberada mais recente,
'     e so se nao houver outra revisao em andamento do mesmo PN.
'   - Save As exige um PN novo que ainda nao exista; nasce na revisao inicial.
'   - Check-in so de Novo ou Checked-out. Desenho sem link para 3D e recusado.
'   - Descartar so de Novo/Checked-out; Checked-in so com SIM_ADMIN=1;
'     Liberado e Obsoleto nunca.
'   - Liberar (operacao de admin, usada nos testes) torna a revisao anterior
'     Obsoleta se SIM_OBSOLETAR_ANTERIOR=1.
' Falha forcada para testar rollback: SIM_FALHAR_EM=<operacao> no config.
' ============================================================

Private Const CAMPOS As String = "ID;PN;REV;TIPO;ESTADO;ARQUIVO;LINK3D;ATUALIZADO"

' ---------------- caminhos ----------------

Public Function SimPastaVault() As String
    Dim p As String
    p = Cfg("SIM_VAULT", PASTA_RAIZ & "\sim_vault")
    If Right$(p, 1) = "\" Then p = Left$(p, Len(p) - 1)
    SimPastaVault = p
End Function

Private Function SimArquivoCatalogo() As String
    SimArquivoCatalogo = SimPastaVault() & "\catalogo.csv"
End Function

Public Function SimCaminho(ByVal doc As Object) As String
    SimCaminho = SimPastaVault() & "\files\" & doc.Item("ARQUIVO")
End Function

' ---------------- consultas ----------------

Public Function SimPesquisar(ByVal pn As String, ByVal tipo As String, ByRef doc As Object) As Boolean
    Dim col As Collection, d As Object, melhor As Object, achouPN As Boolean
    If SimFalhaForcada("Pesquisar") Then Exit Function
    Set col = SimCarregar()
    For Each d In col
        If UCase$(d.Item("PN")) = UCase$(pn) And d.Item("TIPO") = tipo Then
            achouPN = True
            If d.Item("ESTADO") = "Liberado" Then
                If melhor Is Nothing Then
                    Set melhor = d
                ElseIf RevMaior(d.Item("REV"), melhor.Item("REV")) Then
                    Set melhor = d
                End If
            End If
        End If
    Next d
    If Not achouPN Then
        SimPesquisar = SimErro("Pesquisar", pn & " (" & tipo & ") nao existe")
        Exit Function
    End If
    If melhor Is Nothing Then
        SimPesquisar = SimErro("Pesquisar", pn & " (" & tipo & ") nao tem revisao Liberada")
        Exit Function
    End If
    Set doc = melhor
    LogInfo "SIM Pesquisar", pn & " (" & tipo & ") rev " & doc.Item("REV") & " Liberado, ID " & doc.Item("ID")
    SimPesquisar = True
End Function

Public Function SimAcharDesenho(ByVal doc3D As Object, ByRef doc2D As Object) As Boolean
    Dim col As Collection, d As Object, melhor As Object
    If SimFalhaForcada("AcharDesenho") Then Exit Function
    Set col = SimCarregar()
    For Each d In col
        If d.Item("TIPO") = "2D" And d.Item("LINK3D") = doc3D.Item("ID") And d.Item("ESTADO") = "Liberado" Then
            If melhor Is Nothing Then
                Set melhor = d
            ElseIf RevMaior(d.Item("REV"), melhor.Item("REV")) Then
                Set melhor = d
            End If
        End If
    Next d
    If melhor Is Nothing Then
        SimAcharDesenho = SimErro("AcharDesenho", "nenhum desenho Liberado ligado ao 3D ID " & doc3D.Item("ID") & " (" & doc3D.Item("PN") & ")")
        Exit Function
    End If
    Set doc2D = melhor
    LogInfo "SIM AcharDesenho", "3D ID " & doc3D.Item("ID") & " -> 2D ID " & doc2D.Item("ID") & " rev " & doc2D.Item("REV")
    SimAcharDesenho = True
End Function

Public Function SimRevisaoEmAndamento(ByVal pn As String, ByVal tipo As String, ByRef emAndamento As Boolean) As Boolean
    Dim col As Collection, d As Object
    Set col = SimCarregar()
    emAndamento = False
    For Each d In col
        If UCase$(d.Item("PN")) = UCase$(pn) And d.Item("TIPO") = tipo Then
            If EmTrabalho(d.Item("ESTADO")) Then emAndamento = True
        End If
    Next d
    SimRevisaoEmAndamento = True
End Function

Public Function SimExistePN(ByVal pn As String, ByVal tipo As String, ByRef existe As Boolean) As Boolean
    Dim col As Collection, d As Object
    Set col = SimCarregar()
    existe = False
    For Each d In col
        If UCase$(d.Item("PN")) = UCase$(pn) And d.Item("TIPO") = tipo Then existe = True
    Next d
    SimExistePN = True
End Function

Public Function SimEstado(ByVal id As String) As String
    Dim d As Object
    Set d = SimAcharPorId(SimCarregar(), id)
    If d Is Nothing Then SimEstado = "" Else SimEstado = d.Item("ESTADO")
End Function

' ---------------- abrir no CATIA ----------------

Public Function SimAbrir(ByVal doc As Object, ByRef catDoc As Object) As Boolean
    Dim caminho As String, i As Long, msg As String
    If SimFalhaForcada("Abrir") Then Exit Function
    caminho = SimCaminho(doc)
    If Not CreateObject("Scripting.FileSystemObject").FileExists(caminho) Then
        SimAbrir = SimErro("Abrir", "arquivo nao encontrado no vault: " & caminho)
        Exit Function
    End If
    ' Se ja estiver aberto, reaproveita.
    For i = 1 To CATIA.Documents.Count
        If LCase$(CATIA.Documents.Item(i).FullName) = LCase$(caminho) Then
            Set catDoc = CATIA.Documents.Item(i)
            LogInfo "SIM Abrir", doc.Item("PN") & " rev " & doc.Item("REV") & " ja estava aberto"
            SimAbrir = True
            Exit Function
        End If
    Next i
    On Error Resume Next
    Set catDoc = CATIA.Documents.Open(caminho)
    If Err.Number <> 0 Then
        msg = Err.Description
        On Error GoTo 0
        SimAbrir = SimErro("Abrir", "CATIA nao abriu " & caminho & ": " & msg)
        Exit Function
    End If
    On Error GoTo 0
    LogInfo "SIM Abrir", doc.Item("PN") & " rev " & doc.Item("REV") & " (" & doc.Item("ESTADO") & ") " & caminho
    SimAbrir = True
End Function

' ---------------- operacoes que alteram o vault ----------------

Public Function SimSaveAs(ByVal doc As Object, ByVal novoPN As String, ByRef novoDoc As Object) As Boolean
    Dim col As Collection, d As Object, orig As Object, fso As Object
    Dim rev As String, nomeArq As String, destino As String
    On Error GoTo Falha
    If SimFalhaForcada("SaveAs") Then Exit Function
    If Not SimPnValido(novoPN) Then
        SimSaveAs = SimErro("SaveAs", "PN invalido: [" & novoPN & "] (use letras, numeros, - _ .)")
        Exit Function
    End If
    Set col = SimCarregar()
    Set orig = SimAcharPorId(col, doc.Item("ID"))
    If orig Is Nothing Then
        SimSaveAs = SimErro("SaveAs", "documento ID " & doc.Item("ID") & " nao existe")
        Exit Function
    End If
    For Each d In col
        If UCase$(d.Item("PN")) = UCase$(novoPN) And d.Item("TIPO") = orig.Item("TIPO") Then
            SimSaveAs = SimErro("SaveAs", "PN " & novoPN & " (" & orig.Item("TIPO") & ") ja existe")
            Exit Function
        End If
    Next d
    Set fso = CreateObject("Scripting.FileSystemObject")
    If Not fso.FileExists(SimCaminho(orig)) Then
        SimSaveAs = SimErro("SaveAs", "arquivo de origem nao encontrado: " & SimCaminho(orig))
        Exit Function
    End If
    rev = Cfg("SIM_REV_INICIAL", "A")
    nomeArq = novoPN & "_" & rev & "." & fso.GetExtensionName(orig.Item("ARQUIVO"))
    destino = SimPastaVault() & "\files\" & nomeArq
    If fso.FileExists(destino) Then
        SimSaveAs = SimErro("SaveAs", "arquivo ja existe no vault: " & destino)
        Exit Function
    End If
    fso.CopyFile SimCaminho(orig), destino, False
    SimSomenteLeitura destino, False        ' a copia herda o somente leitura do Liberado
    Set d = NovoRegistro(SimProximoId(col), novoPN, rev, orig.Item("TIPO"), "Novo", nomeArq, orig.Item("LINK3D"))
    col.Add d
    SimSalvar col
    Set novoDoc = d
    LogInfo "SIM SaveAs", orig.Item("PN") & " rev " & orig.Item("REV") & " (" & orig.Item("TIPO") & ") -> " & novoPN & " rev " & rev & " Novo, ID " & d.Item("ID")
    SimSaveAs = True
    Exit Function
Falha:
    SimSaveAs = SimErro("SaveAs", "erro inesperado: " & Err.Description)
End Function

Public Function SimNewRelease(ByVal doc As Object, ByRef novoDoc As Object) As Boolean
    Dim col As Collection, d As Object, orig As Object, fso As Object
    Dim rev As String, nomeArq As String, destino As String
    On Error GoTo Falha
    If SimFalhaForcada("NewRelease") Then Exit Function
    Set col = SimCarregar()
    Set orig = SimAcharPorId(col, doc.Item("ID"))
    If orig Is Nothing Then
        SimNewRelease = SimErro("NewRelease", "documento ID " & doc.Item("ID") & " nao existe")
        Exit Function
    End If
    If orig.Item("ESTADO") <> "Liberado" Then
        SimNewRelease = SimErro("NewRelease", "so e permitido a partir de Liberado; estado atual: " & orig.Item("ESTADO"))
        Exit Function
    End If
    For Each d In col
        If UCase$(d.Item("PN")) = UCase$(orig.Item("PN")) And d.Item("TIPO") = orig.Item("TIPO") Then
            If EmTrabalho(d.Item("ESTADO")) Then
                SimNewRelease = SimErro("NewRelease", "ja existe revisao em andamento: rev " & d.Item("REV") & " (" & d.Item("ESTADO") & ")")
                Exit Function
            End If
            If RevMaior(d.Item("REV"), orig.Item("REV")) Then
                SimNewRelease = SimErro("NewRelease", "rev " & orig.Item("REV") & " nao e a mais recente (existe rev " & d.Item("REV") & ")")
                Exit Function
            End If
        End If
    Next d
    rev = SimProximaRev(orig.Item("REV"))
    If rev = "" Then
        SimNewRelease = SimErro("NewRelease", "esquema de revisao esgotado depois da rev " & orig.Item("REV"))
        Exit Function
    End If
    Set fso = CreateObject("Scripting.FileSystemObject")
    nomeArq = orig.Item("PN") & "_" & rev & "." & fso.GetExtensionName(orig.Item("ARQUIVO"))
    destino = SimPastaVault() & "\files\" & nomeArq
    If fso.FileExists(destino) Then
        SimNewRelease = SimErro("NewRelease", "arquivo ja existe no vault: " & destino)
        Exit Function
    End If
    fso.CopyFile SimCaminho(orig), destino, False
    SimSomenteLeitura destino, False
    Set d = NovoRegistro(SimProximoId(col), orig.Item("PN"), rev, orig.Item("TIPO"), "Novo", nomeArq, orig.Item("LINK3D"))
    col.Add d
    SimSalvar col
    Set novoDoc = d
    LogInfo "SIM NewRelease", orig.Item("PN") & " (" & orig.Item("TIPO") & ") rev " & orig.Item("REV") & " -> rev " & rev & " Novo, ID " & d.Item("ID")
    SimNewRelease = True
    Exit Function
Falha:
    SimNewRelease = SimErro("NewRelease", "erro inesperado: " & Err.Description)
End Function

Public Function SimCheckIn(ByRef doc As Object, Optional ByVal link3D As String = "") As Boolean
    Dim col As Collection, reg As Object, alvo As Object, fso As Object
    On Error GoTo Falha
    If SimFalhaForcada("CheckIn") Then Exit Function
    Set col = SimCarregar()
    Set reg = SimAcharPorId(col, doc.Item("ID"))
    If reg Is Nothing Then
        SimCheckIn = SimErro("CheckIn", "documento ID " & doc.Item("ID") & " nao existe")
        Exit Function
    End If
    If reg.Item("ESTADO") <> "Novo" And reg.Item("ESTADO") <> "Checked-out" Then
        SimCheckIn = SimErro("CheckIn", "check-in so de Novo ou Checked-out; estado atual: " & reg.Item("ESTADO"))
        Exit Function
    End If
    Set fso = CreateObject("Scripting.FileSystemObject")
    If Not fso.FileExists(SimCaminho(reg)) Then
        SimCheckIn = SimErro("CheckIn", "arquivo nao encontrado: " & SimCaminho(reg))
        Exit Function
    End If
    If link3D <> "" Then
        Set alvo = SimAcharPorId(col, link3D)
        If alvo Is Nothing Then
            SimCheckIn = SimErro("CheckIn", "link para 3D ID " & link3D & " que nao existe")
            Exit Function
        End If
        If alvo.Item("TIPO") <> "3D" Then
            SimCheckIn = SimErro("CheckIn", "ID " & link3D & " nao e um 3D")
            Exit Function
        End If
        reg.Item("LINK3D") = link3D
    End If
    If reg.Item("TIPO") = "2D" And reg.Item("LINK3D") = "" Then
        SimCheckIn = SimErro("CheckIn", "desenho sem link para um 3D")
        Exit Function
    End If
    reg.Item("ESTADO") = "Checked-in"
    reg.Item("ATUALIZADO") = Format$(Now, "yyyy-mm-dd hh:nn:ss")
    SimSalvar col
    SimSomenteLeitura SimCaminho(reg), True
    Set doc = reg
    LogInfo "SIM CheckIn", reg.Item("PN") & " rev " & reg.Item("REV") & " (" & reg.Item("TIPO") & ") Checked-in, link3D=" & reg.Item("LINK3D")
    SimCheckIn = True
    Exit Function
Falha:
    SimCheckIn = SimErro("CheckIn", "erro inesperado: " & Err.Description)
End Function

Public Function SimDescartar(ByRef doc As Object) As Boolean
    Dim col As Collection, reg As Object, fso As Object, i As Long, idx As Long
    Dim estado As String, caminho As String, msg As String, resumo As String
    On Error GoTo Falha
    If SimFalhaForcada("Descartar") Then Exit Function
    Set col = SimCarregar()
    For i = 1 To col.Count
        If col.Item(i).Item("ID") = doc.Item("ID") Then
            idx = i
            Exit For
        End If
    Next i
    If idx = 0 Then
        SimDescartar = SimErro("Descartar", "documento ID " & doc.Item("ID") & " nao existe")
        Exit Function
    End If
    Set reg = col.Item(idx)
    estado = reg.Item("ESTADO")
    If estado = "Liberado" Or estado = "Obsoleto" Then
        SimDescartar = SimErro("Descartar", "documento " & estado & " nunca e descartado")
        Exit Function
    End If
    If estado = "Checked-in" And Cfg("SIM_ADMIN", "0") <> "1" Then
        SimDescartar = SimErro("Descartar", "descartar documento Checked-in exige o admin (SIM_ADMIN=1)")
        Exit Function
    End If
    Set fso = CreateObject("Scripting.FileSystemObject")
    caminho = SimCaminho(reg)
    If fso.FileExists(caminho) Then
        SimSomenteLeitura caminho, False
        On Error Resume Next
        fso.DeleteFile caminho, True
        If Err.Number <> 0 Then
            msg = Err.Description
            On Error GoTo 0
            SimDescartar = SimErro("Descartar", "nao consegui apagar " & caminho & " (feche o arquivo no CATIA): " & msg)
            Exit Function
        End If
        On Error GoTo Falha
    End If
    resumo = reg.Item("PN") & " rev " & reg.Item("REV") & " (" & reg.Item("TIPO") & ", " & estado & ")"
    col.Remove idx
    SimSalvar col
    Set doc = Nothing
    LogInfo "SIM Descartar", resumo & " descartado"
    SimDescartar = True
    Exit Function
Falha:
    SimDescartar = SimErro("Descartar", "erro inesperado: " & Err.Description)
End Function

' ---------------- operacoes de admin (preparar cenarios e testes) ----------------

' Registra um arquivo no vault. Se o arquivo ja estiver em files\ com o nome
' PN_REV.ext, registra no lugar; senao copia para la.
Public Function SimRegistrar(ByVal arquivoOrigem As String, ByVal pn As String, ByVal rev As String, _
                             ByVal tipo As String, ByVal estado As String, ByVal link3D As String, _
                             ByRef doc As Object) As Boolean
    Dim fso As Object, col As Collection, d As Object, nomeArq As String, destino As String
    On Error GoTo Falha
    If Not SimPnValido(pn) Then
        SimRegistrar = SimErro("Registrar", "PN invalido: [" & pn & "]")
        Exit Function
    End If
    Set fso = CreateObject("Scripting.FileSystemObject")
    If Not fso.FileExists(arquivoOrigem) Then
        SimRegistrar = SimErro("Registrar", "arquivo nao encontrado: " & arquivoOrigem)
        Exit Function
    End If
    Set col = SimCarregar()
    For Each d In col
        If UCase$(d.Item("PN")) = UCase$(pn) And d.Item("REV") = rev And d.Item("TIPO") = tipo Then
            SimRegistrar = SimErro("Registrar", "ja existe " & pn & " rev " & rev & " (" & tipo & ")")
            Exit Function
        End If
    Next d
    nomeArq = pn & "_" & rev & "." & fso.GetExtensionName(arquivoOrigem)
    destino = SimPastaVault() & "\files\" & nomeArq
    If LCase$(fso.GetAbsolutePathName(arquivoOrigem)) <> LCase$(fso.GetAbsolutePathName(destino)) Then
        If fso.FileExists(destino) Then
            SimRegistrar = SimErro("Registrar", "arquivo ja existe no vault: " & destino)
            Exit Function
        End If
        fso.CopyFile arquivoOrigem, destino, False
    End If
    Set d = NovoRegistro(SimProximoId(col), pn, rev, tipo, estado, nomeArq, link3D)
    col.Add d
    SimSalvar col
    SimSomenteLeitura destino, (estado <> "Novo" And estado <> "Checked-out")
    Set doc = d
    LogInfo "SIM Registrar", pn & " rev " & rev & " (" & tipo & ") " & estado & ", ID " & d.Item("ID")
    SimRegistrar = True
    Exit Function
Falha:
    SimRegistrar = SimErro("Registrar", "erro inesperado: " & Err.Description)
End Function

' Libera uma revisao Checked-in (no real, isso e o fluxo de aprovacao).
Public Function SimLiberar(ByRef doc As Object) As Boolean
    Dim col As Collection, reg As Object, d As Object
    On Error GoTo Falha
    Set col = SimCarregar()
    Set reg = SimAcharPorId(col, doc.Item("ID"))
    If reg Is Nothing Then
        SimLiberar = SimErro("Liberar", "documento ID " & doc.Item("ID") & " nao existe")
        Exit Function
    End If
    If reg.Item("ESTADO") <> "Checked-in" Then
        SimLiberar = SimErro("Liberar", "so libera Checked-in; estado atual: " & reg.Item("ESTADO"))
        Exit Function
    End If
    If Cfg("SIM_OBSOLETAR_ANTERIOR", "1") = "1" Then
        For Each d In col
            If UCase$(d.Item("PN")) = UCase$(reg.Item("PN")) And d.Item("TIPO") = reg.Item("TIPO") _
               And d.Item("ESTADO") = "Liberado" Then
                d.Item("ESTADO") = "Obsoleto"
                d.Item("ATUALIZADO") = Format$(Now, "yyyy-mm-dd hh:nn:ss")
                LogInfo "SIM Liberar", d.Item("PN") & " rev " & d.Item("REV") & " (" & d.Item("TIPO") & ") -> Obsoleto"
            End If
        Next d
    End If
    reg.Item("ESTADO") = "Liberado"
    reg.Item("ATUALIZADO") = Format$(Now, "yyyy-mm-dd hh:nn:ss")
    SimSalvar col
    SimSomenteLeitura SimCaminho(reg), True
    Set doc = reg
    LogInfo "SIM Liberar", reg.Item("PN") & " rev " & reg.Item("REV") & " (" & reg.Item("TIPO") & ") Liberado"
    SimLiberar = True
    Exit Function
Falha:
    SimLiberar = SimErro("Liberar", "erro inesperado: " & Err.Description)
End Function

' Escreve o catalogo inteiro no log.
Public Sub SimListar()
    Dim d As Object, n As Long
    For Each d In SimCarregar()
        LogInfo "SIM Catalogo", "ID " & d.Item("ID") & " | " & d.Item("PN") & " | rev " & d.Item("REV") & " | " & _
                d.Item("TIPO") & " | " & d.Item("ESTADO") & " | " & d.Item("ARQUIVO") & " | link3D=" & d.Item("LINK3D")
        n = n + 1
    Next d
    LogInfo "SIM Catalogo", n & " documento(s)"
End Sub

' Apaga o vault simulado inteiro. Por seguranca, so pastas com "sim_vault" no nome.
Public Function SimZerar() As Boolean
    Dim fso As Object, p As String
    On Error GoTo Falha
    p = SimPastaVault()
    If InStr(1, LCase$(p), "sim_vault", vbBinaryCompare) = 0 Then
        SimZerar = SimErro("Zerar", "por seguranca so apago pastas com sim_vault no nome: " & p)
        Exit Function
    End If
    Set fso = CreateObject("Scripting.FileSystemObject")
    If fso.FolderExists(p) Then fso.DeleteFolder p, True
    GarantirPasta p & "\files"
    LogInfo "SIM Zerar", p
    SimZerar = True
    Exit Function
Falha:
    SimZerar = SimErro("Zerar", "erro inesperado (algum arquivo aberto no CATIA?): " & Err.Description)
End Function

' Macro: registra no vault o cenario descrito no config (CENARIO_PN, CENARIO_REV).
' Antes, salve no CATIA a peca e o desenho dentro de <SIM_VAULT>\files com os
' nomes PN_REV.CATPart e PN_REV.CATDrawing (o desenho feito a partir dessa peca).
Public Sub SimCriarCenario()
    Dim pn As String, rev As String, p3 As String, p2 As String, d3 As Object, d2 As Object, fso As Object
    LogInicio "Criar cenario no vault simulado"
    pn = Cfg("CENARIO_PN", "")
    rev = Cfg("CENARIO_REV", "A")
    Set fso = CreateObject("Scripting.FileSystemObject")
    GarantirPasta SimPastaVault() & "\files"
    p3 = SimPastaVault() & "\files\" & pn & "_" & rev & ".CATPart"
    p2 = SimPastaVault() & "\files\" & pn & "_" & rev & ".CATDrawing"
    If SimRegistrar(p3, pn, rev, "3D", "Liberado", "", d3) Then
        If fso.FileExists(p2) Then
            SimRegistrar p2, pn, rev, "2D", "Liberado", d3.Item("ID"), d2
        Else
            LogInfo "SIM Cenario", "sem desenho " & p2 & " (opcional)"
        End If
    End If
    SimListar
    LogFim "fim da criacao do cenario"
    If Cfg("SEM_MSGBOX", "0") <> "1" Then MsgBox "Cenario processado. Log: " & LogCaminho()
End Sub

' ---------------- regras de revisao ----------------

' A -> B (pulando as letras de SIM_REV_PULAR), 01 -> 02. Z devolve "" (esgotou).
Public Function SimProximaRev(ByVal rev As String) As String
    Dim pular As String, c As String
    If Len(rev) = 0 Then
        SimProximaRev = Cfg("SIM_REV_INICIAL", "A")
        Exit Function
    End If
    If IsNumeric(rev) Then
        SimProximaRev = Format$(CLng(rev) + 1, String$(Len(rev), "0"))
        Exit Function
    End If
    pular = UCase$(Cfg("SIM_REV_PULAR", "IO"))
    c = UCase$(Right$(rev, 1))
    Do
        If c >= "Z" Then
            SimProximaRev = ""
            Exit Function
        End If
        c = Chr$(Asc(c) + 1)
    Loop While InStr(pular, c) > 0
    SimProximaRev = Left$(rev, Len(rev) - 1) & c
End Function

Private Function RevMaior(ByVal a As String, ByVal b As String) As Boolean
    If Len(a) <> Len(b) Then
        RevMaior = (Len(a) > Len(b))
    Else
        RevMaior = (UCase$(a) > UCase$(b))
    End If
End Function

Private Function EmTrabalho(ByVal estado As String) As Boolean
    EmTrabalho = (estado = "Novo" Or estado = "Checked-in" Or estado = "Checked-out")
End Function

' ---------------- apoio interno ----------------

Private Function SimCarregar() As Collection
    Dim col As New Collection, fso As Object, ts As Object, linha As String
    Dim nomes() As String, valores() As String, i As Long, d As Object
    Set fso = CreateObject("Scripting.FileSystemObject")
    GarantirPasta SimPastaVault() & "\files"
    If fso.FileExists(SimArquivoCatalogo()) Then
        nomes = Split(CAMPOS, ";")
        Set ts = fso.OpenTextFile(SimArquivoCatalogo(), 1)
        If Not ts.AtEndOfStream Then ts.ReadLine   ' cabecalho
        Do While Not ts.AtEndOfStream
            linha = ts.ReadLine
            If Len(Trim$(linha)) > 0 Then
                valores = Split(linha, ";")
                Set d = CreateObject("Scripting.Dictionary")
                For i = 0 To UBound(nomes)
                    If i <= UBound(valores) Then
                        d.Item(nomes(i)) = valores(i)
                    Else
                        d.Item(nomes(i)) = ""
                    End If
                Next i
                col.Add d
            End If
        Loop
        ts.Close
    End If
    Set SimCarregar = col
End Function

Private Sub SimSalvar(ByVal col As Collection)
    Dim fso As Object, ts As Object, d As Object, nomes() As String, i As Long, linha As String
    Set fso = CreateObject("Scripting.FileSystemObject")
    nomes = Split(CAMPOS, ";")
    Set ts = fso.CreateTextFile(SimArquivoCatalogo(), True)
    ts.WriteLine CAMPOS
    For Each d In col
        linha = ""
        For i = 0 To UBound(nomes)
            If i > 0 Then linha = linha & ";"
            linha = linha & d.Item(nomes(i))
        Next i
        ts.WriteLine linha
    Next d
    ts.Close
End Sub

Private Function SimAcharPorId(ByVal col As Collection, ByVal id As String) As Object
    Dim d As Object
    For Each d In col
        If d.Item("ID") = id Then
            Set SimAcharPorId = d
            Exit Function
        End If
    Next d
    Set SimAcharPorId = Nothing
End Function

Private Function SimProximoId(ByVal col As Collection) As String
    Dim d As Object, m As Long
    For Each d In col
        If CLng(d.Item("ID")) > m Then m = CLng(d.Item("ID"))
    Next d
    SimProximoId = CStr(m + 1)
End Function

Private Function NovoRegistro(ByVal id As String, ByVal pn As String, ByVal rev As String, ByVal tipo As String, _
                              ByVal estado As String, ByVal arquivo As String, ByVal link3D As String) As Object
    Dim d As Object
    Set d = CreateObject("Scripting.Dictionary")
    d.Item("ID") = id
    d.Item("PN") = pn
    d.Item("REV") = rev
    d.Item("TIPO") = tipo
    d.Item("ESTADO") = estado
    d.Item("ARQUIVO") = arquivo
    d.Item("LINK3D") = link3D
    d.Item("ATUALIZADO") = Format$(Now, "yyyy-mm-dd hh:nn:ss")
    Set NovoRegistro = d
End Function

Private Function SimPnValido(ByVal pn As String) As Boolean
    Dim i As Long, ch As String
    If Len(pn) = 0 Or Len(pn) > 60 Then Exit Function
    For i = 1 To Len(pn)
        ch = Mid$(pn, i, 1)
        If Not (ch Like "[A-Za-z0-9]" Or ch = "-" Or ch = "_" Or ch = ".") Then Exit Function
    Next i
    SimPnValido = True
End Function

Private Sub SimSomenteLeitura(ByVal caminho As String, ByVal ligar As Boolean)
    Dim fso As Object, f As Object
    Set fso = CreateObject("Scripting.FileSystemObject")
    If Not fso.FileExists(caminho) Then Exit Sub
    Set f = fso.GetFile(caminho)
    If ligar Then
        f.Attributes = (f.Attributes And 39) Or 1      ' 39 = so os bits gravaveis
    Else
        f.Attributes = (f.Attributes And 39) And (Not 1)
    End If
End Sub

Private Function SimFalhaForcada(ByVal op As String) As Boolean
    If UCase$(Cfg("SIM_FALHAR_EM", "")) = UCase$(op) Then
        StUltimoErro = op & ": falha forcada pelo config (SIM_FALHAR_EM)"
        LogErro "SIM " & op, "falha forcada pelo config (SIM_FALHAR_EM)"
        SimFalhaForcada = True
    End If
End Function

Private Function SimErro(ByVal op As String, ByVal msg As String) As Boolean
    StUltimoErro = op & ": " & msg
    LogErro "SIM " & op, msg
    SimErro = False
End Function
