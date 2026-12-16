# Funções usadas pelo instalar-quiosque.ps1 e pelo desfazer-quiosque.ps1.
$DADOS = 'C:\ProgramData\WMC Conferencia\quiosque'
$TAREFA_VERIFICAR = 'WMC Conferencia - quiosque (verificar)'

function Sou-Admin {
    $p = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
    $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Criar-Atalho($lnk, $alvo, $argumentos, $pasta) {
    $sh = New-Object -ComObject WScript.Shell
    $a = $sh.CreateShortcut($lnk)
    $a.TargetPath = $alvo
    $a.Arguments = $argumentos
    $a.WorkingDirectory = $pasta
    $a.Save()
}

# O Windows só aceita a configuração do quiosque vinda do SYSTEM: cria uma tarefa
# temporária como SYSTEM, roda o quiosque.ps1, espera o resultado e apaga a tarefa.
function Rodar-ComoSystem($acao) {
    $log = Join-Path $DADOS 'resultado.txt'
    Remove-Item $log -ErrorAction SilentlyContinue
    $nome = 'WMC Conferencia - aplicar quiosque'
    Unregister-ScheduledTask -TaskName $nome -Confirm:$false -ErrorAction SilentlyContinue
    $t = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$DADOS\quiosque.ps1`" -Acao $acao"
    $quem = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
    Register-ScheduledTask -TaskName $nome -Action $t -Principal $quem | Out-Null
    Start-ScheduledTask -TaskName $nome
    Write-Host "Aplicando no Windows (pode levar ate 2 minutos)..."
    $limite = (Get-Date).AddMinutes(3)
    while (-not (Test-Path $log) -and (Get-Date) -lt $limite) { Start-Sleep -Seconds 2 }
    Unregister-ScheduledTask -TaskName $nome -Confirm:$false -ErrorAction SilentlyContinue
    if (-not (Test-Path $log)) { Write-Host "ERRO: o Windows nao respondeu a tempo." -ForegroundColor Red; return $false }
    $res = (Get-Content -Raw $log).Trim()
    if ($res -ne 'OK') { Write-Host $res -ForegroundColor Red; return $false }
    $true
}

# Acha o programa do WMC pelos atalhos do PC. Se achar vários ou nenhum, pergunta.
function Achar-Wmc {
    $salvo = Join-Path $DADOS 'wmc.json'
    if (Test-Path $salvo) {
        try {
            $w = Get-Content -Raw $salvo | ConvertFrom-Json
            if (Test-Path $w.exe) {
                $r = Read-Host "  Usar o WMC de antes ($($w.exe))? [S/n]"
                if ($r -notmatch '^[nN]') { return $w }
            }
        } catch { }
    }
    $sh = New-Object -ComObject WScript.Shell
    $locais = @($PSScriptRoot, "$env:PUBLIC\Desktop", (Join-Path $env:ProgramData 'Microsoft\Windows\Start Menu\Programs'))
    Get-ChildItem 'C:\Users' -Directory -ErrorAction SilentlyContinue | ForEach-Object {
        $locais += Join-Path $_.FullName 'Desktop'
        $locais += Join-Path $_.FullName 'AppData\Roaming\Microsoft\Windows\Start Menu\Programs'
        Get-ChildItem $_.FullName -Directory -Filter 'OneDrive*' -ErrorAction SilentlyContinue | ForEach-Object {
            Get-ChildItem $_.FullName -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'Desktop|Trabalho' } | ForEach-Object { $locais += $_.FullName }
        }
    }
    $achados = @()
    # WMC pelo TSplus (16/12/2026): na Área de Trabalho fica um arquivo .connect (não um atalho .lnk);
    # quem abre é o ConnectLauncher.exe do cliente TSplus (pasta RDP6 do usuário)
    $launcher = Achar-TSplus
    if ($launcher) {
        foreach ($l in $locais) {
            Get-ChildItem $l -Recurse -Filter '*.connect' -ErrorAction SilentlyContinue | ForEach-Object {
                $achados += [pscustomobject]@{ exe = $launcher; args = "`"$($_.FullName)`""; dir = (Split-Path $launcher); atalho = $_.FullName; connect = $_.FullName }
            }
        }
    }
    foreach ($l in $locais) {
        Get-ChildItem $l -Recurse -Filter '*.lnk' -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'wmc' -and $_.Name -notmatch 'confer' } | ForEach-Object {
            try {
                $a = $sh.CreateShortcut($_.FullName)
                if ($a.TargetPath -like '*.exe' -and $a.TargetPath -notmatch 'confer|robo' -and (Test-Path $a.TargetPath)) {
                    $achados += [pscustomobject]@{ exe = $a.TargetPath; args = $a.Arguments; dir = $a.WorkingDirectory; atalho = $_.FullName }
                }
            } catch { }
        }
    }
    $achados = @($achados | Sort-Object exe, args -Unique)

    if ($achados.Count -gt 0) {
        Write-Host "  Achei estes atalhos/conexoes do WMC:"
        for ($i = 0; $i -lt $achados.Count; $i++) {
            if ($achados[$i].connect) { Write-Host ("   {0}) Conexao TSplus: {1}" -f ($i + 1), $achados[$i].connect) }
            else { Write-Host ("   {0}) {1} {2}   [{3}]" -f ($i + 1), $achados[$i].exe, $achados[$i].args, $achados[$i].atalho) }
        }
        $r = Read-Host "  Digite o numero do WMC certo (ou P para procurar o arquivo, Enter para pular)"
        if ($r -match '^\d+$' -and [int]$r -ge 1 -and [int]$r -le $achados.Count) { return $achados[[int]$r - 1] | Select-Object exe, args, dir, connect }
        if ($r -notmatch '^[pP]') { return $null }
    } else {
        $r = Read-Host "  Nao achei o atalho do WMC. Procurar o arquivo do programa? [S/n]"
        if ($r -match '^[nN]') { return $null }
    }
    Add-Type -AssemblyName System.Windows.Forms
    $dlg = New-Object System.Windows.Forms.OpenFileDialog
    $dlg.Title = 'Escolha o programa do WMC (.exe) ou a conexao TSplus (.connect)'
    $dlg.Filter = 'Programa ou conexao (*.exe;*.connect)|*.exe;*.connect'
    if ($dlg.ShowDialog() -ne 'OK') { return $null }
    if ($dlg.FileName -like '*.connect') {
        if (-not $launcher) { Write-Host "  Nao achei o cliente TSplus (ConnectLauncher.exe) neste PC. Instale o 'Setup-ConnectionC' antes." -ForegroundColor Yellow; return $null }
        return [pscustomobject]@{ exe = $launcher; args = "`"$($dlg.FileName)`""; dir = (Split-Path $launcher); connect = $dlg.FileName }
    }
    [pscustomobject]@{ exe = $dlg.FileName; args = ''; dir = (Split-Path $dlg.FileName); connect = $null }
}

# Cliente TSplus (abre os arquivos .connect). Instala por usuário em C:\Users\<nome>\RDP6.
# Procura: o que já foi copiado p/ Program Files, o ligado aos .connect no Windows, e o mais novo dos usuários.
function Achar-TSplus {
    $cands = @('C:\Program Files\WMC Client\ConnectLauncher.exe')
    try {
        $cmd = (Get-ItemProperty 'Registry::HKEY_CLASSES_ROOT\ConnectionClient\shell\open\command' -ErrorAction Stop).'(default)'
        if ($cmd -match '^"([^"]+)"') { $cands += $Matches[1] }
    } catch { }
    $cands += Get-ChildItem 'C:\Users\*\RDP6\ConnectLauncher.exe' -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -notmatch '\\kioskUser' } | Sort-Object LastWriteTime -Descending | Select-Object -ExpandProperty FullName
    $cands | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
}

# Kit do fornecedor "Sistema WMC Client" (Setup-ConnectionC*.exe, Setup-VirtualPrinter-Client.msi, *.connect e
# o .bat 1BypassRDP_2FastbootOFF_3Defender). Procura ao lado do instalador e nas Áreas de Trabalho.
function Achar-KitWmc {
    $cands = @((Join-Path $PSScriptRoot 'Sistema WMC Client'), (Join-Path $PSScriptRoot '..\Sistema WMC Client'))
    Get-ChildItem 'C:\Users' -Directory -ErrorAction SilentlyContinue | ForEach-Object {
        $cands += Join-Path $_.FullName 'Desktop\Sistema WMC Client'
        Get-ChildItem $_.FullName -Directory -Filter 'OneDrive*' -ErrorAction SilentlyContinue | ForEach-Object {
            Get-ChildItem $_.FullName -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'Desktop|Trabalho' } |
                ForEach-Object { $cands += Join-Path $_.FullName 'Sistema WMC Client' }
        }
    }
    $cands | Where-Object { Test-Path (Join-Path $_ 'Setup-ConnectionC*.exe') } | Select-Object -First 1
}

# Faz o que o kit do fornecedor faz, para o PC todo: tira o aviso de conexão RDP/RemoteApp, instala o cliente
# TSplus se ainda não houver, e (se o usuário quiser) a impressora virtual.
function Preparar-KitWmc($kit) {
    reg add 'HKLM\Software\Policies\Microsoft\Windows NT\Terminal Services\Client' /v RedirectionWarningDialogVersion /t REG_DWORD /d 1 /f | Out-Null
    if (-not (Achar-TSplus)) {
        $setup = Get-ChildItem $kit -Filter 'Setup-ConnectionC*.exe' | Select-Object -First 1
        Write-Host "  Instalando o cliente TSplus ($($setup.Name))..."
        Start-Process $setup.FullName -ArgumentList '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART' -Wait
        if (-not (Achar-TSplus)) {
            Write-Host "  Abrindo o instalador normal: termine a instalacao e volte aqui." -ForegroundColor Yellow
            Start-Process $setup.FullName -Wait
        }
    }
    $msi = Get-ChildItem $kit -Filter 'Setup-VirtualPrinter*.msi' | Select-Object -First 1
    if ($msi) {
        $r = Read-Host "  Instalar a impressora virtual do WMC ($($msi.Name))? [S/n]"
        if ($r -notmatch '^[nN]') { Start-Process msiexec.exe -ArgumentList "/i `"$($msi.FullName)`" /qn /norestart" -Wait }
    }
}

