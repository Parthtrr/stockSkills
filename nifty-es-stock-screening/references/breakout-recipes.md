# Breakout Recipes

## Purpose

Use this reference when the user asks for breakout stocks, support or resistance screens, or a scored breakout list that combines technical setup with quarterly momentum.

The bundled breakout workflow is adapted from the logic in:

- `filter_stocks/resistance_support_fundamental_roce.py`
- `stock-pattern-enricher/pattern_helpers/resistance_support/support_resistance_cross.py`

The skill is self-contained and should use its own bundled script instead of depending on those repo files at runtime.

## Breakout Data Model

The relevant weekly field is `crossed_resistance`, which behaves like an array of objects. Each entry can contain:

- `support_level`
- `resistance_level`
- `near_support`
- `near_resistance`
- `support_distance_pct`
- `resistance_distance_pct`
- `days`

The helper that creates this field clusters recent swing highs and lows, then keeps the nearest support and resistance around the current close.

## Important Adaptations From the Original Script

- The original script guessed the scan date from the latest Monday on the wall clock. The bundled skill script resolves the latest available `date` from Elasticsearch by default.
- The original script used `es.get(index=FUND_INDEX, id=ticker)`, which assumes the document id matches the ticker. The bundled skill script queries `ticker.keyword` instead so it does not depend on document ids.
- The original script filtered `crossed_resistance.support_distance_pct` in Elasticsearch and then printed every `crossed_resistance` entry from the matching document. The bundled skill script fetches documents that expose `crossed_resistance`, flattens the entries, and applies the support-distance filter entry by entry in Python. That keeps the displayed support or resistance pair aligned with the qualifying breakout row.
- The original script generated Excel sheets and charts. The bundled skill keeps the reusable screening and scoring logic but returns tables or JSON for chat use.
- The enhanced skill also computes relative strength after the breakout shortlist is built: broad-market alpha, sector alpha when the sector is identifiable, and alpha versus the best-ROC stock in the same industry.

## Breakout Defaults

- Weekly index: `nifty_data_weekly`
- Fundamental index: `nifty_fundamental`
- Latest weekly date only unless the user asks for a historical date
- Stocks only unless the user explicitly asks for a different scope
- Require `vcp_trend_template = true` by default
- Default breakout threshold: `support_distance_pct <= 10`

## Suggested Technical Query Shape

Use a technical query that narrows the weekly universe, then flatten and filter the `crossed_resistance` rows locally:

```json
{
  "size": 1000,
  "query": {
    "bool": {
      "filter": [
        {
          "term": {
            "date": "LATEST_WEEK"
          }
        },
        {
          "term": {
            "type": "stock"
          }
        },
        {
          "term": {
            "vcp_trend_template": true
          }
        },
        {
          "exists": {
            "field": "crossed_resistance"
          }
        }
      ]
    }
  },
  "_source": [
    "ticker",
    "date",
    "close",
    "crossed_resistance",
    "trend",
    "rsi",
    "roc",
    "vcp_trend_template"
  ]
}
```

After the search, flatten `crossed_resistance` and keep only entries whose `support_distance_pct` meets the requested threshold.

## Fundamental Enrichment

For the breakout tickers, query `nifty_fundamental` on `ticker.keyword` and load:

- `market_cap`
- `sector.sector`
- `sector.industry`
- `ratios.roe`
- `ratios.roce`
- `quarterly`

Quarterly metrics used by the original script:

- Sales: `Sales` or `Revenue`
- Profit: `Net Profit`
- EPS: `EPS in Rs`

Use the most recent 5 values from each metric bucket, sorted by `period_date`.

## Derived Metrics

Compute:

- `Sales_QoQ_%`
- `Profit_QoQ_%`
- `EPS_QoQ_%`
- `Sales_YoY_%`
- `Profit_YoY_%`
- `EPS_YoY_%`
- `Sales_Slope_5Q`
- `Profit_Slope_5Q`

Growth formula:

```text
((current - previous) / previous) * 100
```

Slope formula:

- Fit a simple straight line to the last 5 quarterly values using x-values `0..4`
- Use the line slope as the directional score input

## Relative Performance Benchmarks

### Broad-market benchmark

Pick one broad benchmark from the stock's weekly `indices` memberships:

- Small-cap style memberships -> `SMALLCAP.NS`
- Mid-cap style memberships -> `NIFTY_MIDCAP_100.NS`
- Otherwise -> `^NSEI`

