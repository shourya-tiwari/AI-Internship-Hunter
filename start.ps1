#requires -version 5.1
<#
  One-command launcher for AI Internship Hunter (Windows / PowerShell).

  What it does:
    1. Checks Docker is installed and running (tries to start Docker Desktop if not).
    2. Creates .env from .env.example on first run and auto-generates the three
       required secrets (DEV_OWNER_TOKEN, SERVICE_TOKEN, TOKEN_ENCRYPTION_KEY)
       so you don't have to. Everything else (Gmail/OpenAI/Telegram keys) stays
       blank until you add it - the app runs fully without them.
    3. Runs `docker compose up --build -d` for the whole stack (db, redis, api,
       worker, beat, web, n8n).
    4. Polls the API health endpoint until it's ready and prints the URLs + your
       login token.

  Usage:
    .\start.ps1              # build + start everything, detached
    .\start.ps1 -Foreground  # start everything, logs stream in this terminal (Ctrl+C stops)
    .\start.ps1 -Down        # stop everything (keeps data)
    .\start.ps1 -Logs        # tail logs of a running stack
    .\start.ps1 -Reset       # stop AND delete all data volumes (DESTRUCTIVE)
#>

param(
    [switch]$Foreground,
    [switch]$Down,
    [switch]$Logs,
    [switch]$Reset
)

$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$compose = Join-Path $root "infra\docker-compose.yml"
$envFile = Join-Path $root ".env"
$envExample = Join-Path $root ".env.example"

if (($Down -or $Reset -or $Logs) -and -not (Test-Path $envFile)) {
    Write-Host "No .env found yet - nothing is running. Run .\start.ps1 first." -ForegroundColor Yellow
    exit 1
}

function Write-Step($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }
function Write-Ok($msg)   { Write-Host "    $msg" -ForegroundColor Green }
function Write-Warn($msg) { Write-Host "    $msg" -ForegroundColor Yellow }

$rng = [Security.Cryptography.RandomNumberGenerator]::Create()

function New-UrlSafeToken([int]$bytes = 32) {
    $b = New-Object byte[] $bytes
    $rng.GetBytes($b)
    ([Convert]::ToBase64String($b)).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}

function New-FernetKey {
    # Fernet needs exactly 32 raw bytes, urlsafe-base64-encoded (44 chars incl. padding).
    $b = New-Object byte[] 32
    $rng.GetBytes($b)
    ([Convert]::ToBase64String($b)).Replace('+', '-').Replace('/', '_')
}

# ---- teardown modes -------------------------------------------------------

if ($Down) {
    Write-Step "Stopping the stack (data volumes kept)"
    docker compose --env-file $envFile -f $compose down
    exit $LASTEXITCODE
}

if ($Reset) {
    Write-Warn "This deletes the database and n8n workflow data. Ctrl+C now to cancel."
    Start-Sleep -Seconds 5
    Write-Step "Stopping the stack and deleting volumes"
    docker compose --env-file $envFile -f $compose down -v
    exit $LASTEXITCODE
}

if ($Logs) {
    docker compose --env-file $envFile -f $compose logs -f
    exit $LASTEXITCODE
}

# ---- 1. Docker check -------------------------------------------------------

Write-Step "Checking Docker"
$dockerCmd = Get-Command docker -ErrorAction SilentlyContinue
if (-not $dockerCmd) {
    Write-Warn "Docker is not installed or not on PATH."
    Write-Warn "Install Docker Desktop: https://www.docker.com/products/docker-desktop/"
    exit 1
}

$dockerRunning = $false
try { docker info *> $null; $dockerRunning = $true } catch { $dockerRunning = $false }

if (-not $dockerRunning) {
    Write-Warn "Docker daemon isn't running. Trying to start Docker Desktop..."
    $ddCandidates = @(
        "$env:ProgramFiles\Docker\Docker\Docker Desktop.exe",
        "$env:LOCALAPPDATA\Programs\DockerDesktop\Docker Desktop.exe"
    )
    $dd = $ddCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
    if ($dd) {
        Start-Process $dd
        $waited = 0
        while (-not $dockerRunning -and $waited -lt 120) {
            Start-Sleep -Seconds 3
            $waited += 3
            try { docker info *> $null; $dockerRunning = $true } catch {}
        }
    }
    if (-not $dockerRunning) {
        Write-Warn "Could not confirm Docker is running. Start Docker Desktop manually, then re-run this script."
        exit 1
    }
}
Write-Ok "Docker is running."

