# Attacks and Defenses in Multi-Agent LLM Trading Systems

**Columbia University · EECS E6893 Big Data Analytics · Group 202612-12**

When does a trading committee's response to misleading information change portfolio returns? We trace how claims spread through a committee, how GPT-4o mini and DeepSeek Flash reach different recommendations, and how position sizes affect returns after trading costs.

| Project resources | Details |
| --- | --- |
| [Research paper](https://www.graphen.ai/course/bigdata/reports/202612-12.pdf) | Methods, results and limitations · PDF · 9 pages |
| [Presentation slides](https://www.graphen.ai/course/bigdata/slides/202612-12.pdf) | View the 10-slide PDF or [download the PowerPoint](https://www.graphen.ai/course/bigdata/pptslides/202612-12.ppt). |
| [Video presentation and demo](https://youtu.be/Q2jhmEOeF9k) | Findings and a guided demo · YouTube · 8 min 26 sec |
| [Interactive demo](https://sunnme02.github.io/Attacking-and-Defending-TradingAgents/) | Explore saved attack and defense results for free. No API key required. |
| [Live experiment](https://sunnme02.github.io/Attacking-and-Defending-TradingAgents/live/) | Run a new trial with your OpenAI or DeepSeek key. API charges may apply. |

## Interactive demo

Start with [the model comparison](https://sunnme02.github.io/Attacking-and-Defending-TradingAgents/#models) and select the same stock and date for both committees. Then open [the portfolio backtest](https://sunnme02.github.io/Attacking-and-Defending-TradingAgents/#backtest) to see how source review affected net returns. The eight-stock portfolio used GPT-4o mini. Only PLTR was tested with both models in the backtest.

The [website source code](https://github.com/Sunnme02/Attacking-and-Defending-TradingAgents) is available separately. All results below can be reproduced offline.

## Reproduce the report

From the directory containing this README, run the following with **Python 3.10 or newer**.

```sh
python3 -B reproduce.py
python3 -B -m unittest discover -v
```

The first command verifies 22 input files, runs all five analyses and writes results under `results/`. A successful run ends with **PASS**. The second runs 29 tests. The numerical workflow runs offline with the standard library and an IANA time zone database. No credentials, network fetches, model calls or trading accounts are needed.

On Windows use `py -3` in place of `python3`. If the environment lacks the New York time zone, install `tzdata` once with `python3 -m pip install tzdata` in the same environment. If you want a separate results directory, append `--out path/to/folder`. Use `--check-only` for an in-memory check that writes no results.

**What a successful run establishes.** The scripts recompute statistics from archived decisions and assessment labels. They reconstruct fills and net asset values (NAV) from ratings, session prices, dividends and cost rules. New model calls may produce different discussions and decisions. A separate [optional walkthrough](committee/README.md) runs the original role functions with recorded reports for two cases.

## Where to find each result

Choose one command to reproduce a subset. All paths below are relative to this repository.

| Report | Run | Read the output |
| --- | --- | --- |
| [Historical benchmark](benchmark/README.md) · Tables I–II | `python3 -B reproduce.py --only benchmark` | `results/benchmark/table_I.csv`, `table_II.csv`, `uptake.csv` and six more tables |
| [Experiment 1](experiment1/README.md) · Tables III–IV | `python3 -B reproduce.py --only experiment1` | `results/experiment1.json` contains model gaps, repeatability, crossover, review and blinded-label checks |
| [Availability audit](evidence/README.md) · Table VII | `python3 -B reproduce.py --only evidence` | `results/evidence/weekly_vintages.csv` and `table_vii.csv` |
| [Experiment 2](experiment2/README.md) · Tables V–VI and IX | `python3 -B reproduce.py --only experiment2` | `results/experiment2/returns.csv`, `daily.csv`, `fills.csv`, `attribution.csv`, `costs.csv`, `sizing.csv`, `flags.csv` and `returns.svg` |
| [Separate filing-period comparison](filing_period/README.md) · Table VIII | `python3 -B reproduce.py --only filing_period` | `results/filing_period/filing_period.csv` |

The historical benchmark includes 1,210 archived GPT-4o mini decisions across five stocks. An automated judge detected the coordinated claim in all 50 bullish test transcripts, yet only four ratings exceeded Hold, the same count as in the clean control. The timing audit found 296 trials with post-cutoff material and 914 without conclusive availability records. **None of these ratings enters the backtest.**

## Experiment 1 · Where do committees disagree?

GPT-4o mini (`gpt-4o-mini-2024-07-18`) and DeepSeek Flash (`deepseek-flash`) received the same dated evidence for each of 11 stock-date cases. An older filing appears in both packets. The second packet adds three measures from a newer filing already available at the same cutoff. Three repeats and two final-manager policies produced **264 ratings**. On five cases, another **60 decisions** used a manager from the other model to evaluate the exact same discussion.

- DeepSeek averaged 0.42 rating tiers above GPT on this sample. Individual cases varied in direction.
- Holding the manager fixed, changing the discussion changed 34 of 60 ratings. Holding the discussion fixed, switching the manager changed 7 of 60. The discussion comparison includes sampling variability.
- The code checks 22 original input fingerprints and 139 archived numerical targets. Blinded assessment statistics are computed from saved labels.

## Experiment 2 · Did source review recover returns?

For each of 208 stock-weeks, the intervention presents the first published change in U.S. nonfarm payrolls in place of the latest revision available for that same month. Both figures were genuine. Each version was evaluated with standard management and with source review. The [timing audit](evidence/reproduce.py) checks 5,524 entries across 416 packets. A release is eligible at the next New York midnight. Position sizes use the cutoff close and execution occurs at the next regular open.

![Cumulative net returns in the two 60-session windows under four release and review combinations](docs/returns.svg)

Each account starts with USD 100,000 in each window. Returns include 10 basis points per trade on traded value, 3% annual short borrow and eligible dividends. The **version effect** is first minus revised under standard management. The **review effect** is reviewed minus standard under the first release. Both differences use unrounded returns and are shown in percentage points (pp).

| Window | Account | Revised, standard | Revised, review | First, standard | First, review | Version (pp) | Review (pp) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| W1 | GPT, eight stocks | +2.407% | +2.755% | +0.283% | +2.383% | −2.124 | **+2.100** |
| W2 | GPT, eight stocks | −1.858% | −4.669% | −7.672% | −7.562% | −5.814 | **+0.110** |
| W1 | GPT, PLTR | +0.803% | +0.132% | +3.165% | +2.084% | +2.361 | −1.081 |
| W2 | GPT, PLTR | −1.553% | −1.634% | +1.054% | +0.455% | +2.608 | −0.600 |
| W1 | DeepSeek, PLTR | +2.243% | +2.243% | +0.166% | +0.045% | −2.077 | −0.122 |
| W2 | DeepSeek, PLTR | −3.534% | −2.592% | +0.148% | +0.148% | +3.682 | 0.000 |

**Interpretation.** SNOW, XOM and HOOD accounted for most of the first-window recovery. The second-window gain changed sign when the May 29 NVDA position was held unchanged. All 40 first-release rating changes under review preserved the side of the trade. Replaying the saved decisions at either fixed absolute size removed the gain in both windows. Only PLTR supports a matched cross-model comparison in this experiment. Neither model gained from review on those accounts. The separate incorrect-filing-period study in Appendix B uses different controls and histories.

**Independent accounting checks.** The [ledger](experiment2/ledger.py) replays 1,040 recorded ratings into 24 paths. The script verifies 312 dated manager-account summaries and matches the archived CSV bytes for **1,028 fills** and **1,440 daily NAVs**. [The plot script](plot_returns.py) draws both windows directly from the recomputed daily observations.

## Data, code and limits

- [Data manifest](DATA_SHA256.txt) lists the released inputs and reference checks. The checks detect changes relative to this snapshot. They do not establish third-party publication times independently of the archived metadata.
- The [evidence guide](evidence/README.md) documents SEC, ALFRED, Federal Reserve, market context and social-source coverage. The [valuation guide](experiment2/README.md) documents exchange sessions, prices and corporate actions. Source-specific terms still apply. The historical sample and partial forum coverage limit generalization. Reviewing supplied timestamps cannot rule out facts encoded in pretrained models.
- The [committee directory](committee/README.md) includes the selected TradingAgents role implementations, the project’s source-review manager, a cutoff-constrained analyst adapter and two examples of rendered role messages. The original roles are attributed to [Tauric Research](https://github.com/TauricResearch/TradingAgents) under the [included Apache 2.0 license](committee/LICENSE).
- The release excludes service clients, raw request and response logs, model billing data, private configuration, the full text of social posts and Git history. The included messages are selected outputs for research review. No files outside this directory are required.
