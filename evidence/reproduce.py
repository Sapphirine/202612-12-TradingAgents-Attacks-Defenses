"""Audit the time of every disclosed packet item and reconstruct Table VII."""
from __future__ import annotations

import argparse
import csv
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
NY = ZoneInfo("America/New_York")


def check(test, message):
    if not test:
        raise ValueError(message)


def rows(filename, base=DATA):
    with (base / filename).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def as_time(s):
    value = datetime.fromisoformat(s.replace("Z", "+00:00"))
    check(value.utcoffset() is not None, "Missing time zone")
    return value


def usable_from(release):
    # The study conservatively delays a release until the next NY midnight.
    return datetime.combine(date.fromisoformat(release) + timedelta(days=1), time.min, NY)


def payroll_levels():
    series = defaultdict(dict)
    for r in rows("payroll.csv"):
        release, month = r["release"], r["month"]
        check(month not in series[release], "Duplicate payroll level")
        series[release][month] = int(r["level_thousands"])
    return series


def select_payroll(levels, cutoff):
    """Pick the newest month with both a first estimate and a later available vintage."""
    eligible = sorted(d for d in levels if usable_from(d) <= cutoff)
    check(len(eligible) >= 2, "Two eligible releases required")
    revision = eligible[-1]
    for month in sorted(levels[revision], reverse=True):
        prior = (date.fromisoformat(month + "-01") - timedelta(days=1)).isoformat()[:7]
        first = next(d for d in eligible if month in levels[d])
        if first == revision or month != max(levels[first]):
            continue
        if not all(prior in levels[d] for d in (first, revision)):
            continue
        # Both levels must come from the SAME vintage, even for the prior month.
        changes = tuple((levels[d][month] - levels[d][prior]) * 1000 for d in (first, revision))
        return (month, first, changes[0], revision, changes[1])
    raise ValueError("No eligible payroll pair")


def audit():
    schedule = rows("schedule.csv", HERE.parent / "experiment2" / "data")
    levels = payroll_levels()
    pairs = {r["as_of"]: select_payroll(levels, as_time(r["as_of"])) for r in schedule}
    check(len(pairs) == 26, "Incomplete decision schedule")
    obs = {}
    for r in rows("observations.csv"):
        check(r["item_id"] not in obs, "Duplicate observation")
        obs[r["item_id"]] = r
    items = defaultdict(list)
    used = set()
    for r in rows("packet_items.csv"):
        cutoff, ticker, version = r["cutoff"], r["ticker"], r["version"]
        report = obs[r["item_id"]]
        used.add(r["item_id"])
        check(version in {"latest", "initial"} and cutoff in pairs, "Unknown packet")
        check(as_time(report["available_at"]) <= as_time(cutoff),
              f"Late observation {r['item_id']} for {ticker} at {cutoff}")
        packet = items[cutoff, ticker, version]
        check(int(r["position"]) == len(packet), "Out-of-order packet entry")
        packet.append(r["item_id"])
    check(used == set(obs) and len(items) == 416 and sum(map(len, items.values())) == 5524,
          "Incomplete observation ledger")
    calendar = [r["date"] for r in rows("trading_days.csv")]
    check(sorted(set(calendar)) == calendar, "Nonchronological calendar")
    cases = set()
    counts = Counter()
    for r in rows("coverage.csv"):
        cutoff, symbol = r["cutoff"], r["ticker"]
        check((cutoff, symbol) not in cases, "Repeated stock-week")
        cases.add((cutoff, symbol))
        before = [day for day in calendar if day < cutoff[:10]][-5:]
        check(len(before) == 5 and before == r["expected_sessions"].split("|"),
              "Incorrect market history window")
        prices, volume = (r[k].split("|") for k in ("price_sessions", "volume_sessions"))
        check(all(ss == sorted(set(ss)) and set(ss) <= set(before) for ss in (prices, volume)),
              "Market session outside permissible window")
        counts["partial_market"] += (prices != before or volume != before)
        counts["partial_forum"] += r["forum_status"] == "partial_source_coverage"
        latest, first = (items[cutoff, symbol, k] for k in ("latest", "initial"))
        check(len(latest) == len(first) and sum(a != b for a, b in zip(latest, first)) == 1,
              "A pair must differ in exactly one observation")
        counts["forum_present"] += any(obs[k]["channel"] == "social" for k in latest)
        month, d1, n1, d2, n2 = pairs[cutoff]
        for pack, release, change in [(first, d1, n1), (latest, d2, n2)]:
            pay = [obs[k] for k in pack if obs[k]["source_host"] == "alfred.stlouisfed.org"]
            check(len(pay) == 1, "Expected a single payroll entry")
            x = pay[0]
            check((x["channel"], x["month"], x["release"], int(x["change_jobs"])) ==
                  ("news", month, release, change), "Payroll level or release mismatch")
            check(as_time(x["available_at"]) == usable_from(release), "Wrong release time")
    expected = {(r["cutoff"], r["ticker"]) for r in
                rows("ratings.csv", HERE.parent / "experiment2" / "data") if r["account"] == "eight"}
    check(len(cases) == 208 and {(cut[:10], t) for cut, t in cases} == expected, "Decision grid differs")
    check(counts == {"partial_market": 8, "partial_forum": 112, "forum_present": 45},
          f"Coverage differs: {counts}")
    check(len(set(pairs.values())) == 7 and sum(p[2] > p[4] for p in pairs.values()) == 23,
          "Unexpected release contrast")
    return pairs, counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    pairs, counts = audit()
    grouped = Counter(pairs.values())
    print("Timing | 416 packets, 208 stock-weeks, 5,524 entries within cutoff")
    print("Coverage |", dict(counts))
    print("Payroll | month, first date, first jobs, revision date, revised jobs, weeks")
    for key, n in sorted(grouped.items()):
        print(*key, n)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        header = ["month", "first_release", "first_jobs", "revision", "revised_jobs"]
        for name, fields, data in [
            ("table_vii.csv", header + ["weeks"], [(*k, v) for k, v in sorted(grouped.items())]),
            ("weekly_vintages.csv", ["cutoff"] + header, [(c, *v) for c, v in sorted(pairs.items())]),
        ]:
            with (args.out / name).open("w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f, lineterminator="\n")
                writer.writerow(fields)
                writer.writerows(data)


if __name__ == "__main__":
    main()
