# Phase 2: Free remote HTTPS setup for Jarvis (Tailscale recommended, or Cloudflare Tunnel).
# Usage:
#   powershell -ExecutionPolicy Bypass -File tools\setup_remote.ps1 -Mode tailscale
#   powershell -ExecutionPolicy Bypass -File tools\setup_remote.ps1 -Mode cloudflare
param(
    [ValidateSet("tailscale", "cloudflare")]
    [string]$Mode = "tailscale",
    [int]$Port = 8080
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root ".env"

function Set-EnvVar([string]$Key, [string]$Value) {
    if (-not (Test-Path $envFile)) {
        Copy-Item (Join-Path $root ".env.example") $envFile
    }
    $lines = Get-Content $envFile -Encoding UTF8
    $found = $false
    $updated = foreach ($line in $lines) {
        if ($line -match "^\s*$([regex]::Escape($Key))=") {
            $found = $true
            "$Key=$Value"
        } else {
            $line
        }
    }
    if (-not $found) { $updated += "$Key=$Value" }
    Set-Content -Path $envFile -Value $updated -Encoding UTF8
    Write-Host "Updated $Key in .env" -ForegroundColor Green
}

function Get-Winget {
    $cmd = Get-Command winget -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $fallback = Join-Path $env:LOCALAPPDATA "Microsoft\WindowsApps\winget.exe"
    if (Test-Path $fallback) { return $fallback }
    throw "winget was not found. Install Tailscale/cloudflared manually from their official site."
}

if ($Mode -eq "tailscale") {
    $tsCmd = Get-Command tailscale -ErrorAction SilentlyContinue
    if (-not $tsCmd -and (Test-Path "C:\Program Files\Tailscale\tailscale.exe")) {
        $env:Path += ";C:\Program Files\Tailscale"
        $tsCmd = Get-Command tailscale -ErrorAction SilentlyContinue
    }
    if (-not $tsCmd) {
        Write-Host "Installing Tailscale via winget..." -ForegroundColor Cyan
        & (Get-Winget) install --id Tailscale.Tailscale --accept-package-agreements --accept-source-agreements
        Write-Host "Tailscale installed. Restart PowerShell or run this script again after signing in." -ForegroundColor Yellow
        exit 0
    }
    Write-Host "Ensuring Tailscale is connected..." -ForegroundColor Cyan
    tailscale up
    $status = tailscale status --json | ConvertFrom-Json
    $dns = ($status.Self.DNSName).TrimEnd(".")
    if (-not $dns) { throw "Could not read Tailscale DNS name. Sign in to Tailscale first." }
    $url = "https://$dns"
    Write-Host "Exposing local port $Port privately over HTTPS via Tailscale Serve..." -ForegroundColor Cyan
    tailscale serve --bg $Port
    Set-EnvVar "PUBLIC_BASE_URL" $url
    Write-Host "`nDone! Restart Jarvis backend, then:" -ForegroundColor Green
    Write-Host "  1. Install Tailscale on your Android phone and sign in with the same account."
    Write-Host "  2. Open $url/pair on your phone (works on Wi-Fi AND 4G/5G, private, HTTPS mic enabled!)."
} else {
    if (-not (Get-Command cloudflared -ErrorAction SilentlyContinue)) {
        Write-Host "Installing Cloudflare Tunnel (cloudflared) via winget..." -ForegroundColor Cyan
        winget install --id Cloudflare.cloudflared --accept-package-agreements --accept-source-agreements
        Write-Host "cloudflared installed. Re-run this script in a new terminal." -ForegroundColor Yellow
        exit 0
    }
    Write-Host "IMPORTANT: Because Cloudflare Tunnel URLs are public, set APP_TOKEN in .env first!" -ForegroundColor Yellow
    Write-Host "Starting temporary HTTPS tunnel to http://127.0.0.1:$Port ..." -ForegroundColor Cyan
    cloudflared tunnel --url "http://127.0.0.1:$Port"
}
