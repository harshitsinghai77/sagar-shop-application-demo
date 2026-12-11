# Dot-source before any command: . .\scripts\dev-env.ps1
# Keeps npm cache, pip cache and temp files (used by CDK's jsii runtime) inside the repo,
# activates the Python venv, and puts the repo's local CLIs (vite, cdk) on PATH.
$root = Split-Path -Parent $PSScriptRoot
$cache = Join-Path $root ".cache"
foreach ($dir in "npm", "pip", "tmp") { New-Item -ItemType Directory -Force (Join-Path $cache $dir) | Out-Null }

$env:npm_config_cache = Join-Path $cache "npm"
$env:npm_config_update_notifier = "false"
$env:PIP_CACHE_DIR = Join-Path $cache "pip"
$env:PIP_DISABLE_PIP_VERSION_CHECK = "1"
$env:TEMP = Join-Path $cache "tmp"
$env:TMP = $env:TEMP
# AWS_PROFILE is set on the owner's machine, never here. The account is read once per shell.
$env:AWS_REGION = "us-east-1"
$env:CDK_DISABLE_VERSION_CHECK = "1"
if (-not $env:CDK_DEFAULT_ACCOUNT) {
    $prevPreference = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $account = aws sts get-caller-identity --query Account --output text 2>$null
    $ErrorActionPreference = $prevPreference
    if ($LASTEXITCODE -eq 0 -and $account) {
        $env:CDK_DEFAULT_ACCOUNT = $account.Trim()
    } else {
        Write-Warning "Could not read the AWS account with 'aws sts get-caller-identity'. Check AWS_PROFILE and your login. CDK commands need CDK_DEFAULT_ACCOUNT."
    }
}
$env:PATH = (Join-Path $root "infra\node_modules\.bin") + ";" + (Join-Path $root "frontend\node_modules\.bin") + ";" + $env:PATH

. (Join-Path $root "env\Scripts\Activate.ps1")
