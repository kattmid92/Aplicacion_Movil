param(
    [string]$DeviceSerial = ""
)

$ErrorActionPreference = "Stop"

$projectRoot = (Resolve-Path (Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) "..\..")).Path
$mobileDir = Join-Path $projectRoot "mobile"
$logsDir = Join-Path $projectRoot "logs"
$toolsDir = Join-Path $projectRoot "tools"
$python = Join-Path $projectRoot ".venv\Scripts\python.exe"
$cloudflared = Join-Path $toolsDir "cloudflared.exe"
$backendStdout = Join-Path $logsDir "api_stdout.log"
$backendStderr = Join-Path $logsDir "api_stderr.log"
$appId = "com.daniel.futbolia.futbolia_mobile"
$cloudflaredUrl = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe"
$buildNumber = [int][DateTimeOffset]::UtcNow.ToUnixTimeSeconds()

New-Item -ItemType Directory -Force -Path $logsDir, $toolsDir | Out-Null

function Get-AdbPath {
    $candidates = @(
        "C:\dev\android-sdk\platform-tools\adb.exe",
        (Join-Path $env:LOCALAPPDATA "Android\Sdk\platform-tools\adb.exe")
    )

    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path $candidate)) {
            return $candidate
        }
    }

    $command = Get-Command adb.exe -ErrorAction SilentlyContinue
    if ($command) {
        return $command.Source
    }

    throw "No encontre adb.exe en esta PC."
}

function Get-ConnectedDevice([string]$adbPath, [string]$serialHint) {
    if ($serialHint) {
        return $serialHint
    }

    $devices = & $adbPath devices |
        Select-Object -Skip 1 |
        Where-Object { $_ -match "device$" } |
        ForEach-Object { ($_ -split "\s+")[0] }

    if (-not $devices) {
        throw "No hay un Android conectado por adb."
    }

    return $devices[0]
}

function Test-BackendHealthy {
    try {
        $response = Invoke-WebRequest -UseBasicParsing "http://127.0.0.1:8000/salud" -TimeoutSec 5
        return $response.StatusCode -eq 200
    } catch {
        return $false
    }
}

function Ensure-Backend([string]$pythonPath) {
    if (-not (Test-Path $pythonPath)) {
        throw "No encontre el Python del entorno virtual en $pythonPath"
    }

    if (Test-BackendHealthy) {
        return
    }

    $listener = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue |
        Select-Object -First 1

    if ($listener) {
        throw "El puerto 8000 esta ocupado y /salud no responde como FutbolIA."
    }

    Start-Process `
        -FilePath $pythonPath `
        -ArgumentList "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8000" `
        -WorkingDirectory $projectRoot `
        -RedirectStandardOutput $backendStdout `
        -RedirectStandardError $backendStderr | Out-Null

    for ($i = 0; $i -lt 24; $i++) {
        Start-Sleep -Seconds 2
        if (Test-BackendHealthy) {
            return
        }
    }

    throw "La API no quedo saludable en http://127.0.0.1:8000/salud"
}

function Ensure-CloudflaredBinary([string]$binaryPath) {
    if (Test-Path $binaryPath) {
        return
    }

    Invoke-WebRequest -Uri $cloudflaredUrl -OutFile $binaryPath
}

function Get-QuickTunnelUrl([string]$binaryPath) {
    $existing = Get-CimInstance Win32_Process |
        Where-Object {
            $_.ExecutablePath -eq $binaryPath -and
            $_.CommandLine -like "*tunnel*--url*127.0.0.1:8000*"
        }

    foreach ($process in $existing) {
        Stop-Process -Id $process.ProcessId -Force
    }

    Start-Sleep -Seconds 1

    $logPath = Join-Path $logsDir ("cloudflared-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".log")

    Start-Process `
        -FilePath $binaryPath `
        -ArgumentList "tunnel", "--url", "http://127.0.0.1:8000", "--logfile", $logPath, "--loglevel", "info" `
        -WorkingDirectory $projectRoot | Out-Null

    for ($i = 0; $i -lt 30; $i++) {
        Start-Sleep -Seconds 2
        if (-not (Test-Path $logPath)) {
            continue
        }

        $raw = Get-Content -Raw $logPath -ErrorAction SilentlyContinue
        $matches = [regex]::Matches($raw, "https://[-a-zA-Z0-9.]+trycloudflare.com")
        if ($matches.Count -gt 0) {
            return $matches[$matches.Count - 1].Value
        }
    }

    throw "No pude obtener la URL publica de cloudflared."
}

