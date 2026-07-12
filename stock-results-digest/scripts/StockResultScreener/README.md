# Stock Result Screener

Small Python CLI to answer three practical questions using Moneycontrol's results data:

- which companies are scheduled to report on a given date
- which of those already show the expected latest quarter on Screener.in
- for declared results, generate per-stock Markdown files with key metrics, result text, and an image-model prompt

The script uses:

- Moneycontrol's results-calendar page for the daily calendar metadata
- Moneycontrol's paginated earnings API for the full list of companies scheduled on the selected day
- Screener.in's company quarterly-results table as the source of truth for whether the latest expected quarter is actually visible
- Screener.in's company quarterly-results table as the source for the generated per-company metrics and cleaned result text

## Requirements

- Python 3.11+
- `curl` available on the machine

No third-party Python packages are required.

## Run

```bash
cd <your-codex-skills-dir>/stock-results-digest/scripts/StockResultScreener
python stock_results_today.py
```

Running `python stock_results_today.py` now creates `results/YYYY-MM-DD/` for today by default.

Useful options:

```bash
python stock_results_today.py --output json
python stock_results_today.py --date 2026-04-30
python stock_results_today.py --no-write-files
python stock_results_today.py --date 2026-04-30 --base-dir /some/path
python stock_results_today.py --debug
```

## Prompt Refresh

If result files already exist and you only want to update the final image prompts without rerunning the full fetch flow, use:

```bash
python update_result_prompts.py --date 2026-04-30
python update_result_prompts.py --folder /path/to/results/2026-05-04
python update_result_prompts.py --all
```

This refreshes only the prompt section inside existing Markdown files. It works with both `results/YYYY-MM-DD/` and legacy `results_YYYY-MM-DD/` folders.

If `--date` is omitted, the script uses today's date in `Asia/Kolkata`.

## Generated Files

When `--write-files` is enabled, the script creates:

- `results/YYYY-MM-DD/summary.md`
- one Markdown file per declared stock, for example `results/2026-04-30/BHEL_Q4.md`

Each stock file includes:

- basic result metadata
- a poster-ready metrics table for `Revenue`, `Net Profit`, `Expenses`, and `EPS` in `current quarter | previous quarter | previous year same quarter` format
- the full parsed metric table from Screener.in when the latest quarter is visible there
- cleaned result text derived from the matched Screener quarterly table
- a YouTube Shorts image-generation prompt modeled on a premium quarterly-results poster

## Data Hierarchy

The script prefers sources in this order:

1. Moneycontrol's results calendar for the expected schedule
2. Screener.in's quarterly-results table for declared/not-declared status
3. Screener.in's quarterly-results table again for per-stock generated result files

Screener.in requests are spaced by 6 seconds.

This means the script can take longer on busy result dates because it checks Screener company pages one by one while keeping the same request spacing.

## Output Meaning

- `Declared = yes` means Screener.in is already showing the expected latest quarter for that company.
- `Declared = no` means the company is on the scheduled results calendar, but Screener.in is still showing an older quarter or no usable quarterly table yet.

## Caveats

- The `declared` signal is based on Screener.in reflecting the latest quarter, not on exchange filing timestamps.
- The `Declared At` column will usually remain blank because Screener.in does not expose a reliable publish timestamp on the quarterly table.
- Detailed per-metric tables depend on Screener.in exposing a compatible latest-quarter table for that stock/date.
- The script depends on Moneycontrol keeping its current page and API structure.
