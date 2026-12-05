#!/usr/bin/env python3
"""
d187_opcode_diff.py - Diff: mock_server vs real capture
-------------------------------------------------------

Objetivo:
    Comparar o conjunto de opcodes do protocolo Hermit observados em uma
    captura real (JSONL produzido por `scripts/d187_decrypt_pcap.py`) com
    o conjunto de opcodes que o servidor mock atualmente trata
    (`scripts/d187-mock-server.py`).

Input:
    - JSONL com uma linha por pacote Hermit decodificado
      (keys esperadas: opcode, opcode_hex, direction, opcode_name)
    - Schema protocolo (`targets/district-187/data/d187_protocol_schema.json`)
    - Mock server (`scripts/d187-mock-server.py`)

Output:
    - stdout: relatorio
    - `--output <file.md>` (opcional): markdown pronto para `notes/`

Agent: E (Dashboard + Reports)
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import sys
from collections import Counter, defaultdict
from typing import Dict, List, Set, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

# Reuse schema + handler extraction from the coverage script.
sys.path.insert(0, HERE)
from d187_protocol_coverage import (  # noqa: E402
    SCHEMA_PATH,
    MOCK_SERVER_PATH,
    extract_mock_handlers,
    load_schema,
)

# Simple heuristic for priority: CQ_ (client query, server MUST answer) and
# critical login/room scenes outweigh notifications/results.
PRIORITY_FAMILIES = {
    "NAccount": 5,
    "NLaunch": 5,
    "NMatchup": 4,
    "NHangar": 3,
    "NBattle": 3,
    "NHosting": 3,
    "NGuild": 2,
    "NMessanger": 2,
    "NMailBox": 1,
    "NAchivement": 1,
    "NTournament": 1,
    "NInsperctor": 1,
    "Hanger": 2,
}
PRIORITY_DIRECTIONS = {
    "CQ": 3,  # client query — server MUST respond
    "CN": 2,  # client notification — usually requires state update
    "SN": 1,  # server notification — missing emit side
    "SA": 1,  # server answer — usually paired with CQ already handled
    "NN": 1,
}


def priority_score(fam: str, direction: str, count: int) -> int:
    fam_w = PRIORITY_FAMILIES.get(fam, 1)
    dir_w = PRIORITY_DIRECTIONS.get(direction, 1)
    # Frequency contribution: log-ish via min-cap
    freq_w = min(count, 20)
    return fam_w * dir_w * (1 + freq_w)


def priority_label(score: int) -> str:
    if score >= 120:
        return "P0-CRITICAL"
    if score >= 60:
        return "P1-HIGH"
    if score >= 25:
        return "P2-MEDIUM"
    return "P3-LOW"


def load_capture(jsonl_path: str) -> Tuple[Counter, Dict[int, dict]]:
    """Returns (opcode_counts, opcode_meta) from a JSONL capture."""
    counts: Counter = Counter()
    meta: Dict[int, dict] = {}
    with open(jsonl_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            op = rec.get("opcode")
            if op is None:
                continue
            counts[op] += 1
            if op not in meta:
                meta[op] = {
                    "opcode": op,
                    "opcode_hex": rec.get("opcode_hex") or f"0x{op:X}",
                    "opcode_name": rec.get("opcode_name"),
                    "direction": rec.get("direction"),
                }
    return counts, meta


def build_diff(
    schema: dict,
    handled: Set[int],
    emitted: Set[int],
    counts: Counter,
    meta: Dict[int, dict],
) -> dict:
    by_opcode = {p["opcode"]: p for p in schema.get("packets", [])}

    seen_in_capture = set(counts.keys())
    touched_in_mock = handled | emitted

    missing_in_mock = seen_in_capture - touched_in_mock  # real -> mock gap
    possibly_obsolete = touched_in_mock - seen_in_capture  # mock -> real gap
    both = seen_in_capture & touched_in_mock

    missing_rows: List[dict] = []
    for op in sorted(missing_in_mock):
        pkt = by_opcode.get(op, {})
        fam = pkt.get("family", "?")
        direction = pkt.get("direction") or (meta.get(op, {}).get("direction") or "?")
        count = counts[op]
        score = priority_score(fam, direction, count)
        missing_rows.append(
            {
                "opcode": op,
                "opcode_hex": f"0x{op:X}",
                "name": pkt.get("name") or (meta.get(op, {}).get("opcode_name") or ""),
                "family": fam,
                "direction": direction,
                "count_in_capture": count,
                "priority_score": score,
                "priority": priority_label(score),
            }
        )
    missing_rows.sort(key=lambda r: (-r["priority_score"], -r["count_in_capture"]))

    obsolete_rows: List[dict] = []
    for op in sorted(possibly_obsolete):
        pkt = by_opcode.get(op, {})
        obsolete_rows.append(
            {
                "opcode": op,
                "opcode_hex": f"0x{op:X}",
                "name": pkt.get("name") or f"Opcode_0x{op:X}",
                "family": pkt.get("family", "?"),
                "direction": pkt.get("direction", "?"),
                "note": "handled no mock mas nunca visto na captura",
            }
        )

    both_rows: List[dict] = []
    for op in sorted(both):
        pkt = by_opcode.get(op, {})
        both_rows.append(
            {
                "opcode_hex": f"0x{op:X}",
                "name": pkt.get("name") or f"Opcode_0x{op:X}",
                "family": pkt.get("family", "?"),
                "count_in_capture": counts[op],
            }
        )

    return {
        "generated_at": _dt.datetime.now().isoformat(timespec="seconds"),
        "capture_summary": {
            "total_packets": sum(counts.values()),
            "unique_opcodes": len(counts),
            "both_sides_align": len(both),
            "missing_in_mock": len(missing_rows),
            "possibly_obsolete": len(obsolete_rows),
        },
        "missing_in_mock": missing_rows,
        "possibly_obsolete": obsolete_rows,
        "aligned": both_rows,
    }


def print_report(report: dict) -> None:
    s = report["capture_summary"]
    print()
    print("=" * 78)
    print(" District 187 - Opcode Diff (mock vs real capture)")
    print("=" * 78)
    print(f"  Generated         : {report['generated_at']}")
    print(f"  Packets in capture: {s['total_packets']}")
    print(f"  Unique opcodes    : {s['unique_opcodes']}")
    print(f"  Aligned (OK)      : {s['both_sides_align']}")
    print(f"  Missing in mock   : {s['missing_in_mock']}  (REAL seen, mock blind)")
    print(f"  Possibly obsolete : {s['possibly_obsolete']}  (mock handles, never captured)")
    print()
    print("-" * 78)
    print(" Top gaps (opcodes seen in real server but NOT handled in mock)")
    print("-" * 78)
    for r in report["missing_in_mock"][:25]:
        print(
            f"  [{r['priority']:<12}] {r['opcode_hex']:<10} "
            f"{r['direction']:<4} {r['family']:<12} "
            f"seen={r['count_in_capture']:>4}  {r['name']}"
        )
    if len(report["missing_in_mock"]) > 25:
        print(f"  ... (+{len(report['missing_in_mock']) - 25} more)")

    if report["possibly_obsolete"]:
        print()
        print("-" * 78)
        print(" Possibly obsolete (handled in mock, never observed)")
        print("-" * 78)
        for r in report["possibly_obsolete"][:15]:
            print(
                f"  {r['opcode_hex']:<10} {r['direction']:<4} "
                f"{r['family']:<12} {r['name']}"
            )
        if len(report["possibly_obsolete"]) > 15:
            print(f"  ... (+{len(report['possibly_obsolete']) - 15} more)")
    print()


def write_markdown(report: dict, out_path: str) -> None:
    s = report["capture_summary"]
    lines: List[str] = []
    lines.append(f"# District 187 - Opcode Diff (Mock vs Real Capture)")
    lines.append("")
    lines.append(f"- **Gerado:** `{report['generated_at']}`")
    lines.append(f"- **Pacotes na captura:** {s['total_packets']}")
    lines.append(f"- **Opcodes unicos:** {s['unique_opcodes']}")
    lines.append(f"- **Alinhados (OK):** {s['both_sides_align']}")
    lines.append(f"- **Faltando no mock:** {s['missing_in_mock']}")
    lines.append(f"- **Possivelmente obsoletos:** {s['possibly_obsolete']}")
    lines.append("")

    lines.append("## Prioridades de implementacao (opcodes vistos na captura real, ausentes no mock)")
    lines.append("")
    lines.append("| Prioridade | Opcode | Dir | Familia | Vistos | Nome |")
    lines.append("|---|---|---|---|---:|---|")
    for r in report["missing_in_mock"]:
        lines.append(
            f"| `{r['priority']}` | `{r['opcode_hex']}` | `{r['direction']}` | "
            f"`{r['family']}` | {r['count_in_capture']} | `{r['name']}` |"
        )
    lines.append("")

    if report["possibly_obsolete"]:
        lines.append("## Possivelmente obsoletos (mock handles, captura nao mostra)")
        lines.append("")
        lines.append("| Opcode | Dir | Familia | Nome |")
        lines.append("|---|---|---|---|")
        for r in report["possibly_obsolete"]:
            lines.append(
                f"| `{r['opcode_hex']}` | `{r['direction']}` | "
                f"`{r['family']}` | `{r['name']}` |"
            )
        lines.append("")

    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Diff opcodes: mock_server.py vs captured JSONL"
    )
    ap.add_argument("capture", help="JSONL produced by d187_decrypt_pcap.py")
    ap.add_argument("--schema", default=SCHEMA_PATH)
    ap.add_argument("--server", default=MOCK_SERVER_PATH)
    ap.add_argument("--output", help="Write Markdown report here")
    ap.add_argument("--json", help="Write JSON report here")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    if not os.path.isfile(args.capture):
        print(f"[error] capture not found: {args.capture}", file=sys.stderr)
        return 2

    schema = load_schema(args.schema)
    handled, emitted, _ = extract_mock_handlers(args.server)
    counts, meta = load_capture(args.capture)
    report = build_diff(schema, handled, emitted, counts, meta)

    if not args.quiet:
        print_report(report)

    if args.output:
        write_markdown(report, args.output)
        print(f"[md]   {args.output}")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        print(f"[json] {args.json}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
