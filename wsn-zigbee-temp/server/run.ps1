param(
    [string]$BindHost = "0.0.0.0",
    [int]$Port = 8000,
    [switch]$Reload,
    [switch]$Sqlite
)

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$VenvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    Write-Error "Khong tim thay .venv\Scripts\python.exe. Vui long tao virtualenv va cai requirements.txt truoc."
    exit 1
}

$EnvFile = Join-Path $PSScriptRoot ".env"
$EnvExample = Join-Path $PSScriptRoot ".env.example"
if ((-not (Test-Path $EnvFile)) -and (Test-Path $EnvExample) -and (-not $Sqlite)) {
    Write-Host "[INFO] Chua co file .env -> Sao chep tu .env.example" -ForegroundColor Yellow
    Copy-Item $EnvExample $EnvFile
}

if ($Sqlite) {
    $env:DATABASE_URL = "sqlite:///./wsn_dev.db"
    Write-Host "[INFO] Dang chay che do SQLite cuc bo: $($env:DATABASE_URL)" -ForegroundColor Cyan
}

$UvicornArgs = @("-m", "uvicorn", "app.main:app", "--host", $BindHost, "--port", "$Port")
if ($Reload) {
    $UvicornArgs += "--reload"
}

Write-Host "[START] WSN Zigbee Server tai http://127.0.0.1:$Port" -ForegroundColor Green
# uvicorn in log ra stderr; PowerShell 5.1 voi ErrorActionPreference Stop se coi do la loi va dung server.
$ErrorActionPreference = "Continue"
& $VenvPython @UvicornArgs
