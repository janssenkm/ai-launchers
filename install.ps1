<#
.SYNOPSIS
    ai-launchers 安装器 (Windows PowerShell 5.1+)

.DESCRIPTION
    安装 ai-launchers 仓库副本，生成按 provider 划分的启动命令，
    并把装载块幂等地写入 PowerShell profile。

.EXAMPLE
    .\install.ps1
    .\install.ps1 -Apply          # 按已保存配置非交互分发
    .\install.ps1 -Uninstall      # 移除生成的命令

.EXAMPLE
    irm https://raw.githubusercontent.com/janssenkm/ai-launchers/main/install.ps1 | iex
#>
[CmdletBinding()]
param(
    [string]$Repo = 'https://github.com/janssenkm/ai-launchers.git',
    [string]$Dir = "$env:USERPROFILE\.local\share\ai-launchers\repo",
    [switch]$Apply,
    [switch]$Uninstall
)

$ErrorActionPreference = 'Stop'

function Write-Info($m) { Write-Host "[INFO] $m" -ForegroundColor Cyan }
function Write-Ok($m)   { Write-Host "[ OK ] $m" -ForegroundColor Green }
function Write-Warn($m) { Write-Host "[WARN] $m" -ForegroundColor Yellow }
function Write-Fail($m) { Write-Host "[FAIL] $m" -ForegroundColor Red; exit 1 }

# --- 依赖检查 ---------------------------------------------------------------
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command python3 -ErrorAction SilentlyContinue }
if (-not $py) { Write-Fail "未找到 Python。请先安装 Python 3.8+ 并确保 python 在 PATH 中。" }
Write-Info "Python: $($py.Source)"

$git = Get-Command git -ErrorAction SilentlyContinue
if (-not $git) { Write-Fail "未找到 git。请先安装 Git for Windows。" }

# --- 卸载模式 ---------------------------------------------------------------
if ($Uninstall) {
    Write-Info "卸载 ai-launchers ..."
    if (Test-Path (Join-Path $Dir 'wizard.py')) {
        & $py.Source (Join-Path $Dir 'wizard.py') uninstall
    } else {
        Write-Warn "未找到安装目录: $Dir"
    }
    Write-Ok "卸载完成（机密文件与配置已保留）"
    exit 0
}

# --- 取得源码 ---------------------------------------------------------------
$srcDir = $null
if (Test-Path (Join-Path $PSScriptRoot 'wizard.py')) {
    $srcDir = $PSScriptRoot
    Write-Info "使用本地源码: $srcDir"
} else {
    $tmp = Join-Path ([System.IO.Path]::GetTempPath()) ("ai-launchers-" + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null
    Write-Info "从仓库获取源码: $Repo"
    & git clone --depth 1 $Repo (Join-Path $tmp 'repo')
    if ($LASTEXITCODE -ne 0) { Write-Fail "克隆仓库失败: $Repo" }
    $srcDir = Join-Path $tmp 'repo'
}

# --- 安装 -------------------------------------------------------------------
Write-Info "安装目录: $Dir"
New-Item -ItemType Directory -Force -Path $Dir | Out-Null
foreach ($item in @('wizard.py', 'ailib', 'catalog', 'runtime', 'security.env.example', 'README.md')) {
    $src = Join-Path $srcDir $item
    if (Test-Path $src) {
        Copy-Item -Path $src -Destination $Dir -Recurse -Force
    }
}
Write-Ok "源码已安装到 $Dir"

# --- 进入向导 ---------------------------------------------------------------
Write-Host ""
Write-Host "=========================================================" -ForegroundColor Cyan
Write-Host "  ai-launchers 安装完成" -ForegroundColor Cyan
Write-Host "=========================================================" -ForegroundColor Cyan
Write-Host ""

if ($Apply) {
    & $py.Source (Join-Path $Dir 'wizard.py') apply
} else {
    & $py.Source (Join-Path $Dir 'wizard.py')
}

Write-Host ""
Write-Ok "全部完成。执行 . `$PROFILE 让当前会话立即生效。"