# ---- 2. .env bootstrap ------------------------------------------------------

Write-Step "Checking .env"
if (-not (Test-Path $envFile)) {
    Copy-Item $envExample $envFile
    Write-Ok "Created .env from .env.example."

    $devOwnerToken = New-UrlSafeToken
    $serviceToken = New-UrlSafeToken
    $fernetKey = New-FernetKey

    (Get-Content $envFile) |
        ForEach-Object {
            $_ -replace '^DEV_OWNER_TOKEN=.*', "DEV_OWNER_TOKEN=$devOwnerToken" `
               -replace '^SERVICE_TOKEN=.*', "SERVICE_TOKEN=$serviceToken" `
               -replace '^TOKEN_ENCRYPTION_KEY=.*', "TOKEN_ENCRYPTION_KEY=$fernetKey"
        } | Set-Content $envFile -Encoding utf8

    Write-Ok "Auto-generated DEV_OWNER_TOKEN, SERVICE_TOKEN, TOKEN_ENCRYPTION_KEY."
    Write-Warn "Gmail/OpenAI/Telegram/Discord keys are still blank in .env - the app runs"
    Write-Warn "fine without them (offline AI, no sending) until you add them. See QUICKSTART.md."
    $script:showToken = $devOwnerToken
}
else {
    Write-Ok ".env already exists - leaving it as-is."
    $existing = Get-Content $envFile | Where-Object { $_ -match '^DEV_OWNER_TOKEN=' }
    if ($existing) { $script:showToken = ($existing -split '=', 2)[1] }
}

$webPort = 3000
$webPortLine = Get-Content $envFile | Where-Object { $_ -match '^WEB_PORT=' } | Select-Object -First 1
if ($webPortLine) { $webPort = ($webPortLine -split '=', 2)[1].Trim() }
if (-not $webPort) { $webPort = 3000 }

# ---- 3. Build + start --------------------------------------------------------

Write-Step "Building and starting the stack (first run can take a few minutes)"
$composeFailed = $false
if ($Foreground) {
    docker compose --env-file $envFile -f $compose up --build
    exit $LASTEXITCODE
}
else {
    docker compose --env-file $envFile -f $compose up --build -d
    if ($LASTEXITCODE -ne 0) { $composeFailed = $true }
}

# ---- 4. Wait for health ------------------------------------------------------

Write-Step "Waiting for the API to become healthy"
$healthy = $false
for ($i = 0; $i -lt 60; $i++) {
    try {
        $resp = Invoke-WebRequest -Uri "http://localhost:8000/api/v1/health" -UseBasicParsing -TimeoutSec 2
        if ($resp.StatusCode -eq 200) { $healthy = $true; break }
    } catch {}
    Start-Sleep -Seconds 3
}

if ($healthy) {
    Write-Ok "API is healthy."
}
else {
    Write-Warn "API didn't report healthy within ~3 minutes. Check logs: .\start.ps1 -Logs"
}

if ($composeFailed) {
    Write-Warn "One or more containers failed to start (often a port already in use)."
    Write-Warn "Check: docker compose -f infra\docker-compose.yml ps"
}

Write-Step "Stack is up"
Write-Host "  Frontend      http://localhost:$webPort" -ForegroundColor White
Write-Host "  API + docs    http://localhost:8000/api/v1/docs" -ForegroundColor White
Write-Host "  n8n           http://localhost:5678" -ForegroundColor White
if ($script:showToken) {
    Write-Host "`n  Log in at http://localhost:$webPort with this token:" -ForegroundColor White
    Write-Host "  $script:showToken" -ForegroundColor Green
}
Write-Host "`n  Stop:    .\start.ps1 -Down" -ForegroundColor DarkGray
Write-Host "  Logs:    .\start.ps1 -Logs" -ForegroundColor DarkGray
Write-Host "  Next steps + API keys: see QUICKSTART.md" -ForegroundColor DarkGray
