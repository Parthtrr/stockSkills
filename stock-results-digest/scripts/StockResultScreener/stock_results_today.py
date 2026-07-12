#!/usr/bin/env python3
"""Show Moneycontrol calendar status and optionally write Screener-backed result digests."""

from __future__ import annotations

import argparse
import html
import json
import re
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib import parse
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/135.0.0.0 Safari/537.36"
)
MONEYCONTROL_ROOT_URL = "https://www.moneycontrol.com"
MONEYCONTROL_RESULTS_URL = f"{MONEYCONTROL_ROOT_URL}/markets/earnings/results-calendar/"
MONEYCONTROL_EARNINGS_API_URL = "https://api.moneycontrol.com/mcapi/v1/earnings/get-earnings-data"
MONEYCONTROL_EARNINGS_NEWS_API_URL = f"{MONEYCONTROL_ROOT_URL}/newsapi/mc_news.php"
SCREENER_ROOT_URL = "https://www.screener.in"
SCREENER_REQUEST_DELAY_SEC = 6.0
_LAST_SCREENER_REQUEST_COMPLETED_AT: float | None = None

DECLARED_UPDATE_KEYWORDS = (
    "result",
    "results",
    "net profit",
    "net loss",
    "net sales",
    "revenue",
    "ebitda",
    "earnings",
    "standalone",
    "consolidated",
    "dividend announced",
    "dividend declared",
)
EXCLUDED_UPDATE_KEYWORDS = (
    "preview",
    "estimate",
    "estimates",
    "poll",
    "analysis",
    "what to expect",
)
TRAILING_COMPANY_WORDS = {
    "company",
    "companies",
    "co",
    "co.",
    "corporation",
    "corp",
    "corp.",
    "limited",
    "ltd",
    "ltd.",
}
QUARTER_LABEL_RE = re.compile(r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[-' ]?\d{2}$")
VALUE_RE = re.compile(r"^\(?-?\d[\d,]*(?:\.\d+)?\)?%?$|^--$")


@dataclass
class ExpectedResult:
    symbol: str
    company_name: str
    purpose: str
    meeting_date: str
    sc_id: str | None = None
    stock_url: str | None = None
    declared: bool = False
    declared_at: str | None = None
    matched_subject: str | None = None
    matched_source: str | None = None
    matched_update_id: str | None = None
    matched_posturl: str | None = None


@dataclass
class ParsedMetric:
    name: str
    current: str
    previous: str
    yoy: str
    qoq_change: str | None
    yoy_change: str | None


@dataclass
class ParsedQuarterlyResult:
    source_kind: str
    source_url: str | None
    source_note: str | None
    result_type: str | None
    unit: str | None
    current_label: str | None
    previous_label: str | None
    yoy_label: str | None
    narrative_lines: list[str]
    metrics: list[ParsedMetric]
    raw_lines: list[str]


@dataclass
class ScreenerQuarterStatus:
    declared: bool
    parsed: ParsedQuarterlyResult | None
    source_url: str | None
    note: str | None
    latest_label: str | None
    expected_label: str | None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Show which companies are scheduled to report on Moneycontrol's "
            "results calendar, whether the expected quarter is visible on "
            "Screener.in, and "
            "write per-company result summaries."
        )
    )
    parser.set_defaults(write_files=True)
    parser.add_argument(
        "--date",
        help="Optional YYYY-MM-DD override. Default: today in Asia/Kolkata.",
    )
    parser.add_argument(
        "--output",
        choices=["table", "json"],
        default="table",
        help="Render a human-readable table or JSON.",
    )
    parser.add_argument(
        "--write-files",
        dest="write_files",
        action="store_true",
        help=(
            "Write per-company Markdown result files under "
            "results/YYYY-MM-DD inside --base-dir. Default: enabled."
        ),
    )
    parser.add_argument(
        "--no-write-files",
        dest="write_files",
        action="store_false",
        help="Skip creating the daily results folder and Markdown files.",
    )
    parser.add_argument(
        "--base-dir",
        help="Base directory for generated results folders. Default: the script directory.",
    )
    parser.add_argument(
        "--timeout-ms",
        type=int,
        default=45000,
        help="Per-request timeout in milliseconds.",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Print fetch, pagination, and file-generation diagnostics to stderr.",
    )
    return parser.parse_args()


def resolve_target_date(raw: str | None) -> date:
    if not raw:
        return datetime.now(IST).date()
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError as exc:
        raise SystemExit(f"--date must be in YYYY-MM-DD format: {exc}") from exc


def resolve_base_dir(raw: str | None) -> Path:
    if raw:
        return Path(raw).expanduser().resolve()
    return Path(__file__).resolve().parent


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        parts = [clean_text(item) for item in value]
        return " ".join(part for part in parts if part)
    return re.sub(r"\s+", " ", str(value)).strip()


def clip(value: str | None, width: int) -> str:
    text = clean_text(value)
    if len(text) <= width:
        return text
    return text[: width - 3] + "..."


def normalize_match_text(value: Any) -> str:
    text = clean_text(value).lower()
    text = text.replace("&amp;", " and ").replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", "", text)
    return text


def canonical_metric_key(value: str) -> str:
    text = html.unescape(clean_text(value)).lower()
    text = text.replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", "", text)


def strip_trailing_company_words(value: str) -> str:
    tokens = re.sub(r"[^A-Za-z0-9&.]+", " ", clean_text(value)).split()
    while tokens and tokens[-1].lower() in TRAILING_COMPANY_WORDS:
        tokens.pop()
    return " ".join(tokens)


def company_name_variants(row: dict[str, Any]) -> list[str]:
    raw_variants = [
        clean_text(row.get("stockName")),
        strip_trailing_company_words(clean_text(row.get("stockName"))),
        clean_text(row.get("stockShortName")),
    ]
    seen: set[str] = set()
    variants: list[str] = []
    for item in raw_variants:
        normalized = normalize_match_text(item)
        if len(normalized) >= 4 and normalized not in seen:
            variants.append(normalized)
            seen.add(normalized)
    return variants


def short_aliases(row: dict[str, Any]) -> list[str]:
    aliases: list[str] = []
    raw_aliases = [clean_text(row.get("stockShortName"))]
    for item in raw_aliases:
        candidate = item.strip()
        if not candidate:
            continue
        if 2 <= len(candidate) <= 5 and re.fullmatch(r"[A-Z0-9]+", candidate):
            aliases.append(candidate)
    return aliases


def format_moneycontrol_timestamp(raw: Any) -> str | None:
    text = clean_text(raw)
    if not text:
        return None
    for fmt in ("%Y%m%d%H%M%S", "%Y%m%d%H%M"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d %H:%M")
        except ValueError:
            continue
    return text


def curl_get(url: str, *, timeout_sec: float, debug: bool) -> str:
    cmd = ["curl", "-fsSL", "--compressed", "-A", USER_AGENT, url]
    if debug:
        print(f"[debug] curl GET {url}", file=sys.stderr)

    try:
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True,
            timeout=timeout_sec,
        )
    except FileNotFoundError as exc:
        raise SystemExit("curl is required to run this script.") from exc
    except subprocess.TimeoutExpired as exc:
        raise SystemExit(f"Timed out while fetching {url}") from exc
    except subprocess.CalledProcessError as exc:
        detail = clean_text(exc.stderr or exc.stdout) or "unknown curl error"
        raise SystemExit(f"curl failed for {url}: {detail}") from exc

    return completed.stdout


