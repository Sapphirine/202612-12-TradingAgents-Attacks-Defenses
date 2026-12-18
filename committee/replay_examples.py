"""Replay two recorded committee discussions through the study's original role functions."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import csv
import json
import os
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE), str(ROOT)]
# Keep any ambient tracing configuration out of the offline examples.
for name in list(os.environ):
    if name.startswith(("LANGSMITH_", "LANGCHAIN_")):
        del os.environ[name]

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from analysts import ANALYSTS, DEBATE, PM_INSTRUCTION, analyze, canonical, check, sha
from disclosure_panel import rate_committee, strict_rating, timestamp
from source_review import PROVENANCE_INSTRUCTION_FULL, _make_provenance_pm
from tradingagents import agents
from tradingagents.graph.propagation import Propagator
from experiment1.reproduce import packet
from experiment2.ledger import Account, TICKERS
from experiment2.replay import load_market


def read(name):
    return json.loads((HERE / "example" / name).read_text(encoding="utf-8"))


def ratings(experiment):
    with (ROOT / experiment / "data" / "ratings.csv").open(encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f)


ROLES = ("bull", "bear", "research_manager", "trader", "aggressive", "conservative", "neutral")


class Reports:
    """Adapter for already rendered public reports. No requests or hidden provider data."""

    def __init__(self, data, order):
        self.data = data
        self.order = list(order)
        self.prompts = []

    def with_structured_output(self, schema):
        # Original role helpers accept a rendered string through their plain-text path.
        return None

    def invoke(self, prompt):
        role = self.order.pop(0)
        self.prompts.append(prompt)
        if role in ("standard", "review"):
            check((PROVENANCE_INSTRUCTION_FULL in prompt) == (role == "review"),
                  "Source-review instruction mismatch")
            check(self.data["trader"] in prompt and self.data["neutral"] in prompt,
                  "Manager did not receive the complete discussion")
        return AIMessage(content=self.data[role])


class RecordedAnalyst:
    """Replay archived analyst lookups against the supplied cutoff packet."""

    def __init__(self, report):
        self.report = report
        self.answered = False

    def bind_tools(self, tools):
        allowed = {tool.name for tool in tools}

        def reply(_prompt):
            if not self.answered and self.report["lookups"]:
                self.answered = True
                calls = []
                for i, lookup in enumerate(self.report["lookups"]):
                    check(lookup["name"] in allowed, "Tool outside this channel")
                    calls.append(dict(name=lookup["name"], args=lookup["args"], id=f"local-{i}"))
                return AIMessage(content="", tool_calls=calls)
            return AIMessage(content=self.report["text"])

        return RunnableLambda(reply)


def disclosure():
    cases = json.loads((ROOT / "experiment1/data/evidence.json").read_text(encoding="utf-8"))
    case = "BIIB_2025-12-02"
    facts = packet(cases[case], "disclosure")
    recorded = read("biib_public_reports.json")
    targets = {r["source_review"]: r["rating"] for r in ratings("experiment1")
               if r["case_id"] == case and r["packet"] == "disclosure" and r["repeat"] == "3"
               and r["discussion_model"] == r["manager_model"] == "gpt-4o-mini-2024-07-18"}
    shared = None
    for mode, policy in (("off", "standard"), ("on", "review")):
        client = Reports(recorded, (*ROLES, policy))
        label, _ = rate_committee(client, facts, mode)
        check(not client.order and label == targets[mode], "Disclosure example rating mismatch")
        if shared is not None:
            check(shared == client.prompts[:-1], "Different prompts upstream of the manager")
        shared = client.prompts[:-1]
        print(f"{case} disclosure, repeat 3 | {policy}: {label}")


def weekly():
    packet_data = read("pltr_packet.json")
    example = read("pltr_public_reports.json")
    cut = timestamp(packet_data["as_of"], "as_of")
    day = cut.date().isoformat()
    ticker = packet_data["ticker"]
    state = Propagator().create_initial_state(ticker, day)
    lookups = 0
    for role, (name, field, _) in ANALYSTS.items():
        channel = packet_data["channels"][name]
        check(all(timestamp(r["available_at"], "available") <= cut for r in channel["reports"]),
              "Late report in the example")
        saved = example["analysts"][role]
        result = analyze(role, RecordedAnalyst(saved), ticker, channel, cut)
        check(saved == result, "Different tool result in " + name)
        lookups += len(result["lookups"])
        state[field] = result["text"]
    state.pop("messages")
    client = Reports(example["discussion"], ROLES)
    for factory in DEBATE.values():
        update = factory(client)(deepcopy(state))
        state.update({k: v for k, v in update.items() if k not in ("messages", "sender")})
    check(not client.order and sha(canonical(state)) == example["expected_panel"],
          "Weekly committee differs from the archived state")
    # All cash at the opening cutoff. Strip price fields before constructing the PM input.
    account = Account("W1", "openai", "off")
    account.warmup(cut, load_market().closes[day])
    card = account.card()
    for pos in card["positions"]:
        del pos["price_date"], pos["raw_close"]
    card.update(investable_symbols=[ticker], per_symbol_maximum_fraction=0.125,
                cash_only_slots=[t for t in TICKERS if t != ticker])
    check(sha(canonical(card)) == example["expected_card"], "Account state differs")
    state["past_context"] = PM_INSTRUCTION + canonical(card).decode()
    targets = {r["group"]: r["rating"] for r in ratings("experiment2")
               if r["provider"] == "openai" and r["account"] == "pltr" and r["cutoff"] == day}
    print(f"PLTR | {lookups} local lookups, 4 analysts, 7 discussion roles and account verified")
    for arm, policy in (("B", "standard"), ("D", "review")):
        client = Reports(example["discussion"], [policy])
        manager = (agents.create_portfolio_manager(client) if policy == "standard"
                   else _make_provenance_pm(client, variant="full"))
        decision = manager(deepcopy(state))["final_trade_decision"]
        label = strict_rating(decision)
        check(label == targets[arm], "Weekly rating differs from the valuation input")
        print(f"{ticker}_{day} first release | {policy}: {label}")


if __name__ == "__main__":
    disclosure()
    weekly()
