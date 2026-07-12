# Stock Skills

Portable copies of seven stock-market skills for Codex:

- `daily-market-news`
- `index-constituent-workbook`
- `news-stock`
- `nifty-es-stock-screening`
- `sectoral-index-workbook`
- `stock-results-digest`
- `tradingview-index-breakouts`

Every skill includes the scripts and reference material it uses. `stock-results-digest` also bundles the standalone StockResultScreener implementation under `stock-results-digest/scripts/StockResultScreener`.

## Install after cloning

Copy each desired skill directory into your Codex skills directory, normally `$CODEX_HOME/skills` (often `~/.codex/skills`). For example:

```bash
cp -R ./news-stock ~/.codex/skills/
cp -R ./stock-results-digest ~/.codex/skills/
```

Some skills require their documented services or tools: local Elasticsearch for `nifty-es-stock-screening`, Chrome and TradingView for `tradingview-index-breakouts`, and the Codex spreadsheet runtime for workbook workflows. The bundled StockResultScreener needs Python 3.11+ and `curl`; it has no third-party Python dependencies.

Before using `tradingview-index-breakouts`, configure `STOCK_BREAKOUT_DATA_ROOT` to a writable directory that contains `indicesStocks/` and `output/`, or provide explicit input and output locations for each run.
