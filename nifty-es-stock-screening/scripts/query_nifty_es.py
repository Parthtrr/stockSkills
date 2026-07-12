#!/usr/bin/env python3
"""Run a two-step local Elasticsearch stock screen and print joined results."""

from __future__ import annotations

import argparse
import copy
import json
from typing import Any
from urllib import error, request


DEFAULT_TECHNICAL_COLUMNS = [
    "ticker",
    "date",
    "close",
    "dist_from_52w_high_pct",
    "vcp_trend_template",
    "trend",
    "rsi",
    "roc",
    "volume",
]

DEFAULT_FUNDAMENTAL_COLUMNS = [
    "market_cap",
    "sector.sector",
    "sector.industry",
    "ratios.roe",
    "ratios.roce",
    "ratios.book_value",
    "ratios.dividend_yield",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Query nifty_data_weekly on the latest week, join the matching tickers "
            "into nifty_fundamental, and print a joined table or JSON payload."
        )
    )
    parser.add_argument("--es-url", default="http://localhost:9200")
    parser.add_argument("--technical-index", default="nifty_data_weekly")
    parser.add_argument("--fundamental-index", default="nifty_fundamental")
    parser.add_argument(
        "--technical-query",
        default="{}",
        help=(
            "JSON object for the technical _search body. The helper merges the "
            "body with the latest weekly date and type=stock filters."
        ),
    )
    parser.add_argument(
        "--fundamental-query",
        default="{}",
        help=(
            "JSON object for the fundamental _search body. The helper merges the "
            "body with a ticker.keyword terms filter built from the technical hits."
        ),
    )
    parser.add_argument(
        "--technical-date",
        help="Optional YYYY-MM-DD override for the weekly snapshot date.",
    )
    parser.add_argument(
        "--technical-columns",
        default=",".join(DEFAULT_TECHNICAL_COLUMNS),
        help="Comma-separated technical columns to show.",
    )
    parser.add_argument(
        "--fundamental-columns",
        default=",".join(DEFAULT_FUNDAMENTAL_COLUMNS),
        help="Comma-separated fundamental columns to show.",
    )
    parser.add_argument(
        "--technical-size",
        type=int,
        default=250,
        help="Default size for the technical search when the query body omits size.",
    )
    parser.add_argument(
        "--include-non-stocks",
        action="store_true",
        help="Do not inject type=stock into the technical query.",
    )
    parser.add_argument(
        "--output",
        choices=["table", "json"],
        default="table",
        help="Render either a human-readable table or JSON.",
    )
    parser.add_argument(
        "--show-queries",
        action="store_true",
        help="Include the final Elasticsearch query bodies in the output.",
    )
    return parser.parse_args()


def parse_json_object(raw: str, label: str) -> dict[str, Any]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"{label} must be valid JSON: {exc}") from exc

    if not isinstance(data, dict):
        raise SystemExit(f"{label} must decode to a JSON object.")
    return data


def parse_columns(raw: str) -> list[str]:
    columns = [item.strip() for item in raw.split(",") if item.strip()]
    if not columns:
        raise SystemExit("At least one output column is required.")
    return columns