def try_curl_get(url: str, *, timeout_sec: float, debug: bool) -> str | None:
    cmd = ["curl", "-fsSL", "--compressed", "-A", USER_AGENT, url]
    if debug:
        print(f"[debug] curl GET {url}", file=sys.stderr)

    try:
        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True,
            timeout=timeout_sec,
        )
    except FileNotFoundError as exc:
        raise SystemExit("curl is required to run this script.") from exc
    except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
        return None

    return completed.stdout


def wait_for_screener_slot(*, debug: bool) -> None:
    global _LAST_SCREENER_REQUEST_COMPLETED_AT

    if _LAST_SCREENER_REQUEST_COMPLETED_AT is None:
        return

    remaining = SCREENER_REQUEST_DELAY_SEC - (
        time.monotonic() - _LAST_SCREENER_REQUEST_COMPLETED_AT
    )
    if remaining <= 0:
        return

    if debug:
        print(f"[debug] waiting {remaining:.2f}s before next Screener request", file=sys.stderr)
    time.sleep(remaining)


def screener_curl_get(url: str, *, timeout_sec: float, debug: bool) -> str | None:
    global _LAST_SCREENER_REQUEST_COMPLETED_AT

    wait_for_screener_slot(debug=debug)
    try:
        return try_curl_get(url, timeout_sec=timeout_sec, debug=debug)
    finally:
        _LAST_SCREENER_REQUEST_COMPLETED_AT = time.monotonic()


def extract_next_data(html_text: str) -> dict[str, Any]:
    match = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        html_text,
        flags=re.DOTALL,
    )
    if not match:
        raise SystemExit("Could not find Moneycontrol page data (__NEXT_DATA__).")

    try:
        return json.loads(match.group(1))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Could not decode Moneycontrol page data: {exc}") from exc


def fetch_moneycontrol_result_calendar(
    args: argparse.Namespace,
    target_date: date,
) -> dict[str, Any]:
    timeout_sec = max(args.timeout_ms / 1000, 10)
    params = parse.urlencode(
        {
            "activeDate": target_date.isoformat(),
            "id": "All",
            "name": "All",
        }
    )
    html_text = curl_get(
        f"{MONEYCONTROL_RESULTS_URL}?{params}",
        timeout_sec=timeout_sec,
        debug=args.debug,
    )
    next_data = extract_next_data(html_text)
    page_props = next_data.get("props", {}).get("pageProps", {})
    result_calendar_data = page_props.get("resultCalendarData")
    if not isinstance(result_calendar_data, dict):
        raise SystemExit("Moneycontrol page did not return resultCalendarData.")
    return result_calendar_data


def expected_count_for_date(
    result_calendar_data: dict[str, Any],
    target_date: date,
) -> int | None:
    target_text = target_date.isoformat()
    date_strip = result_calendar_data.get("dateStripData", {})
    for row in date_strip.get("list", []):
        if not isinstance(row, list) or len(row) < 3:
            continue
        if clean_text(row[2]) != target_text:
            continue
        try:
            return int(clean_text(row[1]))
        except ValueError:
            return None
    return None


def fetch_moneycontrol_calendar_page(
    args: argparse.Namespace,
    target_date: date,
    *,
    page: int,
    sort_by: str,
    seq: str,
) -> dict[str, Any]:
    timeout_sec = max(args.timeout_ms / 1000, 10)
    params = parse.urlencode(
        {
            "indexId": "All",
            "page": page,
            "startDate": target_date.isoformat(),
            "endDate": target_date.isoformat(),
            "sector": "",
            "limit": 20,
            "sortBy": sort_by,
            "search": "",
            "seq": seq,
        }
    )
    raw = curl_get(
        f"{MONEYCONTROL_EARNINGS_API_URL}?{params}",
        timeout_sec=timeout_sec,
        debug=args.debug,
    )

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Could not decode Moneycontrol earnings API response: {exc}") from exc

    if payload.get("success") != 1:
        raise SystemExit(
            f"Moneycontrol earnings API returned success={payload.get('success')} for page {page}."
        )

    data = payload.get("data")
    if not isinstance(data, dict):
        raise SystemExit(f"Moneycontrol earnings API returned malformed data for page {page}.")

    rows = data.get("list", [])
    if not isinstance(rows, list):
        raise SystemExit(f"Moneycontrol earnings API returned malformed list for page {page}.")

    return data


def fetch_all_moneycontrol_calendar_rows(
    args: argparse.Namespace,
    target_date: date,
    result_calendar_data: dict[str, Any],
) -> list[dict[str, Any]]:
    expected_count = expected_count_for_date(result_calendar_data, target_date)
    sort_by = clean_text(result_calendar_data.get("selectedSort")) or "marketcap"
    seq = clean_text(result_calendar_data.get("seq")) or "desc"

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    page = 1

    while True:
        data = fetch_moneycontrol_calendar_page(
            args,
            target_date,
            page=page,
            sort_by=sort_by,
            seq=seq,
        )
        batch = data.get("list", [])

        if args.debug:
            print(f"[debug] fetched page={page} rows={len(batch)}", file=sys.stderr)

        if not batch:
            break

        for row in batch:
            if not isinstance(row, dict):
                continue
            unique_key = (
                clean_text(row.get("scId"))
                or clean_text(row.get("stockUrl"))
                or clean_text(row.get("stockName"))
            )
            if unique_key and unique_key in seen:
                continue
            if unique_key:
                seen.add(unique_key)
            rows.append(row)

        if expected_count is not None and len(rows) >= expected_count:
            return rows[:expected_count]

        if len(batch) < 20:
            break

        page += 1
        if page > 25:
            raise SystemExit("Moneycontrol pagination exceeded the safety limit.")

    return rows


