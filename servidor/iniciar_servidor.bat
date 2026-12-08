@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1

if not exist ".venv\Scripts\python.exe" (
  echo Primeira execucao: preparando o ambiente, aguarde...
  python -m venv .venv || goto erro
)
.venv\Scripts\python.exe -m pip install -q --disable-pip-version-check -r requirements.txt || goto erro
rem Baixa o modelo da IA na primeira vez; sem internet, o servidor liga sem a IA
.venv\Scripts\python.exe -m ia.baixar_pesos
.venv\Scripts\python.exe -m app
pause
exit /b 0

:erro
echo.
echo Nao foi possivel preparar o servidor. O Python 3.11 ou mais novo esta instalado?
pause
exit /b 1
