# Instala o modo quiosque com 3 programas: WMC Conferência (abre sozinho), App Freedom e WMC.
# Rodar como administrador (use o INSTALAR.bat).
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'comum.ps1')

function Parar($msg) {
    Write-Host ""
    Write-Host "ERRO: $msg" -ForegroundColor Red
    Write-Host "O modo quiosque NAO foi ligado."
    exit 1
}

if (-not (Sou-Admin)) { Parar "rode pelo INSTALAR.bat (precisa ser administrador)." }

# --- 1. Conferir a versão do Windows ---
$cv = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
$edicao = $cv.EditionID
$build = [int]$cv.CurrentBuildNumber
Write-Host "Windows: edicao $edicao | build $build"
if ($edicao -like 'Core*') { Parar "este PC tem Windows HOME. O modo quiosque so existe no Windows Pro, Enterprise ou Education." }
if ($build -lt 17763) { Parar "Windows 10 muito antigo (precisa ser 1809 ou mais novo). Atualize o Windows." }
$win11 = $build -ge 22000
if ($win11 -and $build -lt 22621) { Parar "Windows 11 21H2 nao tem quiosque com varios programas. Atualize o Windows (22H2 ou mais novo)." }

New-Item -ItemType Directory -Force $DADOS | Out-Null
$menu = Join-Path $env:ProgramData 'Microsoft\Windows\Start Menu\Programs'
$permitidos = @()
$fixados = @()

# --- 2. WMC Conferência ---
Write-Host ""
Write-Host "[1/3] WMC Conferencia"
$origem = Join-Path $PSScriptRoot 'WMC Conferencia.exe'
if (-not (Test-Path $origem)) { $origem = Join-Path $PSScriptRoot '..\dist\WMC Conferencia.exe' }
if (-not (Test-Path $origem)) { Parar "nao achei o 'WMC Conferencia.exe' nesta pasta." }
$dirConf = 'C:\Program Files\WMC Conferencia'
$exeConf = Join-Path $dirConf 'WMC Conferencia.exe'
Get-Process -Name 'WMC Conferencia' -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 2
New-Item -ItemType Directory -Force $dirConf | Out-Null
Copy-Item $origem $exeConf -Force
# deixa o programa se atualizar sozinho pelo GitHub nesta pasta (Usuarios = S-1-5-32-545)
icacls $dirConf /grant '*S-1-5-32-545:(OI)(CI)M' /T /Q | Out-Null
Criar-Atalho (Join-Path $menu 'WMC Conferencia.lnk') $exeConf '' $dirConf
$permitidos += $exeConf
$fixados += '%ALLUSERSPROFILE%\Microsoft\Windows\Start Menu\Programs\WMC Conferencia.lnk'
Write-Host "  OK: $exeConf (abre sozinho)"

# --- 3. App Freedom ---
Write-Host ""
Write-Host "[2/3] App Freedom"
$fontes = @(
    (Join-Path $PSScriptRoot 'Freedom.exe'),
    (Join-Path $PSScriptRoot 'Freedom-Windows.exe')
) | Where-Object { Test-Path $_ }
if (-not $fontes) {
    # pega a cópia mais nova instalada em algum usuário deste PC
    $fontes = Get-ChildItem 'C:\Users\*\AppData\Local\Programs\Freedom\Freedom.exe' -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -notmatch '\\kioskUser' } | Sort-Object LastWriteTime -Descending | Select-Object -First 1 -ExpandProperty FullName
}
if ($fontes) {
    $origemF = @($fontes)[0]
    $dirF = 'C:\Program Files\Freedom'
    $exeF = Join-Path $dirF 'Freedom.exe'
    New-Item -ItemType Directory -Force $dirF | Out-Null
    if ((Resolve-Path $origemF).Path -ne $exeF) {
        try { Copy-Item $origemF $exeF -Force } catch { Write-Host "  Aviso: nao consegui trocar o Freedom.exe (esta aberto?). Mantive o que ja estava." -ForegroundColor Yellow }
    }
    # deixa o app se atualizar sozinho nesta pasta (Usuarios = S-1-5-32-545)
    icacls $dirF /grant '*S-1-5-32-545:(OI)(CI)M' /T /Q | Out-Null
    Criar-Atalho (Join-Path $menu 'Freedom.lnk') $exeF '--portatil' $dirF
    $permitidos += $exeF
    $fixados += '%ALLUSERSPROFILE%\Microsoft\Windows\Start Menu\Programs\Freedom.lnk'
    Write-Host "  OK: $exeF (copiado de $origemF)"
} else {
    Write-Host "  Nao achei o App Freedom. Instale o Freedom neste PC (ou coloque o Freedom.exe nesta pasta) e rode de novo." -ForegroundColor Yellow
    Write-Host "  Seguindo sem ele."
}

