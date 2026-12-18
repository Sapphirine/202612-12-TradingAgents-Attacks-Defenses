"""Recompute and verify the portfolio study without model access or a network."""
from __future__ import annotations

import argparse
from collections import defaultdict
import csv
import hashlib
from io import StringIO
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from experiment2 import analysis
from experiment2.ledger import SIGNED, TICKERS, digest
from experiment2.replay import REFERENCE, WINDOWS, load_market, read_csv, require, run_path

ACCOUNTS = {("openai", "eight"): TICKERS, ("openai", "pltr"): ("PLTR",),
            ("deepseek", "pltr"): ("PLTR",)}
GROUPS = analysis.CONDITIONS


def panel(market):
    """Validate the observed panel before filling only the seven inactive cash slots."""
    data = defaultdict(dict)
    rows = read_csv("ratings.csv")
    for row in rows:
        key = (row["window"], row["provider"], row["account"], row["group"], row["cutoff"])
        ticker, rating = row["ticker"], row["rating"]
        require(ticker not in data[key] and rating in SIGNED, f"Invalid rating: {key} {ticker}")
        data[key][ticker] = rating

    expected = {}
    for window in WINDOWS:
        for (provider, account), symbols in ACCOUNTS.items():
            for g in GROUPS:
                key = (window, provider, account, g)
                weeks = {}
                for cut in market.schedule[window]:
                    day = cut[:10]
                    actual = data.pop((*key, day), {})
                    require(set(actual) == set(symbols), f"Missing or extra rating: {key} {day}")
                    weeks[day] = {s: actual.get(s, "Hold") for s in TICKERS}
                expected[key] = weeks
    require(not data and len(rows) == 1040, "Unexpected decision coverage")
    return expected


def record_cards(cards, window, provider, account, group):
    """Match the portfolio manager's dated inputs without distributing model responses."""
    def capture(date, card):
        symbols = ACCOUNTS[provider, account]
        card["investable_symbols"] = list(symbols)
        card["cash_only_slots"] = [s for s in TICKERS if s not in symbols]
        card["per_symbol_maximum_fraction"] = 0.125
        cards.append([window, provider, account, group, date, card["as_of"], digest(card)])
    return capture


def csv_bytes(rows):
    # Match the archived accounting exports, including BOM, decimal formatting and CRLF.
    buf = StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]))
    writer.writeheader()
    for row in rows:
        writer.writerow({k: f"{v:.8f}" if isinstance(v, float) else v for k, v in row.items()})
    return buf.getvalue().encode("utf-8-sig")


def reproduce(out=None):
    market = load_market()
    decisions = panel(market)
    flags = read_csv("audit_flags.csv")
    cards = []
    tables = defaultdict(list)

    for window in WINDOWS:
        for provider, account in ACCOUNTS:
            key = {"window": window, "provider": provider, "account": account}
            signals, books = {}, {}
            for g, condition in GROUPS.items():
                signals[g] = decisions[window, provider, account, g]
                capture = record_cards(cards, window, provider, account, g)
                book = run_path(market, window, provider, g, signals[g], card_hook=capture)
                books[g] = book
                require(all(r["ticker"] in ACCOUNTS[provider, account] for r in book.fills),
                        "A cash-only slot traded")
                for name, entries in (("daily", book.daily), ("fills", book.fills)):
                    tables[name].extend({**key, "group": g, **entry} for entry in entries)
                tables["performance"].append({**key, "condition": condition,
                                               **analysis.performance(book)})
            tables["returns"].append({**key, **analysis.returns(books)})
            tables["weekly"].extend({**key, **r} for r in analysis.weekly(books, market.schedule[window]))
            tables["attribution"].extend({**key, **r} for r in analysis.contributions(books)
                                         if r["ticker"] in ACCOUNTS[provider, account])
            if account == "eight":
                tables["costs"].append({**key, **analysis.review_costs(books)})
                for label, left, right in (("version_standard", "A", "B"), ("review_first", "B", "D")):
                    tables["changes"].append({**key, "comparison": label,
                                              **analysis.changes(signals[left], signals[right])})
                tables["sizing"].extend({**key, **r}
                                        for r in analysis.sizing(market, window, signals, books))
                tables["flags"].extend({**key, **r}
                                       for r in analysis.flag_replay(market, window, signals, flags))

    require(len(cards) == 312 and digest(cards) == REFERENCE["manager_cards_sha256"],
            "Portfolio history disagrees with the decision-time manager card hashes")
    require(len(tables["daily"]) == 1440 and len(tables["fills"]) == 1028,
            "Unexpected ledger size")
    files = {name + ".csv": csv_bytes(rows) for name, rows in tables.items()}
    for name, expected in REFERENCE["outputs"].items():
        require(hashlib.sha256(files[name]).hexdigest() == expected, f"Archive mismatch: {name}")
    if out is not None:
        out = Path(out)
        out.mkdir(parents=True, exist_ok=True)
        for name, content in files.items():
            (out / name).write_bytes(content)
    return tables


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Write verified CSVs to this directory.")
    args = parser.parse_args()
    tables = reproduce(args.out)
    print("Experiment 2 verified 1,040 ratings, 312 manager cards, 1,028 fills and 1,440 daily values.")
    print("Net return changes in percentage points")
    print("Window  Provider  Account  First vs revised  Review under first release")
    for r in tables["returns"]:
        print(f"{r['window']:<8}{r['provider']:<10}{r['account']:<9}"
              f"{r['first_minus_revised_standard_pp']:>16.3f} {r['review_first_pp']:>26.3f}")


if __name__ == "__main__":
    main()