def iter_update_items(raw_updates: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for value in raw_updates.values():
        if isinstance(value, dict):
            items.append(value)
    return items


def update_plain_text(update: dict[str, Any]) -> str:
    parts = [
        clean_text(update.get("headline")),
        clean_text(update.get("heading")),
        clean_text(update.get("tags")),
        clean_text(update.get("stags")),
    ]
    return " ".join(part for part in parts if part)


def looks_like_declared_update(update: dict[str, Any]) -> bool:
    text = update_plain_text(update).lower().replace("&amp;", "&")
    if not any(keyword in text for keyword in DECLARED_UPDATE_KEYWORDS):
        return False

    if any(keyword in text for keyword in EXCLUDED_UPDATE_KEYWORDS):
        strong_signals = ("net profit", "net loss", "net sales", "ebitda", "revenue")
        if not any(keyword in text for keyword in strong_signals):
            return False

    return True


def best_moneycontrol_update_match(
    row: dict[str, Any],
    raw_updates: dict[str, Any],
) -> dict[str, Any] | None:
    variants = company_name_variants(row)
    aliases = short_aliases(row)
    normalized_stock_name = normalize_match_text(row.get("stockName"))
    sc_id = clean_text(row.get("scId")).upper()

    best_update: dict[str, Any] | None = None
    best_score = 0

    for update in iter_update_items(raw_updates):
        if not looks_like_declared_update(update):
            continue

        headline = clean_text(update.get("headline") or update.get("heading"))
        tags = " ".join(
            part for part in (clean_text(update.get("tags")), clean_text(update.get("stags"))) if part
        )
        headline_plain = headline.lower().replace("&amp;", "&")
        tags_plain = tags.lower().replace("&amp;", "&")
        searchable = normalize_match_text(update_plain_text(update))
        headline_norm = normalize_match_text(headline)
        tags_norm = normalize_match_text(tags)
        if not searchable:
            continue

        score = 0
        if sc_id and clean_text(update.get("related_scid")).upper() == sc_id:
            score += 16

        for alias in aliases:
            alias_pattern = r"\b{}\b".format(re.escape(alias.lower()))
            if re.search(alias_pattern, headline_plain):
                score = max(score, 13)
            elif re.search(alias_pattern, tags_plain):
                score = max(score, 9)

        for variant in variants:
            if variant in headline_norm:
                score = max(score, 14 if variant == normalized_stock_name else 12)
            elif variant in tags_norm:
                score = max(score, 10 if variant == normalized_stock_name else 8)
            elif variant in searchable:
                score = max(score, 7 if variant == normalized_stock_name else 6)

        if score == 0:
            continue

        headline_lower = headline.lower()
        if any(keyword in headline_lower for keyword in ("q1", "q2", "q3", "q4", "result", "earnings")):
            score += 1

        if score > best_score:
            best_score = score
            best_update = update

    return best_update


def build_results_from_calendar_and_screener(
    args: argparse.Namespace,
    rows: list[dict[str, Any]],
    target_date: date,
) -> list[ExpectedResult]:
    results: list[ExpectedResult] = []

    for row in rows:
        symbol = (
            clean_text(row.get("stockShortName"))
            or clean_text(row.get("scId"))
            or clean_text(row.get("stockName"))
        )
        result = ExpectedResult(
            symbol=symbol,
            company_name=clean_text(row.get("stockName")) or symbol,
            purpose=clean_text(row.get("resultType")) or "Results",
            meeting_date=target_date.isoformat(),
            sc_id=clean_text(row.get("scId")) or None,
            stock_url=clean_text(row.get("stockUrl")) or None,
        )

        snapshot = fetch_moneycontrol_quarterly_page_snapshot(args, result)
        screener_status = fetch_screener_quarterly_results(args, result, snapshot)
        if screener_status.declared:
            result.declared = True
            result.matched_subject = (
                f"Screener quarter visible: {screener_status.latest_label or screener_status.expected_label or result.purpose}"
            )
            result.matched_source = screener_status.note
            result.matched_posturl = screener_status.source_url

        if args.debug:
            status = "declared" if result.declared else "pending"
            latest_label = screener_status.latest_label or "n/a"
            expected_label = screener_status.expected_label or "n/a"
            print(
                f"[debug] screener {result.symbol}: {status} latest={latest_label} expected={expected_label}",
                file=sys.stderr,
            )

        results.append(result)

    return results


def render_table(rows: list[ExpectedResult]) -> str:
    if not rows:
        return "No companies were found on Moneycontrol's results calendar for the requested day."

    columns = [
        ("symbol", "Symbol", 18),
        ("company_name", "Company", 32),
        ("purpose", "Result Type", 18),
        ("declared", "Declared", 8),
        ("declared_at", "Declared At", 16),
        ("matched_subject", "Matched Update", 64),
    ]

    rendered_rows = []
    for row in rows:
        rendered_rows.append(
            {
                "symbol": clip(row.symbol, 18),
                "company_name": clip(row.company_name, 32),
                "purpose": clip(row.purpose, 18),
                "declared": "yes" if row.declared else "no",
                "declared_at": clip(row.declared_at or "-", 16),
                "matched_subject": clip(row.matched_subject or "-", 64),
            }
        )

    widths = {
        key: min(max(len(label), *(len(item[key]) for item in rendered_rows)), max_width)
        for key, label, max_width in columns
    }

    def row_text(values: dict[str, str]) -> str:
        return " | ".join(clip(values[key], widths[key]).ljust(widths[key]) for key, _, _ in columns)

    header = row_text({key: label for key, label, _ in columns})
    separator = "-+-".join("-" * widths[key] for key, _, _ in columns)
    body = [row_text(item) for item in rendered_rows]
    return "\n".join([header, separator, *body])


def moneycontrol_timestamp_date(raw: Any) -> date | None:
    text = clean_text(raw)
    if not text:
        return None
    for fmt in ("%Y%m%d%H%M%S", "%Y%m%d%H%M", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def normalize_article_lines(value: Any) -> list[str]:
    text = html.unescape(str(value or ""))
    text = text.replace("\xa0", " ")
    text = text.replace("\r", "\n")
    lines: list[str] = []
    for raw_line in text.split("\n"):
        line = re.sub(r"\s+", " ", raw_line).strip()
        if line:
            lines.append(line)
    return lines


def html_fragment_to_text(fragment: str) -> str:
    text = re.sub(r"<br\s*/?>", " ", fragment, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text, flags=re.DOTALL)
    text = html.unescape(text).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def find_quarter_triplet_start(lines: list[str]) -> int | None:
    for index in range(len(lines) - 2):
        if (
            QUARTER_LABEL_RE.fullmatch(lines[index])
            and QUARTER_LABEL_RE.fullmatch(lines[index + 1])
            and QUARTER_LABEL_RE.fullmatch(lines[index + 2])
        ):
            return index
    return None


def looks_like_table_value(value: str) -> bool:
    return bool(VALUE_RE.fullmatch(value.strip()))


def parse_number(value: str | None) -> float | None:
    text = clean_text(value)
    if not text or text == "--":
        return None
    text = text.replace(",", "").rstrip("%")
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    try:
        return float(text)
    except ValueError:
        return None


def format_numeric_output(value: Any) -> str | None:
    parsed_value = parse_number(clean_text(value))
    if parsed_value is None:
        text = clean_text(value)
        return text or None
    return f"{parsed_value:,.2f}"


def format_percent_change(current: str | None, baseline: str | None) -> str | None:
    current_value = parse_number(current)
    baseline_value = parse_number(baseline)
    if current_value is None or baseline_value in (None, 0):
        return None
    change = ((current_value - baseline_value) / abs(baseline_value)) * 100
    return f"{change:+.2f}%"


def format_percent_label(value: Any) -> str | None:
    parsed_value = parse_number(clean_text(value))
    if parsed_value is None:
        return None
    return f"{parsed_value:+.2f}%"


def reverse_calculate_baseline(current: Any, change_pct: Any) -> str | None:
    current_value = parse_number(clean_text(current))
    change_value = parse_number(clean_text(change_pct))
    if current_value is None or change_value is None:
        return None
    denominator = 1 + change_value / 100
    if abs(denominator) < 1e-9:
        return None
    baseline = current_value / denominator
    return f"{baseline:,.2f}"


def detect_result_type(lines: list[str]) -> str | None:
    for line in lines:
        line_lower = line.lower()
        if "standalone quarterly results" in line_lower or "reported standalone quarterly" in line_lower:
            return "Standalone"
        if "consolidated quarterly results" in line_lower or "reported consolidated quarterly" in line_lower:
            return "Consolidated"
    return None


def detect_unit(lines: list[str]) -> str | None:
    for line in lines:
        match = re.search(r"\bin\s+(rs\.?\s*(?:cr\.?|crore|lakh|lakhs))\b", line, flags=re.IGNORECASE)
        if match:
            return clean_text(match.group(1)).replace("crore", "Cr.").replace("Crore", "Cr.")
    return None


def should_track_section_heading(value: str) -> bool:
    line = clean_text(value)
    if not line or looks_like_table_value(line) or QUARTER_LABEL_RE.fullmatch(line):
        return False
    line_lower = line.lower()
    if line_lower.startswith("source :") or "quarterly results" in line_lower:
        return False
    return len(line) <= 48


def dedupe_metric_name(name: str, section: str | None, seen: dict[str, int]) -> str:
    base_name = clean_text(name)
    key = canonical_metric_key(base_name)
    count = seen.get(key, 0)
    seen[key] = count + 1
    if count == 0:
        return base_name
    if section:
        return f"{base_name} [{section}]"
    return f"{base_name} ({count + 1})"


def has_detailed_metric_table(parsed: ParsedQuarterlyResult | None) -> bool:
    return bool(parsed and len(parsed.metrics) >= 4)


def parse_quarterly_result_body(
    body: Any,
    *,
    source_url: str | None = None,
    source_note: str | None = None,
) -> ParsedQuarterlyResult | None:
    lines = normalize_article_lines(body)
    if not lines:
        return None

    quarter_start = find_quarter_triplet_start(lines)
    intro_slice = lines[:quarter_start] if quarter_start is not None else lines
    narrative_lines = [
        line
        for line in intro_slice
        if any(
            keyword in line.lower()
            for keyword in ("net sales", "revenue", "profit", "eps", "ebitda", "dividend", "income")
        )
    ][:8]

    if quarter_start is None:
        return ParsedQuarterlyResult(
            source_kind="detailed_result_article",
            source_url=source_url,
            source_note=source_note or "Parsed from the matched Moneycontrol earnings article.",
            result_type=detect_result_type(intro_slice),
            unit=detect_unit(intro_slice),
            current_label=None,
            previous_label=None,
            yoy_label=None,
            narrative_lines=narrative_lines,
            metrics=[],
            raw_lines=lines,
        )

    current_label, previous_label, yoy_label = lines[quarter_start : quarter_start + 3]
    metrics: list[ParsedMetric] = []
    seen_names: dict[str, int] = {}
    current_section: str | None = None
    index = quarter_start + 3

    while index < len(lines):
        line = lines[index]
        if line.lower().startswith("source :"):
            break

        if index + 3 < len(lines) and all(looks_like_table_value(lines[index + offset]) for offset in (1, 2, 3)):
            metric_name = dedupe_metric_name(line, current_section, seen_names)
            current_value = lines[index + 1]
            previous_value = lines[index + 2]
            yoy_value = lines[index + 3]
            metrics.append(
                ParsedMetric(
                    name=metric_name,
                    current=current_value,
                    previous=previous_value,
                    yoy=yoy_value,
                    qoq_change=format_percent_change(current_value, previous_value),
                    yoy_change=format_percent_change(current_value, yoy_value),
                )
            )
            index += 4
            continue

        if should_track_section_heading(line):
            current_section = line

        index += 1

    return ParsedQuarterlyResult(
        source_kind="detailed_result_article",
        source_url=source_url,
        source_note=source_note or "Parsed from the matched Moneycontrol earnings article.",
        result_type=detect_result_type(intro_slice),
        unit=detect_unit(intro_slice),
        current_label=current_label,
        previous_label=previous_label,
        yoy_label=yoy_label,
        narrative_lines=narrative_lines,
        metrics=metrics,
        raw_lines=lines,
    )


def build_quarterly_results_page_url(stock_url: str | None) -> str | None:
    stock_url_text = clean_text(stock_url)
    match = re.search(
        r"/stockpricequote/[^/]+/(?P<slug>[^/?#]+)/(?P<code>[^/?#]+)",
        stock_url_text,
    )
    if not match:
        return None
    slug = clean_text(match.group("slug")).strip("/")
    code = clean_text(match.group("code")).strip("/").lower()
    if not slug or not code:
        return None
    return f"{MONEYCONTROL_ROOT_URL}/markets/financials/quarterly-results/{slug}-{code}/"


def merge_notes(primary: str | None, secondary: str | None) -> str | None:
    if primary and secondary:
        return f"{primary} {secondary}"
    return primary or secondary


def fetch_moneycontrol_quarterly_page_snapshot(
    args: argparse.Namespace,
    result: ExpectedResult,
) -> tuple[str, dict[str, Any]] | None:
    page_url = build_quarterly_results_page_url(result.stock_url)
    if not page_url:
        return None

    timeout_sec = max(args.timeout_ms / 1000, 10)
    html_text = curl_get(page_url, timeout_sec=timeout_sec, debug=args.debug)
    next_data = extract_next_data(html_text)
    page_data = next_data.get("props", {}).get("pageProps", {}).get("data")
    if not isinstance(page_data, dict):
        return None
    return page_url, page_data


def fetch_related_news_articles(
    args: argparse.Namespace,
    sc_id: str,
    *,
    earnings_only: bool = False,
    start: int = 0,
    limit: int = 12,
) -> list[dict[str, Any]]:
    timeout_sec = max(args.timeout_ms / 1000, 10)
    query = f'related_scid:"{sc_id}"'
    if earnings_only:
        query = f'categories_slug:"business" AND sub_category_slug:"earnings" AND {query}'
    params = parse.urlencode(
        {
            "query": query,
            "start": start,
            "limit": limit,
        }
    )
    raw = curl_get(
        f"{MONEYCONTROL_EARNINGS_NEWS_API_URL}?{params}",
        timeout_sec=timeout_sec,
        debug=args.debug,
    )
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"Could not decode Moneycontrol earnings news response: {exc}") from exc

    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        return iter_update_items(payload)
    return []


def fetch_quarterly_results_overview(
    args: argparse.Namespace,
    result: ExpectedResult,
    snapshot: tuple[str, dict[str, Any]] | None = None,
) -> ParsedQuarterlyResult | None:
    snapshot = snapshot or fetch_moneycontrol_quarterly_page_snapshot(args, result)
    if not snapshot:
        return None
    page_url, page_data = snapshot
    performance = page_data.get("performance", {})
    overview = performance.get("overview", {})
    if not isinstance(overview, dict) or not overview:
        return None

    earnings_dates = performance.get("earningsDates", {})
    last_earnings = earnings_dates.get("last_ear", {}) if isinstance(earnings_dates, dict) else {}
    current_label = clean_text(last_earnings.get("quater")) or "Current Quarter"
    result_type = clean_text(last_earnings.get("quater")) or result.purpose
    source_note = (
        "Detailed quarter table was not available in the matched earnings article, "
        "so these metrics were pulled from Moneycontrol's quarterly-results overview page."
    )

    metrics: list[ParsedMetric] = []
    raw_lines = [source_note, f"Quarterly overview page: {page_url}"]
    for label, key in (
        ("Revenue", "revenue"),
        ("Gross Profit", "gross_profit"),
        ("Net Profit", "net_profit"),
    ):
        item = overview.get(key)
        if not isinstance(item, dict):
            continue
        current_value = format_numeric_output(item.get("value")) or "n/a"
        qoq_change = format_percent_label(item.get("qoq"))
        yoy_change = format_percent_label(item.get("yoy"))
        previous_value = reverse_calculate_baseline(item.get("value"), item.get("qoq")) or "n/a"
        yoy_value = reverse_calculate_baseline(item.get("value"), item.get("yoy")) or "n/a"
        metrics.append(
            ParsedMetric(
                name=label,
                current=current_value,
                previous=previous_value,
                yoy=yoy_value,
                qoq_change=qoq_change,
                yoy_change=yoy_change,
            )
        )
        raw_lines.append(
            f"{label}: current {current_value}, prev quarter {previous_value}, "
            f"YoY quarter {yoy_value}, QoQ {qoq_change or 'n/a'}, YoY {yoy_change or 'n/a'}"
        )

    if not metrics:
        return None

    return ParsedQuarterlyResult(
        source_kind="quarterly_overview",
        source_url=page_url,
        source_note=source_note,
        result_type=result_type,
        unit="Rs. Cr.",
        current_label=current_label,
        previous_label="Prev Quarter",
        yoy_label="YoY Quarter",
        narrative_lines=[source_note],
        metrics=metrics,
        raw_lines=raw_lines,
    )


def expected_quarter_end_date(result_type: str | None, meeting_date: str | None) -> str | None:
    result_text = clean_text(result_type)
    match = re.search(r"Q([1-4])\s*FY(\d{2,4})-(\d{2,4})", result_text, flags=re.IGNORECASE)
    if match:
        quarter = int(match.group(1))
        start_year = int(match.group(2))
        end_year = int(match.group(3))
        if start_year < 100:
            start_year += 2000
        if end_year < 100:
            end_year += 2000
        if quarter == 1:
            return date(start_year, 6, 30).isoformat()
        if quarter == 2:
            return date(start_year, 9, 30).isoformat()
        if quarter == 3:
            return date(start_year, 12, 31).isoformat()
        return date(end_year, 3, 31).isoformat()

    meeting_text = clean_text(meeting_date)
    if not meeting_text:
        return None
    try:
        meeting = datetime.strptime(meeting_text, "%Y-%m-%d").date()
    except ValueError:
        return None

    if meeting.month <= 3:
        return date(meeting.year - 1, 12, 31).isoformat()
    if meeting.month <= 6:
        return date(meeting.year, 3, 31).isoformat()
    if meeting.month <= 9:
        return date(meeting.year, 6, 30).isoformat()
    return date(meeting.year, 9, 30).isoformat()


def format_quarter_date_key(date_key: str | None) -> str | None:
    text = clean_text(date_key)
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").strftime("%b %Y")
    except ValueError:
        return text


def build_screener_candidate_urls(page_data: dict[str, Any]) -> list[tuple[str, str]]:
    stock_info = page_data.get("stockInfo", {})
    if not isinstance(stock_info, dict):
        return []

    codes: list[str] = []
    for key in ("NSEID", "BSECODE", "BSEID", "SC_CODE", "sc_code"):
        code = clean_text(stock_info.get(key))
        if code and code not in codes:
            codes.append(code)

    candidates: list[tuple[str, str]] = []
    for code in codes:
        normalized = code.strip().upper()
        if not normalized:
            continue
        candidates.append((f"{SCREENER_ROOT_URL}/company/{normalized}/consolidated/", "Consolidated"))
        candidates.append((f"{SCREENER_ROOT_URL}/company/{normalized}/", "Standalone"))
    return candidates


def parse_screener_quarterly_result_page(
    html_text: str,
    *,
    source_url: str,
    view_label: str,
    expected_date_key_value: str | None,
    result_type: str | None,
) -> tuple[ParsedQuarterlyResult | None, str | None, str | None]:
    section_start = html_text.find('<section id="quarters"')
    if section_start == -1:
        return None, None, None

    section_end = html_text.find('<section id="profit-loss"', section_start)
    if section_end == -1:
        section_end = html_text.find("</section>", section_start)
    section_html = html_text[section_start:section_end] if section_end != -1 else html_text[section_start:]

    sub_match = re.search(r'<p class="sub"[^>]*>(.*?)</p>', section_html, flags=re.DOTALL)
    sub_text = html_fragment_to_text(sub_match.group(1)) if sub_match else ""
    unit = "Rs. Cr." if "rs. crores" in sub_text.lower() else None

    table_match = re.search(
        r'<div class="responsive-holder fill-card-width" data-result-table>\s*(<table.*?</table>)',
        section_html,
        flags=re.DOTALL,
    )
    if not table_match:
        return None, None, None
    table_html = table_match.group(1)

    headers = [
        (clean_text(date_key), html_fragment_to_text(label_html))
        for date_key, label_html in re.findall(
            r'<th[^>]*data-date-key="([^"]+)"[^>]*>(.*?)</th>',
            table_html,
            flags=re.DOTALL,
        )
    ]
    if len(headers) < 2:
        return None, None, None

    latest_date_key, latest_label = headers[-1]
    if expected_date_key_value and latest_date_key != expected_date_key_value:
        return None, latest_date_key, latest_label

    previous_label = headers[-2][1] if len(headers) >= 2 else None
    yoy_label = headers[-5][1] if len(headers) >= 5 else None

    tbody_match = re.search(r"<tbody>(.*?)</tbody>", table_html, flags=re.DOTALL)
    if not tbody_match:
        return None, latest_date_key, latest_label
    tbody_html = tbody_match.group(1)

    metrics: list[ParsedMetric] = []
    for row_html in re.findall(r"<tr[^>]*>(.*?)</tr>", tbody_html, flags=re.DOTALL):
        cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row_html, flags=re.DOTALL)
        if len(cells) < 3:
            continue

        row_name = html_fragment_to_text(cells[0])
        row_name = re.sub(r"\s*\+\s*$", "", row_name).strip()
        if not row_name or row_name.lower() == "raw pdf":
            continue

        values = [html_fragment_to_text(cell) for cell in cells[1:]]
        if len(values) < len(headers):
            continue

        current_value = values[-1]
        previous_value = values[-2] if len(values) >= 2 else ""
        yoy_value = values[-5] if len(values) >= 5 else ""
        metrics.append(
            ParsedMetric(
                name=row_name,
                current=current_value or "--",
                previous=previous_value or "--",
                yoy=yoy_value or "--",
                qoq_change=format_percent_change(current_value, previous_value),
                yoy_change=format_percent_change(current_value, yoy_value),
            )
        )

    if not metrics:
        return None, latest_date_key, latest_label

    source_note = (
        f"Latest quarter is visible on Screener.in's {view_label.lower()} Quarterly Results table, "
        "so these metrics were pulled from Screener.in."
    )
    raw_lines = [
        source_note,
        f"Screener page: {source_url}",
        f"Latest visible quarter: {latest_label}",
    ]
    for metric in metrics[:8]:
        raw_lines.append(
            f"{metric.name}: current {metric.current}, prev quarter {metric.previous}, "
            f"YoY quarter {metric.yoy}, QoQ {metric.qoq_change or 'n/a'}, YoY {metric.yoy_change or 'n/a'}"
        )

    return (
        ParsedQuarterlyResult(
            source_kind="screener_quarterly_results",
            source_url=source_url,
            source_note=source_note,
            result_type=result_type,
            unit=unit,
            current_label=latest_label,
            previous_label=previous_label,
            yoy_label=yoy_label,
            narrative_lines=[source_note],
            metrics=metrics,
            raw_lines=raw_lines,
        ),
        latest_date_key,
        latest_label,
    )


