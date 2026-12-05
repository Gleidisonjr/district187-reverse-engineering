#!/usr/bin/env python3
"""
d187_test_dashboard.py - QA Dashboard Generator
-----------------------------------------------

Consolida em um unico HTML:
  * Protocol coverage (via `d187_protocol_coverage.py`)
  * JUnit test results (se `test_results.xml` existir)
  * Code coverage XML (se `coverage.xml` existir)
  * Menu audit status (parse de `notes/d187-menu-audit-master-blueprint.md`)

Saida:
  * `targets/district-187/analytics/qa_dashboard.html`

Agent: E (Dashboard + Reports)
"""
from __future__ import annotations

import argparse
import datetime as _dt
import html
import os
import re
import sys
import xml.etree.ElementTree as ET
from typing import Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

sys.path.insert(0, HERE)
from d187_protocol_coverage import (  # noqa: E402
    compute_coverage,
    extract_mock_handlers,
    load_schema,
    MOCK_SERVER_PATH,
    SCHEMA_PATH,
)

DEFAULT_OUT = os.path.join(
    REPO, "targets", "district-187", "analytics", "qa_dashboard.html"
)
DEFAULT_JUNIT = os.path.join(REPO, "test_results.xml")
DEFAULT_COVERAGE = os.path.join(REPO, "coverage.xml")
DEFAULT_MENU_AUDIT = os.path.join(
    REPO, "notes", "d187-menu-audit-master-blueprint.md"
)
DEFAULT_PROTO_HTML = os.path.join(
    REPO, "targets", "district-187", "analytics", "protocol_coverage.html"
)


# ---------------------------------------------------------------------------
# JUnit parsing
# ---------------------------------------------------------------------------
def parse_junit(path: str) -> Optional[dict]:
    if not os.path.isfile(path):
        return None
    try:
        tree = ET.parse(path)
    except ET.ParseError:
        return None
    root = tree.getroot()

    suites: List[dict] = []
    totals = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0, "time": 0.0}

    # Accept either <testsuites> root or a bare <testsuite>
    nodes = (
        root.findall(".//testsuite") if root.tag == "testsuites" else [root]
    )
    for s in nodes:
        t = int(s.attrib.get("tests", 0) or 0)
        f = int(s.attrib.get("failures", 0) or 0)
        e = int(s.attrib.get("errors", 0) or 0)
        sk = int(s.attrib.get("skipped", 0) or 0)
        tm = float(s.attrib.get("time", 0) or 0)
        totals["tests"] += t
        totals["failures"] += f
        totals["errors"] += e
        totals["skipped"] += sk
        totals["time"] += tm
        suites.append(
            {
                "name": s.attrib.get("name", "(suite)"),
                "tests": t,
                "failures": f,
                "errors": e,
                "skipped": sk,
                "time": tm,
            }
        )

    passed = totals["tests"] - totals["failures"] - totals["errors"] - totals["skipped"]
    pct = (passed / totals["tests"] * 100.0) if totals["tests"] else 0.0
    totals["passed"] = max(passed, 0)
    totals["pass_pct"] = round(pct, 2)
    return {"totals": totals, "suites": suites, "source": path}


# ---------------------------------------------------------------------------
# coverage.xml parsing (Cobertura format)
# ---------------------------------------------------------------------------
def parse_coverage_xml(path: str) -> Optional[dict]:
    if not os.path.isfile(path):
        return None
    try:
        tree = ET.parse(path)
    except ET.ParseError:
        return None
    root = tree.getroot()
    line_rate = root.attrib.get("line-rate")
    branch_rate = root.attrib.get("branch-rate")

    packages: List[dict] = []
    for pkg in root.findall(".//package"):
        packages.append(
            {
                "name": pkg.attrib.get("name", "?"),
                "line_rate": float(pkg.attrib.get("line-rate", 0) or 0),
                "branch_rate": float(pkg.attrib.get("branch-rate", 0) or 0),
            }
        )
    packages.sort(key=lambda r: r["line_rate"])  # worst first

    return {
        "source": path,
        "line_rate": float(line_rate) if line_rate else 0.0,
        "branch_rate": float(branch_rate) if branch_rate else 0.0,
        "packages": packages,
    }


