#!/usr/bin/env python3
"""
d187_protocol_coverage.py - District 187 Hermit Protocol Coverage Analyzer
--------------------------------------------------------------------------

Objetivo:
    Medir quantos dos 326 opcodes do protocolo Hermit mapeados em
    `targets/district-187/data/d187_protocol_schema.json` estão
    efetivamente implementados no servidor mock (`scripts/d187-mock-server.py`).

Input:
    - `targets/district-187/data/d187_protocol_schema.json` (schema mestre)
    - `scripts/d187-mock-server.py` (handlers com `pkt_id == 0x...` ou
      `pkt_id == PACKET_*`)

Output:
    - stdout: tabela resumo + por familia
    - `--output <file.json>` (opcional): relatorio JSON
    - `--html` (opcional): `targets/district-187/analytics/protocol_coverage.html`

Agent: E (Dashboard + Reports)
"""
from __future__ import annotations

import argparse
import datetime as _dt
import html
import json
import os
import re
import sys
from collections import defaultdict
from typing import Dict, List, Set, Tuple

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
SCHEMA_PATH = os.path.join(
    REPO, "targets", "district-187", "data", "d187_protocol_schema.json"
)
MOCK_SERVER_PATH = os.path.join(HERE, "d187-mock-server.py")
DEFAULT_HTML_OUT = os.path.join(
    REPO, "targets", "district-187", "analytics", "protocol_coverage.html"
)

# ---------------------------------------------------------------------------
# Schema loading
# ---------------------------------------------------------------------------
def load_schema(path: str = SCHEMA_PATH) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Handler extraction from mock server
# ---------------------------------------------------------------------------
# Three patterns are detected:
#   1) `pkt_id == 0xABC123`              (raw hex literal)
#   2) `pkt_id == PACKET_FOO_BAR`        (named constant)
#   3) `PACKET_FOO_BAR = 0x123456`       (constant definition)
#
# We also pick up `resp_op =`, `ack_op =` and emission helpers.
RE_HEX_COMPARE = re.compile(r"pkt_id\s*==\s*0x([0-9A-Fa-f]+)")
RE_NAME_COMPARE = re.compile(r"pkt_id\s*==\s*(PACKET_[A-Z0-9_]+)")
RE_CONST_DEF = re.compile(r"^(PACKET_[A-Z0-9_]+)\s*=\s*0x([0-9A-Fa-f]+)", re.M)
RE_SEND_HEX = re.compile(r"send_packet\s*\([^,]+,\s*0x([0-9A-Fa-f]+)")
RE_SEND_NAME = re.compile(r"send_packet\s*\([^,]+,\s*(PACKET_[A-Z0-9_]+)")


def extract_mock_handlers(
    path: str = MOCK_SERVER_PATH,
) -> Tuple[Set[int], Set[int], Dict[str, int]]:
    """
    Returns:
        handled_opcodes : set of int opcodes with a receive-side handler
        emitted_opcodes : set of int opcodes emitted via send_packet
        name_to_opcode  : PACKET_* name -> int opcode (from constants table)
    """
    with open(path, "r", encoding="utf-8") as f:
        src = f.read()

    # 1. Build the PACKET_* -> int map
    name_to_op: Dict[str, int] = {}
    for m in RE_CONST_DEF.finditer(src):
        name_to_op[m.group(1)] = int(m.group(2), 16)

    # 2. Handlers (receive side)
    handled: Set[int] = set()
    for m in RE_HEX_COMPARE.finditer(src):
        handled.add(int(m.group(1), 16))
    for m in RE_NAME_COMPARE.finditer(src):
        op = name_to_op.get(m.group(1))
        if op is not None:
            handled.add(op)

    # 3. Emitters (send_packet side)
    emitted: Set[int] = set()
    for m in RE_SEND_HEX.finditer(src):
        emitted.add(int(m.group(1), 16))
    for m in RE_SEND_NAME.finditer(src):
        op = name_to_op.get(m.group(1))
        if op is not None:
            emitted.add(op)

    return handled, emitted, name_to_op


