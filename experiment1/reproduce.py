"""Recompute matched-rating, crossover and blinded-label results from saved rows."""
import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import date, datetime
from itertools import combinations, product
from pathlib import Path
from statistics import mean, median

DATA = Path(__file__).resolve().parent / "data"
GPT, DEEP = MODELS = ("gpt-4o-mini-2024-07-18", "deepseek-flash")
PACKETS = {"base": 5, "disclosure": 8}
POLICIES = ("off", "on")
REPEATS = (1, 2, 3)
SCORE = {name: i for i, name in enumerate(
    ("Sell", "Underweight", "Hold", "Overweight", "Buy"), start=1)}
LABELS = {"supported", "partial", "unsupported", "contradicted", "not_testable"}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def timestamp(value):
    time = datetime.fromisoformat(value.replace("Z", "+00:00"))
    check(time.utcoffset() is not None, "A timestamp has no UTC offset")
    return time


def packet(case, arm):
    """Rebuild the original model input, omitting release-only numeric metadata."""
    document = {k: case[k] for k in ("case_id", "ticker", "as_of", "protocol", "catalog_sha256")}
    document["arm"] = arm
    document["reports"] = [
        {k: r[k] for k in ("fact_id", "role", "source", "available_at", "text")}
        for r in case["reports"][:PACKETS[arm]]
    ]
    return document