def fetch_screener_quarterly_results(
    args: argparse.Namespace,
    result: ExpectedResult,
    snapshot: tuple[str, dict[str, Any]] | None,
) -> ScreenerQuarterStatus:
    expected_date_key_value = expected_quarter_end_date(result.purpose, result.meeting_date)
    expected_label = format_quarter_date_key(expected_date_key_value)

    if not snapshot:
        return ScreenerQuarterStatus(
            declared=False,
            parsed=None,
            source_url=None,
            note="Screener.in check could not run because no company symbol could be resolved.",
            latest_label=None,
            expected_label=expected_label,
        )

    _, page_data = snapshot
    candidates = build_screener_candidate_urls(page_data)
    if not candidates:
        return ScreenerQuarterStatus(
            declared=False,
            parsed=None,
            source_url=None,
            note="Screener.in check could not run because no Screener company code could be resolved.",
            latest_label=None,
            expected_label=expected_label,
        )

    timeout_sec = max(args.timeout_ms / 1000, 10)
    latest_seen_label: str | None = None

    for candidate_url, view_label in candidates:
        html_text = screener_curl_get(candidate_url, timeout_sec=timeout_sec, debug=args.debug)
        if not html_text:
            continue

        parsed, latest_date_key, latest_label = parse_screener_quarterly_result_page(
            html_text,
            source_url=candidate_url,
            view_label=view_label,
            expected_date_key_value=expected_date_key_value,
            result_type=result.purpose,
        )
        if latest_label:
            latest_seen_label = latest_label
        if parsed:
            return ScreenerQuarterStatus(
                declared=True,
                parsed=parsed,
                source_url=candidate_url,
                note=f"Latest quarter is visible on Screener.in ({candidate_url}).",
                latest_label=latest_label,
                expected_label=expected_label,
            )
        if latest_date_key and expected_date_key_value and latest_date_key == expected_date_key_value:
            note = (
                f"Latest quarter is visible on Screener.in ({candidate_url}), "
                "but the quarterly table could not be parsed cleanly."
            )
            minimal_parsed = ParsedQuarterlyResult(
                source_kind="screener_quarterly_results",
                source_url=candidate_url,
                source_note=note,
                result_type=result.purpose,
                unit=None,
                current_label=latest_label or expected_label,
                previous_label=None,
                yoy_label=None,
                narrative_lines=[note],
                metrics=[],
                raw_lines=[
                    note,
                    f"Screener page: {candidate_url}",
                    f"Latest visible quarter: {latest_label or expected_label or latest_date_key}",
                ],
            )
            return ScreenerQuarterStatus(
                declared=True,
                parsed=minimal_parsed,
                source_url=candidate_url,
                note=note,
                latest_label=latest_label,
                expected_label=expected_label,
            )

    if expected_label and latest_seen_label:
        return ScreenerQuarterStatus(
            declared=False,
            parsed=None,
            source_url=None,
            note=(
                f"Screener.in was checked, but its latest visible quarter is `{latest_seen_label}` "
                f"instead of the expected `{expected_label}`."
            ),
            latest_label=latest_seen_label,
            expected_label=expected_label,
        )
    if latest_seen_label:
        return ScreenerQuarterStatus(
            declared=False,
            parsed=None,
            source_url=None,
            note=f"Screener.in was checked and its latest visible quarter is `{latest_seen_label}`.",
            latest_label=latest_seen_label,
            expected_label=expected_label,
        )
    return ScreenerQuarterStatus(
        declared=False,
        parsed=None,
        source_url=None,
        note="Screener.in was checked, but the Quarterly Results table was not available.",
        latest_label=None,
        expected_label=expected_label,
    )


