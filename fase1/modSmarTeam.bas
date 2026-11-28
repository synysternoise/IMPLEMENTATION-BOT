Attribute VB_Name = "modSmarTeam"
Option Explicit
' ============================================================
' modSmarTeam - fachada do SmarTeam
' O resto do codigo chama SO estas funcoes. Elas decidem pelo config:
'   MODO=SIMULADO -> modSmarTeamSim (casa, sem servidor)
'   MODO=REAL     -> SmarTeam de verdade (implementado depois da Fase 0)
' Toda funcao devolve True quando deu certo. Em caso de erro devolve False
' e o motivo fica em StUltimoErro (e no log).
' Um documento e um Scripting.Dictionary com as chaves:
'   ID, PN, REV, TIPO (3D ou 2D), ESTADO, ARQUIVO, LINK3D, ATUALIZADO
' ============================================================

Public StUltimoErro As String

Private Function Simulado() As Boolean
    ' Padrao seguro: sem config, fica no simulado e nunca toca o servidor real.
    Simulado = (UCase$(Cfg("MODO", "SIMULADO")) = "SIMULADO")
End Function

Private Function SemReal(ByVal op As String) As Boolean
    StUltimoErro = op & ": MODO=REAL ainda nao implementado (depende da Fase 0)"
    LogErro "SmarTeam", StUltimoErro
    SemReal = False
End Function

' Revisao Liberada mais recente do PN.
Public Function StPesquisar(ByVal pn As String, ByVal tipo As String, ByRef doc As Object) As Boolean
    StUltimoErro = ""
    If Simulado() Then StPesquisar = SimPesquisar(pn, tipo, doc) Else StPesquisar = SemReal("Pesquisar")
End Function

' Desenho Liberado mais recente ligado ao 3D.
Public Function StAcharDesenho(ByVal doc3D As Object, ByRef doc2D As Object) As Boolean
    StUltimoErro = ""
    If Simulado() Then StAcharDesenho = SimAcharDesenho(doc3D, doc2D) Else StAcharDesenho = SemReal("AcharDesenho")
End Function

' emAndamento = True se ja existe revisao do PN que ainda nao foi liberada.
Public Function StRevisaoEmAndamento(ByVal pn As String, ByVal tipo As String, ByRef emAndamento As Boolean) As Boolean
    StUltimoErro = ""
    If Simulado() Then StRevisaoEmAndamento = SimRevisaoEmAndamento(pn, tipo, emAndamento) Else StRevisaoEmAndamento = SemReal("RevisaoEmAndamento")
End Function

' existe = True se o PN ja existe (qualquer revisao e estado).
Public Function StExistePN(ByVal pn As String, ByVal tipo As String, ByRef existe As Boolean) As Boolean
    StUltimoErro = ""
    If Simulado() Then StExistePN = SimExistePN(pn, tipo, existe) Else StExistePN = SemReal("ExistePN")
End Function

' Abre o documento no CATIA. catDoc recebe o Document do CATIA.
Public Function StAbrir(ByVal doc As Object, ByRef catDoc As Object) As Boolean
    StUltimoErro = ""
    If Simulado() Then StAbrir = SimAbrir(doc, catDoc) Else StAbrir = SemReal("Abrir")
End Function

' Reidentificacao: copia com PN novo. novoDoc nasce no estado Novo.
Public Function StSaveAs(ByVal doc As Object, ByVal novoPN As String, ByRef novoDoc As Object) As Boolean
    StUltimoErro = ""
    If Simulado() Then StSaveAs = SimSaveAs(doc, novoPN, novoDoc) Else StSaveAs = SemReal("SaveAs")
End Function

' Revisao: revisao seguinte do mesmo PN, a partir de um Liberado.
Public Function StNewRelease(ByVal doc As Object, ByRef novoDoc As Object) As Boolean
    StUltimoErro = ""
    If Simulado() Then StNewRelease = SimNewRelease(doc, novoDoc) Else StNewRelease = SemReal("NewRelease")
End Function

' Check-in. Para desenho, link3D = ID do 3D para onde ele deve apontar.
' doc volta atualizado (estado novo).
Public Function StCheckIn(ByRef doc As Object, Optional ByVal link3D As String = "") As Boolean
    StUltimoErro = ""
    If Simulado() Then StCheckIn = SimCheckIn(doc, link3D) Else StCheckIn = SemReal("CheckIn")
End Function

' Descarta o que foi criado e ainda nao subiu (freio de emergencia do rollback).
' Se der certo, doc volta Nothing.
Public Function StDescartar(ByRef doc As Object) As Boolean
    StUltimoErro = ""
    If Simulado() Then StDescartar = SimDescartar(doc) Else StDescartar = SemReal("Descartar")
End Function

' Caminho do arquivo do documento no disco.
Public Function StCaminho(ByVal doc As Object) As String
    If Simulado() Then StCaminho = SimCaminho(doc) Else StCaminho = ""
End Function
