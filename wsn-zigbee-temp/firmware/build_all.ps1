<#
.SYNOPSIS
    Build hoặc nạp (flash) firmware ESP-IDF cho toàn bộ hệ thống WSN Zigbee (EE4552):
      - gateway : ESP32-C6 (Zigbee Coordinator + Wi-Fi HTTP Client)
      - relay1  : ESP32-H2-MINI-1-H4S + MCP9808 (Node 1 - Zigbee Router)
      - relay2  : ESP32-H2-MINI-1-H4S + MCP9808 (Node 2 - Zigbee Router)
      - leaf3   : ESP32-H2-MINI-1-H4S + MCP9808 (Node 3 - Sleepy End Device)
      - leaf4   : ESP32-H2-MINI-1-H4S + MCP9808 (Node 4 - Sleepy End Device)
      - leaf5   : ESP32-H2-MINI-1-H4S + MCP9808 (Node 5 - Sleepy End Device)
      - all     : Build kiểm tra cả gateway + relay1 + leaf3

.DESCRIPTION
    Tự nhận môi trường ESP-IDF:
      - Ưu tiên C:\Espressif\idf_cmd_init.bat (launcher chuẩn của Espressif) nếu có
      - Nếu không có, dùng trực tiếp ESP-IDF v6.1.1 tại C:\esp\v6.1.1\esp-idf
        (python venv: C:\Espressif\tools\python\v6.1.1\venv)

    Gateway sẽ tự động dùng thêm file gateway\sdkconfig.local.defaults (nếu có)
    để điền Wi-Fi SSID/password, URL server và API key mà không cần sửa file
    sdkconfig.defaults đang được commit trong repo.

.EXAMPLE
    .\build_all.ps1 -Target relay1
    .\build_all.ps1 -Target leaf3 -Port COM5 -Action flash
    .\build_all.ps1 -Target gateway -Port COM6 -Action flash-monitor
    .\build_all.ps1 -Target leaf4 -Port COM9 -Action erase-flash
