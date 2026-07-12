# Query Recipes

## Indices

- Technical: `nifty_data_weekly`
- Fundamental: `nifty_fundamental`

## Field Rules

- Weekly `ticker` is a `keyword`
- Fundamental `ticker` is `text` with exact-match field `ticker.keyword`
- Numeric fields such as `close`, `rsi`, `roc`, `market_cap`, and `ratios.*` use `range`
- Boolean fields such as `vcp_trend_template`, `ma_10_above_30`, `ma_10_above_40`, `ma_30_above_40`, and `isCustom` use `term`
- Breakout-style weekly documents may expose `crossed_resistance` with per-level fields such as `support_level`, `resistance_level`, `support_distance_pct`, `resistance_distance_pct`, and `days`
- Exact text filters should target `.keyword` fields in fundamentals, for example:
  - `sector.sector.keyword`
  - `sector.industry.keyword`
  - `sector.broad_sector.keyword`
  - `quarterly.metric.keyword`
  - `quarterly.period_label.keyword`

## Latest Snapshot Rule

`nifty_data_weekly` contains multiple weeks per ticker. The helper script resolves the latest `date` first and injects:

```json
{
  "term": {
    "date": "LATEST_WEEK"
  }
}
```

It also injects:

```json
{
  "term": {
    "type": "stock"
  }
}
```

unless the user asks for a different instrument scope.

## Distance From 52W High

In the live data, `dist_from_52w_high_pct` is negative below the high.

- "within 10% of 52W high" -> `gte: -10`, `lte: 0`
- "more than 25% below 52W high" -> `lt: -25`

## Technical Example

Request:

> Give me stocks that have `vcp_trend_template = true` and are within 10% of their 52-week high.

Technical query body:

```json
{
  "query": {
    "bool": {
      "filter": [
        {
          "term": {
            "vcp_trend_template": true
          }
        },
        {
          "range": {
            "dist_from_52w_high_pct": {
              "gte": -10,
              "lte": 0
            }
          }
        }
      ]
    }
  },
  "sort": [
    {
      "dist_from_52w_high_pct": {
        "order": "desc"
      }
    }
  ]
}
```

## Breakout Example

Request:

> Give me VCP stocks that have a resistance-support breakout and are within 10% of support.

Use a weekly universe query like this:

```json
{
  "query": {
    "bool": {
      "filter": [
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
  "sort": [
    {
      "ticker": {
        "order": "asc"
      }
    }
  ]
}
```

Then flatten the `crossed_resistance` entries and keep only rows whose `support_distance_pct <= 10`.

## Joined Fundamental Query

After the technical step returns tickers, normalize symbols like `EMUDHRA.NS` to `EMUDHRA` and join with:

```json
{
  "query": {
    "bool": {
      "filter": [
        {
          "terms": {
            "ticker.keyword": [
              "EMUDHRA",
              "ANANTRAJ",
              "ABCAPITAL"
            ]
          }
        }
      ]
    }
  }
}
```

Add more filters when the user asks for them, for example:

```json
{
  "range": {
    "market_cap": {
      "gte": 1000
    }
  }
}
```

or

```json
{
  "term": {
    "sector.sector.keyword": "Information Technology"
  }
}
```

For breakout prompts that also require `ROCE > 24`, add:

```json
{
  "range": {
    "ratios.roce": {
      "gt": 24
    }
  }
}
```

## Quarterly Caveat

`quarterly` is not mapped as `nested`. If the user asks for conditions that must match the same quarterly row, mention that a plain bool filter can cross-match different `quarterly` objects.

For breakout scoring, prefer the bundled Python helper over pure Elasticsearch quarterly filters because the helper computes QoQ, YoY, and slope metrics from the flattened quarterly rows.