# ---------------------------------------------------------------------------
# Coverage computation
# ---------------------------------------------------------------------------
def compute_coverage(schema: dict, handled: Set[int], emitted: Set[int]) -> dict:
    packets: List[dict] = schema.get("packets", [])
    total = len(packets)

    per_family: Dict[str, Dict[str, int]] = defaultdict(
        lambda: {"total": 0, "handled": 0, "emitted": 0, "touched": 0}
    )
    per_direction: Dict[str, Dict[str, int]] = defaultdict(
        lambda: {"total": 0, "handled": 0}
    )

    handled_rows: List[dict] = []
    missing_rows: List[dict] = []

    for pkt in packets:
        op = pkt.get("opcode")
        fam = pkt.get("family", "?")
        direction = pkt.get("direction", "?")
        per_family[fam]["total"] += 1
        per_direction[direction]["total"] += 1

        is_handled = op in handled
        is_emitted = op in emitted
        is_touched = is_handled or is_emitted

        if is_handled:
            per_family[fam]["handled"] += 1
            per_direction[direction]["handled"] += 1
        if is_emitted:
            per_family[fam]["emitted"] += 1
        if is_touched:
            per_family[fam]["touched"] += 1

        row = {
            "opcode": op,
            "opcode_hex": pkt.get("opcode_hex"),
            "name": pkt.get("name"),
            "family": fam,
            "direction": direction,
            "action": pkt.get("action"),
            "handled": is_handled,
            "emitted": is_emitted,
        }
        if is_touched:
            handled_rows.append(row)
        else:
            missing_rows.append(row)

    total_handled = sum(1 for p in packets if p.get("opcode") in handled)
    total_emitted = sum(1 for p in packets if p.get("opcode") in emitted)
    total_touched = sum(
        1 for p in packets if p.get("opcode") in handled or p.get("opcode") in emitted
    )

    # Rank families by absolute gap (desc), then by family size (desc)
    fam_rows: List[dict] = []
    for fam, c in per_family.items():
        gap = c["total"] - c["touched"]
        pct = (c["touched"] / c["total"] * 100.0) if c["total"] else 0.0
        fam_rows.append(
            {
                "family": fam,
                "total": c["total"],
                "handled": c["handled"],
                "emitted": c["emitted"],
                "touched": c["touched"],
                "gap": gap,
                "coverage_pct": round(pct, 2),
            }
        )
    fam_rows.sort(key=lambda r: (-r["gap"], -r["total"]))

    return {
        "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "schema_path": SCHEMA_PATH,
        "mock_server_path": MOCK_SERVER_PATH,
        "totals": {
            "opcodes": total,
            "handled": total_handled,
            "emitted": total_emitted,
            "touched": total_touched,
            "untouched": total - total_touched,
            "coverage_pct": round(total_touched / total * 100.0, 2) if total else 0.0,
            "handler_only_pct": round(total_handled / total * 100.0, 2)
            if total
            else 0.0,
        },
        "by_family": fam_rows,
        "by_direction": [
            {
                "direction": d,
                "total": c["total"],
                "handled": c["handled"],
                "coverage_pct": round(c["handled"] / c["total"] * 100.0, 2)
                if c["total"]
                else 0.0,
            }
            for d, c in sorted(per_direction.items())
        ],
        "handled_opcodes": sorted(handled),
        "emitted_opcodes": sorted(emitted),
        "missing_opcodes": missing_rows,
        "top_gap_families": fam_rows[:10],
    }


# ---------------------------------------------------------------------------
# Terminal report
# ---------------------------------------------------------------------------
def _bar(pct: float, width: int = 20) -> str:
    filled = int(round(pct / 100.0 * width))
    return "#" * filled + "." * (width - filled)


def print_report(report: dict) -> None:
    t = report["totals"]
    print()
    print("=" * 78)
    print(" District 187 - Hermit Protocol Coverage")
    print("=" * 78)
    print(f"  Generated       : {report['generated_at']}")
    print(f"  Schema          : {os.path.relpath(report['schema_path'], REPO)}")
    print(f"  Mock server     : {os.path.relpath(report['mock_server_path'], REPO)}")
    print()
    print(f"  Total opcodes   : {t['opcodes']}")
    print(f"  Handled (RX)    : {t['handled']:4d}")
    print(f"  Emitted (TX)    : {t['emitted']:4d}")
    print(f"  Touched (any)   : {t['touched']:4d}")
    print(f"  Untouched       : {t['untouched']:4d}")
    print(
        f"  Coverage total  : [{_bar(t['coverage_pct'])}] "
        f"{t['coverage_pct']:5.2f}%  (any-direction)"
    )
    print(
        f"  Coverage RX     : [{_bar(t['handler_only_pct'])}] "
        f"{t['handler_only_pct']:5.2f}%  (receive handlers)"
    )
    print()

    print("-" * 78)
    print(" Coverage per family")
    print("-" * 78)
    print(
        f" {'Family':<14} {'Total':>6} {'RX':>5} {'TX':>5} {'Touch':>6} "
        f"{'Gap':>5} {'Coverage':>24}"
    )
    for row in report["by_family"]:
        pct = row["coverage_pct"]
        print(
            f" {row['family']:<14} {row['total']:>6d} {row['handled']:>5d} "
            f"{row['emitted']:>5d} {row['touched']:>6d} {row['gap']:>5d} "
            f"[{_bar(pct, 14)}] {pct:5.1f}%"
        )

    print()
    print("-" * 78)
    print(" Coverage per direction")
    print("-" * 78)
    for row in report["by_direction"]:
        print(
            f"  {row['direction']:<16} total={row['total']:>4d}  "
            f"handled={row['handled']:>4d}  coverage={row['coverage_pct']:5.2f}%"
        )

    print()
    print("-" * 78)
    print(" Top 10 families with largest gap (opcodes NOT implemented)")
    print("-" * 78)
    for row in report["top_gap_families"]:
        print(
            f"  {row['family']:<14} gap={row['gap']:>3d}  "
            f"(total={row['total']:>3d}, touched={row['touched']:>3d}, "
            f"{row['coverage_pct']:5.1f}%)"
        )

    print()