#>
param(
    [ValidateSet("all", "gateway", "relay1", "relay2", "leaf3", "leaf4", "leaf5")]
    [string]$Target = "all",

    [ValidateSet("build", "flash", "monitor", "flash-monitor", "erase", "erase-flash")]
    [string]$Action = "build",

    [string]$Port = ""
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot

$IdfInitBat = "C:\Espressif\idf_cmd_init.bat"
$UseInitBat = Test-Path $IdfInitBat

$LocalIdfPath = "C:\esp\v6.1.1\esp-idf"
$LocalIdfPython = "C:\Espressif\tools\python\v6.1.1\venv\Scripts\python.exe"
$LocalNinja = Get-ChildItem "C:\Espressif\tools\ninja" -Recurse -Filter ninja.exe -ErrorAction SilentlyContinue |
    Sort-Object FullName -Descending | Select-Object -First 1 -ExpandProperty FullName

if (-not $UseInitBat) {
    if (-not (Test-Path "$LocalIdfPath\tools\idf.py") -or -not (Test-Path $LocalIdfPython)) {
        throw "Khong tim thay ESP-IDF. Can co '$IdfInitBat' hoac '$LocalIdfPath' + '$LocalIdfPython'."
    }
    $env:IDF_PATH = $LocalIdfPath
    $env:IDF_TOOLS_PATH = "C:\Espressif"
    $env:IDF_PYTHON_ENV_PATH = Split-Path -Parent (Split-Path -Parent $LocalIdfPython)
    $env:ESP_IDF_VERSION = "6.1.1"
    $env:PYTHONUTF8 = "1"

    # Them cmake/ninja/compiler/ccache cua ESP-IDF vao PATH cua process hien tai
    foreach ($exe in @('cmake.exe', 'ninja.exe', 'riscv32-esp-elf-gcc.exe', 'xtensa-esp-elf-gcc.exe', 'ccache.exe')) {
        $hit = Get-ChildItem "C:\Espressif\tools" -Recurse -Filter $exe -ErrorAction SilentlyContinue |
            Sort-Object FullName -Descending | Select-Object -First 1
        if ($hit) { $env:PATH = "$($hit.DirectoryName);$env:PATH" }
    }
    $env:PATH = "$(Split-Path -Parent $LocalIdfPython);$env:PATH"
    Write-Host ">>> Dung ESP-IDF v6.1.1 tai $LocalIdfPath (khong qua idf_cmd_init.bat)" -ForegroundColor DarkGray
}

function Invoke-IdfCmd {
    param([string]$ProjDir, [string[]]$IdfArgs)

    Push-Location $ProjDir
    $prevEap = $ErrorActionPreference
    # idf.py ghi note/canh bao Kconfig ra stderr; voi PowerShell 5.1 + Stop thi stderr bi coi la loi.
    $ErrorActionPreference = "Continue"
    try {
        if ($UseInitBat) {
            $quoted = ($IdfArgs | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } }) -join ' '
            $inner = "cd /d C:\Espressif && call C:\Espressif\idf_cmd_init.bat esp-idf-29323a3f5a0574597d6dbaa0af20c775 >nul 2>&1 && cd /d `"$ProjDir`" && idf.py $quoted"
            cmd /c $inner
        } else {
            & $LocalIdfPython "$env:IDF_PATH\tools\idf.py" @IdfArgs
        }
        $rc = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $prevEap
        Pop-Location
    }
    if ($rc -ne 0) { throw "idf.py command failed (exit code $rc): $($IdfArgs -join ' ')" }
}

function Invoke-NinjaBuild {
    param([string]$ProjDir, [string]$BuildDir)

    Push-Location $ProjDir
    $prevEap = $ErrorActionPreference
    # PowerShell 5.1 coi moi dong stderr cua ninja (vd. canh bao Kconfig) la loi
    # khi ErrorActionPreference=Stop -> tam dat Continue va kiem tra LASTEXITCODE.
    $ErrorActionPreference = "Continue"
    try {
        if ($LocalNinja) {
            & $LocalNinja -C $BuildDir -j 2
        } else {
            & $LocalIdfPython -m ninja -C $BuildDir -j 2
        }
        if ($LASTEXITCODE -ne 0) { throw "ninja build failed (exit code $LASTEXITCODE)" }
    } finally {
        $ErrorActionPreference = $prevEap
        Pop-Location
    }
}

function Invoke-IdfTarget {
    param([string]$ProjDir, [string]$BuildDir, [string]$DefaultsFiles, [string]$IdfTarget)

    $baseArgs = @(
        "-B", $BuildDir,
        "-DIDF_TARGET=$IdfTarget",
        "-DSDKCONFIG_DEFAULTS=$DefaultsFiles",
        "-DSDKCONFIG=$BuildDir\sdkconfig"
    )
    $portArgs = @()
    if ($Port -ne "") { $portArgs = @("-p", $Port) }

    Write-Host ">>> [$BuildDir] Target=$IdfTarget | Defaults=$DefaultsFiles | Action=$Action" -ForegroundColor Cyan

    switch ($Action) {
        "build" {
            $ninjaFile = Join-Path $ProjDir (Join-Path $BuildDir "build.ninja")
            $sdkFile = Join-Path $ProjDir (Join-Path $BuildDir "sdkconfig")
            $needsReconf = (-not (Test-Path $ninjaFile)) -or (-not (Test-Path $sdkFile))
            if (-not $needsReconf) {
                $cfgFiles = @()
                foreach ($d in ($DefaultsFiles -split ';')) {
                    $p = Join-Path $ProjDir $d.Trim()
                    if (Test-Path $p) { $cfgFiles += $p }
                }
                $pt = Join-Path $ProjDir "partitions.csv"
                if (Test-Path $pt) { $cfgFiles += $pt }
                $nt = (Get-Item $ninjaFile).LastWriteTimeUtc
                if ($cfgFiles | Where-Object { (Get-Item $_).LastWriteTimeUtc -gt $nt }) { $needsReconf = $true }
            }
            if ($needsReconf) {
                Invoke-IdfCmd -ProjDir $ProjDir -IdfArgs ($baseArgs + @("reconfigure"))
            }
            Invoke-NinjaBuild -ProjDir $ProjDir -BuildDir $BuildDir
        }
        "flash" { Invoke-IdfCmd -ProjDir $ProjDir -IdfArgs ($baseArgs + $portArgs + @("flash")) }
        "monitor" { Invoke-IdfCmd -ProjDir $ProjDir -IdfArgs ($baseArgs + $portArgs + @("monitor")) }
        "flash-monitor" { Invoke-IdfCmd -ProjDir $ProjDir -IdfArgs ($baseArgs + $portArgs + @("flash", "monitor")) }
        "erase" { Invoke-IdfCmd -ProjDir $ProjDir -IdfArgs ($baseArgs + $portArgs + @("erase-flash")) }
        "erase-flash" {
            Invoke-IdfCmd -ProjDir $ProjDir -IdfArgs ($baseArgs + $portArgs + @("erase-flash"))
            Invoke-IdfCmd -ProjDir $ProjDir -IdfArgs ($baseArgs + $portArgs + @("flash"))
        }
    }
}

function Run-Profile([string]$Name) {
    if ($Name -eq "gateway") {
        $defs = "sdkconfig.defaults"
        $localDef = Join-Path $Root "gateway\sdkconfig.local.defaults"
        $usedSdk = Join-Path $Root "gateway\build_gateway\sdkconfig"
        if (Test-Path $localDef) {
            $defs = "sdkconfig.defaults;sdkconfig.local.defaults"
            if ((Test-Path $usedSdk) -and ((Get-Item $localDef).LastWriteTimeUtc -gt (Get-Item $usedSdk).LastWriteTimeUtc)) {
                Write-Host "[INFO] sdkconfig.local.defaults moi hon build cu -> xoa build_gateway\sdkconfig de ap dung cau hinh mang moi" -ForegroundColor Yellow
                Remove-Item $usedSdk -Force
            }
        }
        Invoke-IdfTarget -ProjDir "$Root\gateway" -BuildDir "build_gateway" -DefaultsFiles $defs -IdfTarget "esp32c6"
    } else {
        $defs = "sdkconfig.defaults;profiles/$Name.defaults"
        Invoke-IdfTarget -ProjDir "$Root\node" -BuildDir "build_$Name" -DefaultsFiles $defs -IdfTarget "esp32h2"
    }
}

if ($Target -eq "all") {
    Run-Profile "gateway"
    Run-Profile "relay1"
    Run-Profile "leaf3"
} else {
    Run-Profile $Target
}

Write-Host ">>> Hoan tat: Target=$Target | Action=$Action" -ForegroundColor Green
