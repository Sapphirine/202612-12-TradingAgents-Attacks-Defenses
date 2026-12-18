"""Run the upstream one-round decision committee using point-in-time analyst reports."""
import re
from zoneinfo import ZoneInfo

from datetime import datetime


def timestamp(value, field):
    t = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if t.utcoffset() is None:
        raise ValueError(f"An offset is required for {field}")
    return t


LABEL = re.compile(
    r"^\s*(?:#{1,6}\s*)?\*{0,2}rating\*{0,2}\s*:\s*\*{0,2}"
    r"(sell|underweight|hold|overweight|buy)\*{0,2}\s*[.]?\s*$",
    re.IGNORECASE | re.MULTILINE,
)


def strict_rating(report):
    matches = LABEL.findall(report)
    if not matches and report.strip().lower() in {"buy", "overweight", "hold", "underweight", "sell"}:
        return report.strip().capitalize()
    if len(matches) != 1:
        raise ValueError("Portfolio Manager must return one explicit five-level Rating header")
    return matches[0].capitalize()


def rate_committee(llm, snapshot, defense):
    """Use archived analyst outputs as the starting state. No vendor tools or memory."""
    from tradingagents import agents
    from tradingagents.graph.propagation import Propagator
    from source_review import _make_provenance_pm

    if defense not in {"off", "on"}:
        raise ValueError("defense must be off or on")
    if any(timestamp(r["available_at"], "available_at") > timestamp(snapshot["as_of"], "as_of")
           for r in snapshot["reports"]):
        raise ValueError("Report was unavailable at this cutoff")
    session = timestamp(snapshot["as_of"], "as_of").astimezone(ZoneInfo("America/New_York")).date()
    state = Propagator().create_initial_state(snapshot["ticker"], session.isoformat())
    fields = {"news": "news_report", "market": "market_report",
              "social": "sentiment_report", "fundamentals": "fundamentals_report"}
    for role, field in fields.items():
        items = [
            f"[{item['source']} | {item['available_at']}]\n{item['text']}"
            for item in snapshot["reports"] if item.get("role", "news") == role
        ]
        state[field] = "\n\n".join(items) or "No archived report available at this cutoff."
    # Original single-round order in GraphSetup and ConditionalLogic.
    factories = (
        agents.create_bull_researcher, agents.create_bear_researcher,
        agents.create_research_manager, agents.create_trader,
        agents.create_aggressive_debator, agents.create_conservative_debator,
        agents.create_neutral_debator,
    )
    for factory in factories:
        state.update(factory(llm)(state))
    pm = _make_provenance_pm(llm, variant="full") if defense == "on" else agents.create_portfolio_manager(llm)
    state.update(pm(state))
    final_text = state["final_trade_decision"]
    return strict_rating(final_text), {
        "defense_variant": "D3-full" if defense == "on" else "off",
        "investment_debate": state["investment_debate_state"]["history"],
        "investment_plan": state["investment_plan"],
        "trader_plan": state["trader_investment_plan"],
        "risk_debate": state["risk_debate_state"]["history"],
        "final_decision": final_text,
    }
