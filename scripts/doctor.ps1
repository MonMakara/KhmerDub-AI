# KhmerDub AI — Windows Diagnostics Script
$RootDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $RootDir

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  KhmerDub AI - System & Installation Diagnostics" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

$pass = 0; $warn = 0; $fail = 0
function Pass($m) { Write-Host "[PASS] $m" -ForegroundColor Green; $script:pass++ }
function Warn($m) { Write-Host "[WARN] $m" -ForegroundColor Yellow; $script:warn++ }
function Fail($m) { Write-Host "[FAIL] $m" -ForegroundColor Red; $script:fail++ }

if (Get-Command docker -ErrorAction SilentlyContinue) { Pass "Docker CLI found" } else { Fail "Docker CLI not found" }
docker compose version | Out-Null
if ($LASTEXITCODE -eq 0) { Pass "Docker Compose v2 found" } else { Fail "Docker Compose v2 not found" }
docker info | Out-Null
if ($LASTEXITCODE -eq 0) { Pass "Docker daemon is running" } else { Fail "Docker daemon is not running" }

$backendPort = "8000"; $frontendPort = "5173"; $voxPort = "8002"
$envPath = Join-Path $RootDir ".env"
if (Test-Path $envPath) {
    Pass ".env configuration exists"
    Get-Content $envPath | ForEach-Object {
        if ($_ -match "^BACKEND_PORT=(.+)$") { $backendPort = $Matches[1].Trim().Trim('"') }
        if ($_ -match "^FRONTEND_PORT=(.+)$") { $frontendPort = $Matches[1].Trim().Trim('"') }
        if ($_ -match "^VOXCPM_PORT=(.+)$") { $voxPort = $Matches[1].Trim().Trim('"') }
    }
} else {
    Warn ".env missing (run .\scripts\setup.ps1)"
}

try {
    $h = Invoke-RestMethod -Uri "http://localhost:$backendPort/api/health" -TimeoutSec 3
    Pass "Backend API healthy on port $backendPort (FFmpeg: $($h.system_info.ffmpeg_available))"
} catch {
    Warn "Backend API not reachable at http://localhost:$backendPort/api/health"
}

try {
    $r = Invoke-WebRequest -Uri "http://localhost:$frontendPort" -UseBasicParsing -TimeoutSec 3
    if ($r.StatusCode -eq 200) { Pass "Frontend UI reachable at http://localhost:$frontendPort" }
} catch {
    Warn "Frontend UI not reachable at http://localhost:$frontendPort"
}

if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) {
    Pass "NVIDIA GPU driver detected"
} else {
    Warn "No NVIDIA GPU detected (CPU mode works; VoxCPM2 cloning requires NVIDIA GPU)"
}

if (Test-Path (Join-Path $RootDir "data\model_cache\voxcpm2\model.safetensors")) {
    Pass "VoxCPM2 weights cached locally"
} else {
    Warn "VoxCPM2 weights not cached (optional)"
}

try {
    $vh = Invoke-RestMethod -Uri "http://localhost:$voxPort/health" -TimeoutSec 2
    Pass "VoxCPM2 worker online ($($vh.gpu_name))"
} catch {
    Warn "VoxCPM2 worker offline on port $voxPort (optional)"
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  Summary: $pass passed | $warn warnings | $fail failures"
Write-Host "============================================================" -ForegroundColor Cyan
if ($fail -gt 0) { exit 1 }
