---
name: sectoral-index-workbook
description: Create or refresh an Indian sectoral-index workbook from the union of the named index’s official constituents and its matching Screener.in sub-sector universe, with source status, broad and sectoral NIFTY ES tags, a sector-specific taxonomy, and copy-ready TradingView equal-weight baskets. Use when the user asks to produce the Healthcare-style output for NIFTY IT, Pharma, FMCG, Auto, Energy, Financial Services, or another Indian sectoral index.
---

# Sectoral Index Workbook

Build the same reusable workbook structure used for Healthcare, adapted to the requested sector rather than reusing Healthcare classifications. The stock universe is the union of the named index and its matching Screener.in sub-sector category.

## Start

1. Resolve both names: the user-supplied index name and the matching Screener.in category. They can differ; for example, `NIFTY India Defence` maps to Screener’s `Aerospace & Defense` category.
2. Obtain the current official constituent file for the named index. Obtain the Screener category result set, applying the user’s threshold or ₹5,000 Cr by default to the Screener side only.
3. Read [sectoral-workflow.md](references/sectoral-workflow.md) before gathering data or editing a workbook.
4. Form the ticker union: all official constituents plus all eligible Screener-category stocks. Never remove an official constituent because it misses the Screener threshold or category.
5. Use the `spreadsheets` skill and `@oai/artifact-tool` for `.xlsx` work. Render and inspect the final workbook.
6. Use the `nifty-es-stock-screening` skill when local NIFTY Elasticsearch data is available for stored broad-market and sectoral index tags.

## Required workbook output

Create these worksheets:

- `Sector_Stocks`: `Ticker`, `Universe Source`, `Broad Market Indices (NIFTY ES tags)`, `Sectoral Indices (NIFTY ES tags)`, `Screener Sub-Sector`, `Primary Sub-Sector`, `Secondary Tags`, `Company Name`.
- `Sector_Taxonomy`: one primary sub-sector per row with group, classification rule, and suggested secondary tags.
- `Index_Reference`: index-to-Screener name mapping, official-file and Screener sources, threshold, union reconciliation, controlled vocabulary, and NIFTY ES snapshot notes.
- `TradingView_EW_Indices`: one equal-coefficient basket per primary sub-sector with index tags, secondary tags, the TradingView equation, status, and NSE constituents.

Keep the title bands, teal table headers, filterable tables, frozen headers, wrapped text, and readable column sizing consistent with the Healthcare workbook.

## Classification rules

- Set `Universe Source` to exactly one of `Both — official index constituent + Screener category`, `Official index constituent only`, or `Screener category only`.
- For an official-only ticker, write `No matching Screener category row — official index constituent` in `Screener Sub-Sector`; for a Screener-only ticker, label it as not in the retrieved official constituent file. Do not leave either case blank.
- Make `Primary Sub-Sector` the company’s main economic activity. Do not classify from the index name alone.
- Use `Secondary Tags` for material products, end markets, technologies, geographies, operating drivers, or regulatory exposures. Separate tags with ` | `.
- Create a sector-specific taxonomy first. Do not copy Healthcare primary labels into another sector.
- Treat `NIFTY ES tags` as stored snapshot labels, not as official current constituent confirmation. Keep current official membership in `Universe Source`, and put both source dates and caveats in the workbook.

## TradingView basket rules

- Use `NSE:TICKER` notation and an equal-coefficient price basket: `(NSE:T1+NSE:T2+...)/N`.
- Cap every formula row at nine constituents. If a primary sub-sector has more than nine, split it into exactly two rows labelled `Part 1 of 2` and `Part 2 of 2`; each row must remain at or below nine constituents.
- Mark direct TradingView tests accurately. A basket within the nine-symbol cap is not automatically “validated” unless it was actually loaded in TradingView.
- State that a price-basket formula is not a return-rebased equal-weight index. Use Pine Script for a single combined chart above the formula-field threshold.
- If the user requests TradingView testing, use the Chrome-control skill, test representative and split baskets, and leave the requested chart open only when asked.

## Quality gate

- No blank tagging fields; use an explicit source-status label when a stored tag is absent.
- Reconcile `official constituents + Screener category - overlap = union` and record official-only, Screener-only, overlap, and union counts in `Index_Reference`.
- Confirm every official constituent is present even when the Screener category calls it something else or omits it. Confirm every eligible Screener-category stock is present even when it is not an official constituent.
- Verify every basket denominator equals its constituent count and no formula row exceeds nine tickers.
- Scan for spreadsheet formula errors, inspect representative rows including split rows, and visually render all visible sheets before delivery.
- Deliver only the finished `.xlsx` file unless the user explicitly asks for supporting data or scripts.
