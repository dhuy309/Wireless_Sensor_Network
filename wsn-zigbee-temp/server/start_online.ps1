# Khởi động server FastAPI (dùng .env: Aiven PostgreSQL) + Cloudflare Quick Tunnel
# để có URL HTTPS công khai cho gateway ESP32-C6 gọi mà không cần cấu hình router.
#
# Cách dùng (từ thư mục server/):
#   .\start_online.ps1            # dùng python venv + cloudflared trong PATH / ~/.dsh/tools
#   .\start_online.ps1 -Restart   # dừng tiến trình cũ (uvicorn + cloudflared) rồi chạy lại
#
# LƯU Ý: Quick Tunnel (trycloudflare.com) là miễn phí, không cần tài khoản, nhưng
#   - URL đổi mỗi lần chạy lại cloudflared;
#   - chỉ sống khi máy này bật và tiến trình cloudflared còn chạy.
# URL cố định: deploy lên Render theo render.yaml (xem README mục 7).
param(
    [int]$Port = 8000,
    [switch]$Restart
)

$ErrorActionPreference = "Stop"
$ServerDir = $PSScriptRoot
$Python = Join-Path $ServerDir ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) { throw "Khong tim thay $Python - hay tao venv va pip install -r requirements.txt" }

$Cloudflared = (Get-Command cloudflared -ErrorAction SilentlyContinue).Source
if (-not $Cloudflared) {
    $candidates = @(
        (Join-Path $env:USERPROFILE ".dsh\tools\cloudflared.exe"),
        (Join-Path $env:LOCALAPPDATA "cloudflared\cloudflared.exe")
    )
    $Cloudflared = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $Cloudflared) {
    throw "Khong tim thay cloudflared.exe. Tai tai: https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
}

function Stop-PortOwner {
    param([int]$ListenPort)
    $conns = Get-NetTCPConnection -LocalPort $ListenPort -State Listen -ErrorAction SilentlyContinue
    foreach ($c in ($conns | Select-Object -ExpandProperty OwningProcess -Unique)) {
        if ($c -and $c -ne $PID) { Stop-Process -Id $c -Force -ErrorAction SilentlyContinue }
    }
}

if ($Restart) {
    Stop-PortOwner -ListenPort $Port
    Get-Process cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 1
}

# 1. Kiem tra cong da co server chua
$listening = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
if (-not $listening) {
    Write-Host "[1/3] Khoi dong uvicorn tren cong $Port..." -ForegroundColor Cyan
    $logOut = Join-Path $ServerDir "uvicorn.out.log"
    $logErr = Join-Path $ServerDir "uvicorn.err.log"
    Start-Process -FilePath $Python -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "$Port" `
        -WorkingDirectory $ServerDir -WindowStyle Hidden `
        -RedirectStandardOutput $logOut -RedirectStandardError $logErr | Out-Null
    $ok = $false
    foreach ($i in 1..30) {
        Start-Sleep -Milliseconds 500
        try {
            $h = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/healthz" -TimeoutSec 3
            if ($h.status -eq "ok") { $ok = $true; break }
        } catch { }
    }
    if (-not $ok) { throw "Server khong khoi dong kip. Xem $logErr" }
} else {
    Write-Host "[1/3] Server da chay san tren cong $Port" -ForegroundColor DarkGray
}
$health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/healthz" -TimeoutSec 5
Write-Host "      health: status=$($health.status) db=$($health.db)" -ForegroundColor DarkGray

# 2. Khoi dong Cloudflare Quick Tunnel
$tunnelRunning = Get-Process cloudflared -ErrorAction SilentlyContinue
$errLog = Join-Path $ServerDir "cloudflared.err.log"
$outLog = Join-Path $ServerDir "cloudflared.out.log"
if ($tunnelRunning -and -not $Restart -and (Test-Path $errLog)) {
    $url = (Select-String -Path $errLog -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' -AllMatches |
        ForEach-Object { $_.Matches.Value } | Select-Object -Last 1)
} else {
    Write-Host "[2/3] Khoi dong cloudflared quick tunnel -> http://127.0.0.1:$Port ..." -ForegroundColor Cyan
    Remove-Item $errLog, $outLog -Force -ErrorAction SilentlyContinue
    Start-Process -FilePath $Cloudflared -ArgumentList "tunnel", "--url", "http://127.0.0.1:$Port", "--no-autoupdate" `
        -WindowStyle Hidden -RedirectStandardOutput $outLog -RedirectStandardError $errLog | Out-Null
    $url = $null
    foreach ($i in 1..40) {
        Start-Sleep -Seconds 1
        if (Test-Path $errLog) {
            $url = (Select-String -Path $errLog -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' -AllMatches |
                ForEach-Object { $_.Matches.Value } | Select-Object -Last 1)
            if ($url) { break }
        }
    }
}
if (-not $url) { throw "Khong lay duoc URL trycloudflare. Xem log: $errLog" }

# 3. Kiem tra URL cong khai
Write-Host "[3/3] Kiem tra URL cong khai: $url/healthz" -ForegroundColor Cyan
$publicHealth = $null
foreach ($i in 1..20) {
    try {
        $publicHealth = Invoke-RestMethod -Uri "$url/healthz" -TimeoutSec 8
        if ($publicHealth.status -eq "ok") { break }
    } catch { Start-Sleep -Seconds 1 }
}
Write-Host ""
Write-Host "Server online:" -ForegroundColor Green
Write-Host "  Dashboard : $url/" -ForegroundColor White
Write-Host "  Health    : $url/healthz" -ForegroundColor White
Write-Host "  Gateway   : $url/api/v1/gateway/sync  (header X-Gateway-Key)" -ForegroundColor White
if ($publicHealth -and $publicHealth.status -eq "ok") {
    Write-Host "  Public health: OK (db=$($publicHealth.db))" -ForegroundColor Green
} else {
    Write-Host "  Public health: chua kiem tra duoc (DNS co the tre 1-2 phut)" -ForegroundColor Yellow
}
