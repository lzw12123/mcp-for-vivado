param(
    [string]$Python = "python",
    [switch]$RunSmoke
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$VenvPath = Join-Path $RepoRoot ".venv"
$VenvPython = Join-Path $VenvPath "Scripts\\python.exe"

Write-Host "[1/5] 进入仓库目录: $RepoRoot"
Set-Location $RepoRoot

if (-not (Test-Path $VenvPython)) {
    Write-Host "[2/5] 创建虚拟环境"
    & $Python -m venv $VenvPath
} else {
    Write-Host "[2/5] 已存在虚拟环境，跳过创建"
}

Write-Host "[3/5] 升级 pip"
& $VenvPython -m pip install --upgrade pip

Write-Host "[4/5] 以可编辑模式安装项目"
& $VenvPython -m pip install -e .

Write-Host "[5/5] 基础导入校验"
& $VenvPython -c "from fpga_mcp import FpgaMcpServer; s = FpgaMcpServer(); print('INSTALL_OK'); print(s.list_methods())"

if ($RunSmoke) {
    Write-Host "[SMOKE] 运行最小回归"
    & $VenvPython -m unittest tests.test_mcp_server.McpServerTests.test_stage_g_smoke_mcp_shells_and_errors -v
}

Write-Host ""
Write-Host "安装完成。"
Write-Host "后续可使用："
Write-Host "  $VenvPython"
Write-Host ""
Write-Host "最小使用示例："
Write-Host "  from fpga_mcp import FpgaMcpServer"
Write-Host "  server = FpgaMcpServer()"
Write-Host "  server.list_methods()"

