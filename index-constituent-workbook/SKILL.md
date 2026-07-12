---
name: index-constituent-workbook
description: Create a direct-constituent index workbook from a supplied `.xlsx` file with `matched` and `missed` sheets and a user-selected index list. Use when the user asks to automate or run the NIFTY Midcap 150, Smallcap 250, Pharma, Healthcare, Realty, Chemicals, India Defence, and Energy constituent screen—including “run the index constituent automation” or “run this automated task”—with wide-market and sectoral index tags, sub-sector classification, and fundamental momentum fields.
---

# Index Constituent Workbook

Run the bundled script to generate the same workbook structure as `requested_index_constituent_stocks.xlsx`.

## Required input

- Require an explicit `.xlsx` input path on every run.
- If the user asks to run the automation without a path, stop and ask: “Please provide the input `.xlsx` path.” Do not reuse a path from an earlier task.
- Require the user to provide the list of indices for every run. If the list is missing, stop and ask: “Please provide the index list to include.” Do not assume all configured indices.
- Expect sheets named `matched` and `missed`, each with the screening columns used in the source workbook. Report a clear error if either sheet or required column is absent.

## Run

Run `scripts/build_index_constituent_workbook.mjs` with the exact input path and a comma-separated index list. Use `--output` only when a custom output path is needed; otherwise the output is saved beside the input as `<input-name>_index_constituent_stocks.xlsx`.

```bash
node scripts/build_index_constituent_workbook.mjs "/absolute/path/input.xlsx" --indices "NIFTY Pharma,NIFTY Healthcare"
```

Accept these configured indices: `NIFTY Midcap 150`, `NIFTY Smallcap 250`, `NIFTY Pharma`, `NIFTY Healthcare`, `NIFTY Realty`, `NIFTY Chemicals`, `NIFTY India Defence` (or `NIFTY Defence`), and `NIFTY Energy`.

Keep only direct constituents of the selected indices. Populate `Wide Market Index` and `Sectoral Index` using only the selected indices, add `Sub Sector`, retain source screening metrics except `Net_Score`, and leave `Sub Sector` blank where it duplicates `Industry`.

## Completion

Check the script’s reported output path and row count, then return a link to the generated workbook. Do not add sources or membership URLs to the output workbook.
