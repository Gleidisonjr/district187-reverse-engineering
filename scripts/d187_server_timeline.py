"""Summarize the last client session in traffic/server_host.log with engine timestamps."""
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.join(ROOT, "targets", "district-187", "traffic", "server_host.log")
NOISE = re.compile(r"Time \d+ Size|packet ID 15,|packet ID 10, length 88")


def main():
    with open(LOG, encoding="utf-8", errors="replace") as f:
        lines = f.read().splitlines()
    start = max((i for i, l in enumerate(lines) if "Received conn request" in l), default=0)
    t = "?"
    for l in lines[start:]:
        m = re.search(r"Time (\d+)", l)
        if m:
            t = m.group(1)
        if not NOISE.search(l):
            print(f"[t~{t}] {l}")


if __name__ == "__main__":
    sys.exit(main())
