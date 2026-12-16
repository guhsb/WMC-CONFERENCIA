@echo off
chcp 65001 >nul
cd /d "%~dp0"
python subir_versao.py --ver
echo.
echo Vai publicar no GitHub para os PCs atualizarem? Entao suba a versao (S).
echo So testando aqui? Pode manter (N).
choice /c SN /n /m "Subir a versao? [S/N] "
if errorlevel 2 goto gerar
python subir_versao.py
:gerar
echo.
echo Gerando o WMC Conferencia.exe (leva 1 a 3 minutos)...
echo Feche o programa antes, se estiver aberto.
echo.
python -m PyInstaller --noconfirm --clean --onefile --windowed --name "WMC Conferencia" ^
  --icon "%~dp0wmc\assets\icone.ico" --add-data "%~dp0wmc\assets;assets" ^
  --hidden-import keyring.backends.Windows --hidden-import paramiko --hidden-import firebirdsql ^
  --exclude-module tkinter ^
  --workpath "%TEMP%\wmc-conferencia-build" --specpath "%TEMP%\wmc-conferencia-build" ^
  --distpath "%~dp0dist" main.py
echo.
if errorlevel 1 (
  echo Deu erro ao gerar. Tire um print desta janela e mande para o Claude.
) else (
  echo Pronto! O programa esta em: %~dp0dist\WMC Conferencia.exe
  python subir_versao.py --ver
)
pause
