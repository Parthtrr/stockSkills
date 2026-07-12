---
name: daily-market-news
description: Rank the day's most important stock-market news by combining broad market, sector, geopolitical, company-specific, results, and corporate-action events, then identify the top 3 or user-selected items for a deeper follow-up. Use when the user asks for daily market news, top market-moving headlines, earnings or results, corporate actions, or a prioritized share-market watchlist to analyze further.
---

# Daily Market News

Use this skill when the user wants a ranked daily brief of what matters most for the market, a sector, or a stock watchlist.

## Always Browse

This skill is time-sensitive. Always use `web.run`.

- Prefer authoritative and recent sources.
- Use exact dates in the response, not only relative phrases like "today" or "recently".
- When the request says `today`, anchor the search to the user's current market date first and prefer same-day items before looking at earlier dates.
- If the market is not stated, infer it from the stocks, exchange, or index mentioned. If it is still ambiguous, ask one concise clarification.

## India-Only And Date Discipline

When the user asks for Indian stocks or the context is India-focused:

- Default to NSE/BSE-listed names, Indian indices, RBI, SEBI, company filings, and official Indian policy sources with a direct market transmission channel.
- Use the current IST calendar date first. Only include earlier dates when the user explicitly asks for a recap or when there are too few same-day material items.
- If you must include an earlier item, label it clearly as `Carry-over from [date]` instead of presenting it as today's news.
- For block deals, bulk deals, and shareholding disclosures, distinguish the `trade date` from the `report/publication date`. If both matter, label the item as `Carry-over from [trade date], reported [report date]`.
- On Sundays and market holidays, search same-day filings, board outcomes, block or bulk deals, shareholding changes, regulatory orders, weekend policy statements, and geopolitical items that can affect Indian stocks on the next session.
- If same-day Indian stock items are sparse, widen to the most recent trading session and surface only the most material prior-session items as carry-over for the next session. Do not silently substitute a generic prior-day recap.
- Add a separate sentiment pass for the top 3 most trending X/Twitter hashtags tied to the Indian stock market on the current IST date, but keep them separate from verified news items unless a hashtag points to a corroborated fact.

## Coverage Order

Collect news from these buckets on every pass. Search `Results and corporate actions` first because they are usually the highest-signal items.

1. Results and guidance
- earnings, management commentary, margin trends, guidance changes, surprises versus expectations

2. Corporate actions and official company events
- dividends, bonus, split, buyback, rights issue, merger, demerger, board meeting outcomes, fundraising, block deals, insider transactions, pledges, regulatory orders

3. FII and other institutional stock-flow disclosures
- block deals, bulk deals, anchor allocations, stake sales or purchases, shareholding changes, stock-deal roundups, and other credible disclosures showing FII/FPI or other foreign institutional buying or selling in a named stock
- a named foreign fund, ETF, or global asset manager can count even if the source does not literally say `FII` or `FPI`, as long as the entity is clearly foreign; label this as an inference when needed

4. Individual stock news
- large orders, approvals, launches, litigation, leadership changes, downgrades or upgrades, supply disruptions, financing events

5. Sector and policy read-through
- sector regulation, subsidies, tariffs, pricing changes, demand shifts, commodity pass-through, major competitor updates

6. Broad market and macro
- benchmark indices, rates, yields, inflation, FX, liquidity, crude, metals, central-bank moves

7. Geopolitics with a market transmission channel
- wars, sanctions, tariffs, shipping disruptions, export controls, elections, OPEC actions, border tensions

8. X/Twitter trending hashtags for Indian stock-market sentiment
- top 3 trending hashtags connected to Indian stocks, sectors, indices, or market narratives, with a short explanation of what is driving them

## Source Priority

Use this order when possible:

1. Exchange notices, company filings, investor-relations pages, regulators, governments, and central banks
2. Major wire services and top-tier financial press
3. Specialist industry publications with original reporting
4. Aggregators or blogs only when they add a material fact not available elsewhere, and label them accordingly

If the market is India-focused, prioritize NSE, BSE, company filings, SEBI, RBI, and official ministry releases. If the market is US-focused, prioritize SEC filings, investor relations, the Federal Reserve, and official agencies.

Treat X/Twitter hashtags as a supplemental sentiment source, not as primary evidence for factual claims. If a hashtag suggests a market-moving claim, verify it with a higher-priority source before including it as news.

