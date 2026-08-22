$ErrorActionPreference = "Stop"

$webRoot = Split-Path -Parent $PSScriptRoot
$workspaceRoot = Split-Path -Parent (Split-Path -Parent $webRoot)
$python = Get-Command python -CommandType Application -ErrorAction Stop |
  Select-Object -First 1 -ExpandProperty Source
$node = Get-Command node -CommandType Application -ErrorAction Stop |
  Select-Object -First 1 -ExpandProperty Source
$next = "node_modules\next\dist\bin\next"
$playwright = Join-Path $webRoot "node_modules\playwright\cli.js"
$previousOpenRouter = $env:OPENROUTER_ENABLED
$env:OPENROUTER_ENABLED = "false"

function Wait-ForUrl([string]$url) {
  for ($attempt = 0; $attempt -lt 60; $attempt++) {
    try {
      Invoke-WebRequest -UseBasicParsing -Uri $url -TimeoutSec 1 | Out-Null
      return
    } catch {
      Start-Sleep -Milliseconds 250
    }
  }
  throw "Timed out waiting for $url"
}

$api = $null
$web = $null
try {
  $api = Start-Process -FilePath $python -ArgumentList "-m", "uvicorn", "services.api.app.main:app", "--port", "8000" -WorkingDirectory $workspaceRoot -PassThru -WindowStyle Hidden
  $web = Start-Process -FilePath $node -ArgumentList $next, "dev", "--port", "3000" -WorkingDirectory $webRoot -PassThru -WindowStyle Hidden
  Wait-ForUrl "http://127.0.0.1:8000/health"
  Wait-ForUrl "http://127.0.0.1:3000"
  & $node $playwright test
  exit $LASTEXITCODE
} finally {
  if ($web -and -not $web.HasExited) { Stop-Process -Id $web.Id -Force }
  if ($api -and -not $api.HasExited) { Stop-Process -Id $api.Id -Force }
  $env:OPENROUTER_ENABLED = $previousOpenRouter
}