# ---------------------------------------------------------------------------
# Menu audit parsing (count ✅ 🟡 ❌ ⚪ markers)
# ---------------------------------------------------------------------------
def parse_menu_audit(path: str) -> Optional[dict]:
    if not os.path.isfile(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()

    counts = {
        "done": text.count("✅"),
        "partial": text.count("🟡"),
        "missing": text.count("❌"),
        "untouched": text.count("⚪"),
    }
    total = sum(counts.values())
    pct_done = round(counts["done"] / total * 100.0, 2) if total else 0.0
    return {
        "source": path,
        "counts": counts,
        "total_markers": total,
        "done_pct": pct_done,
    }


# ---------------------------------------------------------------------------
# Dashboard HTML
# ---------------------------------------------------------------------------
HTML = """<!doctype html>
<html lang="pt-br">
<head>
<meta charset="utf-8" />
<title>District 187 - QA Dashboard</title>
<link rel="stylesheet"
  href="https://cdn.datatables.net/1.13.6/css/jquery.dataTables.min.css" />
<style>
  * {{ box-sizing: border-box; }}
  body {{
    margin:0; padding:28px;
    background:#0d1117; color:#e6edf3;
    font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,Helvetica,Arial,sans-serif;
    line-height:1.55;
  }}
  header {{ margin-bottom:22px; }}
  h1 {{ color:#f0b429; margin:0; font-size:30px; letter-spacing:-0.3px; }}
  .meta {{ color:#8b949e; font-size:12px; margin-top:4px; }}
  h2 {{
    color:#f0b429; margin:32px 0 12px; font-size:18px;
    border-bottom:1px solid #30363d; padding-bottom:6px;
  }}
  .kpi-grid {{
    display:grid; grid-template-columns:repeat(4,1fr); gap:14px;
  }}
  .kpi {{
    background:#161b22; border:1px solid #30363d;
    border-radius:10px; padding:16px;
  }}
  .kpi .label {{ font-size:11px; color:#8b949e; text-transform:uppercase; letter-spacing:0.08em; }}
  .kpi .value {{ font-size:30px; font-weight:700; color:#f0b429; margin-top:2px; }}
  .kpi .sub   {{ font-size:12px; color:#8b949e; margin-top:3px; }}
  .kpi.ok     .value {{ color:#3fb950; }}
  .kpi.warn   .value {{ color:#f0883e; }}
  .kpi.danger .value {{ color:#f85149; }}
  .section-grid {{
    display:grid; grid-template-columns:1fr 1fr; gap:22px;
  }}
  table.disp {{
    width:100%; border-collapse:collapse; background:#161b22;
    border-radius:10px; overflow:hidden; font-size:13px;
  }}
  table.disp th, table.disp td {{
    padding:9px 12px; text-align:left; border-bottom:1px solid #30363d;
  }}
  table.disp th {{
    background:#21262d; color:#f0b429; font-weight:600;
  }}
  tr:hover td {{ background:#1c2129; }}
  .bar {{
    display:inline-block; height:9px; width:140px;
    background:#30363d; border-radius:4px; overflow:hidden;
    vertical-align:middle; margin-right:8px;
  }}
  .bar > span {{
    display:block; height:100%;
    background:linear-gradient(90deg,#f85149 0%,#f0883e 50%,#3fb950 100%);
  }}
  a.btn {{
    display:inline-block; padding:8px 14px; background:#21262d;
    border:1px solid #30363d; border-radius:6px; color:#f0b429;
    text-decoration:none; font-weight:600; margin-right:8px;
  }}
  a.btn:hover {{ background:#30363d; }}
  .none {{ color:#8b949e; font-style:italic; }}
  footer {{
    margin-top:40px; padding-top:14px; border-top:1px solid #30363d;
    color:#6e7681; font-size:11px;
  }}
</style>
</head>
<body>

<header>
  <h1>District 187 - QA Dashboard</h1>
  <div class="meta">
    Generated: {generated_at} &middot; Repo: Reverse Engineering /
    district-187
  </div>
</header>

<div class="kpi-grid">
  <div class="kpi {proto_cls}">
    <div class="label">Protocol coverage</div>
    <div class="value">{proto_pct}%</div>
    <div class="sub">{proto_handled}/{proto_total} opcodes com handler</div>
  </div>

  <div class="kpi {tests_cls}">
    <div class="label">Tests passing</div>
    <div class="value">{tests_pass}</div>
    <div class="sub">{tests_sub}</div>
  </div>

  <div class="kpi {covxml_cls}">
    <div class="label">Code coverage</div>
    <div class="value">{covxml_pct}</div>
    <div class="sub">{covxml_sub}</div>
  </div>

  <div class="kpi {menu_cls}">
    <div class="label">Menu audit done</div>
    <div class="value">{menu_done_pct}%</div>
    <div class="sub">{menu_sub}</div>
  </div>
</div>

<h2>Quick links</h2>
<div>
  <a class="btn" href="{proto_html_rel}">Protocol coverage report</a>
  {tests_link}
  {cov_link}
  <a class="btn" href="{menu_audit_rel}">Menu audit note</a>
</div>

<h2>Protocol coverage per family</h2>
<table class="disp" id="fam-tbl">
  <thead><tr>
    <th>Family</th><th>Total</th><th>Handled</th><th>Emitted</th>
    <th>Touched</th><th>Gap</th><th>Coverage</th>
  </tr></thead>
  <tbody>
    {fam_rows}
  </tbody>
</table>

<div class="section-grid">
  <div>
    <h2>Test suites</h2>
    {tests_block}
  </div>
  <div>
    <h2>Code coverage - worst packages</h2>
    {cov_block}
  </div>
</div>

<h2>Menu audit snapshot</h2>
<table class="disp">
  <thead><tr>
    <th>Status</th><th>Count</th>
  </tr></thead>
  <tbody>
    {menu_rows}
  </tbody>
</table>

<footer>
  Agent E - Dashboard + Reports. Auto-generated. For details see
  <code>scripts/d187_test_dashboard.py</code>.
</footer>

<script src="https://code.jquery.com/jquery-3.7.1.min.js"></script>
<script src="https://cdn.datatables.net/1.13.6/js/jquery.dataTables.min.js"></script>
<script>
  $(function(){{
    $('#fam-tbl').DataTable({{
      paging:false, searching:false, info:false,
      order:[[5,'desc']]
    }});
  }});
</script>
</body></html>
"""


def _classify(pct: float, good: float = 60, warn: float = 25) -> str:
    if pct >= good:
        return "ok"
    if pct >= warn:
        return "warn"
    return "danger"


def _relpath(p: str, base: str) -> str:
    try:
        return os.path.relpath(p, base).replace("\\", "/")
    except ValueError:
        return p.replace("\\", "/")


def build_dashboard(
    out_path: str,
    schema_path: str,
    server_path: str,
    junit_path: str,
    cov_path: str,
    menu_audit_path: str,
    proto_html_path: str,
) -> dict:
    # --- Protocol coverage
    schema = load_schema(schema_path)
    handled, emitted, _ = extract_mock_handlers(server_path)
    coverage = compute_coverage(schema, handled, emitted)
    t = coverage["totals"]

    fam_rows: List[str] = []
    for r in coverage["by_family"]:
        fam_rows.append(
            f"<tr><td>{html.escape(r['family'])}</td>"
            f"<td>{r['total']}</td><td>{r['handled']}</td>"
            f"<td>{r['emitted']}</td><td>{r['touched']}</td>"
            f"<td>{r['gap']}</td>"
            f"<td><span class='bar'><span style='width:{r['coverage_pct']}%'></span></span>"
            f"{r['coverage_pct']:.1f}%</td></tr>"
        )

    # --- JUnit
    junit = parse_junit(junit_path)
    if junit:
        jt = junit["totals"]
        tests_cls = _classify(jt["pass_pct"], 90, 60)
        tests_pass = f"{jt['passed']} / {jt['tests']}"
        tests_sub = (
            f"fail={jt['failures']} err={jt['errors']} "
            f"skip={jt['skipped']} ({jt['pass_pct']:.1f}%)"
        )
        tbl = ["<table class='disp'><thead><tr>"
               "<th>Suite</th><th>Tests</th><th>Fail</th>"
               "<th>Err</th><th>Skip</th><th>Time</th></tr></thead><tbody>"]
        for s in junit["suites"]:
            tbl.append(
                f"<tr><td>{html.escape(s['name'])}</td>"
                f"<td>{s['tests']}</td><td>{s['failures']}</td>"
                f"<td>{s['errors']}</td><td>{s['skipped']}</td>"
                f"<td>{s['time']:.2f}s</td></tr>"
            )
        tbl.append("</tbody></table>")
        tests_block = "".join(tbl)
        tests_link = (
            f"<a class='btn' href='{_relpath(junit_path, os.path.dirname(out_path))}'>"
            "JUnit XML</a>"
        )
    else:
        tests_cls = "warn"
        tests_pass = "n/a"
        tests_sub = "test_results.xml nao encontrado"
        tests_block = "<div class='none'>Nenhum relatorio JUnit encontrado. Rode <code>pytest --junitxml=test_results.xml</code>.</div>"
        tests_link = ""

    # --- coverage.xml
    cov = parse_coverage_xml(cov_path)
    if cov:
        pct = cov["line_rate"] * 100.0
        covxml_cls = _classify(pct, 80, 60)
        covxml_pct = f"{pct:.1f}%"
        covxml_sub = f"branch {cov['branch_rate']*100:.1f}%"
        tbl = ["<table class='disp'><thead><tr>"
               "<th>Package</th><th>Line</th><th>Branch</th></tr></thead><tbody>"]
        for p in cov["packages"][:20]:
            tbl.append(
                f"<tr><td>{html.escape(p['name'])}</td>"
                f"<td><span class='bar'><span style='width:{p['line_rate']*100}%'></span></span>"
                f"{p['line_rate']*100:.1f}%</td>"
                f"<td>{p['branch_rate']*100:.1f}%</td></tr>"
            )
        tbl.append("</tbody></table>")
        cov_block = "".join(tbl)
        cov_link = (
            f"<a class='btn' href='{_relpath(cov_path, os.path.dirname(out_path))}'>"
            "coverage.xml</a>"
        )
    else:
        covxml_cls = "warn"
        covxml_pct = "n/a"
        covxml_sub = "coverage.xml nao encontrado"
        cov_block = "<div class='none'>Nenhum coverage.xml. Rode <code>pytest --cov --cov-report=xml</code>.</div>"
        cov_link = ""

    # --- Menu audit
    menu = parse_menu_audit(menu_audit_path)
    if menu:
        c = menu["counts"]
        menu_cls = _classify(menu["done_pct"], 60, 30)
        menu_done_pct = menu["done_pct"]
        menu_sub = (
            f"{c['done']} done, {c['partial']} partial, "
            f"{c['missing']} missing, {c['untouched']} untouched"
        )
        menu_rows = (
            f"<tr><td>Done</td><td>{c['done']}</td></tr>"
            f"<tr><td>Partial</td><td>{c['partial']}</td></tr>"
            f"<tr><td>Missing</td><td>{c['missing']}</td></tr>"
            f"<tr><td>Untouched</td><td>{c['untouched']}</td></tr>"
        )
    else:
        menu_cls = "warn"
        menu_done_pct = 0
        menu_sub = "menu audit nao encontrado"
        menu_rows = "<tr><td class='none' colspan='2'>sem dados</td></tr>"

    proto_cls = _classify(t["coverage_pct"], 60, 25)
    out_dir = os.path.dirname(out_path)

    rendered = HTML.format(
        generated_at=_dt.datetime.now().isoformat(timespec="seconds"),
        proto_cls=proto_cls,
        proto_pct=t["coverage_pct"],
        proto_handled=t["handled"],
        proto_total=t["opcodes"],
        proto_html_rel=_relpath(proto_html_path, out_dir),
        tests_cls=tests_cls,
        tests_pass=tests_pass,
        tests_sub=tests_sub,
        covxml_cls=covxml_cls,
        covxml_pct=covxml_pct,
        covxml_sub=covxml_sub,
        menu_cls=menu_cls,
        menu_done_pct=menu_done_pct,
        menu_sub=menu_sub,
        menu_audit_rel=_relpath(menu_audit_path, out_dir),
        tests_link=tests_link,
        cov_link=cov_link,
        fam_rows="\n".join(fam_rows),
        tests_block=tests_block,
        cov_block=cov_block,
        menu_rows=menu_rows,
    )

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(rendered)

    return {
        "out": out_path,
        "protocol_coverage_pct": t["coverage_pct"],
        "tests_found": junit is not None,
        "coverage_found": cov is not None,
        "menu_audit_found": menu is not None,
    }


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Generate the D187 QA dashboard HTML")
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--schema", default=SCHEMA_PATH)
    ap.add_argument("--server", default=MOCK_SERVER_PATH)
    ap.add_argument("--junit", default=DEFAULT_JUNIT)
    ap.add_argument("--coverage", default=DEFAULT_COVERAGE)
    ap.add_argument("--menu-audit", default=DEFAULT_MENU_AUDIT)
    ap.add_argument("--protocol-html", default=DEFAULT_PROTO_HTML)
    args = ap.parse_args(argv)

    info = build_dashboard(
        out_path=args.out,
        schema_path=args.schema,
        server_path=args.server,
        junit_path=args.junit,
        cov_path=args.coverage,
        menu_audit_path=args.menu_audit,
        proto_html_path=args.protocol_html,
    )
    print(f"[html] {info['out']}")
    print(
        f"       protocol_coverage={info['protocol_coverage_pct']:.2f}%  "
        f"tests_xml={info['tests_found']}  "
        f"coverage_xml={info['coverage_found']}  "
        f"menu_audit={info['menu_audit_found']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
