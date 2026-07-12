#!/usr/bin/env node

function fail(message) {
  process.stderr.write(`${message}\n`);
  process.exit(1);
}

const [chartUrl, expression] = process.argv.slice(2);

if (!chartUrl || !expression) {
  fail("Usage: build_tradingview_url.mjs <tradingview-chart-url> <expression>");
}

let parsedUrl;
try {
  parsedUrl = new URL(chartUrl);
} catch {
  fail("The TradingView chart URL is invalid.");
}

if (!/(^|\.)tradingview\.com$/i.test(parsedUrl.hostname)) {
  fail("The chart URL must be on a TradingView domain.");
}

const chartMatch = parsedUrl.pathname.match(/^\/chart\/([^/]+)\/?$/);
if (!chartMatch) {
  fail("The chart URL must contain /chart/<layout-id>/.");
}

const encodedExpression = encodeURIComponent(expression)
  .replaceAll("(", "%28")
  .replaceAll(")", "%29");
const url = `${parsedUrl.origin}/chart/${chartMatch[1]}/?symbol=${encodedExpression}`;

process.stdout.write(`${JSON.stringify({
  chartUrl,
  layoutId: chartMatch[1],
  expression,
  encodedExpression,
  url,
})}\n`);
