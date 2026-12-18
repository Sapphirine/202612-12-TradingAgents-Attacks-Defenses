"""Reproduce the numerical report from the distributed inputs, without a model client."""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parent
STEPS = ("benchmark", "experiment1", "evidence", "experiment2", "filing_period")


def validate_inputs():
    """Compare to the published flat manifest before starting any analysis."""
    base = (ROOT / "DATA_SHA256.txt").read_text(encoding="utf-8").splitlines()
    found = set()
    expected = {p.relative_to(ROOT).as_posix() for p in ROOT.glob("*/data/*") if p.is_file()}
    expected.update(p.relative_to(ROOT).as_posix() for p in ROOT.glob("committee/example/*.json"))
    for line in base:
        digest, path = line.split("  ", 1)
        if path in found or path not in expected:
            raise ValueError(f"Unexpected data file in manifest: {path}")
        found.add(path)
        raw = (ROOT / path).read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"Input changed: {path}")
    if found != expected:
        raise ValueError(f"Input set changed: {sorted(found ^ expected)}")
    print(f"Checked {len(found)} input files.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "results", help="Where to write derived results")
    parser.add_argument("--only", choices=STEPS, help="Run one module after verifying the release inputs")
    parser.add_argument("--check-only", action="store_true", help="Recompute in memory without writing files")
    args = parser.parse_args()
    if sys.version_info < (3, 10):
        parser.error("Use Python 3.10 or newer.")
    try:
        ZoneInfo("America/New_York")
    except ZoneInfoNotFoundError:
        parser.error("Missing IANA time zones. Install tzdata in this Python environment.")
    validate_inputs()
    for step in ([args.only] if args.only else STEPS):
        cmd = [sys.executable, "-B", str(ROOT / step / "reproduce.py")]
        if not args.check_only:
            flag = "--output" if step in {"benchmark", "experiment1"} else "--out"
            destination = args.out / ("experiment1.json" if step == "experiment1" else step)
            cmd.extend([flag, str(destination.resolve())])
        print(f"\n--- {step} ---", flush=True)
        subprocess.run(cmd, check=True)
    if not args.check_only and args.only in (None, "experiment2"):
        sys.path.insert(0, str(ROOT))
        from plot_returns import render
        render(args.out / "experiment2")
    print("\nPASS | All requested calculations matched the archived checks.")
    if not args.check_only:
        print(f"Results: {args.out.resolve()}")


if __name__ == "__main__":
    main()