For India-focused institutional-flow items, prefer exchange bulk/block disclosures first. If indexed access to exchange records is weak, use a reputable secondary source such as a major market publication and label it accordingly.

Do not exclude a valid stock-specific flow item just because it appears inside a multi-stock bulk-deal roundup or because the article headline leads with a different company.

## Ranking Rules

Return the items sorted from most important to least important. Rank by market impact, not by how dramatic the headline sounds.

- Put official results, guidance changes, major corporate actions, regulatory orders, and macro or geopolitical shocks with an immediate transmission channel near the top.
- Rank items higher when they affect index heavyweights, multiple sectors, or a basket of stocks rather than a small isolated name.
- Rank items higher when the event changes earnings, cash flow, capital structure, regulation, liquidity, or supply chain risk in the near term.
- Collapse duplicate headlines into one item with the strongest primary source.
- Push down commentary that adds no new fact.
- If two items are close, rank the one with the faster and clearer market read-through higher.
- Do not rank a hashtag trend above a verified filing, result, corporate action, or policy event unless the underlying fact is confirmed independently.

## Output Format

Return a compact ranked list or table with:

- `Rank`
- `Event`
- `Bucket`
- `Date`
- `Affected names or indices`
- `Why it matters`
- `Importance` as `critical`, `high`, `medium`, or `low`
- `Direction` as `positive`, `negative`, `mixed`, or `unclear` when it can be inferred

When the event date and the publication date differ, format `Date` as `Carry-over from [event date], reported [report date]`.

After the ranked list, add:

- `FII stock-flow section:` with `Stock`, `Flow`, `Date`, `Evidence`, and `Why it matters`
- `Evidence` should identify the buyer or seller, quantity, price when available, and whether the source is exchange-primary or secondary coverage
- If same-day stock-specific FII/FPI flow is absent but a same-day report covers prior-trading-day block or bulk deals, include those items with explicit carry-over labels instead of saying none were found
- Only say `No fresh same-day stock-specific FII/FPI buying/selling disclosure found for [date], and no credible carry-over block/bulk deal reported on [date]` after checking both same-day disclosures and same-day reporting of prior-session deals
- `Top 3 X/Twitter hashtags:` with `Hashtag`, `Date`, `Why it is trending`, `Related stocks or sectors`, and `Confidence`
- If no credible India stock-market hashtag trend can be established for the day, say `No reliable same-day Indian stock-market hashtag trend identified for [date]`
- `Top 3 deep-dive candidates:` with one line each explaining why they deserve deeper analysis

If the user asks to continue, deep dive the top 3 or the specific ranks, sectors, or tickers they choose.

## Deep-Dive Follow-Up

For each selected item:

- separate reported facts from inference
- explain the transmission channel into the market, sector, or stock
- mention the most affected names, indices, or themes
- identify the next watchpoints such as management calls, board dates, ex-dates, regulatory deadlines, or macro data releases
- keep citations attached to factual claims
- if the item came from a hashtag trend, explicitly label the trend as sentiment and separate it from verified facts

## Query Strategy

Start with 3 to 5 targeted queries across the highest-signal buckets, then refine only where the first pass shows real importance.

For India-focused `today` requests:

- Start with exact-date NSE, BSE, company-filing, and regulator searches before general market-news queries.
- Run a separate pass for stock-specific institutional flow using terms like `FII bought stake`, `FII sold stake`, `foreign portfolio investor`, `block deal`, `bulk deal`, `stock deals`, `large deals`, named buyer or seller, and `shareholding`.
- On Sundays, holidays, and thin-news days, run one pass on the current report date and one pass on the most recent trading date so prior-session block or bulk deals reported later are not missed.
- Search stock-specific deal pages and bulk-deal roundups, not only generic `FII` headlines.
- If a source names a foreign fund, ETF, or global asset manager without saying `FII/FPI`, treat it as a valid stock-specific foreign-flow candidate only when the entity is clearly foreign, and state when that classification is an inference.
- Run a separate pass for the top 3 Indian stock-market hashtags on X/Twitter using indexed search results, reliable social-trend trackers, or credible news coverage of the trend.
- If direct X/Twitter evidence is unavailable, say so and avoid pretending a hashtag is trending without support.
- Prefer saying `no fresh same-day item found` over backfilling with stale headlines.

Read [search-patterns.md](./references/search-patterns.md) for reusable query templates and a quick relevance checklist.
