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

.EXAMPLE
    .\build_all.ps1 -Target relay1
    .\build_all.ps1 -Target leaf3 -Port COM5 -Action flash
    .\build_all.ps1 -Target gateway -Port COM6 -Action flash-monitor
#>
param(
    [ValidateSet("all", "gateway", "relay1", "relay2", "leaf3", "leaf4", "leaf5")]
    [string]$Target = "all",

    [ValidateSet("build", "flash", "monitor", "flash-monitor")]
    [string]$Action = "build",

    [string]$Port = ""
)

$ErrorActionPreference = "Stop"
$FwRoot = Split-Path -Parent $MyInvocation.MyCommand.Path

function Invoke-IdfTarget {
    param([string]$ProjDir, [string]$BuildDir, [string]$DefaultsFiles, [string]$IdfTarget)

    $portArg = ""
    if ($Port -ne "") { $portArg = "-p $Port" }

    $actCmd = "build"
    $useLowMemNinja = $false
    if ($Action -eq "build") { $useLowMemNinja = $true }
    elseif ($Action -eq "flash") { $actCmd = "$portArg flash" }
    elseif ($Action -eq "monitor") { $actCmd = "$portArg monitor" }
    elseif ($Action -eq "flash-monitor") { $actCmd = "$portArg flash monitor" }

    Write-Host ">>> [$BuildDir] Target=$IdfTarget | Defaults=$DefaultsFiles | Action=$Action" -ForegroundColor Cyan

    $initBat = "C:\Espressif\idf_cmd_init.bat"
    Push-Location $ProjDir
    try {
        if (Test-Path $initBat) {
            # Run idf_cmd_init.bat from C:\Espressif first to avoid cmd.exe ')' bug when workspace path has parentheses like 'New folder (2)'
            # Use 'ninja -j 2' directly for build so laptops with tight RAM never hit cc1plus out-of-memory
            if ($useLowMemNinja) {
                $reconf = ""
                if (-not (Test-Path "$ProjDir\$BuildDir\build.ninja")) {
                    $reconf = "idf.py -B $BuildDir -DIDF_TARGET=$IdfTarget -DSDKCONFIG_DEFAULTS=`"$DefaultsFiles`" -DSDKCONFIG=$BuildDir/sdkconfig reconfigure && "
                }
                $inner = "cd /d C:\Espressif && call C:\Espressif\idf_cmd_init.bat esp-idf-29323a3f5a0574597d6dbaa0af20c775 >nul 2>&1 && cd /d `"$ProjDir`" && ${reconf}ninja -C $BuildDir -j 2"
            } else {
                $inner = "cd /d C:\Espressif && call C:\Espressif\idf_cmd_init.bat esp-idf-29323a3f5a0574597d6dbaa0af20c775 >nul 2>&1 && cd /d `"$ProjDir`" && idf.py -B $BuildDir -DIDF_TARGET=$IdfTarget -DSDKCONFIG_DEFAULTS=`"$DefaultsFiles`" -DSDKCONFIG=$BuildDir/sdkconfig $actCmd"
            }
            cmd /c $inner
        } else {
            idf.py -B $BuildDir -DIDF_TARGET=$IdfTarget -DSDKCONFIG_DEFAULTS="$DefaultsFiles" -DSDKCONFIG="$ProjDir\$BuildDir\sdkconfig" $actCmd.Split(" ")
        }
    } finally {
        Pop-Location
    }
    if ($LASTEXITCODE -ne 0) {
        throw "Build/Flash failed for $BuildDir (exit code $LASTEXITCODE)"
    }
}

function Run-Profile([string]$Name) {
    if ($Name -eq "gateway") {
        Invoke-IdfTarget -ProjDir "$FwRoot\gateway" -BuildDir "build_gateway" -DefaultsFiles "sdkconfig.defaults" -IdfTarget "esp32c6"
    } else {
        $defs = "sdkconfig.defaults;profiles/$Name.defaults"
        Invoke-IdfTarget -ProjDir "$FwRoot\node" -BuildDir "build_$Name" -DefaultsFiles $defs -IdfTarget "esp32h2"
    }
}

if ($Target -eq "all") {
    Run-Profile "gateway"
    Run-Profile "relay1"
    Run-Profile "leaf3"
} else {
    Run-Profile $Target
}
