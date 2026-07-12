#!/usr/bin/env python3
"""Run breakout screens against local Elasticsearch and enrich with fundamentals."""

from __future__ import annotations

import argparse
import json
from typing import Any
from urllib import error, request


DEFAULT_OUTPUT_COLUMNS = [
    "ticker",
    "date",
    "close",
    "sector",
    "industry",
    "support_level",
    "resistance_level",
    "support_distance_pct",
    "resistance_distance_pct",
    "breakout_days",
    "trend",
    "rsi",
    "roc",
    "roce",
    "relative_benchmark",
    "outperformance_vs_relative_benchmark",
    "industry_leader",
    "industry_leader_roc",
    "alpha_vs_industry_leader",
    "broad_market_benchmark",
    "broad_market_roc",
    "alpha_vs_broad_market",
    "sector_benchmark",
    "sector_benchmark_roc",
    "alpha_vs_sector",
    "net_score",
]

SECTOR_INDEX_TICKERS = {
    "NIFTY_FIN_SERVICE.NS",
    "^CNXAUTO",
    "^CNXCMDT",
    "^CNXCONSUM",
    "^CNXENERGY",
    "^CNXFMCG",
    "^CNXINFRA",
    "^CNXIT",
    "^CNXMEDIA",
    "^CNXMETAL",
    "^CNXMNC",
    "^CNXPHARMA",
    "^CNXPSE",
    "^CNXPSUBANK",
    "^CNXREALTY",
    "^CNXSERVICE",
    "^NSEBANK",
}

SMALLCAP_MEMBERSHIPS = {
    "SMALLCAP.NS",
    "NIFTYSMLCAP250.NS",
    "NIFTYSMLCAP50.NS",
    "^CNXSC",
    "NIFTY_MICROCAP250.NS",
}

MIDCAP_MEMBERSHIPS = {
    "NIFTY_MIDCAP_100.NS",
    "NIFTYMIDCAP150.NS",
    "^NSMIDCP",
    "^NSEMDCP50",
    "NIFTYMIDSML400.NS",
    "NIFTY_MID_SELECT.NS",
    "NIFTY_LARGEMID250.NS",
    "MIDSMALL.NS",
    "MIDQ50ADD.NS",
}

INDUSTRY_BENCHMARK_RULES = [
    (("psu bank", "public sector bank"), ["^CNXPSUBANK", "^NSEBANK", "NIFTY_FIN_SERVICE.NS"]),
    (("bank",), ["^NSEBANK", "NIFTY_FIN_SERVICE.NS"]),
    (("insurance", "wealth", "broker", "trading", "finance", "financial"), ["NIFTY_FIN_SERVICE.NS", "^CNXSERVICE"]),
    (("automobile", "auto", "vehicle", "2 and 3 wheelers", "2 wheeler", "car"), ["^CNXAUTO"]),
    (("pharma", "pharmaceutical", "diagnostic", "hospital", "healthcare"), ["^CNXPHARMA"]),
    (("metal", "mining", "aluminium", "steel", "ore", "coal"), ["^CNXMETAL", "^CNXENERGY"]),
    (("oil", "gas", "energy", "power", "utility"), ["^CNXENERGY", "^CNXPSE"]),
    (("real estate", "realty", "property"), ["^CNXREALTY"]),
    (("media", "broadcast", "entertainment", "publishing"), ["^CNXMEDIA"]),
    (("software", "information technology", "it services", "technology"), ["^CNXIT"]),
    (("fmcg", "staples"), ["^CNXFMCG"]),
    (("infrastructure", "construction", "engineering", "electrical equipment", "capital goods"), ["^CNXINFRA"]),
    (("consumer durables", "retail", "apparel", "consumer"), ["^CNXCONSUM"]),
    (("telecom", "communication", "service"), ["^CNXSERVICE"]),
    (("commodity", "chemical", "materials"), ["^CNXCMDT"]),
]

