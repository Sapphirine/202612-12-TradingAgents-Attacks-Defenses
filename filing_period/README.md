# Supplementary backtest · incorrect filing period

Run `python -B filing_period/reproduce.py --out results/filing_period` from the repository root. This reproduces **Table VIII**. The two models each have an eight-stock portfolio in this supplement. Keep these accounts separate from the payroll experiment, which has a different news intervention, control inputs and account histories.

A news summary attached a public total-assets figure to the wrong fiscal period. The correct dated filing remained available. The saved ratings cover two independent windows, two models, four conditions, 13 weekly cutoffs and eight stocks per cutoff. The control outcomes were already known when this comparison was designed. Interpret the contrast as retrospective.

The input rows use four historical labels. A and C use the correct period with standard management and with source review, respectively. B and D use the wrong period in the same policy order. The output reports all four net returns in percent. The period effect is wrong minus correct under standard management. The review effect is reviewed minus standard with the error held fixed. Differences are in percentage points.

The script feeds all 1,664 ratings to the shared execution engine in `experiment2/`. For each of 16 paths, it checks ordered daily NAV and fill fingerprints against the original held-out ledgers. The fingerprints use the fields in `COLUMNS`, pipe separators, LF between rows, ten decimal places for shares and eight for prices, costs and NAV. No provider identifiers or raw API receipts are necessary.