function Invoke-External([scriptblock]$command, [string]$errorMessage) {
    & $command
    if ($LASTEXITCODE -ne 0) {
        throw $errorMessage
    }
}

function Set-AndroidNetworkWhitelist([string]$adbPath, [string]$deviceSerial, [string]$packageName) {
    try {
        $packageInfo = & $adbPath -s $deviceSerial shell cmd package list packages -U $packageName
        $uidMatch = [regex]::Match(($packageInfo | Out-String), "uid:(\d+)")

        if (-not $uidMatch.Success) {
            $packageDump = & $adbPath -s $deviceSerial shell dumpsys package $packageName
            $uidMatch = [regex]::Match(($packageDump | Out-String), "(userId|appId)=(\d+)")
        }

        if ($uidMatch.Success) {
            $uid = if ($uidMatch.Groups.Count -ge 3) {
                $uidMatch.Groups[$uidMatch.Groups.Count - 1].Value
            } else {
                $uidMatch.Groups[1].Value
            }
            & $adbPath -s $deviceSerial shell cmd netpolicy add restrict-background-whitelist $uid | Out-Null
        }
    } catch {
        Write-Warning "No pude agregar whitelist de datos en segundo plano: $($_.Exception.Message)"
    }

    try {
        & $adbPath -s $deviceSerial shell dumpsys deviceidle whitelist +$packageName | Out-Null
    } catch {
        Write-Warning "No pude agregar whitelist de battery optimization."
    }

    try {
        & $adbPath -s $deviceSerial shell cmd appops set $packageName RUN_IN_BACKGROUND allow | Out-Null
    } catch {
        Write-Warning "No pude fijar RUN_IN_BACKGROUND=allow."
    }
}

function Start-AndroidApp([string]$adbPath, [string]$deviceSerial, [string]$packageName) {
    & $adbPath -s $deviceSerial shell am start -n "$packageName/.MainActivity" | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "No pude abrir la app por adb. Abrela manualmente en el telefono."
    }
}

$adb = Get-AdbPath
$device = Get-ConnectedDevice -adbPath $adb -serialHint $DeviceSerial

Ensure-Backend -pythonPath $python
Ensure-CloudflaredBinary -binaryPath $cloudflared
$publicUrl = Get-QuickTunnelUrl -binaryPath $cloudflared

Push-Location $mobileDir
try {
    Invoke-External `
        { flutter build apk --debug --build-number=$buildNumber --dart-define=ENTORNO=dev --dart-define=API_BASE_URL=$publicUrl } `
        "Fallo el build Android."
} finally {
    Pop-Location
}

$apkPath = Join-Path $mobileDir "build\app\outputs\flutter-apk\app-debug.apk"

Invoke-External { & $adb -s $device install -r $apkPath } "No pude instalar el APK en el Android."
Set-AndroidNetworkWhitelist -adbPath $adb -deviceSerial $device -packageName $appId
Invoke-External { & $adb -s $device shell am force-stop $appId } "No pude detener la app antes de abrirla."
Start-AndroidApp -adbPath $adb -deviceSerial $device -packageName $appId

Write-Host ""
Write-Host "Android listo."
Write-Host "Device: $device"
Write-Host "API publica: $publicUrl"
Write-Host "APK: $apkPath"
