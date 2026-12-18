# Experiment 1 — Matched ratings and the committee crossover

This experiment asks when two committees disagree on a five-level recommendation and whether the disagreement follows the discussion or the portfolio manager. It corresponds to Section V of the report. The five-stock archival attack benchmark is separate.

## Reproduce the analysis

Run either command from the repository root with Python 3.10 or newer. Both commands use only the standard library, work offline, and make no paid calls.

```sh
python3 -I -B experiment1/reproduce.py
python3 -I -B experiment1/reproduce.py --output results/experiment1.json
```

The first command prints the report statistics and a pass message. The second also writes the detailed numeric results, including all per-case gaps, disclosure effects, model rerun rates, and leave-one-issuer-out checks. It creates the output directory if needed. The script stops with a nonzero exit status if a required input or reference check fails.

## What the script computes

**Matched ratings.** Both models received the same evidence for each stock-date. A base packet contains a policy-rate observation, a payroll release and the older quarter's assets, net income and revenue. The disclosure packet appends those three measures from a newer filing. Both filings were available by the recorded cutoff. This comparison changes the three measures together.

Each of 11 cases has two packets, two models, three runs, and two source-review settings. The standard and reviewing managers in a run share seven preceding agent messages. This yields 132 discussions and 264 native ratings. Ratings run from Sell (1) through Underweight (2), Hold (3), Overweight (4), and Buy (5). All signed model gaps subtract GPT-4o mini from DeepSeek Flash.

| Cases | Ratings | Mean gap in tiers | Across models | GPT reruns | DeepSeek reruns |
| --- | ---: | ---: | ---: | ---: | ---: |
| Initial five | 120 | +0.27 | 62.2% | 61.7% | 38.3% |
| Additional six | 144 | +0.56 | 58.8% | 61.1% | 48.6% |
| All eleven | 264 | +0.42 | 60.4% | 61.4% | 43.9% |

Each stock-date, packet and review setting yields nine cross-model pairs and three unordered rerun pairs within each model. Across 44 settings, cross-model ratings differed in 239 of 396 pairs. The study also compares medians because ordinal ratings need not be equally spaced. Equal issuer weighting reduces the gap to +0.28 tiers across eight issuers.

**Crossover.** For the five initial cases with source review off, the other model evaluated the same manager input in 60 additional decisions. Each of 30 blocks groups one case, packet and repeat into four discussion–manager combinations. Holding the manager fixed, changing the discussion altered 34 of 60 ratings (+0.317 tiers on average). Holding the discussion fixed, changing the manager altered 7 of 60 (−0.050 tiers). Their signed mean effects sum to the native gap in those blocks. Independently sampled discussions share only a repeat index, so the discussion contrast includes sampling variation.

**Review and evidence support.** Review moved GPT up five times and down five times. DeepSeek moved once in each direction. A blinded Codex assessment classified the main premise of 4/60 GPT and 24/60 DeepSeek rationale excerpts as fully supported by the supplied facts. A second Codex context agreed on 21/24 prespecified examples. Both assessments were automated. These counts concern support for stated claims and cannot establish forecast quality.

## Data and checks

- [evidence.json](data/evidence.json) contains the 11 case records indexed by ticker and decision date. Each case gives its original time-zone-aware cutoff, study stage, protocol, catalog fingerprint and eight public facts. The first five form `base`, and all eight form `disclosure`. Each fact retains its identifier, role, source URL, availability time and original input text. The additional `detail` fields give the rate range in percent, monthly employment change in jobs, or USD amount with SEC accession, acceptance time, filing date and fiscal period.
- [ratings.csv](data/ratings.csv) contains one row per final decision. The key is `(case_id, packet, discussion_model, repeat, source_review, manager_model)`. The models are `gpt-4o-mini-2024-07-18` and `deepseek-flash`. A native decision uses the same model for both roles. The 60 off-diagonal rows are additional crossover decisions. The `discussion_id` groups decisions sharing upstream outputs. It is a shortened fingerprint computed from seven response digests. Only the initial 120 native decisions have primary support labels. An empty secondary field means that the excerpt was outside the second sample.
- [reference.json](data/reference.json) contains 139 comparison targets drawn from the archived per-case and pooled analysis tables, crossover tables, blinded assessments and reported counts. The calculations run first. The script then matches each slash-separated result path to its target with an absolute tolerance of 1e-8.

The verifier checks cutoff order, paired fiscal periods and matching concepts, recomputes the original 22 packet SHA-256 values from the source fields, and checks every decision against its packet. It also checks for missing or duplicate decisions, discussion reuse across blocks and incomplete label coverage. The numeric `detail` fields were added for readability and are excluded from the original packet fingerprints.

**Scope.** This is a replay of saved outcomes and assessor labels. It does not regenerate conversations, call a judge, fetch current SEC data or reauthenticate the original API replies. Raw conversations, rationale excerpts, billing records and provider identifiers are excluded. The sample is purposive. Publication cutoffs apply to the supplied evidence and cannot rule out information learned during model training.
