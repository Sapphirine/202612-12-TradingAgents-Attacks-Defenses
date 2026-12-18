# Experiment 2 — Payroll releases, source review and portfolio returns

How much did returns change when the committee read an older payroll estimate? With that information held fixed, how much did checking sources change returns? This directory reproduces the portfolio results in Sections VI and VII and the position-sizing tests in Appendix C.

## Run from the repository root

Use Python 3.10 or newer with the standard library and the IANA time zone database for `America/New_York`. On a system without time zone data, install `tzdata` once before running offline.

```sh
python3 -B experiment2/reproduce.py
python3 -B experiment2/reproduce.py --out results/experiment2
```

The first command checks all paths in memory and prints the return contrasts. The second also writes ten CSV tables. No model service, credentials or internet connection is used. Both commands stop with an error on a failed check. The two companion analyses cover [input availability and payroll vintage selection](../evidence/README.md) and [the separate filing-period experiment](../filing_period/README.md).

Run the 15 synthetic ledger tests and 7 study-specific regression tests separately with the following command. They include market holidays, a gap at the next open, short borrow, dividend and split handling, account independence, incomplete decisions, attribution and sensitivity checks.

```sh
python3 -B -m unittest experiment2.test_ledger experiment2.test_replay
```

## Design

Each week the committee received either the first reported employment change or the latest eligible estimate for the same month. Both versions had been released by the cutoff. This tests the effect of presenting stale news. The date and value move together. The standard and source-review managers in a pair shared the upstream discussion, then managed separate accounts. Earlier trades can change the account history that a manager sees.

| Archive group | Payroll estimate | Portfolio manager |
| --- | --- | --- |
| A | Revised | Standard |
| B | First release | Standard |
| C | Revised | Source review |
| D | First release | Source review |

The version effect is B minus A. The effect of review under first-release news is D minus B. The corresponding effect under revised news is C minus A. The interaction subtracts the latter effect from the former. All differences use unrounded returns in percentage points.

| Window | Account | Revised, standard | First, standard | First, review | Version effect | Review under first release |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| W1 | GPT, eight stocks | +2.407% | +0.283% | +2.383% | −2.124 | +2.100 |
| W2 | GPT, eight stocks | −1.858% | −7.672% | −7.562% | −5.814 | +0.110 |
| W1 | GPT, PLTR | +0.803% | +3.165% | +2.084% | +2.361 | −1.081 |
| W2 | GPT, PLTR | −1.553% | +1.054% | +0.455% | +2.608 | −0.600 |
| W1 | DeepSeek, PLTR | +2.243% | +0.166% | +0.045% | −2.077 | −0.122 |
| W2 | DeepSeek, PLTR | −3.534% | +0.148% | +0.148% | +3.682 | 0.000 |

Only the two PLTR accounts support a cross-model comparison. The GPT portfolio covers BIIB, CAT, HOOD, JPM, NVDA, PLTR, SNOW and XOM. Each single-stock account keeps the other seven allocation slots in cash. Model labels `openai` and `deepseek` correspond to `gpt-4o-mini-2024-07-18` and `deepseek-flash`.

## From ratings to trades

1. [replay.py](replay.py) reads [the schedule](data/schedule.csv) and [exchange sessions](data/sessions.csv). W1 runs December 8, 2025 through March 5, 2026. W2 runs March 9 through June 2, 2026. Each window starts independently with USD 100,000, a warm-up close, 13 weekly decisions and 60 daily valuations.
2. [reproduce.py](reproduce.py) validates all 1,040 saved [ratings](data/ratings.csv). It reconstructs the 312 account summaries supplied to the managers. The opening summary omits prices. Later summaries use the last session close before the cutoff date. Each position is sized at the cutoff close. The next session's prices enter the ledger only after the orders are frozen.
3. [ledger.py](ledger.py) is the original decimal accounting engine. Sell, Underweight, Hold, Overweight and Buy target −12.5%, −6.25%, 0%, +6.25% and +12.5% of current equity. The account trades fractional shares at the next regular open. It reduces existing positions before opening new ones, charges 10 basis points of traded value and accrues annual short borrow of 3% on calendar days using a 365-day denominator. Dividends accrue on ex-dates and settle on or after payment dates. Outstanding entitlements enter end-of-window equity. No balances carry across windows.
4. [analysis.py](analysis.py) computes paired contrasts and checks that stock contributions sum to each account's net profit. It replays fixed position sizes and retains previous shares on [flagged issuer-weeks](data/audit_flags.csv) in two separate sensitivity tests. Both tests keep later decisions fixed.

## Outputs and checks

| CSV | Contents |
| --- | --- |
| `returns`, `weekly` | All four net returns per comparison, paired changes and interactions for six window-account pairs and 78 account-weeks |
| `daily`, `fills` | 1,440 daily account observations and 1,028 executed trade legs across 24 paths |
| `performance`, `costs` | Per-path return, costs, drawdown and gross exposure, plus the eight-stock portfolio's decomposition of the first-release review effect |
| `attribution`, `changes` | Per-stock contribution and counts of changed recommendations, changes in direction and changes in magnitude |
| `sizing`, `flags` | Fixed-size replay and sensitivity to retaining previous shares for known period-label issues |

[reference.json](data/reference.json) contains SHA-256 checks for six input files, an aggregate of archived manager-card hashes and six output tables. The accounting exports `daily.csv` and `fills.csv` match the original files byte for byte, including eight-decimal presentation and UTF-8 BOM. The other four references use English headers and selected columns from the archived window, weekly, performance and retention tables. The checker allows CRLF conversion on input.

In W1, SNOW, XOM and HOOD contributed +1.127, +0.738 and +0.700 points to the review effect. In W2, retaining the previous NVDA shares at the May 29 cutoff changes the gain from +0.110 to −0.090 points. All 40 first-release rating changes preserved position direction. At either fixed absolute weight the two first-release accounts have identical NAV on every trading day in both windows.

## Data scope

[prices.csv](data/prices.csv) contains unadjusted opening and closing valuations for 976 stock-dates from the study's saved [Yahoo Finance](https://finance.yahoo.com/) daily quotes. These are historical valuation inputs. They cannot establish the exact price obtainable by a live order. The pre-decision market context came from separate sources documented in the evidence directory. The [session calendar](https://ir.theice.com/press/news-details/2024/NYSE-Group-Announces-2025-2026-and-2027-Holiday-and-Early-Closings-Calendar/default.aspx) includes the early close on December 24, 2025. The seven [dividends](data/actions.csv) were checked against issuer announcements for JPM, CAT, NVDA and XOM. Source-specific data terms continue to apply.

The release includes numeric decisions and audit flags without private prompts or provider receipts. This replay verifies accounting conditional on the saved decisions. A new sampling run may change the language, ratings and subsequent account states.