def unique_strings(items: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in items:
        if item and item not in seen:
            ordered.append(item)
            seen.add(item)
    return ordered


def es_search(es_url: str, index: str, body: dict[str, Any]) -> dict[str, Any]:
    url = f"{es_url.rstrip('/')}/{index}/_search"
    payload = json.dumps(body).encode("utf-8")
    req = request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with request.urlopen(req, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise SystemExit(f"Elasticsearch HTTP error for {index}: {exc.code} {detail}") from exc
    except error.URLError as exc:
        raise SystemExit(f"Unable to reach Elasticsearch at {es_url}: {exc.reason}") from exc


def resolve_latest_date(es_url: str, technical_index: str) -> str:
    response = es_search(
        es_url,
        technical_index,
        {
            "size": 1,
            "sort": [{"date": {"order": "desc"}}],
            "_source": ["date"],
        },
    )
    hits = response.get("hits", {}).get("hits", [])
    if not hits:
        raise SystemExit(f"No documents found in {technical_index}.")
    latest_date = hits[0].get("_source", {}).get("date")
    if not latest_date:
        raise SystemExit(f"Could not resolve the latest date from {technical_index}.")
    return latest_date


def merge_query(existing_query: dict[str, Any] | None, filters: list[dict[str, Any]]) -> dict[str, Any]:
    if not existing_query:
        return {"bool": {"filter": filters}}

    if "bool" in existing_query and isinstance(existing_query["bool"], dict):
        merged = copy.deepcopy(existing_query)
        bool_query = merged["bool"]
        current_filter = bool_query.get("filter", [])
        if isinstance(current_filter, list):
            bool_query["filter"] = current_filter + filters
        else:
            bool_query["filter"] = [current_filter] + filters
        return merged

    return {
        "bool": {
            "must": [existing_query],
            "filter": filters,
        }
    }


def ensure_source_fields(body: dict[str, Any], required_fields: list[str]) -> None:
    source = body.get("_source")
    required_fields = unique_strings(required_fields)

    if source is None:
        body["_source"] = required_fields
        return

    if source is False:
        body["_source"] = required_fields
        return

    if source is True:
        return

    if isinstance(source, list):
        body["_source"] = unique_strings(source + required_fields)
        return

    if isinstance(source, dict):
        includes = source.get("includes") or source.get("include") or []
        if isinstance(includes, str):
            includes = [includes]
        source["includes"] = unique_strings(list(includes) + required_fields)


def build_technical_body(
    base_body: dict[str, Any],
    latest_date: str,
    required_fields: list[str],
    include_non_stocks: bool,
    technical_size: int,
) -> dict[str, Any]:
    body = copy.deepcopy(base_body)
    filters = [{"term": {"date": latest_date}}]
    if not include_non_stocks:
        filters.append({"term": {"type": "stock"}})
    body["query"] = merge_query(body.get("query"), filters)
    body.setdefault("size", technical_size)
    body.setdefault("sort", [{"ticker": {"order": "asc"}}])
    body.setdefault("track_total_hits", True)
    ensure_source_fields(body, required_fields)
    return body


def normalize_ticker(ticker: str | None) -> str:
    if not ticker:
        return ""
    return ticker.upper().split(".", 1)[0].strip()


def ticker_aliases(tickers: list[str]) -> list[str]:
    aliases: list[str] = []
    for ticker in tickers:
        if not ticker:
            continue
        upper = ticker.upper().strip()
        aliases.append(upper)
        aliases.append(normalize_ticker(upper))
    return unique_strings(aliases)


def build_fundamental_body(
    base_body: dict[str, Any],
    ticker_values: list[str],
    required_fields: list[str],
) -> dict[str, Any]:
    body = copy.deepcopy(base_body)
    filters = [{"terms": {"ticker.keyword": ticker_values}}]
    body["query"] = merge_query(body.get("query"), filters)
    body.setdefault("size", max(1, len(ticker_values)))
    body.setdefault("sort", [{"ticker.keyword": {"order": "asc"}}])
    body.setdefault("track_total_hits", True)
    ensure_source_fields(body, required_fields)
    return body


def get_value(doc: Any, path: str) -> Any:
    def walk(current: Any, parts: list[str]) -> Any:
        if not parts:
            return current
        if isinstance(current, list):
            values = [walk(item, parts) for item in current]
            compact = [value for value in values if value not in (None, "", [], {})]
            return compact or None
        if not isinstance(current, dict):
            return None
        return walk(current.get(parts[0]), parts[1:])

    return walk(doc, path.split("."))


def format_value(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return f"{value:.2f}".rstrip("0").rstrip(".")
    if isinstance(value, list):
        return ", ".join(format_value(item) for item in value)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=True, sort_keys=True)
    return str(value)


def render_table(rows: list[dict[str, Any]], columns: list[str]) -> str:
    if not rows:
        return "No matching stocks found."

    string_rows = [{column: format_value(row.get(column)) for column in columns} for row in rows]
    widths = {
        column: max(len(column), *(len(row[column]) for row in string_rows))
        for column in columns
    }

    def render_row(row: dict[str, str]) -> str:
        return " | ".join(row[column].ljust(widths[column]) for column in columns)

    header = render_row({column: column for column in columns})
    separator = "-+-".join("-" * widths[column] for column in columns)
    body = [render_row(row) for row in string_rows]
    return "\n".join([header, separator, *body])


def main() -> None:
    args = parse_args()
    technical_query = parse_json_object(args.technical_query, "--technical-query")
    fundamental_query = parse_json_object(args.fundamental_query, "--fundamental-query")
    technical_columns = parse_columns(args.technical_columns)
    fundamental_columns = parse_columns(args.fundamental_columns)

    latest_date = args.technical_date or resolve_latest_date(args.es_url, args.technical_index)
    technical_body = build_technical_body(
        technical_query,
        latest_date,
        required_fields=unique_strings(technical_columns + ["ticker", "date"]),
        include_non_stocks=args.include_non_stocks,
        technical_size=args.technical_size,
    )
    technical_response = es_search(args.es_url, args.technical_index, technical_body)
    technical_hits = technical_response.get("hits", {}).get("hits", [])

    technical_tickers = [
        hit.get("_source", {}).get("ticker")
        for hit in technical_hits
        if hit.get("_source", {}).get("ticker")
    ]
    fund_aliases = ticker_aliases(technical_tickers)

    fundamental_hits: list[dict[str, Any]] = []
    fundamental_body: dict[str, Any] | None = None
    if fund_aliases:
        fundamental_body = build_fundamental_body(
            fundamental_query,
            fund_aliases,
            required_fields=unique_strings(fundamental_columns + ["ticker"]),
        )
        fundamental_response = es_search(args.es_url, args.fundamental_index, fundamental_body)
        fundamental_hits = fundamental_response.get("hits", {}).get("hits", [])

    fundamentals_by_ticker = {
        normalize_ticker(hit.get("_source", {}).get("ticker")): hit.get("_source", {})
        for hit in fundamental_hits
    }

    rows: list[dict[str, Any]] = []
    output_columns = list(technical_columns)
    resolved_fund_columns: list[str] = []
    for column in fundamental_columns:
        resolved_fund_columns.append(column if column not in output_columns else f"fundamental.{column}")
    output_columns.extend(resolved_fund_columns)

    for hit in technical_hits:
        tech_source = hit.get("_source", {})
        normalized = normalize_ticker(tech_source.get("ticker"))
        fund_source = fundamentals_by_ticker.get(normalized, {})
        row: dict[str, Any] = {}

        for column in technical_columns:
            row[column] = get_value(tech_source, column)

        for raw_column, display_column in zip(fundamental_columns, resolved_fund_columns):
            row[display_column] = get_value(fund_source, raw_column)

        rows.append(row)

    if args.output == "json":
        payload: dict[str, Any] = {
            "latest_technical_date": latest_date,
            "technical_hits": len(technical_hits),
            "fundamental_hits": len(fundamental_hits),
            "rows": rows,
        }
        if args.show_queries:
            payload["technical_query"] = technical_body
            payload["fundamental_query"] = fundamental_body
        print(json.dumps(payload, indent=2, ensure_ascii=True))
        return

    print(f"Latest technical date: {latest_date}")
    print(f"Technical matches: {len(technical_hits)}")
    print(f"Fundamental matches: {len(fundamental_hits)}")
    print()
    print(render_table(rows, output_columns))
    if args.show_queries:
        print()
        print("Technical query:")
        print(json.dumps(technical_body, indent=2, ensure_ascii=True))
        print()
        print("Fundamental query:")
        print(json.dumps(fundamental_body or {}, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
