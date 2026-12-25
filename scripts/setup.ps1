# KhmerDub AI — Automated Idempotent Setup Script (Windows PowerShell + Docker Desktop)
# Usage:
#   .\scripts\setup.ps1
#   .\scripts\setup.ps1 -Gpu
#   .\scripts\setup.ps1 -NoBuild

param(
    [switch]$Gpu,
    [switch]$NoBuild
)

$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $RootDir

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  KhmerDub AI - Automated Windows Setup" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# 1. Verify Docker & Compose v2
if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Error "Docker is not installed. Install Docker Desktop with WSL2 backend: https://docs.docker.com/desktop/install/windows-install/"
}
docker compose version | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Error "Docker Compose v2 ('docker compose') is not available."
}
docker info | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Error "Docker Desktop is not running. Start Docker Desktop and re-run this script."
}
Write-Host "[ OK ] Docker & Docker Compose v2 detected." -ForegroundColor Green

# 2. Check disk space
$drive = (Get-Item $RootDir).PSDrive
if ($drive) {
    $freeGB = [math]::Floor($drive.Free / 1GB)
    if ($freeGB -lt 10) {
        Write-Warning "Low disk space (~${freeGB} GB free). At least 10 GB is recommended."
    } else {
        Write-Host "[ OK ] Available disk space: ~${freeGB} GB" -ForegroundColor Green
    }
}

# 3. Ensure data directories exist
foreach ($sub in @("uploads", "outputs", "temp", "projects", "voice_profiles", "toolkit", "logs", "model_cache")) {
    New-Item -ItemType Directory -Force -Path (Join-Path $RootDir "data\$sub") | Out-Null
}
Write-Host "[ OK ] Persistent data directories verified." -ForegroundColor Green

# 4. Create .env from .env.example if missing
$envPath = Join-Path $RootDir ".env"
if (-not (Test-Path $envPath)) {
    Copy-Item (Join-Path $RootDir ".env.example") $envPath
    $bytes = New-Object byte[] 24
    [System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $secret = ($bytes | ForEach-Object { $_.ToString("x2") }) -join ""
    $content = Get-Content $envPath -Raw
    $content = $content -replace "(?m)^VOXCPM_INTERNAL_SECRET=.*$", "VOXCPM_INTERNAL_SECRET=$secret"
    Set-Content -Path $envPath -Value $content -NoNewline
    Write-Host "[ OK ] Created .env from .env.example (with generated VOXCPM_INTERNAL_SECRET)." -ForegroundColor Green
} else {
    Write-Host "[ OK ] Existing .env preserved." -ForegroundColor Green
}

# Parse ports from .env
$backendPort = "8000"
$frontendPort = "5173"
Get-Content $envPath | ForEach-Object {
    if ($_ -match "^BACKEND_PORT=(.+)$") { $backendPort = $Matches[1].Trim().Trim('"') }
    if ($_ -match "^FRONTEND_PORT=(.+)$") { $frontendPort = $Matches[1].Trim().Trim('"') }
}

# 5. Build and start services
$composeArgs = @("compose", "-f", "compose.yaml")
if ($Gpu) {
    $composeArgs += @("-f", "compose.gpu.yaml")
    Write-Host "[INFO] Starting KhmerDub AI in NVIDIA GPU Docker mode..." -ForegroundColor Blue
} else {
    Write-Host "[INFO] Starting KhmerDub AI in standard Docker mode..." -ForegroundColor Blue
}
$composeArgs += @("up", "-d")
if (-not $NoBuild) { $composeArgs += "--build" }

& docker @composeArgs
if ($LASTEXITCODE -ne 0) {
    Write-Error "Docker Compose startup failed. Run 'docker compose logs' for details."
}

# 6. Wait for readiness
Write-Host "[INFO] Waiting for backend health at http://localhost:$backendPort/api/health ..." -ForegroundColor Blue
$ready = $false
for ($i = 0; $i -lt 45; $i++) {
    try {
        $resp = Invoke-WebRequest -Uri "http://localhost:$backendPort/api/health" -UseBasicParsing -TimeoutSec 3
        if ($resp.StatusCode -eq 200) { $ready = $true; break }
    } catch {}
    Start-Sleep -Seconds 2
}
if (-not $ready) {
    Write-Error "Backend did not become healthy within 90 seconds. Check 'docker compose logs backend'."
}
Write-Host "[ OK ] Backend API is healthy!" -ForegroundColor Green

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host "  KhmerDub AI is Ready!" -ForegroundColor Green
Write-Host "  Web App:      http://localhost:$frontendPort"
Write-Host "  Backend API:  http://localhost:$backendPort"
Write-Host "  Swagger Docs: http://localhost:$backendPort/docs"
Write-Host "  Diagnostics:  .\scripts\doctor.ps1"
Write-Host "============================================================" -ForegroundColor Green