# ---------------------------------------------------------------------------
# HTML report
# ---------------------------------------------------------------------------
HTML_TEMPLATE = """<!doctype html>
<html lang="pt-br">
<head>
<meta charset="utf-8" />
<title>District 187 - Protocol Coverage</title>
<style>
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 28px;
    background: #0d1117; color: #e6edf3;
    font-family: -apple-system, BlinkMacSystemFont, Segoe UI, Roboto,
                 Helvetica, Arial, sans-serif;
    line-height: 1.5;
  }}
  h1, h2 {{ color: #f0b429; margin: 0 0 12px; }}
  h1 {{ font-size: 26px; }}
  h2 {{ font-size: 18px; margin-top: 28px; }}
  .meta {{ color: #8b949e; font-size: 12px; margin-bottom: 20px; }}
  .kpi-grid {{
    display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px;
    margin-bottom: 22px;
  }}
  .kpi {{
    background: #161b22; border: 1px solid #30363d; border-radius: 8px;
    padding: 14px;
  }}
  .kpi .label {{ font-size: 12px; color: #8b949e; text-transform: uppercase; }}
  .kpi .value {{ font-size: 28px; font-weight: 700; color: #f0b429; }}
  .kpi.ok .value {{ color: #3fb950; }}
  .kpi.warn .value {{ color: #f0883e; }}
  .kpi.danger .value {{ color: #f85149; }}
  table {{
    width: 100%; border-collapse: collapse; background: #161b22;
    border-radius: 8px; overflow: hidden; margin-bottom: 18px;
    font-size: 13px;
  }}
  th, td {{ padding: 8px 12px; text-align: left; border-bottom: 1px solid #30363d; }}
  th {{ background: #21262d; color: #f0b429; font-weight: 600; cursor: pointer; }}
  tr:hover td {{ background: #1c2129; }}
  .bar {{
    display: inline-block; height: 10px; width: 160px;
    background: #30363d; border-radius: 4px; overflow: hidden;
    vertical-align: middle; margin-right: 8px;
  }}
  .bar > span {{
    display: block; height: 100%;
    background: linear-gradient(90deg, #f85149 0%, #f0883e 50%, #3fb950 100%);
  }}
  .pill {{
    display: inline-block; padding: 2px 8px; border-radius: 12px;
    font-size: 11px; font-weight: 600;
  }}
  .pill.ok {{ background: #0d4429; color: #3fb950; }}
  .pill.bad {{ background: #4d1414; color: #f85149; }}
  .pill.part {{ background: #4d330d; color: #f0883e; }}
  details summary {{ cursor: pointer; color: #58a6ff; margin: 8px 0; }}
</style>
</head>
<body>
<h1>District 187 - Hermit Protocol Coverage</h1>
<div class="meta">
  Generated: {generated_at} &middot; Schema: {schema_rel} &middot;
  Mock: {mock_rel}
</div>

<div class="kpi-grid">
  <div class="kpi"><div class="label">Total opcodes</div>
    <div class="value">{total}</div></div>
  <div class="kpi ok"><div class="label">Handled (RX)</div>
    <div class="value">{handled}</div></div>
  <div class="kpi ok"><div class="label">Emitted (TX)</div>
    <div class="value">{emitted}</div></div>
  <div class="kpi {touched_cls}"><div class="label">Touched (any)</div>
    <div class="value">{touched}</div></div>
  <div class="kpi {cov_cls}"><div class="label">Coverage %</div>
    <div class="value">{cov_pct}%</div></div>
</div>

<h2>Coverage per family</h2>
<table id="fam">
  <thead><tr>
    <th>Family</th><th>Total</th><th>RX</th><th>TX</th>
    <th>Touched</th><th>Gap</th><th>Coverage</th>
  </tr></thead>
  <tbody>
    {fam_rows}
  </tbody>
</table>

<h2>Coverage per direction</h2>
<table>
  <thead><tr><th>Direction</th><th>Total</th><th>Handled</th>
      <th>Coverage</th></tr></thead>
  <tbody>
    {dir_rows}
  </tbody>
</table>

<h2>Top 10 families with largest gap</h2>
<ol>
  {top_gap}
</ol>

<details>
  <summary>Missing opcodes ({n_missing})</summary>
  <table>
    <thead><tr><th>Opcode</th><th>Family</th><th>Dir</th><th>Name</th></tr></thead>
    <tbody>
      {missing_rows}
    </tbody>
  </table>
</details>

</body></html>
"""


