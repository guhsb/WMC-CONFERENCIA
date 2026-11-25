# Monta e aplica (ou remove) a configuração do quiosque. RODA COMO SYSTEM
# (chamado pelo instalar/desfazer e por uma tarefa ao ligar o PC).
#   -Acao Aplicar   : monta o XML a partir de apps.json e aplica
#   -Acao Verificar : só reaplica se a pasta do WebView2 mudou (atualização do Windows/Edge)
#   -Acao Remover   : desliga o quiosque
param([ValidateSet('Aplicar', 'Remover', 'Verificar')] [string]$Acao = 'Aplicar')
$ErrorActionPreference = 'Stop'
$dados = 'C:\ProgramData\WMC Conferencia\quiosque'
$log = Join-Path $dados 'resultado.txt'
$estado = Join-Path $dados 'aplicado.txt'
$perfil = '{6B1F2C3D-4E5A-4B6C-8D7E-9F0A1B2C3D4E}'

function Esc([string]$s) { [Security.SecurityElement]::Escape($s) }

# O App Freedom usa o WebView2, que abre o msedgewebview2.exe de uma pasta com o número da versão.
function Achar-WebView2 {
    $lista = @()
    foreach ($base in @(${env:ProgramFiles(x86)}, $env:ProgramFiles)) {
        if (-not $base) { continue }
        $pasta = Join-Path $base 'Microsoft\EdgeWebView\Application'
        Get-ChildItem $pasta -Directory -ErrorAction SilentlyContinue | ForEach-Object {
            $e = Join-Path $_.FullName 'msedgewebview2.exe'
            if (Test-Path $e) { $lista += $e }
        }
    }
    $lista | Sort-Object -Unique
}

function Montar-Xml($cfg, $webviews) {
    $apps = ''
    foreach ($a in $cfg.permitidos) {
        $auto = ''
        if ($a -eq $cfg.autoLaunch) { $auto = ' rs5:AutoLaunch="true"' }
        $apps += "          <App DesktopAppPath=""$(Esc $a)""$auto />`r`n"
    }
    foreach ($w in $webviews) { $apps += "          <App DesktopAppPath=""$(Esc $w)"" />`r`n" }

    if ($cfg.win11) {
        $pins = ($cfg.fixados | ForEach-Object { '{"desktopAppLink":' + (ConvertTo-Json ([string]$_)) + '}' }) -join ','
        $inicio = "      <win11:StartPins><![CDATA[{""pinnedList"":[$pins]}]]></win11:StartPins>`r`n"
    } else {
        $tiles = ''
        $i = 0
        foreach ($l in $cfg.fixados) {
            $col = ($i % 3) * 2; $lin = [math]::Floor($i / 3) * 2
            $tiles += "          <start:DesktopApplicationTile Size=""2x2"" Column=""$col"" Row=""$lin"" DesktopApplicationLinkPath=""$(Esc $l)"" />`r`n"
            $i++
        }
        $inicio = @"
      <StartLayout><![CDATA[<LayoutModificationTemplate xmlns:defaultlayout="http://schemas.microsoft.com/Start/2014/FullDefaultLayout" xmlns:start="http://schemas.microsoft.com/Start/2014/StartLayout" Version="1" xmlns="http://schemas.microsoft.com/Start/2014/LayoutModification">
  <LayoutOptions StartTileGroupCellWidth="6" />
  <DefaultLayoutOverride>
    <StartLayoutCollection>
      <defaultlayout:StartLayout GroupCellWidth="6">
        <start:Group Name="Conferencia">
$tiles        </start:Group>
      </defaultlayout:StartLayout>
    </StartLayoutCollection>
  </DefaultLayoutOverride>
</LayoutModificationTemplate>]]></StartLayout>

"@
    }

    $xml = @"
<?xml version="1.0" encoding="utf-8"?>
<AssignedAccessConfiguration
  xmlns="http://schemas.microsoft.com/AssignedAccess/2017/config"
  xmlns:rs5="http://schemas.microsoft.com/AssignedAccess/201810/config"
  xmlns:win11="http://schemas.microsoft.com/AssignedAccess/2022/config">
  <Profiles>
    <Profile Id="$perfil">
      <AllAppsList>
        <AllowedApps>
$apps        </AllowedApps>
      </AllAppsList>
$inicio      <Taskbar ShowTaskbar="true" />
    </Profile>
  </Profiles>
  <Configs>
    <Config>
      <AutoLogonAccount rs5:DisplayName="Conferencia WMC" />
      <DefaultProfile Id="$perfil" />
    </Config>
  </Configs>
</AssignedAccessConfiguration>
"@
    [xml]$null = $xml   # confere se ficou bem formado
    $xml
}

function Gravar-Config($valor) {
    $obj = Get-CimInstance -Namespace 'root\cimv2\mdm\dmmap' -ClassName 'MDM_AssignedAccess'
    $obj.Configuration = $valor
    Set-CimInstance -CimInstance $obj -ErrorAction Stop
}

try {
    if ($Acao -eq 'Remover') {
        Gravar-Config $null
        Remove-Item $estado -ErrorAction SilentlyContinue
    } else {
        $webviews = @(Achar-WebView2)
        $marca = ($webviews -join '|')
        if ($Acao -eq 'Verificar') {
            if (-not (Test-Path $estado)) { exit 0 }                       # quiosque não está ligado
            if ((Get-Content -Raw $estado).Trim() -eq $marca) { exit 0 }   # nada mudou
        }
        $cfg = Get-Content -Raw -Encoding UTF8 (Join-Path $dados 'apps.json') | ConvertFrom-Json
        $xml = Montar-Xml $cfg $webviews
        Set-Content -Path (Join-Path $dados 'quiosque.xml') -Value $xml -Encoding UTF8
        Gravar-Config ([System.Net.WebUtility]::HtmlEncode($xml))
        Set-Content -Path $estado -Value $marca -Encoding UTF8
    }
    Set-Content -Path $log -Value 'OK' -Encoding UTF8
} catch {
    Set-Content -Path $log -Value "ERRO: $($_.Exception.Message)" -Encoding UTF8
}
