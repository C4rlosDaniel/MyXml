<#
.SYNOPSIS
    Configura as variaveis de ambiente da API no Render e dispara um deploy.

.DESCRIPTION
    Le os segredos do arquivo api/.env local (que nunca vai para o Git) e envia
    para o servico myxml-api no Render usando a API oficial.

    O token do Render NUNCA deve ser colado no chat. Coloque-o em um arquivo
    local (padrao: %TEMP%\opencode\render-key.txt) ou defina a variavel de
    ambiente RENDER_API_KEY. O script nao imprime valores de segredos.

.EXAMPLE
    .\scripts\setup-render.ps1

.EXAMPLE
    .\scripts\setup-render.ps1 -TokenFile 'C:\caminho\render-key.txt'
#>
[CmdletBinding()]
param(
    [string]$ServiceName = 'myxml-api',
    [string]$TokenFile = (Join-Path $env:TEMP 'opencode\render-key.txt'),
    [string]$EnvFile = (Join-Path $PSScriptRoot '..\api\.env'),
    [string]$HealthUrl = 'https://myxml-api.onrender.com/health',
    [switch]$SkipDeploy,
    [switch]$SkipWait
)

$ErrorActionPreference = 'Stop'
[System.Net.ServicePointManager]::SecurityProtocol = [System.Net.SecurityProtocolType]::Tls12

function Read-DotEnv([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "Arquivo .env nao encontrado: $Path"
    }

    $values = @{}
    foreach ($raw in Get-Content -LiteralPath $Path) {
        $line = $raw.Trim()
        if ($line -eq '' -or $line.StartsWith('#')) { continue }
        if ($line -match '^export\s+') { $line = $line.Substring(7) }
        if ($line -notmatch '^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$') { continue }

        $key = $Matches[1]
        $value = $Matches[2].Trim()
        if ($value.Length -ge 2 -and (
                ($value.StartsWith('"') -and $value.EndsWith('"')) -or
                ($value.StartsWith("'") -and $value.EndsWith("'"))
            )) {
            $value = $value.Substring(1, $value.Length - 2)
        }
        $values[$key] = $value
    }
    return $values
}

function Get-RenderToken {
    if ($env:RENDER_API_KEY -and $env:RENDER_API_KEY.Trim() -ne '') {
        return $env:RENDER_API_KEY.Trim()
    }
    if (Test-Path -LiteralPath $TokenFile) {
        $token = (Get-Content -LiteralPath $TokenFile -Raw).Trim()
        if ($token -ne '') { return $token }
    }
    throw @"
Token do Render nao encontrado.

Nao cole o token no chat. Salve apenas o token (sem aspas, sem 'Bearer') em:
  $TokenFile

Depois rode novamente:
  .\scripts\setup-render.ps1

Ou defina a variavel de ambiente RENDER_API_KEY na sua sessao do PowerShell.
"@
}

function Invoke-RenderApi {
    param(
        [string]$Method,
        [string]$Path,
        [object]$Body
    )

    $uri = "https://api.render.com/v1$Path"
    $headers = @{
        Authorization  = "Bearer $script:RenderToken"
        Accept         = 'application/json'
        'Content-Type' = 'application/json'
    }

    $params = @{
        Method      = $Method
        Uri         = $uri
        Headers     = $headers
        ErrorAction = 'Stop'
    }
    if ($null -ne $Body) {
        $params.Body = ($Body | ConvertTo-Json -Depth 10 -Compress)
    }
    return Invoke-RestMethod @params
}

function Get-ServiceId {
    $items = Invoke-RenderApi -Method GET -Path "/services?name=$([uri]::EscapeDataString($ServiceName))&limit=50"
    $services = @()
    foreach ($item in $items) {
        if ($null -ne $item.service) { $services += $item.service }
        elseif ($null -ne $item.id) { $services += $item }
    }

    $match = $services | Where-Object { $_.name -eq $ServiceName } | Select-Object -First 1
    if (-not $match) {
        $found = ($services | ForEach-Object { $_.name }) -join ', '
        throw "Servico '$ServiceName' nao encontrado no Render. Servicos visiveis: $found"
    }
    return $match.id
}

Write-Host 'Lendo segredos de' $EnvFile
$envValues = Read-DotEnv -Path $EnvFile

$required = @('SUPABASE_URL', 'SUPABASE_SERVICE_ROLE_KEY', 'CERT_ENCRYPTION_KEY')
foreach ($key in $required) {
    if (-not $envValues.ContainsKey($key) -or [string]::IsNullOrWhiteSpace($envValues[$key])) {
        throw "Variavel obrigatoria ausente em api/.env: $key"
    }
}