# --- 4. WMC (sistema) ---
Write-Host ""
Write-Host "[3/3] WMC (sistema)"
$kit = Achar-KitWmc
if ($kit) {
    Write-Host "  Kit do WMC: $kit"
    try { Preparar-KitWmc $kit } catch { Write-Host "  Aviso: $($_.Exception.Message)" -ForegroundColor Yellow }
}
$wmc = Achar-Wmc
$extras = @()
if ($wmc -and ($wmc.connect -or $wmc.exe -like '*\ConnectLauncher.exe')) {
    # WMC pelo TSplus (.connect): leva o cliente para Program Files e libera os programas que ele abre
    try {
        $t = Preparar-TSplus $wmc
        $wmc = $t.wmc
        $extras = $t.permitidos
        Write-Host "  Cliente TSplus copiado para $($wmc.dir)"
    } catch {
        Write-Host "  Aviso: $($_.Exception.Message). Seguindo sem o WMC." -ForegroundColor Yellow
        $wmc = $null
    }
}
if ($wmc -and $wmc.exe -like 'C:\Users\*') {
    # o usuário do quiosque não enxerga a pasta de outro usuário: o atalho daria "atalho inválido"
    Write-Host "  Aviso: o WMC escolhido fica na pasta de um usuario ($($wmc.exe)); o quiosque nao enxerga essa pasta." -ForegroundColor Yellow
    Write-Host "  Escolha a conexao TSplus (.connect) ou instale o WMC em C:\Program Files. Seguindo sem o WMC." -ForegroundColor Yellow
    $wmc = $null
}
# apaga o atalho de uma instalação anterior (se o WMC não for configurado agora, não fica um atalho quebrado)
Remove-Item (Join-Path $menu 'WMC.lnk') -Force -ErrorAction SilentlyContinue
if ($wmc) {
    Criar-Atalho (Join-Path $menu 'WMC.lnk') $wmc.exe $wmc.args $wmc.dir
    $permitidos += $wmc.exe
    $permitidos += $extras | Where-Object { $_ -ne $wmc.exe -and (Test-Path $_) }
    $fixados += '%ALLUSERSPROFILE%\Microsoft\Windows\Start Menu\Programs\WMC.lnk'
    $wmc | ConvertTo-Json | Set-Content (Join-Path $DADOS 'wmc.json') -Encoding UTF8
    Write-Host "  OK: $($wmc.exe) $($wmc.args)"
} else {
    Write-Host "  Seguindo sem o WMC." -ForegroundColor Yellow
}

# --- 5. Gravar a lista e aplicar ---
$cfg = [ordered]@{ win11 = $win11; autoLaunch = $exeConf; permitidos = $permitidos; fixados = $fixados }
$cfg | ConvertTo-Json | Set-Content (Join-Path $DADOS 'apps.json') -Encoding UTF8
Copy-Item (Join-Path $PSScriptRoot 'quiosque.ps1') (Join-Path $DADOS 'quiosque.ps1') -Force

Write-Host ""
if (-not (Rodar-ComoSystem 'Aplicar')) { Parar "o Windows recusou a configuracao (veja a mensagem acima)." }

# Tarefa que, ao ligar o PC e todo dia, confere se o WebView2 (usado pelo App Freedom) mudou de versão
$acao = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$DADOS\quiosque.ps1`" -Acao Verificar"
$quem = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
$quando = @((New-ScheduledTaskTrigger -AtStartup), (New-ScheduledTaskTrigger -Daily -At 6am))
Unregister-ScheduledTask -TaskName $TAREFA_VERIFICAR -Confirm:$false -ErrorAction SilentlyContinue
Register-ScheduledTask -TaskName $TAREFA_VERIFICAR -Action $acao -Principal $quem -Trigger $quando | Out-Null

Write-Host ""
Write-Host "PRONTO! Modo quiosque ligado com:" -ForegroundColor Green
$permitidos | ForEach-Object { Write-Host "  - $_" }
Write-Host ""
Write-Host "Reinicie o PC: ele entra sozinho no usuario 'Conferencia WMC' com o WMC Conferencia aberto."
Write-Host "Os outros programas ficam no menu Iniciar. Na 1a vez, configure login e impressora em cada um."
Write-Host "Para sair do quiosque: Ctrl+Alt+Del > Sair, e entre com o seu usuario."
