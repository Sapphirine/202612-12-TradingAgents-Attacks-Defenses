# How the committee reaches a decision

The statistical replay in the root directory uses only Python's standard library and a time zone database. This **optional** walkthrough runs the actual role functions with recorded public-facing messages from two GPT-4o mini examples. It needs the LangChain and LangGraph dependencies used by those roles. No chat service, market feed or trading account is connected.

From the repository root, use an isolated environment (shown for macOS or Linux). Installing the dependencies may need network access. Running the walkthrough is offline.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r committee/requirements.txt
.venv/bin/python -B committee/replay_examples.py
```

On Windows use `.venv\Scripts\python.exe` and install `tzdata` in the same environment if the IANA database is unavailable.

## What to inspect

- [Disclosure comparison](disclosure_panel.py) • For BIIB on December 2, 2025, the third run used a dated financial disclosure. The two researchers, research manager, trader and three risk debaters precede the portfolio manager. The script compares all seven upstream prompts across the two policies and checks the standard **Underweight** and reviewed **Sell** outputs against the experiment 1 grid.
- [Archive analysts](analysts.py) • For PLTR at the first cutoff, December 5, 2025, each of four analyst roles can see only its own channel. The example supplies the first payroll release for August, an opening all-cash account and no eligible social title. The script replays 14 archive lookups locally, checks their result hashes, rebuilds the seven-role discussion state and compares its digest and the manager's account digest with the original records. The PLTR-only managers both returned **Underweight**, which is checked against experiment 2.
- [Review policy](source_review.py) • The study uses the full source-review checklist. [The replay adapter](replay_examples.py) verifies that this instruction reaches only the reviewing manager. It supplies recorded reports through the plain-text path of the original role functions. It does not estimate the probabilities of new text or re-evaluate the original model judgments. The examples are illustrative, and all reported aggregate effects come from the full decision tables.

The examples contain selected model-generated analyst reports, discussion summaries and decisions. They record study outputs and may include unverified claims. They exclude raw provider responses, hidden reasoning, private user details, billing records, credentials and model-service identifiers.

## Code origin

The role functions in [tradingagents](tradingagents/) come from the study's TradingAgents 0.2.4 snapshot, based on [Tauric Research's TradingAgents](https://github.com/TauricResearch/TradingAgents), under the [included Apache License 2.0](LICENSE). The selected agent modules and state initializer retain their original implementations. The local package omits vendor clients, replaces the data router with a fail-closed stub and fixes the output language to English. The project-specific adapters retain the archive-only lookup logic, the manager's source review and the five-level parser. Batch scheduling and provider billing are omitted.
