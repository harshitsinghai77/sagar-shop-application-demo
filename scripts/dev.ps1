# Start (or restart) the local API and the Vite dev server as detached background processes.
#   .\scripts\dev.ps1          start both, logs in .cache\api.log and .cache\vite.log
#   .\scripts\dev.ps1 -Stop    stop both
param([switch]$Stop)

$root = Split-Path -Parent $PSScriptRoot
$pidFile = Join-Path $root ".cache\dev.pids"

if (Test-Path $pidFile) {
    Get-Content $pidFile | ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }
    Remove-Item $pidFile
}
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -like "*scripts.local_server*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Get-CimInstance Win32_Process -Filter "Name='node.exe'" | Where-Object { $_.CommandLine -like "*$root\frontend*vite*" } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
if ($Stop) { "stopped (local DynamoDB keeps running: docker compose down)"; return }

New-Item -ItemType Directory -Force (Join-Path $root ".cache") | Out-Null
docker compose -f (Join-Path $root "docker-compose.yml") up -d
if ($LASTEXITCODE -ne 0) { throw "Local DynamoDB did not start. Start Docker Desktop and retry." }
$envScript = Join-Path $root "scripts\dev-env.ps1"
$api = Start-Process powershell -WindowStyle Hidden -PassThru -ArgumentList "-NoProfile", "-Command",
    ". '$envScript'; Set-Location '$root'; python -m scripts.local_server *> '$root\.cache\api.log'"
$vite = Start-Process powershell -WindowStyle Hidden -PassThru -ArgumentList "-NoProfile", "-Command",
    ". '$envScript'; Set-Location '$root\frontend'; npx vite *> '$root\.cache\vite.log'"
$api.Id, $vite.Id | Set-Content $pidFile

Start-Sleep -Seconds 6
foreach ($check in @(@{ Name = "ui"; Url = "http://127.0.0.1:5173/" }, @{ Name = "api via proxy"; Url = "http://127.0.0.1:5173/api/health" })) {
    try { "{0}: {1}" -f $check.Name, (Invoke-WebRequest $check.Url -UseBasicParsing -TimeoutSec 5).StatusCode }
    catch { "{0}: FAILED {1}" -f $check.Name, $_.Exception.Message }
}
