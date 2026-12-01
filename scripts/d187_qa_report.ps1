# d187_qa_report.ps1 - Orchestrates the full QA pipeline for District 187.
#
# Order:
#   1. pytest (JUnit XML + coverage XML)
#   2. protocol coverage (JSON + HTML)
#   3. consolidated QA dashboard
#
# Agent: E (Dashboard + Reports)

$ErrorActionPreference = "Continue"

$HERE = Split-Path -Parent $MyInvocation.MyCommand.Path
$REPO = Split-Path -Parent $HERE
Set-Location $REPO

$JUNIT_XML  = Join-Path $REPO "test_results.xml"
$COV_XML    = Join-Path $REPO "coverage.xml"
$PROTO_JSON = Join-Path $REPO "targets\district-187\data\protocol_coverage.json"
$DASHBOARD  = Join-Path $REPO "targets\district-187\analytics\qa_dashboard.html"
$PROTO_HTML = Join-Path $REPO "targets\district-187\analytics\protocol_coverage.html"

Write-Host "=============================================================="
Write-Host " District 187 - QA Report Pipeline"
Write-Host "=============================================================="

Write-Host ""
Write-Host "[1/3] pytest + coverage..."
$pytest = Get-Command pytest -ErrorAction SilentlyContinue
if ($pytest) {
    try {
        & pytest --cov --cov-report=xml --junitxml=$JUNIT_XML
    } catch {
        Write-Host "  (pytest exited non-zero; continuing)"
    }
} else {
    Write-Host "  pytest nao instalado - pulando (dashboard mostrara n/a)"
}

Write-Host ""
Write-Host "[2/3] protocol coverage..."
& python (Join-Path $HERE "d187_protocol_coverage.py") `
    --output $PROTO_JSON `
    --html $PROTO_HTML `
    --quiet
if ($LASTEXITCODE -ne 0) {
    Write-Host "  protocol coverage falhou"; exit 1
}

Write-Host ""
Write-Host "[3/3] QA dashboard..."
& python (Join-Path $HERE "d187_test_dashboard.py") `
    --out $DASHBOARD `
    --junit $JUNIT_XML `
    --coverage $COV_XML `
    --protocol-html $PROTO_HTML
if ($LASTEXITCODE -ne 0) {
    Write-Host "  dashboard falhou"; exit 1
}

Write-Host ""
Write-Host "=============================================================="
Write-Host " QA pipeline OK"
Write-Host "=============================================================="
Write-Host " Dashboard : $DASHBOARD"
Write-Host " Protocol  : $PROTO_HTML"
Write-Host " JSON      : $PROTO_JSON"
Write-Host "=============================================================="
