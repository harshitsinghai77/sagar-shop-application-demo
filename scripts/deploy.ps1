# Build and verify the Lambda zip, deploy the CDK stack, then delete the zip.
# Run from anywhere: .\scripts\deploy.ps1. The dev environment is loaded here, so no dot-sourcing is needed.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
. (Join-Path $root "scripts\dev-env.ps1")

$zipDir = Join-Path $root "infra\build"
$zip = Join-Path $zipDir "api.zip"
Push-Location $root
try {
    python -m scripts.build_lambda
    if ($LASTEXITCODE -ne 0) { throw "Lambda build failed. cdk was not run." }

    Push-Location (Join-Path $root "infra")
    try {
        npx cdk deploy --require-approval never
        if ($LASTEXITCODE -ne 0) { throw "cdk deploy failed." }
    }
    finally { Pop-Location }
}
finally {
    Remove-Item $zip -ErrorAction SilentlyContinue
    if ((Test-Path $zipDir) -and -not (Get-ChildItem $zipDir -Force)) { Remove-Item $zipDir }
    Pop-Location
}