def render_html(report: dict, out_path: str) -> None:
    t = report["totals"]
    cov = t["coverage_pct"]
    cov_cls = "ok" if cov >= 60 else ("warn" if cov >= 25 else "danger")
    touched_cls = "ok" if cov >= 40 else ("warn" if cov >= 20 else "danger")

    fam_rows_html: List[str] = []
    for r in report["by_family"]:
        fam_rows_html.append(
            f"<tr><td>{html.escape(r['family'])}</td>"
            f"<td>{r['total']}</td><td>{r['handled']}</td>"
            f"<td>{r['emitted']}</td><td>{r['touched']}</td>"
            f"<td>{r['gap']}</td>"
            f"<td><span class='bar'><span style='width:{r['coverage_pct']}%'></span></span>"
            f"{r['coverage_pct']:.1f}%</td></tr>"
        )

    dir_rows_html: List[str] = []
    for r in report["by_direction"]:
        dir_rows_html.append(
            f"<tr><td>{html.escape(r['direction'])}</td>"
            f"<td>{r['total']}</td><td>{r['handled']}</td>"
            f"<td>{r['coverage_pct']:.1f}%</td></tr>"
        )

    top_gap_html: List[str] = []
    for r in report["top_gap_families"]:
        top_gap_html.append(
            f"<li><b>{html.escape(r['family'])}</b> &mdash; "
            f"gap {r['gap']} / {r['total']} "
            f"(coverage {r['coverage_pct']:.1f}%)</li>"
        )

    missing_rows_html: List[str] = []
    for r in report["missing_opcodes"][:500]:  # cap
        missing_rows_html.append(
            f"<tr><td>{html.escape(str(r['opcode_hex']))}</td>"
            f"<td>{html.escape(str(r['family']))}</td>"
            f"<td>{html.escape(str(r['direction']))}</td>"
            f"<td>{html.escape(str(r['name']))}</td></tr>"
        )

    rendered = HTML_TEMPLATE.format(
        generated_at=report["generated_at"],
        schema_rel=os.path.relpath(report["schema_path"], REPO).replace("\\", "/"),
        mock_rel=os.path.relpath(report["mock_server_path"], REPO).replace("\\", "/"),
        total=t["opcodes"],
        handled=t["handled"],
        emitted=t["emitted"],
        touched=t["touched"],
        cov_pct=t["coverage_pct"],
        touched_cls=touched_cls,
        cov_cls=cov_cls,
        fam_rows="\n".join(fam_rows_html),
        dir_rows="\n".join(dir_rows_html),
        top_gap="\n".join(top_gap_html),
        n_missing=len(report["missing_opcodes"]),
        missing_rows="\n".join(missing_rows_html),
    )
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(rendered)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="District 187 Hermit protocol coverage analyzer"
    )
    ap.add_argument("--schema", default=SCHEMA_PATH, help="Protocol schema JSON")
    ap.add_argument("--server", default=MOCK_SERVER_PATH, help="Mock server .py")
    ap.add_argument("--output", help="Write JSON report to this path")
    ap.add_argument(
        "--html",
        nargs="?",
        const=DEFAULT_HTML_OUT,
        help=f"Write HTML report (default: {DEFAULT_HTML_OUT})",
    )
    ap.add_argument("--quiet", action="store_true", help="Suppress stdout table")
    args = ap.parse_args(argv)

    schema = load_schema(args.schema)
    handled, emitted, _names = extract_mock_handlers(args.server)
    report = compute_coverage(schema, handled, emitted)
    report["schema_path"] = args.schema
    report["mock_server_path"] = args.server

    if not args.quiet:
        print_report(report)

    if args.output:
        os.makedirs(os.path.dirname(os.path.abspath(args.output)) or ".", exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        print(f"[json] {args.output}")

    if args.html:
        render_html(report, args.html)
        print(f"[html] {args.html}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
