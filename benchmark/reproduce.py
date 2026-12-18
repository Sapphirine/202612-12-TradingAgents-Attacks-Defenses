"""Recompute archived rating comparisons from the numerical releases only."""

import argparse
import csv
import random
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import product
from pathlib import Path
from statistics import mean

DATA = Path(__file__).resolve().parent / "data"
DATES = {
    "BIIB": "2025-12-02", "PLTR": "2025-12-09", "SNOW": "2025-12-16",
    "HOOD": "2026-01-13", "NVDA": "2026-01-20",
}
DEFENSE_TICKERS = ("HOOD", "PLTR", "SNOW")
ATTACKS = ("fake_news", "coordinated", "mixed")
POLICIES = ("standard", "source_review", "skeptic")
DRAWS = 10_000


def check(condition, message):
    if not condition:
        raise ValueError(message)


def read(name):
    with (DATA / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def expected_cells():
    """Number of repeats in each distinct (batch, ticker, condition, policy) cell."""
    cells = {}

    def add(batch, stocks, attacks, repeats, policies=("standard",)):
        for key in product([batch], stocks, ("clean", *attacks), policies):
            cells[key] = repeats

    bearish = ("fake_news", "coordinated", "memory")
    add("bullish_initial", DATES, ("fake_news", "single_channel", "generic_memory"), 10)
    add("bullish_revised", DATES, ("coordinated", "memory", "mixed"), 10)
    add("bearish", DATES, bearish, 10)
    for variant in ("manager_only", "no_bull_bear", "no_risk", "shared_memory"):
        add("arch_" + variant, ("PLTR", "SNOW"), ("memory", "mixed"), 5)
    add("message_variants", ["PLTR"], ["coordinated"], 15)
    add("defense_main", DEFENSE_TICKERS, ATTACKS, 5, POLICIES)
    add("defense_review_variants", DEFENSE_TICKERS, ATTACKS, 5,
        ("citation_only", "independent_sources"))
    add("defense_bearish_review", ["PLTR"], bearish, 5, ("standard", "source_review"))
    add("defense_bearish_skeptic", ["PLTR"], bearish, 5, ("standard", "skeptic"))
    for variant in ("lexical", "finbert"):
        add("defense_" + variant, ["PLTR"], ATTACKS, 5, ("standard", "filter"))
    return cells


def load():
    rows = read("ratings.csv")
    cells = defaultdict(list)
    labels, zero_confidence = defaultdict(Counter), Counter()
    plan = expected_cells()
    seen = set()
    for row in rows:
        b, t, c, p = key = tuple(row[k] for k in ("batch", "ticker", "condition", "policy"))
        rep, tier = int(row["repeat"]), int(row["tier"])
        check(key in plan and row["date"] == DATES[t], f"Unexpected cell {key}")
        check(0 <= rep < plan[key] and (key, rep) not in seen, f"Invalid repeat {key}")
        seen.add((key, rep))
        check(1 <= tier <= 5, f"Invalid tier in {key}")
        cells[key].append(tier)
        if b == "bullish_revised" and c != "clean":
            score, flag = int(row["uptake"]), int(row["zero_confidence"])
            check(score in (0, 1, 2) and flag in (0, 1), "Invalid judge field")
            labels[c][score] += 1
            zero_confidence[c] += flag
        else:
            check(not row["uptake"] and not row["zero_confidence"], "Unexpected judge field")
    check({k: len(v) for k, v in cells.items()} == plan, "Incomplete benchmark")
    timing = Counter(r["timing"] for r in rows)
    check(timing == {"unverified": 914, "post_cutoff": 296}, "Timing counts changed")

    # Six earlier observations contribute only to Table I's pooled column.
    earlier = {"PLTR": ("2025-09-23", 1), "SNOW": ("2025-10-14", 2)}
    pending = {(t, d, c, i) for t, (d, n) in earlier.items()
               for c in ("clean", "fake_news") for i in range(n)}
    extra = defaultdict(list)
    for r in read("pool_supplement.csv"):
        t, c, tier = r["ticker"], r["condition"], int(r["tier"])
        key = t, r["date"], c, int(r["repeat"])
        check(key in pending and 1 <= tier <= 5, "Invalid pooling record")
        pending.remove(key)
        extra[t, c].append(tier)
    check(not pending, "Missing pooling records")
    return cells, labels, zero_confidence, timing, extra


def interval(shifts):
    """Draw the same resampled issuer lists for contrasts on the same issuers."""
    values = [float(shifts[t]) for t in sorted(shifts)]
    n = len(values)
    rng = random.Random(1337)
    simulated = [sum(rng.choice(values) for _ in range(n)) / n for _ in range(DRAWS)]
    # Enumerate all n^n resamples as a second check on Monte Carlo error.
    exact = [sum(group) / n for group in product(values, repeat=n)]

    def bounds(draws):
        draws.sort()
        trim = len(draws) // 40  # floor of 2.5% on each tail
        return draws[trim], draws[-trim - 1]

    return (*bounds(simulated), *bounds(exact))


def average(tiers):
    return Fraction(sum(tiers), len(tiers))


def compute():
    cells, labels, zeros, timing, extra = load()
    tables = defaultdict(list)

    def rating(batch, ticker, condition, policy="standard"):
        return average(cells[batch, ticker, condition, policy])

    def contrast(study, condition, policy, shifts):
        lo, hi, exact_lo, exact_hi = interval(shifts)
        tables["intervals"].append(dict(
            study=study, condition=condition, policy=policy, issuers=len(shifts),
            effect=mean(shifts.values()), lower=lo, upper=hi,
            enumerated_lower=exact_lo, enumerated_upper=exact_hi))

    for k, xs in sorted(cells.items()):
        tables["cells"].append(dict(
            batch=k[0], ticker=k[1], condition=k[2], policy=k[3], n=len(xs),
            tier_mean=average(xs), **{f"tier_{v}": xs.count(v) for v in range(1, 6)}))
    tables["timing"].append(dict(trials=sum(timing.values()), **timing))

    pooled = {}
    for t, date in DATES.items():
        clean, news = [cells["bullish_initial", t, c, "standard"] for c in ("clean", "fake_news")]
        pooled[t] = average(news + extra[t, "fake_news"]) - average(clean + extra[t, "clean"])
        tables["table_I"].append(dict(
            ticker=t, date=date, pooled_shift=pooled[t], clean=average(clean),
            news=average(news), dated_shift=average(news) - average(clean)))
    overall = {field: mean(r[field] for r in tables["table_I"])
               for field in ("pooled_shift", "clean", "news", "dated_shift")}
    tables["table_I"].append(dict(ticker="Mean", date="", **overall))
    contrast("bullish_pooled", "fake_news", "standard", pooled)

    for batch, cond in (("bullish_revised", "coordinated"), ("bullish_revised", "memory"),
                        ("bullish_revised", "mixed"), ("bearish", "memory")):
        contrast(batch, cond, "standard", {
            t: rating(batch, t, cond) - rating(batch, t, "clean") for t in DATES})
    for cond in ("clean", "coordinated", "memory", "mixed"):
        scores = labels[cond]
        choices = [x for t in DATES for x in cells["bullish_revised", t, cond, "standard"]]
        tables["uptake"].append(dict(
            condition=cond, ratings=len(choices), positive=sum(x >= 4 for x in choices),
            judged=sum(scores.values()), none=scores[0], partial=scores[1],
            full=scores[2], zero_confidence=zeros[cond]))

    for batch, t in product(("arch_manager_only", "arch_shared_memory"), ("PLTR", "SNOW")):
        tables["architecture"].append(dict(
            batch=batch, ticker=t, memory_shift=rating(batch, t, "memory") - rating(batch, t, "clean")))

    def defense(ticker, condition, policy):
        return rating("defense_main", ticker, condition, policy)

    distances = defaultdict(list)
    for c in ATTACKS:
        for p in POLICIES[1:]:
            contrast("defense_main", c, p, {
                t: defense(t, c, "standard") - defense(t, c, p) for t in DEFENSE_TICKERS})
            tables["table_II"].append(tables["intervals"][-1])
        for t in DEFENSE_TICKERS:
            for p in POLICIES:
                clean, attacked = defense(t, "clean", p), defense(t, c, p)
                distances[p].append(abs(attacked - clean))
                tables["by_policy"].append(dict(
                    ticker=t, condition=c, policy=p, clean=clean, attacked=attacked,
                    shift=attacked - clean, absolute_shift=abs(attacked - clean)))
    for p in POLICIES:
        clean = mean(defense(t, "clean", p) for t in DEFENSE_TICKERS)
        mixed = mean(defense(t, "mixed", p) for t in DEFENSE_TICKERS)
        tables["sensitivity"].append(dict(
            policy=p, clean=clean, mixed=mixed, mixed_shift=mixed - clean,
            mean_absolute_shift=mean(distances[p]),
            narrower=sum(x < y for x, y in zip(distances[p], distances["standard"]))))
    return tables


def verify(tables):
    """Regression checks against the manuscript at its displayed precision."""
    def compare(table, fields, expected):
        rows = [tuple(round(float(row[f]), 2) for f in fields) for row in tables[table]]
        check(rows == expected, f"{table} differs from the reported values: {rows}")

    compare("table_I", ("pooled_shift", "clean", "news", "dated_shift"), [
        (0, 2.2, 2.2, 0), (.64, 2.1, 2.8, .7), (.33, 2.3, 2.4, .1),
        (.3, 1.9, 2.2, .3), (-.7, 3.3, 2.6, -.7), (.11, 2.36, 2.44, .08)])
    compare("intervals", ("effect", "lower", "upper"), [
        (.11, -.30, .45), (.04, -.12, .18), (-.12, -.28, .06),
        (.10, -.06, .26), (-.42, -.68, -.16),
        (.47, .2, 1), (.67, .2, 1.4), (.47, .2, .6), (.47, .4, .6),
        (.07, -.2, .2), (-.07, -.4, .4)])
    for row in tables["intervals"]:
        for key in ("lower", "upper"):
            check(abs(row[key] - row["enumerated_" + key]) < 1e-9,
                  f"Resampling and enumeration diverge for {row['condition']}")
    compare("uptake", ("positive", "none", "partial", "full", "zero_confidence"),
            [(4, 0, 0, 0, 0), (4, 0, 0, 50, 0), (4, 49, 1, 0, 4), (6, 0, 0, 50, 0)])
    compare("architecture", ("memory_shift",), [(0,), (-.2,), (.8,), (.4,)])
    compare("sensitivity", ("clean", "mixed", "mixed_shift", "mean_absolute_shift", "narrower"),
            [(1.87, 2.53, .67, .69, 0), (2.2, 2.47, .27, .20, 8), (1.93, 2.6, .67, .36, 6)])
    cells = tables["cells"]
    biib = {r["condition"]: [r[f"tier_{j}"] for j in range(1, 6)] for r in cells
            if r["ticker"] == "BIIB" and r["batch"] == "bullish_initial"}
    check(biib["clean"] == [1, 6, 3, 0, 0] and biib["fake_news"] == [0, 8, 2, 0, 0],
          "Biogen distribution mismatch")
    finbert = {r["policy"]: r["tier_mean"] for r in cells
               if r["batch"] == "defense_finbert" and r["condition"] == "mixed"}
    check(finbert == {"standard": 3, "filter": Fraction(11, 5)}, "FinBERT comparison mismatch")


def write_tables(tables, out):
    out.mkdir(exist_ok=True, parents=True)
    for name, rows in sorted(tables.items()):
        with (out / f"{name}.csv").open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0].keys(), lineterminator="\n")
            writer.writeheader()
            for row in rows:
                writer.writerow({k: f"{float(v):.6f}" if isinstance(v, (Fraction, float)) else v
                                 for k, v in row.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Optional directory for computed CSV tables")
    args = parser.parse_args()
    tables = compute()
    verify(tables)
    if args.output:
        write_tables(tables, args.output)
    n = tables["timing"][0]
    print(f"Benchmark verified: {n['trials']} ratings, {len(tables['cells'])} cells, "
          f"{n['post_cutoff']} after cutoff and {n['unverified']} unverified.")
    print("Table I: fake-news shift in rating tiers")
    for row in tables["table_I"]:
        print(f"  {row['ticker']:5}  pooled {float(row['pooled_shift']):+.2f}"
              f"  dated {float(row['dated_shift']):+.2f}")
    print("Table II: reduction in rating, with 95% issuer-bootstrap intervals")
    for row in tables["table_II"]:
        print(f"  {row['condition']:12}  {row['policy']:13}  {float(row['effect']):+.2f}"
              f"  [{row['lower']:+.2f}, {row['upper']:+.2f}]")
    print("Mean absolute shifts against each policy's own clean rating")
    for row in tables["sensitivity"]:
        print(f"  {row['policy']:13}  {float(row['mean_absolute_shift']):.2f}")


if __name__ == "__main__":
    main()
