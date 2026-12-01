#!/usr/bin/env bash
# d187_qa_report.sh - Orchestrates the full QA pipeline for District 187.
#
# Order:
#   1. pytest (JUnit XML + coverage XML)
#   2. protocol coverage (JSON + HTML)
#   3. consolidated QA dashboard
#
# Any step that fails (e.g. no tests) is tolerated: the dashboard renders
# "n/a" cards instead of aborting.
#
# Agent: E (Dashboard + Reports)

set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "${HERE}/.." && pwd)"
cd "${REPO}"

JUNIT_XML="${REPO}/test_results.xml"
COV_XML="${REPO}/coverage.xml"
PROTO_JSON="${REPO}/targets/district-187/data/protocol_coverage.json"
DASHBOARD="${REPO}/targets/district-187/analytics/qa_dashboard.html"
PROTO_HTML="${REPO}/targets/district-187/analytics/protocol_coverage.html"

echo "=============================================================="
echo " District 187 - QA Report Pipeline"
echo "=============================================================="

echo
echo "[1/3] pytest + coverage..."
if command -v pytest >/dev/null 2>&1; then
  pytest \
    --cov \
    --cov-report=xml \
    --junitxml="${JUNIT_XML}" \
    || echo "  (pytest exited non-zero; continuing)"
else
  echo "  pytest nao instalado - pulando (dashboard mostrara n/a)"
fi

echo
echo "[2/3] protocol coverage..."
python "${HERE}/d187_protocol_coverage.py" \
  --output "${PROTO_JSON}" \
  --html "${PROTO_HTML}" \
  --quiet \
  || { echo "  protocol coverage falhou"; exit 1; }

echo
echo "[3/3] QA dashboard..."
python "${HERE}/d187_test_dashboard.py" \
  --out "${DASHBOARD}" \
  --junit "${JUNIT_XML}" \
  --coverage "${COV_XML}" \
  --protocol-html "${PROTO_HTML}" \
  || { echo "  dashboard falhou"; exit 1; }

echo
echo "=============================================================="
echo " QA pipeline OK"
echo "=============================================================="
echo " Dashboard : ${DASHBOARD}"
echo " Protocol  : ${PROTO_HTML}"
echo " JSON      : ${PROTO_JSON}"
echo "=============================================================="