# O quiosque roda com outro usuário, que não enxerga C:\Users\<outro>\RDP6: copia o cliente TSplus e a
# conexão para C:\Program Files\WMC Client (com escrita: ele grava Session.rdp/logs ao conectar).
# Devolve o WMC apontando para a cópia e a lista de programas a liberar (launcher, cliente, svcr, impressora,
# leitor de PDF e o mstsc.exe do Windows, que é quem abre a área de trabalho remota).
function Preparar-TSplus($wmc) {
    $dest = 'C:\Program Files\WMC Client'
    $origem = Split-Path $wmc.exe
    New-Item -ItemType Directory -Force $dest | Out-Null
    if ((Resolve-Path $origem).Path -ne (Resolve-Path $dest).Path) {
        robocopy $origem $dest /E /R:1 /W:1 /NFL /NDL /NJH /NJS /NP /XD logs signed_rdp /XF Session.rdp RemoteApp.txt | Out-Null
        if ($LASTEXITCODE -ge 8) { throw "nao consegui copiar o cliente TSplus de $origem" }
    }
    $conn = Join-Path $dest 'WMC.connect'
    if ($wmc.connect -and (Test-Path $wmc.connect) -and ((Resolve-Path $wmc.connect).Path -ne $conn)) { Copy-Item $wmc.connect $conn -Force }
    if (-not (Test-Path $conn)) { throw "nao achei a conexao WMC (.connect)" }
    icacls $dest /grant '*S-1-5-32-545:(OI)(CI)M' /T /Q | Out-Null
    # igual ao .bat do fornecedor (exclusão da pasta RDP6 no Defender), mas na pasta copiada
    try { if (-not ((Get-MpPreference).ExclusionPath -contains $dest)) { Add-MpPreference -ExclusionPath $dest } } catch { }
    $exes = @(Get-ChildItem $dest -Filter '*.exe' | Where-Object { $_.Name -notmatch '^(unins|Setup-)' } | Select-Object -ExpandProperty FullName)
    $exes += Join-Path $env:windir 'System32\mstsc.exe'
    [pscustomobject]@{
        wmc = [pscustomobject]@{ exe = (Join-Path $dest 'ConnectLauncher.exe'); args = "`"$conn`""; dir = $dest; connect = $conn }
        permitidos = $exes
    }
}