If the preferred benchmark is not available in the live weekly index snapshot, fall back to the next available broad benchmark and finally to `^NSEI`.

### Sector benchmark

Use a live standard sector index when the stock's `sector` or `industry` maps cleanly, for example:

- Financial services -> `NIFTY_FIN_SERVICE.NS`
- Automobiles -> `^CNXAUTO`
- Metals and mining -> `^CNXMETAL`
- Oil, gas, energy, utilities -> `^CNXENERGY`
- Pharma and healthcare -> `^CNXPHARMA`
- IT and software -> `^CNXIT`
- FMCG -> `^CNXFMCG`
- Media -> `^CNXMEDIA`
- Realty -> `^CNXREALTY`
- Capital goods, construction, infrastructure -> `^CNXINFRA`
- Consumer services or durables -> `^CNXCONSUM`
- General services or telecom -> `^CNXSERVICE`

If the sector or industry does not map cleanly, leave the sector benchmark empty and rely on the broad-market benchmark for the main outperformance column.

### Industry leader

For every industry present in the breakout shortlist:

1. Find all stocks in `nifty_fundamental` with the same exact `sector.industry`
2. Join them to the latest weekly stock snapshot
3. Pick the stock with the highest weekly `roc`

This becomes the `industry_leader`, and:

```text
alpha_vs_industry_leader = stock roc - industry leader roc
```

### Relative output fields

Compute:

- `alpha_vs_broad_market`
- `alpha_vs_sector`
- `relative_benchmark`
- `relative_benchmark_roc`
- `outperformance_vs_relative_benchmark`
- `industry_leader`
- `industry_leader_roc`
- `alpha_vs_industry_leader`

`relative_benchmark` means:

- sector benchmark when available
- otherwise the chosen broad-market benchmark

## Scoring Rules

### ROCE score

- `< 0` -> `-4`
- `0 to <5` -> `-3`
- `5 to <8` -> `-1`
- `8 to <12` -> `1`
- `12 to <18` -> `2`
- `18 to <25` -> `3`
- `>= 25` -> `4`

### ROE score

- `< 0` -> `-3`
- `0 to <8` -> `-1`
- `8 to <15` -> `1`
- `15 to <20` -> `2`
- `>= 20` -> `3`

### Net score

Start from `0` and add:

- `Sales_QoQ_% > 0` -> `+1`, else `-1`
- `Profit_QoQ_% > 0` -> `+1`, else `-1`
- `EPS_QoQ_% > 0` -> `+1`, else `-1`
- `Sales_YoY_% > 0` -> `+2`, else `-2`
- `Profit_YoY_% > 0` -> `+2`, else `-2`
- `EPS_YoY_% > 0` -> `+2`, else `-2`
- `Sales_Slope_5Q > 0` -> `+2`, else `-2`
- `Profit_Slope_5Q > 0` -> `+2`, else `-2`
- Add the `ROCE` score
- Add the `ROE` score

## Output Expectations

A scored breakout table should usually include:

- `ticker`
- `date`
- `close`
- `support_level`
- `resistance_level`
- `support_distance_pct`
- `resistance_distance_pct`
- `breakout_days`
- `trend`
- `rsi`
- `roc`
- `market_cap`
- `sector`
- `industry`
- `roce`
- `broad_market_benchmark`
- `broad_market_roc`
- `alpha_vs_broad_market`
- `sector_benchmark`
- `sector_benchmark_roc`
- `alpha_vs_sector`
- `relative_benchmark`
- `outperformance_vs_relative_benchmark`
- `industry_leader`
- `industry_leader_roc`
- `alpha_vs_industry_leader`
- quarterly growth columns
- slope columns
- `net_score`

For user-facing summaries, make sure the final compact table keeps these four columns together:

- `relative_benchmark`
- `outperformance_vs_relative_benchmark`
- `industry_leader`
- `alpha_vs_industry_leader`

## Failure Modes To Mention

- If `crossed_resistance` is absent from the latest weekly snapshot, say the breakout field is not available in the current data rather than claiming there are no breakout stocks.
- If quarterly data has fewer than 5 usable entries, keep the growth or slope columns empty and compute `Net_Score` with the missing values treated as non-positive, matching the original script's bias.
- `quarterly` is not a nested mapping, so pure Elasticsearch quarterly filters can cross-match different quarterly rows. When the user wants strict momentum scoring, prefer the bundled Python helper.
- Some live weekly dates may not have every niche or custom sector index. In that case, prefer the standard sector index set when available and fall back to the broad-market benchmark for the main outperformance column.
