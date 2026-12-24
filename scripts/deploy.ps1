# Deploys the app: Lambda zip, CDK stack, then the site (build, S3 sync, CloudFront invalidation).
# -SkipSite deploys only the Lambda and infra. Run from anywhere: .\scripts\deploy.ps1
param([switch]$SkipSite)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
. (Join-Path $root "scripts\dev-env.ps1")

$zip = Join-Path $root "infra\build\api.zip"
$zipDir = Split-Path -Parent $zip
$dist = Join-Path $root "frontend\dist"
Push-Location $root
try {
    python -m scripts.build_lambda
    if ($LASTEXITCODE -ne 0) { throw "Lambda build failed. cdk was not run." }

    Push-Location (Join-Path $root "infra")
    try {
        npx cdk deploy --require-approval never --outputs-file outputs.json
        if ($LASTEXITCODE -ne 0) { throw "cdk deploy failed." }
    }
    finally { Pop-Location }

    $outputs = (Get-Content (Join-Path $root "infra\outputs.json") -Raw | ConvertFrom-Json)."gujrati-sweets-sagar-makronia"
    if (-not $SkipSite) {
        Push-Location (Join-Path $root "frontend")
        try {
            npm run build
            if ($LASTEXITCODE -ne 0) { throw "Site build failed." }
        }
        finally { Pop-Location }

        aws s3 sync $dist "s3://$($outputs.SiteBucketName)" --delete
        if ($LASTEXITCODE -ne 0) { throw "S3 sync failed." }
        aws cloudfront create-invalidation --distribution-id $outputs.DistributionId --paths "/*"
        if ($LASTEXITCODE -ne 0) { throw "CloudFront invalidation failed." }
    }
    Write-Host "Site: $($outputs.SiteUrl)"
}
finally {
    Remove-Item $zip -ErrorAction SilentlyContinue
    if ((Test-Path $zipDir) -and -not (Get-ChildItem $zipDir -Force)) { Remove-Item $zipDir }
    Remove-Item $dist -Recurse -Force -ErrorAction SilentlyContinue
    Pop-Location
}
