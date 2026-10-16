@echo off
chcp 65001 >nul
title Auto Transcript
cd /d "%~dp0"

rem Cherche une version de Python compatible (3.12 de preference).
set "PY="
where py >nul 2>nul
if not errorlevel 1 (
  for %%v in (3.12 3.13 3.11 3.10 3) do (
    if not defined PY (
      py -%%v -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set "PY=py -%%v"
    )
  )
)
if not defined PY (
  python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul && set "PY=python"
)
if not defined PY (
  echo.
  echo   Python est introuvable sur cet ordinateur.
  echo   Installez Python 3.12 depuis https://www.python.org/downloads/
  echo   puis relancez ce fichier.
  echo.
  pause
  exit /b 1
)

%PY% lancer.py %*
if errorlevel 1 pause