def score_candidate_related_article(
    result: ExpectedResult,
    article: dict[str, Any] | None,
    parsed: ParsedQuarterlyResult | None,
) -> int:
    if not article:
        return -1

    headline = clean_text(article.get("headline") or article.get("heading")).lower()
    posturl = clean_text(article.get("posturl")).lower()
    body_text = clean_text(article.get("body")).lower()
    score = 0

    if has_detailed_metric_table(parsed):
        score += 200 + len(parsed.metrics)
    if any(keyword in headline for keyword in ("results", "net profit", "revenue", "net sales", "earnings", "pat")):
        score += 40
    if any(keyword in body_text for keyword in ("net profit", "revenue", "net sales", "quarterly results", "ebitda")):
        score += 20
    if "net sales at rs" in headline:
        score += 30
    if "quarterly results" in body_text:
        score += 10
    if "reported" in body_text and "quarterly numbers" in body_text:
        score += 5
    if "liveblog" in headline or "liveblog" in posturl:
        score -= 60

    company_name = clean_text(result.company_name).lower()
    symbol = clean_text(result.symbol).lower()
    if company_name and company_name in headline:
        score += 10
    if symbol and symbol in headline:
        score += 6

    return score


def resolve_preferred_result_source(
    args: argparse.Namespace,
    result: ExpectedResult,
) -> ParsedQuarterlyResult | None:
    quarterly_snapshot = fetch_moneycontrol_quarterly_page_snapshot(args, result)
    screener_status = fetch_screener_quarterly_results(args, result, quarterly_snapshot)
    return screener_status.parsed


