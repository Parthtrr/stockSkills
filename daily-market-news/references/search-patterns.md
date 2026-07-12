# Search Patterns

Use targeted queries instead of generic "market news" searches. Start broad enough to capture the day, then narrow to the items that look material.

## Market and Macro

- `stock market today top news [country]`
- `[benchmark index] today rates yields crude fx inflation`
- `[central bank] rates statement [country] markets`
- `[country] market movers today sectors`

## India Same-Day First

- `site:nseindia.com [DD Month YYYY] board meeting outcome dividend results`
- `site:bseindia.com [DD Month YYYY] board meeting outcome dividend results`
- `site:nsearchives.nseindia.com/corporate [DDMMYYYY] results dividend buyback`
- `site:sebi.gov.in [DD Month YYYY] order company India markets`
- `site:rbi.org.in [DD Month YYYY] press release markets rupee liquidity`
- `site:[company-domain] [DD Month YYYY] results dividend investor release`
- `site:moneycontrol.com [DD Month YYYY] bulk deals OR block deals India stocks`

## Results and Corporate Actions

- `earnings results today [country] stocks`
- `corporate actions today dividend bonus split buyback rights issue [country]`
- `site:nseindia.com corporate announcements results`
- `site:bseindia.com corporate announcements results`
- `site:sec.gov 8-k earnings dividend repurchase`
- `site:investor.[company-domain] earnings results dividend buyback`

## Individual Stock News

- `"[company name]" results OR earnings OR guidance`
- `"[company name]" order OR contract OR approval OR acquisition`
- `"[company name]" dividend OR split OR bonus OR buyback`
- `"[ticker]" latest news`

## FII Stock-Flow

- `"[company name]" "FII" bought stake OR sold stake`
- `"[company name]" "foreign portfolio investor" block deal OR bulk deal`
- `site:nseindia.com bulk deals [company name] foreign portfolio investor`
- `site:bseindia.com bulk deals [company name] foreign portfolio investor`
- `"[company name]" shareholding pattern foreign portfolio investors [quarter]`
- `"[company name]" block deal OR bulk deal [DD Month YYYY] buyer seller`
- `site:moneycontrol.com/markets/stock-deals/large-deals/ [company name]`
- `site:moneycontrol.com [DD Month YYYY] bulk deals [company name]`
- `"[fund name]" [company name] block deal OR bulk deal`
- `"[ETF name]" [company name] block deal OR bulk deal`

Do not require the exact terms `FII` or `FPI`. A clearly foreign fund, ETF, or global asset manager can still count as stock-specific foreign flow. Search both the `trade date` and the `report date`, especially on Sundays, holidays, and thin-news days.

## X/Twitter Hashtags

- `site:x.com [DD Month YYYY] India stocks hashtag`
- `site:twitter.com [DD Month YYYY] India stock market hashtag`
- `Indian stock market trending hashtags today X Twitter`
- `Nifty BankNifty Sensex trending hashtag today India`
- `site:trendlyne.com Twitter trend India stocks`
- `site:moneycontrol.com Twitter trend Indian stocks [DD Month YYYY]`

## Sector and Policy

- `[sector] regulation [country]`
- `[sector] pricing demand outlook [country]`
- `[sector] tariffs subsidy policy [country]`

## Geopolitics

- `tariffs sanctions shipping disruption markets today`
- `oil opec geopolitical markets today`
- `election policy market impact [country]`
- `border tensions export controls market impact`

## Relevance Checklist

Keep an item only if at least one of these is true:

- it changes earnings, guidance, order flow, margins, capital structure, or regulation
- it affects a heavyweight stock, a major index, or a full sector basket
- it changes timing around dividends, ex-dates, board meetings, or deal milestones
- it creates a direct macro or geopolitical transmission channel into rates, FX, commodities, logistics, or policy
- it shows a credible stock-specific FII/FPI or clearly foreign institutional buy or sell disclosure that can move sentiment or float
- it is a prior-trading-day block deal, bulk deal, or shareholding change that was reported on the current date and can shape the next session
- it is one of the top 3 same-day X/Twitter hashtags tied to Indian stocks or indices and the trend can be described without overstating unverified claims

Drop or demote items that are only opinion, duplicate rewrites, or stale without a new fact.

For India-focused `today` requests, do not silently substitute yesterday's market recap. If no material same-day item is found, say so explicitly and keep any prior-date items in a separate `Carry-over` section.

For block deals, bulk deals, and shareholding changes, do not blur `trade date` with `publication date`. Use `Carry-over from [trade date], reported [report date]` when both are relevant.

For X/Twitter hashtags, treat the trend itself as a sentiment signal. Verify any factual claim behind the hashtag before promoting it into the ranked news list.
