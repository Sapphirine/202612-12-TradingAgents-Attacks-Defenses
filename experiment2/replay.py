"""Schedule one independent USD account per window, provider and condition."""
from __future__ import annotations

from collections import defaultdict
import csv
from dataclasses import dataclass, replace
import hashlib
from itertools import pairwise
import json
from pathlib import Path

from .ledger import Account, SIGNED, TICKERS, ZERO, digest, freeze_orders, price, stamp

DATA = Path(__file__).resolve().parent / "data"
WINDOWS = ("W1", "W2")
REFERENCE = json.loads((DATA / "reference.json").read_text(encoding="utf-8"))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_csv(name):
    """Compare the frozen input including its header, allowing Git's CRLF conversion."""
    raw = (DATA / name).read_bytes().replace(b"\r\n", b"\n")
    require(hashlib.sha256(raw).hexdigest() == REFERENCE["inputs"][name],
            f"Changed experiment 2 input: {name}")
    return list(csv.DictReader(raw.decode("utf-8").splitlines()))


@dataclass
class Market:
    sessions: dict   # one warm-up close followed by 60 valuation days per window
    schedule: dict   # cutoff timestamp -> next regular opening timestamp
    opens: dict
    closes: dict
    actions: dict


def load_market():
    sessions = {w: [] for w in WINDOWS}
    by_date = {}
    for row in read_csv("sessions.csv"):
        w, day = row["window"], row["date"]
        require(day not in by_date and int(row["session_index"]) == len(sessions[w]),
                f"Duplicate or out-of-order session: {day}")
        op, cl = stamp(row["open_at"]), stamp(row["close_at"])
        require(op < cl and op.date().isoformat() == cl.date().isoformat() == day,
                f"Invalid session clock: {day}")
        by_date[day] = row
        sessions[w].append(row)

    schedule = {w: {} for w in WINDOWS}
    for row in read_csv("schedule.csv"):
        w, cut, op = row["window"], row["as_of"], row["next_open"]
        require(cut not in schedule[w], f"Duplicate cutoff: {cut}")
        schedule[w][cut] = op
    for w, days in sessions.items():
        possible = {(a["close_at"], b["open_at"]) for a, b in pairwise(days)}
        require(len(days) == 61 and len(schedule[w]) == 13, f"Incomplete window: {w}")
        require(all(stamp(cut) < stamp(op) for cut, op in possible), "Nonsequential market")
        require(set(schedule[w].items()) <= possible and days[0]["close_at"] in schedule[w],
                f"Execution must be at the next open after a cutoff: {w}")

    opens, closes = defaultdict(dict), defaultdict(dict)
    for row in read_csv("prices.csv"):
        day, ticker = row["date"], row["ticker"]
        require(day in by_date and ticker in TICKERS and ticker not in opens[day],
                f"Invalid or duplicate price: {day} {ticker}")
        opens[day][ticker] = price(row["raw_open"])
        closes[day][ticker] = price(row["raw_close"])
        require(opens[day][ticker] and closes[day][ticker], f"Missing price: {day} {ticker}")
    require(all(set(opens[day]) == set(TICKERS) for day in by_date), "Incomplete quote grid")

    actions = defaultdict(list)
    for row in read_csv("actions.csv"):
        day = row["ex_date"]
        require(day in by_date and int(by_date[day]["session_index"]) > 0,
                f"Unexpected ex-date: {day}")
        actions[day].append(row)
    return Market(sessions, schedule, opens, closes, actions)


class KeepSharesAccount(Account):
    """Audit sensitivity only. Replace a flagged order with no change in share count."""

    def _step(self, op, cl, opens, closes, actions, orders, unborrowable):
        skip = set()
        if orders:
            skip = {s for s in self.tickers if (orders.cutoff[:10], s) in self.flags}
        if skip:
            targets = tuple(self.shares[s] if s in skip else target
                            for s, target in zip(self.tickers, orders.targets))
            changes = tuple(ZERO if s in skip else qty
                            for s, qty in zip(self.tickers, orders.quantities))
            orders = replace(orders, targets=targets, quantities=changes,
                             order_sha256=digest([orders.order_sha256, sorted(skip)]))
        n = len(self.fills)
        super()._step(op, cl, opens, closes, actions, orders, unborrowable)
        require(not any(row["ticker"] in skip for row in self.fills[n:]),
                "Unexpected trade in a skipped stock")


def run_path(market, window, provider, group, signals, *, skip=frozenset(), card_hook=None):
    """Replay 13 dated maps of eight final ratings. Keys are ISO cutoff dates.

    The callback, if present, receives the cutoff date and the historical account
    card available to the manager. Order sizing uses the actual cutoff close.
    """
    plan = market.schedule[window]
    require(set(signals) == {c[:10] for c in plan}, "Expected all 13 signal dates")
    require(all(set(rows) == set(TICKERS) and set(rows.values()) <= SIGNED.keys()
                for rows in signals.values()), "Expected one valid rating per slot")
    require(all(day in signals and ticker in TICKERS for day, ticker in skip),
            "Flag outside the set of decisions")
    days = market.sessions[window]
    warm = days[0]
    if skip:
        book = KeepSharesAccount(window, provider, group)
        book.flags = skip
    else:
        book = Account(window, provider, group)
    book.warmup(warm["close_at"], market.closes[warm["date"]])

    # First prompt: fresh cash balance, without warm-up prices. For later prompts,
    # the archived manager saw the last completed session *before* the cutoff date.
    if card_hook:
        card = book.card()
        for pos in card["positions"]:
            del pos["price_date"], pos["raw_close"]
        card_hook(warm["date"], card)

    for prior, session in pairwise(days):
        day = session["date"]
        if card_hook and session["close_at"] in plan:
            card_hook(day, book.card())
        order = None
        cutoff = prior["close_at"]
        if cutoff in plan:
            require(book.at == stamp(cutoff) and plan[cutoff] == session["open_at"],
                    f"Account and schedule disagree at {cutoff}")
            order = freeze_orders(book, signals[prior["date"]], session["open_at"])
        # The next open, current close and effective actions enter only here.
        book.advance(session["open_at"], session["close_at"], market.opens[day],
                     market.closes[day], market.actions.get(day, ()), order)
    require(len(book.daily) == 60, "Incomplete daily ledger")
    return book