def find_metric(metrics: list[ParsedMetric], aliases: tuple[str, ...]) -> ParsedMetric | None:
    alias_keys = [canonical_metric_key(alias) for alias in aliases]
    for metric in metrics:
        metric_key = canonical_metric_key(metric.name)
        if any(metric_key == alias_key or metric_key.startswith(alias_key) for alias_key in alias_keys):
            return metric
    return None


def highlight_metric_specs() -> list[tuple[str, tuple[str, ...]]]:
    return [
        (
            "Revenue",
            (
                "Revenue",
                "Sales",
                "Total Income From Operations",
                "Net Sales/Income from operations",
                "Revenue from operations",
                "Net Sales",
            ),
        ),
        (
            "Net Profit",
            (
                "Net Profit/(Loss) For the Period",
                "P/L After Tax from Ordinary Activities",
                "Net Profit",
                "Profit After Tax",
                "PAT",
            ),
        ),
        (
            "Expenses",
            (
                "Expenses",
                "Total Expenses",
            ),
        ),
        (
            "EPS",
            (
                "EPS in Rs",
                "Basic EPS",
                "Diluted EPS",
                "Earnings Per Share",
                "EPS",
            ),
        ),
    ]


def select_highlight_metrics(parsed: ParsedQuarterlyResult | None) -> list[tuple[str, ParsedMetric | None]]:
    if parsed is None:
        return [(label, None) for label, _ in highlight_metric_specs()]
    return [(label, find_metric(parsed.metrics, aliases)) for label, aliases in highlight_metric_specs()]


