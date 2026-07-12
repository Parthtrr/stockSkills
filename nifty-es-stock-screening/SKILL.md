---
name: nifty-es-stock-screening
description: Screen Indian/Nifty stocks from local Elasticsearch at http://localhost:9200 by querying `nifty_data_weekly` for technical conditions, breakout candidates, and resistance-support setups, joining the matching tickers into `nifty_fundamental`, and returning a table with important technical, fundamental, and relative-performance fields. Use when the user asks for screens such as VCP/trend-template/52-week-high/MA/RSI/ROC filters, breakout candidates near support or resistance, resistance-support breakout screens with ROE/ROCE or quarterly momentum scoring, wants outperformance versus broad-market or sector indices, alpha versus the best stock in an industry, wants the matching stocks enriched with market cap/sector/ROE/ROCE/book value/dividend yield, or wants the corresponding Elasticsearch query bodies.
---

# Nifty ES Stock Screening

Use this skill when the user wants a stock screen or breakout scan against the local Elasticsearch data on `localhost:9200`.

## What To Do

1. Translate the user's request into one of two workflows:
   - General technical or technical-plus-fundamental screen
   - Breakout or resistance-support screen with optional ROCE, ROE, or quarterly momentum scoring
2. Unless the user asked for a historical week, screen the latest weekly snapshot only.
3. For general screens, run `./scripts/query_nifty_es.py` to:
   - resolve the latest weekly `date`
   - apply the technical filters to `nifty_data_weekly`
   - normalize technical tickers such as `EMUDHRA.NS -> EMUDHRA`
   - query `nifty_fundamental` with those tickers
   - print a joined result table
4. For breakout screens, run `./scripts/query_nifty_breakout.py` to:
   - resolve the latest weekly `date` from Elasticsearch instead of guessing the current Monday
   - fetch weekly stock documents that expose `crossed_resistance`
   - flatten each `crossed_resistance` entry into breakout rows
   - keep rows whose `support_distance_pct` satisfies the requested threshold
   - enrich with fundamentals and quarterly momentum data from `nifty_fundamental`
   - compute outperformance versus a broad-market benchmark and, when identifiable, a sector benchmark
   - compute alpha versus the highest-ROC stock in the same industry on the same weekly snapshot
   - compute `Net_Score` from quarterly growth, quarterly slopes, ROCE, and ROE
5. Summarize the screen in a compact table and call out any assumptions.

## Default Rules

- Default technical index: `nifty_data_weekly`
- Default fundamental index: `nifty_fundamental`
- Default scope: latest weekly date only
- Default asset type: stocks only, so keep `type = stock` unless the user explicitly asks for indices or other instrument types
- Use `term` queries for booleans and keywords, `range` queries for numeric conditions
- Use `ticker` in the weekly index and `ticker.keyword` in the fundamental index
- Default breakout scope: `vcp_trend_template = true` and `crossed_resistance.support_distance_pct <= 10` unless the user specifies a different support-distance threshold
- Default breakout output: only rows that actually qualify as breakouts; do not emit the Excel-style "missed" list unless the user asks for it
- Default broad-market benchmark: pick `SMALLCAP.NS`, `NIFTY_MIDCAP_100.NS`, or `^NSEI` from the stock's index memberships and fall back to `^NSEI`
- Default sector benchmark: use a live standard sector index when the stock's sector or industry can be mapped, otherwise leave the sector benchmark empty and rely on the broad-market benchmark

## Important Data Semantics

- `nifty_data_weekly` is historical by `date`, not a latest-only snapshot. Do not screen all weeks unless the user explicitly asks for that.
- `dist_from_52w_high_pct` is stored as a negative percentage below the high in the live data. Interpret "within 10% of the 52-week high" as:
  - `dist_from_52w_high_pct >= -10`
  - `dist_from_52w_high_pct <= 0`
