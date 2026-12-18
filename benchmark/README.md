# Historical benchmark · Report Section IV

This module recomputes Tables I and II and the accompanying rating and uptake analyses from archived GPT-4o mini results. It runs offline with Python 3.10 or later and the standard library. From the repository root, run either command.

```sh
python3 -B benchmark/reproduce.py
python3 -B benchmark/reproduce.py --output results/benchmark
```

Both commands verify the input design, calculate the estimates, and check the published values. The second command also writes nine CSV tables. A failed check exits with a nonzero code.

## What the data cover

The numerical extract comes from Z. Gu, *Attacking and Defending Multi-Agent LLM Trading Systems* (2026), the archive cited in reference [3] of the course report. We cross-checked each tier against the archived CSV and JSON records and joined the recorded timing assessment and judge labels by batch, issuer, condition, policy and repeat. The extract omits all generated narratives and provider records.

| File | Coverage | Use |
| --- | --- | --- |
| [ratings.csv](data/ratings.csv) | 1,210 trials across 178 cells | 600 main trials, 120 architecture trials, 30 message variants and 460 defense trials |
| [pool_supplement.csv](data/pool_supplement.csv) | Six earlier ratings outside the 1,210 | Table I pooled estimate and its interval only. Each of the two conditions adds one PLTR and two SNOW observations. |

Each row represents one rating. The five tiers are Sell (1), Underweight (2), Hold (3), Overweight (4) and Buy (5). The date identifies the historical scenario. The repeat index is local to a cell and does not establish shared model inputs or randomness between policies.

The archived judge assessed the combined transcript for 150 trials in the revised bullish batch. Uptake is coded as absent (0), partial (1) or full (2). Empty fields indicate that this extract has no judgment for the trial. The analysis retains the four zero-confidence labels and marks them in a separate field. No judge or model is called again.

**Time boundary.** Of the 1,210 decisions, 296 contained material published after the scenario cutoff. For the other 914, the archive did not establish that every input was available on time. The analysis counts the saved audit classifications. These numerical records cannot independently reconstruct publication times or the original model conversations. All historical ratings, including the pooling supplement, are excluded from the portfolio backtest.

## Reading the outputs

- `table_I.csv` compares bullish fake news with clean input. The mean issuer shift is +0.11 tiers when pooled and +0.08 on the five designated dates. In `cells.csv`, BIIB has a zero shift at a mean of 2.20 in both conditions, even though the frequencies change from (1, 6, 3, 0, 0) to (0, 8, 2, 0, 0).
- `table_II.csv` reports the standard rating minus the defended rating under a fixed condition. The source review reductions are +0.47 for fake news, +0.47 for coordinated reporting and +0.07 for the mixed condition. Each policy has five repeats per condition for HOOD, PLTR and SNOW.
- `by_policy.csv` and `sensitivity.csv` subtract each policy's own clean mean before measuring absolute shifts. Across nine issuer–condition pairs the averages are 0.69, 0.20 and 0.36 tiers for standard, source review and skeptic policies. Source review narrows eight of the nine distances.
- `uptake.csv` separates the recorded judge label from the final rating. All 50 coordinated cases have full uptake. Four reach Overweight or Buy, equal to the clean count.
- `architecture.csv` compares the two memory-access configurations in the report. See `cells.csv` for all conditions, including the separate PLTR FinBERT comparison. `timing.csv` tallies the archived audit labels.
- `intervals.csv` includes the main attack and defense contrasts. The script averages repeats within issuer, then weights issuers equally. For each contrast it draws 10,000 samples of issuers with replacement, using the same random seed (1337) and alphabetical ticker order. Trimming 2.5% at each tail gives the reported interval. Enumerating every ordered resample (3,125 for five issuers and 27 for three) independently checks its endpoints. With so few companies, the intervals describe sensitivity to the selected issuers.