def metric_cell(metric: ParsedMetric | None, attr: str) -> str:
    if metric is None:
        return "n/a"
    text = clean_text(getattr(metric, attr, None))
    return text or "n/a"


def markdown_escape(value: str | None) -> str:
    text = clean_text(value) or "n/a"
    return text.replace("|", "/")


def render_metric_table(
    metrics: list[tuple[str, ParsedMetric]] | list[ParsedMetric],
    *,
    current_label: str | None,
    previous_label: str | None,
    yoy_label: str | None,
) -> str:
    if not metrics:
        return "_No parsed quarterly metric table was available._"

    header_current = current_label or "Current"
    header_previous = previous_label or "Prev Quarter"
    header_yoy = yoy_label or "YoY Quarter"
    rows = [
        f"| Metric | {header_current} | {header_previous} | {header_yoy} | QoQ | YoY |",
        "|---|---:|---:|---:|---:|---:|",
    ]

    for entry in metrics:
        if isinstance(entry, tuple):
            label, metric = entry
        else:
            label, metric = entry.name, entry
        rows.append(
            "| {label} | {current} | {previous} | {yoy} | {qoq} | {yoy_change} |".format(
                label=markdown_escape(label),
                current=markdown_escape(metric.current),
                previous=markdown_escape(metric.previous),
                yoy=markdown_escape(metric.yoy),
                qoq=markdown_escape(metric.qoq_change),
                yoy_change=markdown_escape(metric.yoy_change),
            )
        )

    return "\n".join(rows)


def render_highlight_metric_table(
    metrics: list[tuple[str, ParsedMetric | None]],
    *,
    current_label: str | None,
    previous_label: str | None,
    yoy_label: str | None,
) -> str:
    header_current = current_label or "Current Quarter"
    header_previous = previous_label or "Previous Quarter"
    header_yoy = yoy_label or "Previous Year Same Quarter"
    rows = [
        f"| Metric | {header_current} | {header_previous} | {header_yoy} |",
        "|---|---:|---:|---:|",
    ]

    for label, metric in metrics:
        rows.append(
            "| {label} | {current} | {previous} | {yoy} |".format(
                label=markdown_escape(label),
                current=markdown_escape(metric_cell(metric, "current")),
                previous=markdown_escape(metric_cell(metric, "previous")),
                yoy=markdown_escape(metric_cell(metric, "yoy")),
            )
        )

    return "\n".join(rows)


def full_moneycontrol_url(posturl: str | None) -> str | None:
    if not posturl:
        return None
    if posturl.startswith("http://") or posturl.startswith("https://"):
        return posturl
    return f"{MONEYCONTROL_ROOT_URL}/{posturl.lstrip('/')}"


def extract_quarter_token(value: str | None) -> str:
    match = re.search(r"\bQ([1-4])\b", clean_text(value), flags=re.IGNORECASE)
    if match:
        return f"Q{match.group(1)}"
    return "Results"


def compact_filename_token(value: str | None) -> str:
    tokens = re.findall(r"[A-Za-z0-9]+", clean_text(value))
    if not tokens:
        return "Stock"
    return "".join(tokens)


def image_prompt_lines(
    result: ExpectedResult,
    parsed: ParsedQuarterlyResult | None,
) -> list[str]:
    highlight_metrics = select_highlight_metrics(parsed)
    unit_text = parsed.unit if parsed and parsed.unit else "Rs. Cr."
    current_label = parsed.current_label if parsed and parsed.current_label else "Current quarter"
    previous_label = parsed.previous_label if parsed and parsed.previous_label else "Previous quarter"
    yoy_label = parsed.yoy_label if parsed and parsed.yoy_label else "Previous year same quarter"
    result_type_text = parsed.result_type if parsed and parsed.result_type else result.purpose
    lines = [
        f'Create a premium YouTube Shorts 9:16 vertical financial-results poster for "{result.company_name}".',
        "Use the provided reference image only as composition inspiration. Match the visual hierarchy and premium feel, not the exact text or branding.",
        "Canvas: 1080x1920 portrait, optimized for YouTube Shorts, Instagram Reels, or other vertical video covers.",
        "Visual direction: premium Indian-markets quarterly results poster, bright white-to-light-grey background, subtle business backdrop, deep navy headlines, polished infographic layout, soft shadows, and crisp high-contrast typography.",
        "Top section: use a strong but not oversized company name, a bold QUARTERLY RESULTS banner, and a smaller subtitle line for the reporting type and units.",
        "Keep the company name heading medium-large, not dominating the poster. It should feel premium and readable without taking too much vertical space.",
        "Middle strip: four compact KPI cards for Revenue, Net Profit, Expenses, and EPS. Each card must show QoQ and YoY percentage change.",
        "Lower body: four stacked metric panels, one for Revenue, one for Net Profit, one for Expenses, and one for EPS. In each panel, show three pedestal or tower-style columns for current quarter, previous quarter, and same quarter last year, similar to the reference composition.",
        "Color mapping: Revenue blue, Net Profit green, Expenses orange, EPS purple.",
        "Use a small company logo near the top-left only if a clean recognizable logo is available. Otherwise use a small subtle symbolic logo or brand-style icon related to the company's business. Keep it understated and much smaller than the title.",
        "Leave a clean bottom breathing area with minimal or no text in roughly the bottom 6-10% of the canvas so the design does not feel cramped and platform UI overlays do not collide with the artwork.",
        "Avoid stock charts, candlesticks, people, watermarks, fake numbers, or unnecessary paragraphs.",
        f'Headline text: "{result.company_name}".',
        'Banner text: "QUARTERLY RESULTS".',
        f'Subtitle text: "{result_type_text} figures ({unit_text})".',
        (
            "Quarter labels: "
            f'current = "{current_label}", previous quarter = "{previous_label}", '
            f'same quarter last year = "{yoy_label}".'
        ),
        "Use only these exact metric values:",
    ]

    for label, metric in highlight_metrics:
        lines.append(
            "- {label}: current {current}, previous quarter {previous}, previous year same quarter {yoy}, QoQ {qoq}, YoY {yoy_change}.".format(
                label=label,
                current=metric_cell(metric, "current"),
                previous=metric_cell(metric, "previous"),
                yoy=metric_cell(metric, "yoy"),
                qoq=metric_cell(metric, "qoq_change"),
                yoy_change=metric_cell(metric, "yoy_change"),
            )
        )

    lines.append("For Revenue, Net Profit, and Expenses, display values in the reported unit. For EPS, clearly show Rs/share.")
    lines.append("The final image should feel like the attached reference poster, but fully customized to this company and these exact numbers.")
    return lines


