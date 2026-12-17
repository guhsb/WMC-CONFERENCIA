# Junta num arquivo só o que precisa para descobrir por que um programa não abre no quiosque.
# Rodar como administrador (use o DIAGNOSTICO.bat), DEPOIS de tentar abrir o WMC no quiosque.
$saida = Join-Path $PSScriptRoot ("diagnostico_{0}_{1}.txt" -f $env:COMPUTERNAME, (Get-Date -Format 'yyyyMMdd_HHmm'))
$dados = 'C:\ProgramData\WMC Conferencia\quiosque'

function Secao($t) { "`r`n===== $t =====" }

& {
    Secao 'PC'
    $cv = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion'
    "Windows $($cv.EditionID) build $($cv.CurrentBuildNumber) - $(Get-Date)"

    # O quiosque usa o AppLocker: cada programa barrado vira um evento 8004 (8003 = só aviso)
    Secao 'PROGRAMAS BLOQUEADOS PELO QUIOSQUE (ultimos 3 dias)'
    $desde = (Get-Date).AddDays(-3)
    foreach ($log in 'Microsoft-Windows-AppLocker/EXE and DLL', 'Microsoft-Windows-AppLocker/MSI and Script', 'Microsoft-Windows-AppLocker/Packaged app-Execution') {
        try {
            Get-WinEvent -FilterHashtable @{ LogName = $log; StartTime = $desde } -ErrorAction Stop |
                Where-Object { $_.Id -in 8003, 8004, 8006, 8007, 8022, 8025 } |
                ForEach-Object { "{0:dd/MM HH:mm:ss}  [{1}] {2}" -f $_.TimeCreated, $_.Id, ($_.Message -replace '\s+', ' ') } |
                Select-Object -Unique -First 80
        } catch { "($log : nenhum evento)" }
    }

    Secao 'AVISOS DO ASSIGNED ACCESS (quiosque)'
    try {
        Get-WinEvent -FilterHashtable @{ LogName = 'Microsoft-Windows-AssignedAccess/Admin'; StartTime = $desde } -ErrorAction Stop |
            Select-Object -First 30 | ForEach-Object { "{0:dd/MM HH:mm:ss}  [{1}] {2}" -f $_.TimeCreated, $_.Id, ($_.Message -replace '\s+', ' ') }
    } catch { '(nenhum)' }

    Secao 'ERROS DE PROGRAMA (Application, ultimos 3 dias, so TSplus/mstsc)'
    try {
        Get-WinEvent -FilterHashtable @{ LogName = 'Application'; Level = 1, 2; StartTime = $desde } -ErrorAction Stop |
            Where-Object { $_.Message -match 'svcr|Connect|mstsc|WMC|RDP' } | Select-Object -First 20 |
            ForEach-Object { "{0:dd/MM HH:mm:ss}  {1}" -f $_.TimeCreated, ($_.Message -replace '\s+', ' ').Substring(0, [Math]::Min(400, ($_.Message -replace '\s+', ' ').Length)) }
    } catch { '(nenhum)' }

    foreach ($f in 'resultado.txt', 'wmc.json', 'apps.json', 'quiosque.xml') {
        Secao $f
        $p = Join-Path $dados $f
        if (Test-Path $p) { Get-Content -Raw $p } else { '(nao existe)' }
    }

    Secao 'ATALHO WMC.lnk do menu Iniciar'
    $lnk = Join-Path $env:ProgramData 'Microsoft\Windows\Start Menu\Programs\WMC.lnk'
    if (Test-Path $lnk) {
        $a = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
        "Alvo: $($a.TargetPath)  (existe: $(Test-Path $a.TargetPath))`r`nArgumentos: $($a.Arguments)`r`nPasta: $($a.WorkingDirectory)"
        "Criado/alterado em: $((Get-Item $lnk).LastWriteTime)"
    } else { '(nao existe)' }

    Secao 'C:\Program Files\WMC Client'
    $dest = 'C:\Program Files\WMC Client'
    if (Test-Path $dest) {
        Get-ChildItem $dest -Recurse -ErrorAction SilentlyContinue | Where-Object { -not $_.PSIsContainer } |
            ForEach-Object { "{0,10}  {1:dd/MM HH:mm}  {2}" -f $_.Length, $_.LastWriteTime, $_.FullName.Substring($dest.Length) }
        (icacls $dest) -join "`r`n"
    } else { '(nao existe)' }

    Secao 'Pastas RDP6 dos usuarios (o TSplus pode procurar a do proprio usuario)'
    Get-ChildItem 'C:\Users\*\RDP6' -Directory -ErrorAction SilentlyContinue | ForEach-Object { "$($_.FullName)  ($((Get-ChildItem $_.FullName -File).Count) arquivos)" }
    Get-ChildItem 'C:\Users' -Directory -ErrorAction SilentlyContinue | ForEach-Object { $_.Name }

    Secao 'Ligacao do arquivo .connect no Windows'
    foreach ($k in 'Registry::HKEY_CLASSES_ROOT\.connect', 'Registry::HKEY_CLASSES_ROOT\ConnectionClient\shell\open\command') {
        try { "$k = $((Get-ItemProperty $k -ErrorAction Stop).'(default)')" } catch { "$k = (nao existe)" }
    }
} *>&1 | Out-File -FilePath $saida -Encoding UTF8 -Width 400

Write-Host ""
Write-Host "Pronto. Arquivo gerado:" -ForegroundColor Green
Write-Host "  $saida"
Write-Host "Mande esse arquivo (traga num pendrive ou pela rede)."
