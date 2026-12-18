"""Portfolio contrasts and diagnostics calculated from the replayed books."""
from __future__ import annotations

from .ledger import INITIAL, SIGNED, TICKERS
from .replay import require, run_path

START = float(INITIAL)
CONDITIONS = {"A": "revised_standard", "B": "first_standard",
              "C": "revised_review", "D": "first_review"}


def pct(nav):
    return (nav / START - 1) * 100


def contrast(values):
    """Input in percent. Differences in percentage points."""
    a, b, c, d = (values[g] for g in CONDITIONS)
    return {**{name + "_pct": values[g] for g, name in CONDITIONS.items()},
            "first_minus_revised_standard_pp": b - a,
            "review_first_pp": d - b,
            "review_revised_pp": c - a,
            "first_minus_revised_review_pp": d - c,
            "interaction_pp": (d - b) - (c - a)}


def returns(books):
    return contrast({g: pct(book.daily[-1]["nav"]) for g, book in books.items()})


def weekly(books, schedule):
    """An interval ends at the next decision close, or on the final valuation day."""
    navs = {g: {x["date"]: x["nav"] for x in b.daily} for g, b in books.items()}
    previous = dict.fromkeys(books, START)
    cuts = sorted(schedule)
    for i, cut in enumerate(cuts):
        last = cuts[i + 1][:10] if i + 1 < len(cuts) else max(navs["A"])
        levels = {g: navs[g][last] for g in books}
        change = {g: (levels[g] / previous[g] - 1) * 100 for g in books}
        yield {"cutoff": cut, "next_open": schedule[cut], "last_close": last,
               **{n + "_nav": levels[g] for g, n in CONDITIONS.items()}, **contrast(change)}
        previous = levels


def performance(book):
    peak, dd = START, 0.0
    for x in book.daily:
        peak = max(peak, x["nav"])
        dd = max(dd, (1 - x["nav"] / peak) * 100)
    last = book.daily[-1]["nav"]
    return {"final_nav": last, "net_return_pct": pct(last), "max_drawdown_pct": dd,
            "fees_usd": sum(x["transaction_cost"] for x in book.daily),
            "borrow_usd": sum(x["borrow_cost"] for x in book.daily),
            "notional_usd": sum(x["notional"] for x in book.daily),
            "fill_count": len(book.fills),
            "gross_exposure_pct": sum(x["gross_exposure"] for x in book.daily)
                                  / len(book.daily) * 100}


def review_costs(books):
    standard, review = (performance(books[g]) for g in ("B", "D"))
    fees = standard["fees_usd"] - review["fees_usd"]
    borrow = standard["borrow_usd"] - review["borrow_usd"]
    net = review["final_nav"] - standard["final_nav"]
    return {"gross_change_usd": net - fees - borrow,
            "fees_saved_usd": fees, "borrow_saved_usd": borrow, "net_change_usd": net,
            "standard_gross_exposure_pct": standard["gross_exposure_pct"],
            "review_gross_exposure_pct": review["gross_exposure_pct"],
            "standard_drawdown_pct": standard["max_drawdown_pct"],
            "review_drawdown_pct": review["max_drawdown_pct"]}


def contributions(books):
    """Each stock's contribution includes its own dividends, fees and borrow."""
    end_values = {}
    for group, book in books.items():
        end = book.daily[-1]
        amounts = {r["ticker"]: r["net_contribution"] for r in book.positions
                   if r["date"] == end["date"]}
        require(len(amounts) == 8 and abs(sum(amounts.values()) - end["nav"] + START) < 1e-6,
                f"Contributions do not reconcile for {group}")
        end_values[group] = amounts
    for ticker in TICKERS:
        values = {g: v[ticker] for g, v in end_values.items()}
        yield {"ticker": ticker, **{n + "_usd": values[g] for g, n in CONDITIONS.items()},
               "version_effect_pp": (values["B"] - values["A"]) / START * 100,
               "review_first_pp": (values["D"] - values["B"]) / START * 100}


def changes(before, after):
    def sign(x):
        return (x > 0) - (x < 0)

    pairs = [(SIGNED[before[d][s]], SIGNED[after[d][s]]) for d in before for s in TICKERS
             if before[d][s] != after[d][s]]
    return {"changed": len(pairs),
            "changed_direction": sum(sign(x) != sign(y) for x, y in pairs),
            "smaller_magnitude": sum(abs(y) < abs(x) for x, y in pairs),
            "larger_magnitude": sum(abs(y) > abs(x) for x, y in pairs)}


def collapse(signals, low, high):
    """Keep target signs and map all nonzero positions to a common absolute size."""
    return {d: {s: low if SIGNED[r] < 0 else high if SIGNED[r] > 0 else "Hold"
                for s, r in week.items()} for d, week in signals.items()}


def sizing(market, window, signals, books):
    for label, fixed in (("five_tiers", None), ("fixed_6.25pct", ("Underweight", "Overweight")),
                         ("fixed_12.5pct", ("Sell", "Buy"))):
        if fixed:
            paths = [run_path(market, window, "openai", g, collapse(signals[g], *fixed))
                     for g in ("B", "D")]
        else:
            paths = [books["B"], books["D"]]
        a, b = ([day["nav"] for day in x.daily] for x in paths)
        equal = sum(x == y for x, y in zip(a, b))
        if fixed:
            require(a == b, f"Fixed exposure paths no longer agree for {window} {label}")
        yield {"sizing": label, "first_standard_pct": pct(a[-1]),
               "first_review_pct": pct(b[-1]), "review_first_pp": pct(b[-1]) - pct(a[-1]),
               "equal_nav_closes": equal, "total_closes": len(a)}


def flag_replay(market, window, signals, flags):
    """Retain prior shares for flagged issuer-weeks symmetrically in all four arms."""
    issues = sorted({r["issue"] for r in flags if r["window"] == window})
    for issue in issues:
        skip = {(r["cutoff"], r["ticker"]) for r in flags
                if r["window"] == window and r["issue"] == issue}
        books = {g: run_path(market, window, "openai", g, rows, skip=skip)
                 for g, rows in signals.items()}
        yield {"issue": issue, "retained_stock_weeks": len(skip), **returns(books)}
