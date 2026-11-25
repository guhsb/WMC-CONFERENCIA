@echo off
chcp 65001 >nul
cd /d "%~dp0"
python main.py
if errorlevel 1 (
  echo.
  echo O programa fechou com erro. Tire um print desta janela e mande para o Claude.
  pause
)
