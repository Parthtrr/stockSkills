# Sectoral workbook data contract

## Inputs

- User-supplied sectoral index name and its current official constituent file.
- Matching Screener.in category name and category result set.
- User’s market-cap threshold for the Screener side only; default to ₹5,000 Cr.
- Local NIFTY Elasticsearch weekly snapshot for `indices` tags.

## Universe contract

Resolve the named index and Screener category separately. They may have different names and coverage. The stock universe is:

`official index constituents ∪ eligible Screener-category stocks`

Do not apply the Screener market-cap threshold to official constituents unless the user explicitly asks. Normalise ticker formats before matching. Assign source status per ticker:

- `Both — official index constituent + Screener category`
- `Official index constituent only`
- `Screener category only`

In `Index_Reference`, record the supplied index name, resolved official index name, resolved Screener category, official-file URL/as-of date, Screener URL/snapshot date, threshold, and set counts for official, Screener, overlap, official-only, Screener-only, and union.

## Research order

1. Resolve the official index and Screener category names and sources.
2. Build and reconcile the union universe before classifying stocks.
3. Create the sector’s primary taxonomy before filling stock rows.
4. Assign one primary sub-sector and material secondary tags to each ticker.
5. Map stored ES index tags to readable NIFTY labels; retain explicit fallbacks instead of blanks.
6. Build TradingView baskets from primary sub-sectors and apply the nine-symbol cap.

## Index-tag mapping

Use the stored `nifty_data_weekly.indices` field as the source. Map only recognised broad-market and relevant sectoral labels. Examples of broad-market labels include `NIFTY TOTAL MARKET`, `NIFTY 100`, `NIFTY 200`, `NIFTY MIDCAP 150`, `NIFTY SMALLCAP 250`, and `NIFTY MICROCAP 250`.

Use a fallback such as `No stored broad-index tag` or `No stored ES sectoral tag` when the snapshot has no mapped tag. Do not turn a missing tag into a claim of index membership; membership belongs in `Universe Source` and comes from the official constituent file.

## TradingView split algorithm

For a primary sub-sector with `N` tickers:

- If `N <= 9`, create one row with all tickers.
- If `9 < N <= 18`, create two rows. Put `floor(N/2)` tickers in Part 1 and the rest in Part 2.
- If a future universe has more than 18 tickers, do not create a formula row above nine. Flag that a Pine Script index is required or split into more parts only after the user agrees.

Each row must contain its own component-specific broad tags, sectoral tags, secondary tags, formula, status, and constituent list.

## Test and disclosure language

- State the date, test result, and tested formula or part.
- Use `Validated in TradingView` only for formulas that actually loaded.
- Use `Within tested 9-symbol threshold — N symbols` for formulas not individually loaded.
- Describe the formula as an equal-coefficient price basket; do not call it a true equal-return index unless all components are rebased to a common date.
