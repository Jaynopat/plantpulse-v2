<#
PlantPulse v2 - Phase 4 - start the SEPARATE v2 Node-RED instance.

Usage (from the repo root):
    powershell -ExecutionPolicy Bypass -File scripts\start-nodered.ps1
    powershell -ExecutionPolicy Bypass -File scripts\start-nodered.ps1 -SetupOnly   # install nodes, don't start

What it does:
 1. First run only: creates nodered\userdir (git-ignored) and installs the SAME palette nodes and
    versions v1 uses (Dashboard 2.0, PostgreSQL, e-mail) into it.
 2. Loads ONLY config\nodered.env into this process (least privilege: Node-RED never sees the
    database superuser password, the pp_api password or the model-signing key in .env).
 3. Runs node-red with its own user directory and the hardened settings file.
v1 (C:\Users\User\.node-red) is never used or changed. Only one Node-RED can use port 1880,
so stop v1's Node-RED first.
#>
param([switch]$SetupOnly)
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
Write-Host "Starting PlantPulse v2 Node-RED"
Write-Host "  editor:    http://127.0.0.1:1880  (user admin, password = NODE_RED_ADMIN_PASSWORD in .env)"
Write-Host "  dashboard: http://127.0.0.1:1880/dashboard"
& node-red --userDir $userDir --settings $settings
