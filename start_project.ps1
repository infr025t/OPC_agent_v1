param([switch]$OpenBrowser)

$ErrorActionPreference = 'Stop'
$projectDir = $PSScriptRoot
$projectUrl = 'http://127.0.0.1:8000'
function Show-ProjectReady([string]$message) {
    Write-Output $message
    Write-Output '项目在后台运行。关闭此启动窗口不会停止项目。'
    if ($OpenBrowser) { Start-Process -FilePath $projectUrl }
}
$pythonExe = Join-Path $projectDir '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonExe)) { throw '请先按 README 创建项目的 Python 虚拟环境。' }
$frontendDir = Join-Path $projectDir 'frontend'
$builtIndex = Join-Path $frontendDir 'dist\index.html'
$sourceFiles = @(Get-ChildItem -LiteralPath (Join-Path $frontendDir 'src') -Recurse -File)
$sourceFiles += Get-Item -LiteralPath (Join-Path $frontendDir 'index.html'),(Join-Path $frontendDir 'package.json'),(Join-Path $frontendDir 'vite.config.js')
$latestSource = ($sourceFiles | Sort-Object LastWriteTimeUtc -Descending | Select-Object -First 1).LastWriteTimeUtc
if (-not (Test-Path -LiteralPath $builtIndex) -or (Get-Item -LiteralPath $builtIndex).LastWriteTimeUtc -lt $latestSource) {
    $viteScript = Join-Path $frontendDir 'node_modules\vite\bin\vite.js'
    if (-not (Test-Path -LiteralPath $viteScript)) { throw '请先在 frontend 中安装依赖。' }
    Write-Output '正在更新前端页面…'
    Push-Location $frontendDir
    try {
        & node $viteScript build
        if ($LASTEXITCODE -ne 0) { throw '前端构建失败，请检查上方提示。' }
    } finally { Pop-Location }
}
$health = $null
try { $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/health' -TimeoutSec 3 } catch {}
if ($health) {
    if (-not $health.ok) { throw '8000 端口已被其他服务占用，请检查后再启动。' }
    if ($health.features -notcontains 'desktop_status') { throw '当前运行的是旧版后端。请先停止旧后台，再重新运行此脚本。' }
    if (-not $health.desktop.available) { throw $health.desktop.message }
    Show-ProjectReady '项目已在运行：http://127.0.0.1:8000（刷新浏览器可加载最新页面）'
    return
}
Push-Location (Join-Path $projectDir 'backend')
try {
    $desktopStatus = & $pythonExe -X utf8 -c 'import json; from core.wechat_desktop import desktop_status; print(json.dumps(desktop_status()))'
    if ($LASTEXITCODE -ne 0) { throw '无法检查桌面访问，请检查项目 Python 环境。' }
    $desktopStatus = $desktopStatus | ConvertFrom-Json
    if (-not $desktopStatus.available) { throw $desktopStatus.message }
} finally { Pop-Location }
$service = Start-Process -FilePath $pythonExe -ArgumentList @('-X','utf8','-m','uvicorn','main:app','--host','127.0.0.1','--port','8000') -WorkingDirectory (Join-Path $projectDir 'backend') -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $projectDir 'backend\run.stdout.log') -RedirectStandardError (Join-Path $projectDir 'backend\run.stderr.log')
for ($attempt = 0; $attempt -lt 40; $attempt++) {
    Start-Sleep -Milliseconds 250
    if ($service.HasExited) {
        Get-Content -LiteralPath (Join-Path $projectDir 'backend\run.stderr.log') -Tail 20 -ErrorAction SilentlyContinue | Write-Output
        throw '启动失败，请检查上方错误或 backend/run.stderr.log。'
    }
    try {
        $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/health' -TimeoutSec 1
        if ($health.ok) {
            Show-ProjectReady '项目已启动：http://127.0.0.1:8000（客服保持暂停，需在页面手动启动）'
            return
        }
    } catch {}
}
throw '启动超时，请检查 backend/run.stderr.log。'
