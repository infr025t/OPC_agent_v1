$ErrorActionPreference = 'Stop'
$projectDir = $PSScriptRoot
$pythonExe = Join-Path $projectDir '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonExe)) { throw '请先按 README 创建项目的 Python 虚拟环境。' }
if (-not (Test-Path -LiteralPath (Join-Path $projectDir 'frontend\dist\index.html'))) { throw '请先构建前端：在 frontend 中运行 node node_modules/vite/bin/vite.js build。' }
$existing = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if ($existing) {
    try {
        $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/health' -TimeoutSec 3
        if ($health.ok) { Write-Output '项目已在运行：http://127.0.0.1:8000'; exit 0 }
    } catch {}
    throw '8000 端口已被其他服务占用，请检查后再启动。'
}
$service = Start-Process -FilePath $pythonExe -ArgumentList @('-X','utf8','-m','uvicorn','main:app','--host','127.0.0.1','--port','8000') -WorkingDirectory (Join-Path $projectDir 'backend') -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $projectDir 'backend\run.stdout.log') -RedirectStandardError (Join-Path $projectDir 'backend\run.stderr.log')
for ($attempt = 0; $attempt -lt 40; $attempt++) {
    Start-Sleep -Milliseconds 250
    if ($service.HasExited) { throw '启动失败，请检查 backend/run.stderr.log。' }
    try {
        $health = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/health' -TimeoutSec 1
        if ($health.ok) { Write-Output '项目已启动：http://127.0.0.1:8000（客服保持暂停，需在页面手动启动）'; exit 0 }
    } catch {}
}
throw '启动超时，请检查 backend/run.stderr.log。'
