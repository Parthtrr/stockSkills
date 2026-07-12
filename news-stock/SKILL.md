---
name: news-stock
description: Research the latest news for a stock by combining company-specific developments, analyst ratings, sector or industry news, broad market news, and macro or geopolitical events that could affect price, then rate the net impact as strongly positive, positive, neutral, negative, or strongly negative. Use when the user asks for recent news, why a stock is moving, what news could impact a stock, or wants a cited summary and rating of company, analyst, sectoral, market-wide, and geopolitical drivers.
---

# News Stock

Use this skill when the user wants a current-news view for a stock or wants to understand news-driven risks and catalysts.

This is an alias of `stock-news-context` so `$news-stock` works as an intuitive shorthand.

## Always Browse

This skill is time-sensitive. Always use `web.run`.

- Prefer authoritative and recent sources.
- Use exact dates in the response, not only relative phrases such as "today" or "recently".
- If the stock trades in a specific country, tailor the market and macro layer to that country.
- Treat analyst-rating headlines as a separate layer from company news and say clearly when they are only opinion versus when they carry fresh facts or estimate changes.

## Rating Goal

Always rate the likely stock impact of the news, not just whether the headline sounds good or bad in general.

- Rate each material item as `strongly positive`, `positive`, `neutral`, `negative`, or `strongly negative`.
- Add a bucket-level rating for `Company`, `Analyst Ratings`, `Sector`, `Market`, and `Geopolitics`.
- Add one final `Overall news rating` that nets all buckets together.
- Weight company-specific news most heavily by default, then fresh analyst actions that materially change expectations, then sector news, then market and geopolitical news, unless a macro or geopolitical event has a direct and immediate transmission channel to the stock.
- If positives and negatives mostly offset or the impact is unclear, use `neutral` instead of forcing a directional call.

## Inputs

Collect or infer:
- company name and ticker
- primary listing country or exchange
- sector or industry
- optional time window

Default time window:
- start with the last 7 days for fast-moving news
- expand to 30 days if the first pass is thin or the user asks for broader context

If the user gives only a company name, resolve the traded company before searching.
If the name is ambiguous and could map to multiple listed companies, ask one concise clarification.

## Search Flow

1. Company news
- Search for the exact company name and ticker with recency.
- Look for earnings, guidance, orders, regulations, management changes, M&A, lawsuits, product launches, dividends, block deals, insider activity, exchange filings, and management commentary.
- Prefer exchange filings, investor-relations pages, and official company releases before press summaries when the item originated from the company.

2. Analyst ratings
- Search for upgrades, downgrades, initiations, reiterations with target-price changes, estimate revisions, and notable channel-check commentary.
- Prefer exact firm names, action dates, prior versus new rating where available, and target-price or estimate changes over vague "bullish" summaries.
- Distinguish between a routine reiteration and a rating action that reflects fresh information or changes the market's expectations.
- If no fresh analyst action is found, say so instead of padding the section with stale consensus commentary.

3. Sector news
- Search the company's sector or industry and region.
- Look for demand or pricing shifts, regulation, subsidies, tariffs, input-cost changes, competitor moves, channel checks, and supply-chain issues.
- If the stock is India-listed, include Indian policy and regulatory sources relevant to the sector when applicable.

4. Broad market news
- Search the main benchmark, rates, FX, commodities, and policy backdrop that matter for the stock.
- Adapt the context to the business model:
  - banks and financials: policy rates, bond yields, liquidity, credit rules
  - exporters and importers: FX and trade policy
  - oil, gas, chemicals, paints, and aviation: crude and energy prices
  - metals and mining: base-metal, steel, coal, or alumina pricing
  - consumer names: inflation, wage trends, and demand commentary
- For India-listed stocks, common market context includes Nifty or Sensex, RBI, INR, crude, FII or DII flow commentary, and major government policy updates.

5. Geopolitics and macro shocks
- Search for wars, sanctions, tariffs, export controls, shipping disruptions, elections, border tensions, OPEC decisions, and cross-border policy moves that touch the company's revenue, supply chain, customers, or input costs.
- Only include geopolitical items with a plausible transmission channel to the stock.

6. Net assessment
- After collecting the relevant items, net them into a stock-impact view rather than listing headlines mechanically.
- Do not average sentiment blindly; explain which items dominate and why.
- If company news conflicts with analyst, sector, or geopolitical news, say which one is stronger for the stock right now.

## Source Priority

Use this order when possible:
1. Company filings, exchange notices, investor relations, official regulators, governments, and central banks
2. Major wire services and top-tier financial press
3. Industry publications with clear original reporting
4. Aggregators or blogs only if they add a material fact not available elsewhere, and label them accordingly

## Rating Scale

- `strongly positive`: clear and material upside catalyst for revenue, margins, orders, capacity, regulation, funding, or risk removal; or multiple positives reinforce each other.
- `positive`: favorable for the stock, but smaller in magnitude, less certain, or slower to flow through.
- `neutral`: informational, low-impact, or balanced by offsetting positives and negatives.
- `negative`: identifiable downside risk to demand, orders, margins, supply chain, regulation, financing, or sentiment, but not clearly thesis-breaking.
- `strongly negative`: direct and material downside shock such as a major miss, order cancellation, adverse regulation, legal setback, supply disruption, or severe macro or geopolitical hit.

## Output Format

Return a compact, cited note with these sections:
- Company
- Analyst Ratings
- Sector
- Market
- Geopolitics
- Read-through

For each item:
- include the event date
- explain why it matters to the stock
- rate it as `strongly positive`, `positive`, `neutral`, `negative`, or `strongly negative`
- distinguish clearly between reported facts and your inference

For each bucket:
- add `Bucket rating:` using the same five-point scale
- say clearly if the search found no material news in that bucket

In the final `Read-through`:
- separate near-term catalysts from background noise
- mention the 1 to 3 most important risks or supports
- add `Overall news rating:` using the same five-point scale
- explain briefly how the company, analyst, sector, market, and geopolitical items net together

## Query Strategy

Start with 4 to 5 targeted queries, then refine only if needed.
Keep queries specific enough to avoid generic market noise.

Read [search-patterns.md](./references/search-patterns.md) when you want ready-to-use query templates, source ideas, and a quick relevance checklist.
