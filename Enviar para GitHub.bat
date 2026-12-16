@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "DESTINO=%USERPROFILE%\OneDrive - CABLE BOX ELETRONICA LTDA\Documentos\GitHub\WMC-CONFERENCIA"
if not exist "%DESTINO%\.git" (
  echo Nao achei o repositorio em: %DESTINO%
  echo Clone o guhsb/WMC-CONFERENCIA pelo GitHub Desktop nessa pasta.
  pause
  exit /b 1
)
python subir_versao.py --ver
echo.
echo Para os PCs atualizarem, a versao tem que subir (S).
echo Se for so guardar o codigo, sem publicar versao nova, responda N.
choice /c SN /n /m "Subir a versao? [S/N] "
if errorlevel 2 goto copiar
python subir_versao.py
:copiar
echo.
echo Copiando para %DESTINO% ...
robocopy "%~dp0." "%DESTINO%" /MIR /XD .git dist build __pycache__ docs "Sistema WMC Client" /XF ESPECIFICACAO.md *.pyc *.exe *.exe.novo *.exe.old *.connect *.msi *.rdp *.env /NFL /NDL /NJH /NJS /NP
if errorlevel 8 (
  echo Deu erro ao copiar. Tire um print e mande para o Claude.
  pause
  exit /b 1
)
echo.
echo Pronto. Agora no GitHub Desktop: repositorio WMC-CONFERENCIA, escreva um resumo,
echo clique em "Commit to main" e depois em "Push origin".
echo O GitHub gera o .exe sozinho (aba Actions, uns 5 minutos) e publica a versao.
python subir_versao.py --ver
pause
