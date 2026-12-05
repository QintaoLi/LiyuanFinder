param(
    [ValidateRange(1024,65535)][int]$Port = 8000,
    [switch]$Normal,
    [switch]$EnableCloud,
    [switch]$OfflineCloud,
    [switch]$ReloadBackend,
    [switch]$SkipBuild
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

function Assert-CommandSucceeded([string]$Step) {
    if ($LASTEXITCODE -ne 0) { throw "$Step 失败，退出码 $LASTEXITCODE。" }
}

$venvPython = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $venvPython)) {
    python -m venv .venv
    Assert-CommandSucceeded '创建虚拟环境'
}
if ($SkipBuild) {
    if (-not (Test-Path -LiteralPath 'frontend/dist/index.html')) {
        throw '前端尚未构建，请去掉 -SkipBuild 后重试。'
    }
    $builtAt = (Get-Item -LiteralPath 'frontend/dist/index.html').LastWriteTimeUtc
    $inputs = Get-ChildItem -Path 'frontend/src','frontend/public' -Recurse -File
    $inputs += Get-ChildItem -LiteralPath 'frontend' -File
    if ($inputs | Where-Object { $_.LastWriteTimeUtc -gt $builtAt -and $_.Extension -ne '.tsbuildinfo' } | Select-Object -First 1) {
        Write-Host '检测到前端文件已更新，正在重新构建。'
        npm.cmd --prefix frontend run build
        Assert-CommandSucceeded '更新前端构建'
    }
} else {
    & $venvPython -m pip install --disable-pip-version-check -r backend/requirements-api.txt
    Assert-CommandSucceeded '安装 Python 依赖'
    npm.cmd --prefix frontend ci --no-audit --no-fund
    Assert-CommandSucceeded '安装前端依赖'
    npm.cmd --prefix frontend run build
    Assert-CommandSucceeded '构建前端'
}

if ($EnableCloud -and $OfflineCloud) { throw '请只选择一种云端模式。' }
if ($EnableCloud) { $env:LIYUAN_FINDER_ENABLE_CLOUD = '1' }
if ($OfflineCloud) { $env:LIYUAN_FINDER_ENABLE_CLOUD = '0' }
$env:LIYUAN_FINDER_DEMO = if ($Normal) { '0' } else { '1' }
Write-Host "打开 http://127.0.0.1:$Port 。按 Ctrl+C 停止。"
$reloadArgs = @()
if ($ReloadBackend) { $reloadArgs = @('--reload', '--reload-dir', 'backend', '--reload-dir', 'scripts') }
& $venvPython -m uvicorn backend.main:app --host 127.0.0.1 --port $Port --no-access-log @reloadArgs
Assert-CommandSucceeded '启动荔园寻物通'