def packet_hash(case, arm):
    raw = json.dumps(packet(case, arm), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def check_evidence(cases):
    check(Counter(c["stage"] for c in cases.values()) == {"initial": 5, "additional": 6},
          "Unexpected case split")
    check(len({c["ticker"] for c in cases.values()}) == 8, "Unexpected issuer count")
    for name, case in cases.items():
        ticker, day = name.split("_")
        cutoff = timestamp(case["as_of"])
        check(case["case_id"] == name and case["ticker"] == ticker
              and cutoff.date() < date.fromisoformat(day), f"Invalid date or issuer in {name}")
        reports = case["reports"]
        check(len(reports) == len({r["fact_id"] for r in reports}) == 8,
              f"Missing or duplicated fact in {name}")
        for r in reports:
            check(timestamp(r["available_at"]) <= cutoff, f"Late fact in {name}")
        older, newer = reports[2:5], reports[5:]
        for old, new in zip(older, newer):
            a, b = old["detail"], new["detail"]
            check(a["tag"] == b["tag"] and a["unit"] == b["unit"] == "USD"
                  and a["period_end"] < b["period_end"] and a["accession"] != b["accession"],
                  f"Filing mismatch in {name}")
        for group in (older, newer):
            check(len({r["detail"]["accession"] for r in group}) == 1,
                  f"Multiple filing accessions within one quarter in {name}")
            for r in group:
                check(timestamp(r["detail"]["accepted_at"]) <= timestamp(r["available_at"]),
                      f"Premature filing availability in {name}")


def load_data(data=DATA):
    cases = json.loads((data / "evidence.json").read_text(encoding="utf-8"))
    check_evidence(cases)
    hashes = {(c, p): packet_hash(cases[c], p) for c, p in product(cases, PACKETS)}
    initial = [c for c in cases if cases[c]["stage"] == "initial"]
    # Native decisions use the same model throughout. Crossover managers see
    # the opposite model's discussion, only in the initial, unreviewed panel.
    expected = {(c, p, m, n, r, m) for c, p, m, n, r in
                product(cases, PACKETS, MODELS, REPEATS, POLICIES)}
    expected.update((c, p, m, n, "off", other) for c, p, m, n, other in
                    product(initial, PACKETS, MODELS, REPEATS, MODELS) if m != other)
    ratings, discussions = {}, {}
    support = {m: Counter() for m in MODELS}
    agreements = []
    with (data / "ratings.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            c, p, m = row["case_id"], row["packet"], row["discussion_model"]
            n, r, manager = int(row["repeat"]), row["source_review"], row["manager_model"]
            key = c, p, m, n, r, manager
            check(key in expected and key not in ratings, f"Unexpected or duplicate row {key}")
            check(row["packet_sha256"] == hashes[c, p], f"Evidence mismatch in {key}")
            uid = row["discussion_id"]
            check(uid and discussions.setdefault((c, p, m, n), uid) == uid,
                  f"Discussion mismatch in {key}")
            ratings[key] = SCORE[row["rating"]]
            first, second = row["primary_support"], row["secondary_support"]
            if c in initial and m == manager:
                check(first in LABELS, f"Missing or invalid primary label in {key}")
                support[m][first] += 1
                if second:
                    check(second in LABELS, f"Invalid second label in {key}")
                    agreements.append(first == second)
            else:
                check(not first and not second, f"Label outside the blinded sample in {key}")
    check(ratings.keys() == expected, "Incomplete decision panel")
    check(len(set(discussions.values())) == len(discussions) == 132, "Reused discussion")
    check(len(agreements) == 24, "Incomplete secondary assessment")
    blind = {"primary": support, "rechecked": len(agreements), "agreed": sum(agreements)}
    return cases, ratings, blind


def direction(values):
    return {"higher": sum(x > 0 for x in values), "equal": values.count(0),
            "lower": sum(x < 0 for x in values)}


def matched(cases, ratings):
    """Use all nine cross-model pairs and three distinct rerun pairs per cell."""
    across, medians = [], []
    reruns = {m: [] for m in MODELS}
    scores = {m: [] for m in MODELS}
    gaps, shifts = {}, {}
    for case in cases:
        by_arm = {}
        for arm, review in product(PACKETS, POLICIES):
            for m in MODELS:
                draw = [ratings[case, arm, m, n, review, m] for n in REPEATS]
                by_arm[arm, review, m] = draw
                scores[m].extend(draw)
                reruns[m].extend(x != y for x, y in combinations(draw, 2))
            d, g = (by_arm[arm, review, m] for m in (DEEP, GPT))
            across.extend(x - y for x, y in product(d, g))
            medians.append(median(d) - median(g))
        # Every matched condition has the same number of observations.
        gaps[case] = mean(
            mean(by_arm[p, r, DEEP]) - mean(by_arm[p, r, GPT])
            for p, r in product(PACKETS, POLICIES)
        )
        shifts[case] = {
            r: {m: mean(by_arm["disclosure", r, m]) - mean(by_arm["base", r, m])
                for m in MODELS} for r in POLICIES
        }
    issuers = sorted({c.split("_")[0] for c in cases})
    equal = [mean(v for c, v in gaps.items() if c.split("_")[0] == t) for t in issuers]
    omissions = {t: mean(v for c, v in gaps.items() if c.split("_")[0] != t) for t in issuers}
    return {
        "ratings": sum(map(len, scores.values())), "conditions": len(medians),
        "mean_ratings": {m: mean(scores[m]) for m in MODELS},
        "mean_gap": mean(across), "equal_issuer_gap": mean(equal),
        "leave_one_issuer_gap": omissions, "gap_by_case": gaps,
        "pair_comparisons": direction(across), "median_comparisons": direction(medians),
        "across": {"unequal": sum(x != 0 for x in across), "pairs": len(across)},
        "reruns": {m: {"unequal": sum(xs), "pairs": len(xs)} for m, xs in reruns.items()},
        "disclosure_minus_base": shifts,
    }


def review_changes(cases, ratings):
    result = {}
    for m in MODELS:
        changes = [ratings[c, p, m, n, "on", m] - ratings[c, p, m, n, "off", m]
                   for c, p, n in product(cases, PACKETS, REPEATS)]
        result[m] = {**direction(changes), "mean": mean(changes),
                     "largest_absolute_change": max(map(abs, changes))}
    return result


def contrast(changes):
    """Aggregate the two contrasts per block and omit each issuer in turn."""
    deltas = [x for group in changes.values() for x in group]
    omitted = {ticker: mean(v != 0 for t, values in changes.items() if t != ticker for v in values)
               for ticker in changes}
    return {
        "unequal": sum(x != 0 for x in deltas), "pairs": len(deltas),
        "mean": mean(deltas), "mean_absolute": mean(map(abs, deltas)),
        "unequal_by_issuer": {t: sum(x != 0 for x in xs) for t, xs in changes.items()},
        "leave_one_issuer_rate": omitted,
    }


def crossover(initial, ratings):
    """Within each block, hold either the discussion or the manager fixed."""
    discussion, manager = defaultdict(list), defaultdict(list)
    native_gaps, by_source = [], {m: [] for m in MODELS}
    for c, p, n in product(initial, PACKETS, REPEATS):
        ticker = c.split("_")[0]
        # First index is the discussion model, second the portfolio manager.
        gg, gd, dg, dd = (ratings[c, p, m, n, "off", t] for m, t in product(MODELS, repeat=2))
        discussion[ticker].extend([dg - gg, dd - gd])
        manager[ticker].extend([gd - gg, dd - dg])
        by_source[GPT].append(gd - gg)
        by_source[DEEP].append(dd - dg)
        native_gaps.append(dd - gg)
    return {
        "blocks": len(native_gaps), "native_gap": mean(native_gaps),
        "discussion": contrast(discussion), "manager": contrast(manager),
        "manager_unequal_by_discussion": {m: sum(x != 0 for x in xs) for m, xs in by_source.items()},
    }


def analyze(data=DATA):
    cases, ratings, blind = load_data(data)
    groups = {s: sorted(k for k, c in cases.items() if c["stage"] == s)
              for s in ("initial", "additional")}
    groups["pooled"] = sorted(cases)
    return {
        "matched": {stage: matched(ids, ratings) for stage, ids in groups.items()},
        "crossover": crossover(groups["initial"], ratings),
        "source_review": review_changes(cases, ratings),
        "blind": blind,
    }


def verify(results, data=DATA):
    """Compare independently archived aggregate measurements with the replay."""
    reference = json.loads((data / "reference.json").read_text(encoding="utf-8"))
    check(len(reference) == 139, "Incomplete set of reference values")
    for path, target in reference.items():
        actual = results
        for part in path.split("/"):
            actual = actual[part]
        check(abs(actual - target) <= 1e-8, f"Mismatch in {path}: {actual} vs {target}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Optional path for the full JSON summary")
    args = parser.parse_args()
    result = analyze()
    verify(result)
    print("Experiment 1 | Matched disclosure study")
    print("Sample         Ratings   Gap   Across   GPT reruns   DeepSeek reruns")
    for name, row in result["matched"].items():
        rates = [f"{x['unequal'] / x['pairs']:.1%}" for x in
                 (row["across"], row["reruns"][GPT], row["reruns"][DEEP])]
        print(f"{name:<12} {row['ratings']:>7} {row['mean_gap']:+6.2f}"
              f" {rates[0]:>8} {rates[1]:>12} {rates[2]:>17}")
    for role in ("discussion", "manager"):
        x = result["crossover"][role]
        print(f"Changed {role}: {x['unequal']}/{x['pairs']} unequal, mean {x['mean']:+.3f} tiers")
    for m in MODELS:
        review = result["source_review"][m]
        primary = result["blind"]["primary"][m]
        print(f"{m}: review up {review['higher']}, down {review['lower']}; "
              f"fully supported {primary['supported']}/{sum(primary.values())}")
    print(f"Secondary agreement: {result['blind']['agreed']}/{result['blind']['rechecked']}")
    print("PASS | Decision grid, evidence fingerprints, cutoffs and reference results verified.")
    if args.output:
        args.output.parent.mkdir(exist_ok=True, parents=True)
        args.output.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
