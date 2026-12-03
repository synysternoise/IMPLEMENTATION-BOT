@echo off
rem Abre a janela do lote do Ciclo de PN (python -m ciclopn janela).
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" -m ciclopn janela
) else (
    start "" pythonw -m ciclopn janela
)
