---
name: tradingview-index-breakouts
description: Check a single custom-index Excel workbook for TradingView basket breakouts. Use when a user wants to extract entries from a `TradingView_EW_Indices` (or case variant) sheet, load each copy-ready equation reliably in their existing Chrome TradingView session, compare the displayed current price with a chart resistance level, and return only the formulas that have broken out above resistance.
---

# TradingView Index Breakouts

Check exactly one `.xlsx` workbook per run. Read it without modifying it; do not scan or report a whole folder in one request.

## Source and result locations

Use `$STOCK_BREAKOUT_DATA_ROOT/indicesStocks` as the default input root, where `STOCK_BREAKOUT_DATA_ROOT` is a user-configured writable folder. If it is not configured, require an explicit input workbook path. When the user gives only an index name, resolve exactly one matching workbook under the configured input root; if the name is ambiguous or no matching workbook exists, report that and ask for the exact file rather than choosing a different workbook.

Store every completed screen in `$STOCK_BREAKOUT_DATA_ROOT/output`. If the root is not configured, require an explicit output directory. Use the Monday-to-Sunday week containing the analysis timestamp in `Asia/Kolkata`, with filename `DDMon-DDMon.xlsx` and no year, for example `06Jul-12Jul.xlsx`.

Use one worksheet per requested index in that weekly file. Normalize a request such as `healthcare index` to the sheet name `Healthcare`. If the weekly file already exists, preserve its other sheets and replace or update only the matching index sheet; do not create a duplicate workbook.

## Extract the formula rows

1. Use the standalone **Spreadsheets** workflow to read the selected workbook. Call `load_workspace_dependencies` first. In a temporary working directory, make a `node_modules` symlink to the loader-provided Node modules and copy `scripts/extract_equations.mjs` there; execute that copy with the loader-provided Node binary and the workbook path. The script reads only and prints JSON.
2. `extract_equations.mjs` finds `TradingView_EW_Indices` case-insensitively and locates the `Index`, `TradingView Equation`, and `TradingView Test Status` headers rather than assuming fixed columns. If `TradingView Equation` is absent, it uses an `Equation` header instead. It also reads `Constituents (NSE)` when present and returns eligible formula rows as JSON.
3. Treat values in the selected equation column as TradingView expressions, not Excel cell formulas. Preserve each expression exactly.
4. Skip blank TradingView equations and rows whose `TradingView Test Status` is marked `Pine Script required`; do not create a Pine script, split a basket, or substitute constituents.

If the workbook has no matching sheet, headers, or eligible rows, report that precise reason and stop.

## Inspect each formula in TradingView

Use the available `chrome:control-chrome` skill and follow its Chrome setup, safe-interaction, and tab-finalization guidance before browser work. Use the user's existing signed-in Chrome session; do not use another browser or a search-engine substitute.

Record the active timeframe once before the loop. Do not alter the user's existing chart tab.

For each eligible expression, sequentially:

1. Create a fresh agent-owned Chrome tab in the user's signed-in session. Prefer a direct URL based on the user's TradingView chart/layout URL: `https://www.tradingview.com/chart/<layout-id>/?symbol=<encoded-expression>`. Apply the recorded timeframe unless the user specifies another one.
2. Use `scripts/build_tradingview_url.mjs` with the loader-provided Node binary to build that URL from the user chart URL and exact workbook expression. Do not hand-build the `symbol` parameter. The script uses `encodeURIComponent(expression)`, then encodes the literal `(` and `)` as `%28` and `%29`, while preserving encoded `+` operators as `%2B`. A raw `+` in a query parameter can be decoded as a space, causing TradingView to display a false `This symbol doesn't exist` result.
3. Wait for navigation and chart hydration (at least two seconds), then verify that the chart header identifies the requested basket (normalizing only `NSE:` prefixes and whitespace) and that a current price/close is visible. Capture the exact URL, header, timeframe, and close in the run notes.
4. If the direct URL fails either verification, rebuild it from the original expression and retry once in a new agent-owned tab. If that also fails, use the unique **Change symbol** control as one fallback: focus the unique **Symbol, ISIN, or CUSIP** search box, replace any existing text, type the exact equation, and submit it.
5. Mark a formula as `unverified — browser/load failure` only after both the canonical direct URL and the Symbol Search fallback fail. Call a formula `invalid` only when TradingView independently shows an invalid-symbol state after both attempts; never infer invalidity from a malformed URL or a stale chart header.
6. Inspect a verified chart visually at the active timeframe. Identify the most recent clearly established horizontal resistance from price action (normally a prior multi-touch or prior swing-high level). Read the current displayed price and that resistance level.
7. Count a breakout only if the current displayed price is strictly above the identified resistance. A touch, an intrabar-only move, or an unclear level is not a breakout.
8. Close every agent-owned chart tab before proceeding to the next basket, whether it was confirmed, rejected, or unverified. Never close a user-owned source tab. At the end, finalize the Chrome session with no per-basket tab kept.

Do not invent a resistance formula or reuse a manually drawn line from a previous basket. If resistance is not visually clear for a successfully loaded basket, mark it `unverified — resistance unclear` and exclude it from the breakout list. Do not place trades, create alerts, publish, save a layout, or alter chart drawings.

## Store the completed screen

After all formula checks, create or update the weekly `.xlsx` report with the standalone **Spreadsheets** workflow. Use `@oai/artifact-tool` with the loader-provided runtime; do not use a CSV-only export or an alternate spreadsheet library.

On the index-named sheet, include:

- a title identifying the index and the active timeframe;
- run metadata: analysis timestamp, Monday-Sunday week, source workbook path, formulas evaluated, confirmed breakouts, no-breakout count, and unverified counts grouped by reason;
- a `Confirmed Breakouts` table with `Index`, `Formula`, `Current price`, `Resistance`, `Timeframe`, and `Status` columns;
- `No confirmed breakouts` in the table area when no rows qualify.

Keep source formulas as literal text, prices and resistance as numeric values with readable number formats, and use `Confirmed Breakout` as the only breakout status. Do not store an unverified or rejected formula as a confirmed result. Apply a readable header style, fit columns without clipping formulas, inspect the populated ranges, scan for formula errors, and render the completed sheet for visual verification before saving.

## Return the result

Return only confirmed breakouts, one per row:

| Index | Formula | Current price | Resistance | Timeframe |
|---|---|---:|---:|---|

Link the weekly `.xlsx` report in the final response. If none qualify, say `No confirmed breakouts.` Optionally add one concise count of skipped or unverified formulas, separating `browser/load failure`, `resistance unclear`, and `invalid after both attempts` when present. Never present an unverified formula as a breakout. State that this is a chart-based technical screen, not investment advice.
