<#
PlantPulse v2 - Phase 4 (auto-restart added in Phase 7) - start the SEPARATE v2 Node-RED instance.

Usage (from the repo root):
    powershell -ExecutionPolicy Bypass -File scripts\start-nodered.ps1
    powershell -ExecutionPolicy Bypass -File scripts\start-nodered.ps1 -SetupOnly   # install nodes, don't start
    powershell -ExecutionPolicy Bypass -File scripts\start-nodered.ps1 -NoRestart   # no auto-restart

What it does:
 1. First run only: creates nodered\userdir (git-ignored) and installs the SAME palette nodes and
    versions v1 uses (Dashboard 2.0, PostgreSQL, e-mail) into it.
 2. Loads ONLY config\nodered.env into this process (least privilege: Node-RED never sees the
    database superuser password, the pp_api password or the model-signing key in .env).
 3. Runs node-red with its own user directory and the hardened settings file.
 4. Supervisor (Phase 7, resilience test R2): if Node-RED CRASHES (exits with an error code) it is
    started again after 5 s and the restart is written to nodered\userdir\restarts.log. This is what
    systemd / PM2 do in production. Found by R2: stopping the database crashed Node-RED, because
    node-red-contrib-postgresql leaves a busy pool connection without an error listener. A clean stop
    or Ctrl+C really stops; 5 crashes within 10 minutes stop the supervisor (no endless crash loop).
v1 (C:\Users\User\.node-red) is never used or changed. Only one Node-RED can use port 1880,
so stop v1's Node-RED first.
#>
param([switch]$SetupOnly, [switch]$NoRestart)
$ErrorActionPreference = "Stop"

$root     = Split-Path -Parent $PSScriptRoot
$envFile  = Join-Path $root "config\nodered.env"
$userDir  = Join-Path $root "nodered\userdir"
$settings = Join-Path $root "nodered\settings_snippet.js"

# ---- 1. palette nodes for the v2 instance (pinned to the versions v1 uses)
if (-not (Test-Path (Join-Path $userDir "node_modules\node-red-contrib-postgresql"))) {
    Write-Host "First run: installing Node-RED palette nodes into nodered\userdir ..."
    New-Item -ItemType Directory -Force $userDir | Out-Null
    $pkg = @'
{
  "name": "plantpulse-v2-node-red",
  "description": "Palette for the separate PlantPulse v2 Node-RED instance (created by scripts/start-nodered.ps1)",
  "version": "2.0.0",
  "private": true,
  "dependencies": {
    "@flowfuse/node-red-dashboard": "1.30.2",
    "node-red-contrib-postgresql": "0.15.4",
    "node-red-node-email": "5.2.5"
  }
}
'@
    [IO.File]::WriteAllText((Join-Path $userDir "package.json"), $pkg)
    Push-Location $userDir
    try {
        npm install --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { throw "npm install failed" }
    } finally { Pop-Location }
}
if ($SetupOnly) { Write-Host "Setup done (nodered\userdir ready)."; exit 0 }

# ---- 2. load config\nodered.env into THIS process only
if (-not (Test-Path $envFile)) { throw "config\nodered.env not found - run: python scripts/gen_secrets.py" }
$loaded = 0
foreach ($line in Get-Content $envFile) {
    if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
        [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], "Process")
        $loaded++
    }
}
foreach ($k in "NODE_RED_ADMIN_HASH", "NODE_RED_CREDENTIAL_SECRET", "PP_HMAC_MASTER", "PP_API_KEY", "PP_REPLAY_FILE") {
    if (-not [Environment]::GetEnvironmentVariable($k, "Process")) {
        throw "$k is empty in config\nodered.env - run: python scripts/gen_secrets.py"
    }
}
foreach ($k in "PP_SMTP_HOST", "PP_SMTP_PORT", "PP_ALERT_TO") {
    if (-not [Environment]::GetEnvironmentVariable($k, "Process")) {
        Write-Warning "$k is empty in config\nodered.env - alert e-mails will not work"
    }
}

# ---- 3. start (port 1880 must be free: v1's Node-RED uses it too)
if (Get-NetTCPConnection -LocalPort 1880 -State Listen -ErrorAction SilentlyContinue) {
    throw "Port 1880 is already in use - stop the other Node-RED (v1?) first."
}
Write-Host "Loaded $loaded settings from config\nodered.env (values not shown)."
Write-Host ("Starting PlantPulse v2 Node-RED" + $(if ($NoRestart) { "" } else { " (auto-restart on crash)" }))
Write-Host "  editor:    http://127.0.0.1:1880  (user admin, password = NODE_RED_ADMIN_PASSWORD in .env)"
Write-Host "  dashboard: http://127.0.0.1:1880/dashboard"

# ---- 4. supervisor: restart after a crash
$restartLog = Join-Path $userDir "restarts.log"
$ctrlC = -1073741510                          # 0xC000013A = stopped with Ctrl+C on Windows
$crashes = @()
while ($true) {
    & node-red --userDir $userDir --settings $settings
    $code = $LASTEXITCODE
    if ($NoRestart -or $code -eq 0 -or $code -eq $ctrlC) { break }       # clean stop / Ctrl+C
    $now = Get-Date
    $crashes = @($crashes | Where-Object { $_ -gt $now.AddMinutes(-10) }) + $now
    $line = "{0:yyyy-MM-dd HH:mm:ss} Node-RED exited with code {1} (crash {2} in the last 10 min)" -f $now, $code, $crashes.Count
    Add-Content -Path $restartLog -Value $line
    if ($crashes.Count -ge 5) {
        Write-Warning "$line - giving up after 5 crashes in 10 minutes; see the log above. Not restarting."
        exit $code
    }
    Write-Warning "$line - restarting in 5 s (logged to nodered\userdir\restarts.log)"
    Start-Sleep -Seconds 5
}