# CORS sempre com os dominios de producao + localhost para desenvolvimento.
$cors = 'https://myxml-app.vercel.app,https://myfly.vercel.app,http://localhost:5173'
$storageBucket = if ($envValues['STORAGE_BUCKET']) { $envValues['STORAGE_BUCKET'] } else { 'documentos' }

$renderVars = @(
    @{ key = 'MOCK_MODE';                   value = 'false' },
    @{ key = 'SUPABASE_URL';                value = $envValues['SUPABASE_URL'] },
    @{ key = 'SUPABASE_SERVICE_ROLE_KEY';   value = $envValues['SUPABASE_SERVICE_ROLE_KEY'] },
    @{ key = 'CERT_ENCRYPTION_KEY';         value = $envValues['CERT_ENCRYPTION_KEY'] },
    @{ key = 'CORS_ORIGINS';                value = $cors },
    @{ key = 'STORAGE_BUCKET';              value = $storageBucket },
    @{ key = 'NFSE_ENABLED';                value = 'false' },
    @{ key = 'NFSE_ADN_ENV';                value = 'homologacao' },
    @{ key = 'NFE_ENABLED';                 value = 'false' },
    @{ key = 'NFE_ENV';                     value = 'homologacao' },
    @{ key = 'NFE_CUF_AUTOR';               value = '35' }
)

# DATABASE_URL e opcional; a API atual nao usa, mas mantemos se existir.
if ($envValues.ContainsKey('DATABASE_URL') -and -not [string]::IsNullOrWhiteSpace($envValues['DATABASE_URL'])) {
    $renderVars += @{ key = 'DATABASE_URL'; value = $envValues['DATABASE_URL'] }
}
if ($envValues.ContainsKey('ALERT_WEBHOOK_URL') -and -not [string]::IsNullOrWhiteSpace($envValues['ALERT_WEBHOOK_URL'])) {
    $renderVars += @{ key = 'ALERT_WEBHOOK_URL'; value = $envValues['ALERT_WEBHOOK_URL'] }
}

$script:RenderToken = Get-RenderToken
Write-Host 'Localizando servico' $ServiceName 'no Render...'
$serviceId = Get-ServiceId
Write-Host 'Servico encontrado:' $serviceId

Write-Host 'Enviando variaveis (valores ocultos):'
$renderVars | ForEach-Object { Write-Host ('  - ' + $_.key) }

Invoke-RenderApi -Method PUT -Path "/services/$serviceId/env-vars" -Body $renderVars | Out-Null
Write-Host 'Variaveis atualizadas.'

if ($SkipDeploy) {
    Write-Host 'Deploy ignorado (-SkipDeploy).'
    return
}

Write-Host 'Disparando deploy...'
$deploy = Invoke-RenderApi -Method POST -Path "/services/$serviceId/deploys" -Body @{ clearCache = 'do_not_clear' }
$deployId = $deploy.id
Write-Host 'Deploy criado:' $deployId

if ($SkipWait) {
    Write-Host 'Acompanhe em https://dashboard.render.com/'
    return
}

$deadline = (Get-Date).AddMinutes(12)
$lastStatus = ''
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 10
    $current = Invoke-RenderApi -Method GET -Path "/services/$serviceId/deploys/$deployId"
    if ($current.status -ne $lastStatus) {
        $lastStatus = $current.status
        Write-Host ('Status do deploy: ' + $lastStatus)
    }
    if ($lastStatus -in @('live', 'build_failed', 'update_failed', 'canceled', 'deactivated')) { break }
}

if ($lastStatus -ne 'live') {
    throw "Deploy terminou com status '$lastStatus'. Veja os logs em https://dashboard.render.com/"
}

Write-Host 'Deploy live. Testando health check...'
$healthDeadline = (Get-Date).AddMinutes(3)
$health = $null
while ((Get-Date) -lt $healthDeadline) {
    try {
        $health = Invoke-RestMethod -Method GET -Uri $HealthUrl -TimeoutSec 20
        if ($health.status -eq 'ok') { break }
    } catch {
        Write-Host 'API ainda acordando...'
    }
    Start-Sleep -Seconds 10
}

if ($null -eq $health -or $health.status -ne 'ok') {
    throw "Health check nao respondeu ok em $HealthUrl. Veja os logs do Render."
}

Write-Host ''
Write-Host 'API configurada e respondendo:' ($health | ConvertTo-Json -Compress)
