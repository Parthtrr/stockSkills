---
name: stock-results-digest
description: Use when the user wants to find which India-listed stocks have results out today or on a given date, generate per-stock quarterly result files, or create image-model prompts from result summaries using the bundled `scripts/StockResultScreener/stock_results_today.py`.
---

# Stock Results Digest

Use this skill when the user asks for:

- stocks whose results are already out today
- stocks whose results are out for a specific date
- a result folder with one file per declared stock
- per-stock quarterly result summaries and image prompts

## Workflow

1. Use the bundled `scripts/StockResultScreener/stock_results_today.py`.
2. If the user gives a date, pass `--date YYYY-MM-DD`. If not, omit `--date` so the script uses today in `Asia/Kolkata`.
3. If the user wants files, run:

```bash
python scripts/StockResultScreener/stock_results_today.py --write-files --base-dir scripts/StockResultScreener
```

For a specific date:

```bash
python scripts/StockResultScreener/stock_results_today.py --date 2026-04-30 --write-files --base-dir scripts/StockResultScreener
```

4. Generated output lives in `scripts/StockResultScreener/results/YYYY-MM-DD/` and includes:
- `summary.md`
- one Markdown file per declared stock

5. Each stock file already includes:
- key metrics
- the best available result text
- a parsed Screener.in quarterly table when the latest quarter is visible there
- an image-generation prompt based on that stock's numbers

## Notes

- The script prefers a same-day stock-specific result article for the narrative text.
- For structured metrics, it checks Screener.in's company page and uses the latest quarterly table when that latest quarter is visible there.
- Screener.in requests are spaced by 6 seconds.
- If Screener.in does not yet show the expected latest quarter, the script falls back to the stock's Moneycontrol quarterly-results overview page for structured metrics.
- After running the script, report the output folder path and the declared stock count back to the user.
