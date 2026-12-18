"""Rebuild the eight-stock, two-model filing-period comparison in Appendix B."""
from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
from itertools import product
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from experiment2.ledger import TICKERS, INITIAL, SIGNED
from experiment2.replay import WINDOWS, load_market, require, run_path

# Historical labels appear in the small inputs to preserve source identities.
CONDITIONS = {"A": "correct_standard", "B": "wrong_standard",
              "C": "correct_review", "D": "wrong_review"}
MODELS = {"openai": "GPT-4o mini", "deepseek": "DeepSeek Flash"}
COLUMNS = {"daily_nav": ("date", "nav"),
           "fills": ("open_at", "ticker", "stage", "shares", "raw_open", "transaction_cost")}


def read(name):
    with (HERE / "data" / name).open(encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream)


def item(value, field):
    if field not in {"nav", "shares", "raw_open", "transaction_cost"}:
        return str(value)
    return format(Decimal(str(value)).quantize(Decimal("1e-10" if field == "shares" else "1e-8")), "f")


def fingerprint(records, table):
    lines = ["|".join(item(r[key], key) for key in COLUMNS[table]) for r in records]
    return sha256("\n".join(lines).encode()).hexdigest()


def reproduce():
    market = load_market()
    signals = defaultdict(lambda: defaultdict(dict))
    keys = set(product(WINDOWS, MODELS, CONDITIONS))
    for r in read("ratings.csv"):
        key = r["window"], r["model"], r["condition"]
        cutoff, symbol = r["cutoff"], r["ticker"]
        require(key in keys and cutoff in market.schedule[key[0]], "Bad label or timestamp")
        day = signals[key][cutoff[:10]]
        require(symbol in TICKERS and symbol not in day and r["rating"] in SIGNED,
                "Invalid or duplicate filing-period decision")
        day[symbol] = r["rating"]
    require(set(signals) == keys, "Missing account")
    checks = {}
    for r in read("checks.csv"):
        key = r["window"], r["model"], r["condition"], r["table"]
        require(key not in checks, "Duplicate reference")
        checks[key] = (int(r["rows"]), r["sha256"])
    require(set(checks) == {(*key, table) for key in keys for table in COLUMNS},
            "Incomplete set of reference fingerprints")

    output = []
    for window, model in product(WINDOWS, MODELS):
        returns = {}
        for arm in CONDITIONS:
            key = window, model, arm
            book = run_path(market, *key, signals[key])
            for table, rows in (("daily_nav", book.daily), ("fills", book.fills)):
                require((len(rows), fingerprint(rows, table)) == checks[(*key, table)],
                        f"Archived {table} disagrees with {key}")
            returns[arm] = (Decimal(str(book.daily[-1]["nav"])) / INITIAL - 1) * 100
        changes = {"period_effect_pp": returns["B"] - returns["A"],
                   "review_effect_pp": returns["D"] - returns["B"]}
        output.append({"window": window, "model": MODELS[model],
                       **{label + "_pct": f"{returns[a]:.8f}" for a, label in CONDITIONS.items()},
                       **{key: f"{v:.8f}" for key, v in changes.items()}})
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Write filing_period.csv to this directory")
    args = parser.parse_args()
    results = reproduce()
    print("Appendix B | 1,664 decisions | 1,746 fills | 960 daily NAVs verified")
    for r in results:
        print(f"{r['window']} {r['model']:<15}  period {float(r['period_effect_pp']):+.3f} pp"
              f"   review {float(r['review_effect_pp']):+.3f} pp")
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        with (args.out / "filing_period.csv").open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(results[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(results)


if __name__ == "__main__":
    main()