SECTOR_BENCHMARK_RULES = [
    (("financial services",), ["NIFTY_FIN_SERVICE.NS", "^NSEBANK"]),
    (("automobile", "auto"), ["^CNXAUTO"]),
    (("healthcare", "pharma", "pharmaceutical"), ["^CNXPHARMA"]),
    (("oil, gas", "consumable fuels", "energy", "utilities"), ["^CNXENERGY", "^CNXPSE"]),
    (("metals", "mining"), ["^CNXMETAL"]),
    (("media", "entertainment", "publication"), ["^CNXMEDIA"]),
    (("information technology",), ["^CNXIT"]),
    (("fast moving consumer goods", "fmcg"), ["^CNXFMCG"]),
    (("realty", "real estate"), ["^CNXREALTY"]),
    (("capital goods", "construction"), ["^CNXINFRA"]),
    (("consumer services", "consumer durables"), ["^CNXCONSUM"]),
    (("services",), ["^CNXSERVICE"]),
    (("chemicals", "materials"), ["^CNXCMDT"]),
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Resolve the latest weekly snapshot, find stocks with crossed_resistance "
            "entries close to support, enrich them from nifty_fundamental, and score "
            "their quarterly momentum."
        )
    )
    parser.add_argument("--es-url", default="http://localhost:9200")
    parser.add_argument("--technical-index", default="nifty_data_weekly")
    parser.add_argument("--fundamental-index", default="nifty_fundamental")
    parser.add_argument("--technical-date", help="Optional YYYY-MM-DD snapshot override.")
    parser.add_argument(
        "--support-distance-lte",
        type=float,
        default=10.0,
        help="Keep breakout rows whose support_distance_pct is less than or equal to this value.",
    )
    parser.add_argument(
        "--min-roce",
        type=float,
        help="Optional minimum ROCE filter applied after fundamental enrichment.",
    )
    parser.add_argument(
        "--min-net-score",
        type=float,
        help="Optional minimum net score filter applied after fundamental enrichment.",
    )
    parser.add_argument(
        "--tickers",
        help="Optional comma-separated list of technical tickers such as ABC.NS,XYZ.NS.",
    )
    parser.add_argument(
        "--technical-size",
        type=int,
        default=1000,
        help="Maximum number of weekly technical documents to inspect.",
    )
    parser.add_argument(
        "--include-non-stocks",
        action="store_true",
        help="Do not inject type=stock into the technical query.",
    )
    parser.add_argument(
        "--include-non-vcp",
        action="store_true",
        help="Do not inject vcp_trend_template=true into the technical query.",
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


def unique_strings(items: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in items:
        if item and item not in seen:
            ordered.append(item)
            seen.add(item)
    return ordered


def parse_tickers(raw: str | None) -> list[str]:
    if not raw:
        return []
    return unique_strings([item.strip().upper() for item in raw.split(",") if item.strip()])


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


def build_technical_body(args: argparse.Namespace, latest_date: str) -> dict[str, Any]:
    filters: list[dict[str, Any]] = [
        {"term": {"date": latest_date}},
        {"exists": {"field": "crossed_resistance"}},
    ]
    if not args.include_non_stocks:
        filters.append({"term": {"type": "stock"}})
    if not args.include_non_vcp:
        filters.append({"term": {"vcp_trend_template": True}})
    tickers = parse_tickers(args.tickers)
    if tickers:
        filters.append({"terms": {"ticker": tickers}})

    return {
        "size": args.technical_size,
        "query": {"bool": {"filter": filters}},
        "sort": [{"ticker": {"order": "asc"}}],
        "track_total_hits": True,
        "_source": [
            "ticker",
            "date",
            "close",
            "crossed_resistance",
            "dist_from_52w_high_pct",
            "indices",
            "roc",
            "rsi",
            "trend",
            "vcp_trend_template",
            "volume",
        ],
    }


def normalize_ticker(ticker: str | None) -> str:
    if not ticker:
        return ""
    return ticker.upper().split(".", 1)[0].strip()


def normalize_crossed_resistance(value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if isinstance(value, dict):
        return [value]
    return []


def safe_number(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_label(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).lower()
    for old, new in (
        ("&", " and "),
        ("-", " "),
        ("/", " "),
        (",", " "),
    ):
        text = text.replace(old, new)
    return " ".join(text.split())


def normalize_indices(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return unique_strings([str(item).strip() for item in value if str(item).strip()])
    if isinstance(value, str):
        return unique_strings([item.strip() for item in value.split(",") if item.strip()])
    return []


def first_available(candidates: list[str], index_rocs: dict[str, float | None]) -> str | None:
    for candidate in candidates:
        if candidate in index_rocs:
            return candidate
    return None


def choose_broad_market_benchmark(indices: Any, index_rocs: dict[str, float | None]) -> str | None:
    memberships = set(normalize_indices(indices))

    if memberships & SMALLCAP_MEMBERSHIPS:
        return first_available(["SMALLCAP.NS", "NIFTY_MIDCAP_100.NS", "^NSEI"], index_rocs)

    if memberships & MIDCAP_MEMBERSHIPS:
        return first_available(
            ["NIFTY_MIDCAP_100.NS", "NIFTYMIDCAP150.NS", "^NSMIDCP", "^NSEMDCP50", "^NSEI"],
            index_rocs,
        )

    return first_available(["^NSEI", "^CNX100", "^CNX200"], index_rocs)


def choose_sector_benchmark(
    sector: Any,
    industry: Any,
    indices: Any,
    index_rocs: dict[str, float | None],
) -> str | None:
    industry_key = normalize_label(industry)
    sector_key = normalize_label(sector)

    for keywords, candidates in INDUSTRY_BENCHMARK_RULES:
        if any(keyword in industry_key for keyword in keywords):
            benchmark = first_available(candidates, index_rocs)
            if benchmark:
                return benchmark

    for keywords, candidates in SECTOR_BENCHMARK_RULES:
        if any(keyword in sector_key for keyword in keywords):
            benchmark = first_available(candidates, index_rocs)
            if benchmark:
                return benchmark

    for candidate in normalize_indices(indices):
        if candidate in SECTOR_INDEX_TICKERS and candidate in index_rocs:
            return candidate

    return None


def calculate_alpha(lhs: Any, rhs: Any) -> float | None:
    left = safe_number(lhs)
    right = safe_number(rhs)
    if left is None or right is None:
        return None
    return left - right


def build_live_index_body(latest_date: str) -> dict[str, Any]:
    return {
        "size": 1000,
        "query": {
            "bool": {
                "filter": [
                    {"term": {"date": latest_date}},
                    {"term": {"type": "index"}},
                ]
            }
        },
        "sort": [{"ticker": {"order": "asc"}}],
        "track_total_hits": True,
        "_source": ["ticker", "roc", "type"],
    }


def build_all_stock_snapshot_body(latest_date: str) -> dict[str, Any]:
    return {
        "size": 10000,
        "query": {
            "bool": {
                "filter": [
                    {"term": {"date": latest_date}},
                    {"term": {"type": "stock"}},
                ]
            }
        },
        "sort": [{"ticker": {"order": "asc"}}],
        "track_total_hits": True,
        "_source": ["ticker", "roc", "indices"],
    }


def build_industry_fundamental_body(industries: list[str]) -> dict[str, Any]:
    return {
        "size": 10000,
        "query": {
            "bool": {
                "filter": [
                    {"terms": {"sector.industry.keyword": industries}},
                ]
            }
        },
        "sort": [{"ticker.keyword": {"order": "asc"}}],
        "track_total_hits": True,
        "_source": [
            "ticker",
            "sector.sector",
            "sector.industry",
        ],
    }


def build_industry_leaders(
    peer_fundamental_hits: list[dict[str, Any]],
    all_stock_snapshot_by_ticker: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    leaders: dict[str, dict[str, Any]] = {}

    for hit in peer_fundamental_hits:
        source = hit.get("_source", {})
        industry = source.get("sector", {}).get("industry")
        if not industry:
            continue

        normalized = normalize_ticker(source.get("ticker"))
        technical = all_stock_snapshot_by_ticker.get(normalized)
        if not technical:
            continue

        ticker = technical.get("ticker") or source.get("ticker")
        roc = safe_number(technical.get("roc"))
        if not ticker or roc is None:
            continue

        current = leaders.get(industry)
        if current is None or roc > current["roc"] or (roc == current["roc"] and ticker < current["ticker"]):
            leaders[industry] = {"ticker": ticker, "roc": roc}

    return leaders


def extract_breakout_rows(
    technical_hits: list[dict[str, Any]],
    support_distance_lte: float,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []

    for hit in technical_hits:
        source = hit.get("_source", {})
        events = normalize_crossed_resistance(source.get("crossed_resistance"))

        for event in events:
            support_distance_pct = safe_number(event.get("support_distance_pct"))
            if support_distance_pct is None or support_distance_pct > support_distance_lte:
                continue

            rows.append(
                {
                    "ticker": source.get("ticker"),
                    "date": source.get("date"),
                    "close": source.get("close"),
                    "support_level": event.get("support_level"),
                    "resistance_level": event.get("resistance_level"),
                    "support_distance_pct": support_distance_pct,
                    "resistance_distance_pct": safe_number(event.get("resistance_distance_pct")),
                    "breakout_days": event.get("days"),
                    "near_support": event.get("near_support"),
                    "near_resistance": event.get("near_resistance"),
                    "dist_from_52w_high_pct": source.get("dist_from_52w_high_pct"),
                    "indices": source.get("indices"),
                    "roc": safe_number(source.get("roc")),
                    "rsi": safe_number(source.get("rsi")),
                    "trend": source.get("trend"),
                    "vcp_trend_template": source.get("vcp_trend_template"),
                    "volume": source.get("volume"),
                }
            )

    return rows


def build_fundamental_body(tickers: list[str]) -> dict[str, Any]:
    return {
        "size": max(1, len(tickers)),
        "query": {
            "bool": {
                "filter": [
                    {"terms": {"ticker.keyword": tickers}},
                ]
            }
        },
        "sort": [{"ticker.keyword": {"order": "asc"}}],
        "track_total_hits": True,
        "_source": [
            "ticker",
            "market_cap",
            "quarterly",
            "ratios.roe",
            "ratios.roce",
            "sector.sector",
            "sector.industry",
        ],
    }


def normalize_quarterly(value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    if isinstance(value, list):
        return [item for item in value if isinstance(item, dict)]
    if isinstance(value, dict) and {"metric", "period_date", "value"} & set(value.keys()):
        return [value]
    return []


def metric_values(quarterly: list[dict[str, Any]], accepted_names: set[str]) -> list[float]:
    matches: list[tuple[str, float]] = []
    for item in quarterly:
        metric = str(item.get("metric", "")).strip().lower()
        if metric not in accepted_names:
            continue
        period_date = str(item.get("period_date", ""))
        numeric_value = safe_number(item.get("value"))
        if numeric_value is None:
            continue
        matches.append((period_date, numeric_value))

    matches.sort(key=lambda item: item[0])
    return [value for _, value in matches][-5:]


def calculate_growth(current: float | None, previous: float | None) -> float | None:
    if current is None or previous in (None, 0):
        return None
    return ((current - previous) / previous) * 100


def calculate_slope(values: list[float]) -> float | None:
    if len(values) < 5:
        return None

    count = len(values)
    x_values = list(range(count))
    x_mean = sum(x_values) / count
    y_mean = sum(values) / count
    numerator = sum((x - x_mean) * (y - y_mean) for x, y in zip(x_values, values))
    denominator = sum((x - x_mean) ** 2 for x in x_values)
    if denominator == 0:
        return None
    return numerator / denominator


def score_roce(roce: float | None) -> int:
    value = roce or 0
    if value < 0:
        return -4
    if value < 5:
        return -3
    if value < 8:
        return -1
    if value < 12:
        return 1
    if value < 18:
        return 2
    if value < 25:
        return 3
    return 4


def score_roe(roe: float | None) -> int:
    value = roe or 0
    if value < 0:
        return -3
    if value < 8:
        return -1
    if value < 15:
        return 1
    if value < 20:
        return 2
    return 3


def calculate_net_score(metrics: dict[str, float | None]) -> int:
    def signed_score(value: float | None, positive_points: int, negative_points: int) -> int:
        return positive_points if value is not None and value > 0 else negative_points

    score = 0
    score += signed_score(metrics.get("sales_qoq_pct"), 1, -1)
    score += signed_score(metrics.get("profit_qoq_pct"), 1, -1)
    score += signed_score(metrics.get("eps_qoq_pct"), 1, -1)

    score += signed_score(metrics.get("sales_yoy_pct"), 2, -2)
    score += signed_score(metrics.get("profit_yoy_pct"), 2, -2)
    score += signed_score(metrics.get("eps_yoy_pct"), 2, -2)

    score += signed_score(metrics.get("sales_slope_5q"), 2, -2)
    score += signed_score(metrics.get("profit_slope_5q"), 2, -2)

    score += score_roce(metrics.get("roce"))
    score += score_roe(metrics.get("roe"))
    return score


def build_fundamental_metrics(source: dict[str, Any]) -> dict[str, Any]:
    quarterly = normalize_quarterly(source.get("quarterly"))
    sales_values = metric_values(quarterly, {"sales", "revenue"})
    profit_values = metric_values(quarterly, {"net profit"})
    eps_values = metric_values(quarterly, {"eps in rs"})

    metrics = {
        "market_cap": safe_number(source.get("market_cap")),
        "sector": source.get("sector", {}).get("sector"),
        "industry": source.get("sector", {}).get("industry"),
        "roe": safe_number(source.get("ratios", {}).get("roe")),
        "roce": safe_number(source.get("ratios", {}).get("roce")),
        "sales_qoq_pct": calculate_growth(sales_values[-1], sales_values[-2]) if len(sales_values) >= 2 else None,
        "profit_qoq_pct": calculate_growth(profit_values[-1], profit_values[-2]) if len(profit_values) >= 2 else None,
        "eps_qoq_pct": calculate_growth(eps_values[-1], eps_values[-2]) if len(eps_values) >= 2 else None,
        "sales_yoy_pct": calculate_growth(sales_values[-1], sales_values[0]) if len(sales_values) >= 5 else None,
        "profit_yoy_pct": calculate_growth(profit_values[-1], profit_values[0]) if len(profit_values) >= 5 else None,
        "eps_yoy_pct": calculate_growth(eps_values[-1], eps_values[0]) if len(eps_values) >= 5 else None,
        "sales_slope_5q": calculate_slope(sales_values),
        "profit_slope_5q": calculate_slope(profit_values),
    }
    metrics["net_score"] = calculate_net_score(metrics)
    return metrics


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
        return "No matching breakout stocks found."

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
    latest_date = args.technical_date or resolve_latest_date(args.es_url, args.technical_index)
    technical_body = build_technical_body(args, latest_date)
    technical_response = es_search(args.es_url, args.technical_index, technical_body)
    technical_hits = technical_response.get("hits", {}).get("hits", [])

    breakout_rows = extract_breakout_rows(technical_hits, args.support_distance_lte)
    normalized_tickers = unique_strings([normalize_ticker(row.get("ticker")) for row in breakout_rows])

    fundamental_body: dict[str, Any] | None = None
    live_index_body: dict[str, Any] | None = None
    all_stock_snapshot_body: dict[str, Any] | None = None
    industry_fundamental_body: dict[str, Any] | None = None
    fundamentals_by_ticker: dict[str, dict[str, Any]] = {}
    if normalized_tickers:
        fundamental_body = build_fundamental_body(normalized_tickers)
        fundamental_response = es_search(args.es_url, args.fundamental_index, fundamental_body)
        fundamental_hits = fundamental_response.get("hits", {}).get("hits", [])
        fundamentals_by_ticker = {
            normalize_ticker(hit.get("_source", {}).get("ticker")): build_fundamental_metrics(hit.get("_source", {}))
            for hit in fundamental_hits
        }
    else:
        fundamental_hits = []

    enriched_rows: list[dict[str, Any]] = []
    for row in breakout_rows:
        normalized = normalize_ticker(row.get("ticker"))
        merged = dict(row)
        merged.update(
            fundamentals_by_ticker.get(
                normalized,
                {
                    "market_cap": None,
                    "sector": None,
                    "industry": None,
                    "roe": None,
                    "roce": None,
                    "sales_qoq_pct": None,
                    "profit_qoq_pct": None,
                    "eps_qoq_pct": None,
                    "sales_yoy_pct": None,
                    "profit_yoy_pct": None,
                    "eps_yoy_pct": None,
                    "sales_slope_5q": None,
                    "profit_slope_5q": None,
                    "net_score": calculate_net_score({}),
                },
            )
        )

        if args.min_roce is not None:
            roce_value = merged.get("roce")
            if roce_value is None or roce_value < args.min_roce:
                continue
        if args.min_net_score is not None:
            net_score = merged.get("net_score")
            if net_score is None or net_score < args.min_net_score:
                continue

        enriched_rows.append(merged)

    index_rocs: dict[str, float | None] = {}
    all_stock_snapshot_by_ticker: dict[str, dict[str, Any]] = {}
    peer_fundamental_hits: list[dict[str, Any]] = []
    industry_leaders: dict[str, dict[str, Any]] = {}

    if enriched_rows:
        live_index_body = build_live_index_body(latest_date)
        live_index_response = es_search(args.es_url, args.technical_index, live_index_body)
        live_index_hits = live_index_response.get("hits", {}).get("hits", [])
        index_rocs = {
            hit.get("_source", {}).get("ticker"): safe_number(hit.get("_source", {}).get("roc"))
            for hit in live_index_hits
            if hit.get("_source", {}).get("ticker")
        }

        all_stock_snapshot_body = build_all_stock_snapshot_body(latest_date)
        all_stock_snapshot_response = es_search(args.es_url, args.technical_index, all_stock_snapshot_body)
        all_stock_snapshot_hits = all_stock_snapshot_response.get("hits", {}).get("hits", [])
        all_stock_snapshot_by_ticker = {
            normalize_ticker(hit.get("_source", {}).get("ticker")): hit.get("_source", {})
            for hit in all_stock_snapshot_hits
            if hit.get("_source", {}).get("ticker")
        }

        industries = unique_strings(
            [str(row.get("industry")).strip() for row in enriched_rows if str(row.get("industry") or "").strip()]
        )
        if industries:
            industry_fundamental_body = build_industry_fundamental_body(industries)
            industry_fundamental_response = es_search(args.es_url, args.fundamental_index, industry_fundamental_body)
            peer_fundamental_hits = industry_fundamental_response.get("hits", {}).get("hits", [])
            industry_leaders = build_industry_leaders(peer_fundamental_hits, all_stock_snapshot_by_ticker)

        for row in enriched_rows:
            broad_market_benchmark = choose_broad_market_benchmark(row.get("indices"), index_rocs)
            sector_benchmark = choose_sector_benchmark(
                row.get("sector"),
                row.get("industry"),
                row.get("indices"),
                index_rocs,
            )
            relative_benchmark = sector_benchmark or broad_market_benchmark
            industry_leader = industry_leaders.get(str(row.get("industry"))) if row.get("industry") else None

            row["broad_market_benchmark"] = broad_market_benchmark
            row["broad_market_roc"] = index_rocs.get(broad_market_benchmark) if broad_market_benchmark else None
            row["alpha_vs_broad_market"] = calculate_alpha(row.get("roc"), row.get("broad_market_roc"))

            row["sector_benchmark"] = sector_benchmark
            row["sector_benchmark_roc"] = index_rocs.get(sector_benchmark) if sector_benchmark else None
            row["alpha_vs_sector"] = calculate_alpha(row.get("roc"), row.get("sector_benchmark_roc"))

            row["relative_benchmark"] = relative_benchmark
            row["relative_benchmark_roc"] = index_rocs.get(relative_benchmark) if relative_benchmark else None
            row["outperformance_vs_relative_benchmark"] = calculate_alpha(
                row.get("roc"),
                row.get("relative_benchmark_roc"),
            )

            row["industry_leader"] = industry_leader.get("ticker") if industry_leader else None
            row["industry_leader_roc"] = industry_leader.get("roc") if industry_leader else None
            row["alpha_vs_industry_leader"] = calculate_alpha(
                row.get("roc"),
                row.get("industry_leader_roc"),
            )

    def descending_metric(value: Any) -> float:
        number = safe_number(value)
        if number is None:
            return float("inf")
        return -number

    enriched_rows.sort(
        key=lambda row: (
            descending_metric(row.get("outperformance_vs_relative_benchmark")),
            descending_metric(row.get("alpha_vs_industry_leader")),
            descending_metric(row.get("net_score")),
            row.get("support_distance_pct") if row.get("support_distance_pct") is not None else 9999,
            row.get("ticker") or "",
        )
    )

    if args.output == "json":
        payload: dict[str, Any] = {
            "latest_technical_date": latest_date,
            "technical_documents_with_crossed_resistance": len(technical_hits),
            "breakout_rows_before_fundamentals": len(breakout_rows),
            "fundamental_hits": len(fundamental_hits),
            "peer_fundamental_hits": len(peer_fundamental_hits),
            "rows": enriched_rows,
        }
        if args.show_queries:
            payload["technical_query"] = technical_body
            payload["fundamental_query"] = fundamental_body or {}
            payload["live_index_query"] = live_index_body or {}
            payload["all_stock_snapshot_query"] = all_stock_snapshot_body or {}
            payload["industry_fundamental_query"] = industry_fundamental_body or {}
        print(json.dumps(payload, indent=2, ensure_ascii=True))
        return

    print(f"Latest technical date: {latest_date}")
    print(f"Technical docs with crossed_resistance: {len(technical_hits)}")
    print(f"Breakout rows within support distance <= {args.support_distance_lte}: {len(breakout_rows)}")
    print(f"Fundamental matches: {len(fundamental_hits)}")
    print(f"Industry peer fundamentals scanned: {len(peer_fundamental_hits)}")
    print()
    print(render_table(enriched_rows, DEFAULT_OUTPUT_COLUMNS))
    if args.show_queries:
        print()
        print("Technical query:")
        print(json.dumps(technical_body, indent=2, ensure_ascii=True))
        print()
        print("Fundamental query:")
        print(json.dumps(fundamental_body or {}, indent=2, ensure_ascii=True))
        print()
        print("Live index query:")
        print(json.dumps(live_index_body or {}, indent=2, ensure_ascii=True))
        print()
        print("All stock snapshot query:")
        print(json.dumps(all_stock_snapshot_body or {}, indent=2, ensure_ascii=True))
        print()
        print("Industry fundamental query:")
        print(json.dumps(industry_fundamental_body or {}, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
