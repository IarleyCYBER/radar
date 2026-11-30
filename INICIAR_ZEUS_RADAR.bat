@echo off
chcp 65001 >nul
title ZEUS RADAR INTELIGENTE
cd /d "%~dp0"

REM Coloque aqui o seu e-mail para ter acesso ao painel de Administração:
set ADRADAR_ADMIN_EMAILS=seu-iarleytopdostop@gmail.com

set PY=python
where python >/dev/null 2>/dev/null || set PY=py -3
%PY% --version >/dev/null 2>/dev/null || (
  echo.
  echo Python nao encontrado.
  echo Instale em https://www.python.org/downloads/ e marque "Add python.exe to PATH".
  echo Depois, abra este arquivo de novo.
  pause
  exit /b
)

if not exist ".venv\Scripts\python.exe" (
  echo Primeira execucao: instalando componentes. Isso leva alguns minutos...
  %PY% -m venv .venv || (pause & exit /b)
  .venv\Scripts\python -m pip install --upgrade pip
  .venv\Scripts\python -m pip install -r backend\requirements.txt || (echo Falha na instalacao. Verifique sua internet. & pause & exit /b)
)

echo.
echo ZEUS RADAR iniciado. O navegador vai abrir em http://127.0.0.1:8765
echo Para encerrar, feche esta janela.
start "" cmd /c "timeout /t 5 >/dev/null & start http://127.0.0.1:8765"
.venv\Scripts\python backend\run.py
pause
