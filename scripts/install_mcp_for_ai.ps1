param(
    [string]$Python = "python",
    [switch]$RunSmoke
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$VenvPath = Join-Path $RepoRoot ".venv"
$VenvPython = Join-Path $VenvPath "Scripts\\python.exe"
$SitePackages = Join-Path $VenvPath "Lib\\site-packages"
$EditablePth = Join-Path $SitePackages "fpga_mcp_local_editable.pth"
$SrcPath = Join-Path $RepoRoot "src"
$StdioCmd = Join-Path $VenvPath "Scripts\\fpga-mcp-stdio.cmd"
$CodexCommand = Join-Path $VenvPath "Scripts\\python.exe"

Write-Host "[1/5] Enter repo root: $RepoRoot"
Set-Location $RepoRoot

if (-not (Test-Path $VenvPython)) {
    Write-Host "[2/5] Create virtual environment"
    & $Python -m venv $VenvPath
} else {
    Write-Host "[2/5] Virtual environment already exists"
}

Write-Host "[3/5] Upgrade pip"
& $VenvPython -m pip install --upgrade pip

Write-Host "[4/5] Install project"
$installOk = $true
& $VenvPython -m pip install -e .
if ($LASTEXITCODE -ne 0) {
    $installOk = $false
    Write-Host "[4/5] pip editable install failed, fallback to .pth install"
    New-Item -ItemType Directory -Force $SitePackages | Out-Null
    Set-Content $EditablePth $SrcPath
}

@"
@echo off
"%~dp0python.exe" -m fpga_mcp.mcp.stdio_server %*
"@ | Set-Content $StdioCmd

Write-Host "[5/5] Validate v2 public server import"
& $VenvPython -c "from fpga_mcp import FpgaMcpV2PublicServer; s = FpgaMcpV2PublicServer(); print('INSTALL_OK'); print(s.list_methods())"

if ($RunSmoke) {
    Write-Host "[SMOKE] Run v2 public server tests"
    & $VenvPython -m unittest tests.test_v2_public_server -v
}

Write-Host ""
Write-Host "Install complete."
if (-not $installOk) {
    Write-Host "Install mode: .pth fallback"
    Write-Host "Editable path file:"
    Write-Host "  $EditablePth"
} else {
    Write-Host "Install mode: pip editable"
}
Write-Host "Python:"
Write-Host "  $VenvPython"
Write-Host "stdio command:"
Write-Host "  $StdioCmd"
Write-Host ""
Write-Host "Recommended Codex MCP config (safe TOML on Windows):"
Write-Host "  [mcp_servers.fpga_mcp_v2]"
Write-Host "  command = '$CodexCommand'"
Write-Host "  args = ['-u', '-m', 'fpga_mcp.mcp.stdio_server']"
Write-Host ""
Write-Host "Use single-quoted TOML strings for Windows paths."
Write-Host "Do not use double-quoted TOML strings with single backslashes like D:\path\to\exe."
Write-Host ""
Write-Host "Minimal usage:"
Write-Host "  from fpga_mcp import FpgaMcpV2PublicServer"
Write-Host "  server = FpgaMcpV2PublicServer()"
Write-Host "  server.list_methods()"
