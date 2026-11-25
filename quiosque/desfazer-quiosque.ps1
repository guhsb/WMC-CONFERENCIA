# Desliga o modo quiosque e volta o PC ao normal. Rodar como administrador (DESFAZER.bat).
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'comum.ps1')

if (-not (Sou-Admin)) { Write-Host "ERRO: rode pelo DESFAZER.bat (precisa ser administrador)." -ForegroundColor Red; exit 1 }

if (-not (Test-Path (Join-Path $DADOS 'quiosque.ps1'))) {
    New-Item -ItemType Directory -Force $DADOS | Out-Null
    Copy-Item (Join-Path $PSScriptRoot 'quiosque.ps1') (Join-Path $DADOS 'quiosque.ps1') -Force
}
if (-not (Rodar-ComoSystem 'Remover')) { exit 1 }
Unregister-ScheduledTask -TaskName $TAREFA_VERIFICAR -Confirm:$false -ErrorAction SilentlyContinue

# Tira o login automático, se ainda estiver apontando para o usuário do quiosque
$wl = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Winlogon'
$p = Get-ItemProperty $wl
if ($p.DefaultUserName -like 'kioskUser*') { Set-ItemProperty $wl -Name AutoAdminLogon -Value '0' }

# Apaga o usuário criado pelo quiosque (se o Windows ainda não apagou)
Get-LocalUser -Name 'kioskUser*' -ErrorAction SilentlyContinue | ForEach-Object {
    try { Remove-LocalUser -Name $_.Name; Write-Host "Usuario $($_.Name) apagado." }
    catch { Write-Host "Nao consegui apagar o usuario $($_.Name) (pode apagar depois em Contas)." }
}

Write-Host ""
Write-Host "PRONTO! Modo quiosque desligado. Reinicie o PC." -ForegroundColor Green
Write-Host "Os programas continuam instalados (C:\Program Files\WMC Conferencia e C:\Program Files\Freedom)."