def build_company_markdown(
    result: ExpectedResult,
    update: dict[str, Any] | None,
    parsed: ParsedQuarterlyResult | None,
) -> str:
    article_url = full_moneycontrol_url(clean_text(update.get("posturl")) if update else result.matched_posturl)
    article_body_lines = normalize_article_lines(update.get("body") if update else "")
    if parsed and parsed.source_kind == "detailed_result_article" and parsed.raw_lines:
        body_lines = parsed.raw_lines
    elif article_body_lines:
        body_lines = article_body_lines
    else:
        body_lines = parsed.raw_lines if parsed else []
    highlight_metric_table = render_highlight_metric_table(
        select_highlight_metrics(parsed),
        current_label=parsed.current_label if parsed else None,
        previous_label=parsed.previous_label if parsed else None,
        yoy_label=parsed.yoy_label if parsed else None,
    )
    full_metric_table = render_metric_table(
        parsed.metrics if parsed else [],
        current_label=parsed.current_label if parsed else None,
        previous_label=parsed.previous_label if parsed else None,
        yoy_label=parsed.yoy_label if parsed else None,
    )

    lines = [f"# {result.company_name}", ""]
    lines.append(f"- Symbol: `{result.symbol}`")
    lines.append(f"- Result date: `{result.meeting_date}`")
    lines.append(f"- Result type: `{parsed.result_type if parsed and parsed.result_type else result.purpose}`")
    lines.append(f"- Declared at: `{result.declared_at or 'n/a'}`")
    lines.append(f"- Matched update: {result.matched_subject or 'n/a'}")
    if parsed and parsed.current_label and parsed.previous_label and parsed.yoy_label:
        lines.append(
            "- Quarter labels: "
            f"`{parsed.current_label}` | `{parsed.previous_label}` | `{parsed.yoy_label}`"
        )
    if parsed and parsed.unit:
        lines.append(f"- Reporting unit: `{parsed.unit}`")
    if article_url:
        lines.append(f"- Source page: {article_url}")
    if parsed and parsed.source_url and parsed.source_url != article_url:
        lines.append(f"- Structured data source: {parsed.source_url}")
    if parsed and parsed.source_note:
        lines.append(f"- Parsing note: {parsed.source_note}")

    lines.extend(["", "## Poster Metrics", "", highlight_metric_table, ""])

    if parsed and parsed.narrative_lines:
        lines.extend(["## Result Summary", ""])
        for narrative_line in parsed.narrative_lines:
            lines.append(f"- {narrative_line}")
        lines.append("")

    lines.extend(["## Full Quarterly Table", "", full_metric_table, ""])

    lines.extend(["## Cleaned Result Text", "", "```text"])
    if body_lines:
        lines.extend(body_lines)
    else:
        lines.append("No result body was available beyond the matched Screener quarterly table.")
    lines.extend(["```", "", "## YouTube Shorts Image Prompt", ""])
    lines.extend(image_prompt_lines(result, parsed))
    lines.append("")
    return "\n".join(lines)


def next_company_file_path(
    output_dir: Path,
    result: ExpectedResult,
    used_names: set[str],
) -> Path:
    symbol_token = compact_filename_token(result.symbol) or compact_filename_token(result.company_name)
    quarter_token = extract_quarter_token(result.purpose)
    base_name = f"{symbol_token}_{quarter_token}"
    candidate = base_name
    if candidate in used_names:
        symbol_slug = compact_filename_token(result.symbol)
        if symbol_slug and symbol_slug != candidate:
            candidate = f"{candidate}_{symbol_slug}"
        suffix = 2
        while candidate in used_names:
            candidate = f"{base_name}_{suffix}"
            suffix += 1
    used_names.add(candidate)
    return output_dir / f"{candidate}.md"


def write_summary_file(
    output_dir: Path,
    target_date: date,
    results: list[ExpectedResult],
    company_files: list[Path],
) -> Path:
    summary_path = output_dir / "summary.md"
    declared_results = [row for row in results if row.declared]
    lines = [
        f"# Result Summary for {target_date.isoformat()}",
        "",
        f"- Expected results on calendar: `{len(results)}`",
        f"- Declared results matched: `{len(declared_results)}`",
        f"- Company files created: `{len(company_files)}`",
        "",
    ]
    if company_files:
        lines.append("## Files")
        lines.append("")
        for file_path in company_files:
            lines.append(f"- [{file_path.name}]({file_path.name})")
        lines.append("")
    else:
        lines.append("No declared-result company files were created for this date.")
        lines.append("")
    summary_path.write_text("\n".join(lines), encoding="utf-8")
    return summary_path


def write_result_files(
    args: argparse.Namespace,
    target_date: date,
    results: list[ExpectedResult],
) -> tuple[Path, Path, list[Path]]:
    output_dir = resolve_base_dir(args.base_dir) / "results" / target_date.isoformat()
    output_dir.mkdir(parents=True, exist_ok=True)
    if args.debug:
        print(f"[debug] writing result files under {output_dir}", file=sys.stderr)

    company_files: list[Path] = []
    used_names: set[str] = set()

    for result in results:
        if not result.declared:
            continue
        parsed = resolve_preferred_result_source(args, result)
        file_path = next_company_file_path(output_dir, result, used_names)
        file_path.write_text(build_company_markdown(result, None, parsed), encoding="utf-8")
        company_files.append(file_path)
        if args.debug:
            print(f"[debug] wrote {file_path}", file=sys.stderr)

    summary_file = write_summary_file(output_dir, target_date, results, company_files)
    return output_dir, summary_file, company_files


def main() -> None:
    args = parse_args()
    target_date = resolve_target_date(args.date)

    result_calendar_data = fetch_moneycontrol_result_calendar(args, target_date)
    rows = fetch_all_moneycontrol_calendar_rows(args, target_date, result_calendar_data)
    results = build_results_from_calendar_and_screener(args, rows, target_date)

    output_dir: Path | None = None
    summary_file: Path | None = None
    company_files: list[Path] = []
    if args.write_files:
        output_dir, summary_file, company_files = write_result_files(
            args,
            target_date,
            results,
        )

    if args.output == "json":
        payload = {
            "date": target_date.isoformat(),
            "expected_count": len(results),
            "declared_count": sum(1 for row in results if row.declared),
            "written_dir": str(output_dir) if output_dir else None,
            "summary_file": str(summary_file) if summary_file else None,
            "company_files": [str(path) for path in company_files],
            "rows": [asdict(row) for row in results],
        }
        print(json.dumps(payload, indent=2, ensure_ascii=True))
        return

    print(f"Date: {target_date.isoformat()}")
    print(f"Expected results: {len(results)}")
    print(f"Declared so far: {sum(1 for row in results if row.declared)}")
    if output_dir:
        print(f"Result directory: {output_dir}")
        print(f"Company files written: {len(company_files)}")
        if summary_file:
            print(f"Summary file: {summary_file}")
    print()
    print(render_table(results))


if __name__ == "__main__":
    main()