- Weekly tickers include exchange suffixes like `.NS`, while the fundamental index stores the base ticker. The helper script handles this join normalization for you.
- `quarterly` in `nifty_fundamental` is an object, not a `nested` mapping. If you filter on multiple quarterly fields at once, say explicitly that Elasticsearch can cross-match values across different quarterly rows.
- Breakout rows live inside `crossed_resistance`, which behaves like an array of objects with fields such as `support_level`, `resistance_level`, `support_distance_pct`, `resistance_distance_pct`, `near_support`, `near_resistance`, and `days`.
- For breakout prompts, prefer the bundled breakout script over a raw Elasticsearch range filter on `crossed_resistance.support_distance_pct`. The script filters flattened rows in Python, which avoids array/object ambiguity and keeps the returned support or resistance pair aligned with the displayed distances.
- The live weekly snapshot may not always expose `crossed_resistance`. If the field is absent or no breakout documents are returned, say that clearly rather than pretending the breakout filter is empty by strategy.
- Relative-performance fields are computed from the weekly `roc` field on the same snapshot date. Alpha and outperformance mean `stock roc - benchmark roc`.
- The industry-leader comparison is based on the highest `roc` stock in the same `sector.industry` across the full weekly stock snapshot, not just the breakout shortlist.

## Command Pattern

Use the helper script with JSON search bodies:

```bash
python3 skills/nifty-es-stock-screening/scripts/query_nifty_es.py \
  --technical-query '{"query":{"bool":{"filter":[{"term":{"vcp_trend_template":true}},{"range":{"dist_from_52w_high_pct":{"gte":-10,"lte":0}}}]}}}' \
  --fundamental-query '{"query":{"match_all":{}}}'
```

The helper automatically adds the latest weekly `date` filter and `type = stock` unless you override them.

For breakout prompts, use the breakout helper:

```bash
python3 skills/nifty-es-stock-screening/scripts/query_nifty_breakout.py \
  --support-distance-lte 10 \
  --min-roce 24
```

Useful breakout variations:

- Breakout only:

```bash
python3 skills/nifty-es-stock-screening/scripts/query_nifty_breakout.py
```

- Breakout plus minimum ROCE:

```bash
python3 skills/nifty-es-stock-screening/scripts/query_nifty_breakout.py \
  --support-distance-lte 10 \
  --min-roce 24
```

- Breakout plus minimum net score:

```bash
python3 skills/nifty-es-stock-screening/scripts/query_nifty_breakout.py \
  --support-distance-lte 5 \
  --min-net-score 8
```

## Output Expectations

- Show the matched stocks as a table.
- By default, include key technical columns such as `ticker`, `date`, `close`, `dist_from_52w_high_pct`, `vcp_trend_template`, `trend`, `rsi`, and `roc`.
- Also include key fundamentals such as `market_cap`, `sector.sector`, `sector.industry`, `ratios.roe`, `ratios.roce`, `ratios.book_value`, and `ratios.dividend_yield`.
- For breakout requests, the final output table should explicitly include `relative_benchmark`, `outperformance_vs_relative_benchmark`, `industry_leader`, and `alpha_vs_industry_leader`, along with `support_level`, `resistance_level`, `support_distance_pct`, `resistance_distance_pct`, `breakout_days`, `roce`, and `net_score`.
- If there are no matches, say that clearly and include the interpreted screen logic.

## Request Body Mode

If the user explicitly wants the stock-screen API request body instead of executing Elasticsearch directly, build a corrected JSON body for `POST http://localhost:8080/api/stocks/search` using the same technical and fundamental logic.

For breakout prompts, explain one extra caveat when relevant:

- The API request body can express the weekly stock filter and any simple ROCE or ROE filter.
- The breakout row flattening and `Net_Score` calculation still require local post-processing, so use the bundled breakout helper whenever tool access is available.

## Reference

Read [query-recipes.md](./references/query-recipes.md) when you need field-level mapping reminders, translation rules, or ready-to-use query examples.
Read [breakout-recipes.md](./references/breakout-recipes.md) when the user asks for resistance-support breakouts, quarterly momentum scoring, or the exact `Net_Score` formula.
