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
    $locais = @("$env:PUBLIC\Desktop", (Join-Path $env:ProgramData 'Microsoft\Windows\Start Menu\Programs'))
    Get-ChildItem 'C:\Users' -Directory -ErrorAction SilentlyContinue | ForEach-Object {
        $locais += Join-Path $_.FullName 'Desktop'
        $locais += Join-Path $_.FullName 'AppData\Roaming\Microsoft\Windows\Start Menu\Programs'
        Get-ChildItem $_.FullName -Directory -Filter 'OneDrive*' -ErrorAction SilentlyContinue | ForEach-Object {
            Get-ChildItem $_.FullName -Directory -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'Desktop|Trabalho' } | ForEach-Object { $locais += $_.FullName }
        }
    }
    $achados = @()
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
        Write-Host "  Achei estes atalhos do WMC:"
        for ($i = 0; $i -lt $achados.Count; $i++) { Write-Host ("   {0}) {1} {2}   [{3}]" -f ($i + 1), $achados[$i].exe, $achados[$i].args, $achados[$i].atalho) }
        $r = Read-Host "  Digite o numero do WMC certo (ou P para procurar o arquivo, Enter para pular)"
        if ($r -match '^\d+$' -and [int]$r -ge 1 -and [int]$r -le $achados.Count) { return $achados[[int]$r - 1] | Select-Object exe, args, dir }
        if ($r -notmatch '^[pP]') { return $null }
    } else {
        $r = Read-Host "  Nao achei o atalho do WMC. Procurar o arquivo do programa? [S/n]"
        if ($r -match '^[nN]') { return $null }
    }
    Add-Type -AssemblyName System.Windows.Forms
    $dlg = New-Object System.Windows.Forms.OpenFileDialog
    $dlg.Title = 'Escolha o programa do WMC (.exe)'
    $dlg.Filter = 'Programas (*.exe)|*.exe'
    if ($dlg.ShowDialog() -ne 'OK') { return $null }
    [pscustomobject]@{ exe = $dlg.FileName; args = ''; dir = (Split-Path $dlg.FileName) }
}
