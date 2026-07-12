#!/usr/bin/env python3
"""Refresh image prompt sections in existing result markdown files without refetching data."""

from __future__ import annotations

import argparse
import importlib.util
import re
import sys
from pathlib import Path
from typing import Iterable


SCRIPT_DIR = Path(__file__).resolve().parent
MAIN_SCRIPT_PATH = SCRIPT_DIR / "stock_results_today.py"


def load_main_module():
    spec = importlib.util.spec_from_file_location("stock_results_today", MAIN_SCRIPT_PATH)
    if spec is None or spec.loader is None:
        raise SystemExit(f"Could not load {MAIN_SCRIPT_PATH}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


stock_results_today = load_main_module()


PROMPT_SECTION_RE = re.compile(
    r"(?ms)^## (?:YouTube Shorts Image Prompt|Image Prompt)\n.*?(?=^## |\Z)"
)
DATE_DIR_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LEGACY_DATE_DIR_RE = re.compile(r"^results_(\d{4}-\d{2}-\d{2})$")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Update image prompt sections inside existing result markdown files "
            "without rerunning the Moneycontrol/Screener fetch flow."
        )
    )
    parser.add_argument(
        "--date",
        help=(
            "Optional YYYY-MM-DD target. The script checks both "
            "results/YYYY-MM-DD and legacy results_YYYY-MM-DD."
        ),
    )
    parser.add_argument(
        "--folder",
        help="Optional explicit results folder path to update.",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Update every detected results folder under the project.",
    )
    parser.add_argument(
        "--base-dir",
        help="Base directory of the project. Default: this script's directory.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would change without rewriting files.",
    )
    return parser.parse_args()


def resolve_base_dir(raw: str | None) -> Path:
    if raw:
        return Path(raw).expanduser().resolve()
    return SCRIPT_DIR


def candidate_result_dirs(base_dir: Path) -> list[Path]:
    candidates: list[Path] = []

    modern_root = base_dir / "results"
    if modern_root.is_dir():
        for child in modern_root.iterdir():
            if child.is_dir() and DATE_DIR_RE.fullmatch(child.name):
                candidates.append(child)

    for child in base_dir.iterdir():
        if child.is_dir() and LEGACY_DATE_DIR_RE.fullmatch(child.name):
            candidates.append(child)

    return sorted(candidates)


def resolve_target_dirs(args: argparse.Namespace, base_dir: Path) -> list[Path]:
    if args.folder:
        folder = Path(args.folder).expanduser().resolve()
        if not folder.is_dir():
            raise SystemExit(f"Folder does not exist: {folder}")
        return [folder]

    if args.date:
        candidates = [
            base_dir / "results" / args.date,
            base_dir / f"results_{args.date}",
        ]
        existing = [path for path in candidates if path.is_dir()]
        if not existing:
            raise SystemExit(
                f"No results folder found for {args.date}. Checked: "
                + ", ".join(str(path) for path in candidates)
            )
        return existing

    all_dirs = candidate_result_dirs(base_dir)
    if not all_dirs:
        raise SystemExit(f"No result folders found under {base_dir}")

    if args.all:
        return all_dirs

    return [all_dirs[-1]]


def extract_metadata_value(text: str, label: str) -> str | None:
    pattern = rf"(?m)^- {re.escape(label)}:\s+`([^`]*)`"
    match = re.search(pattern, text)
    return stock_results_today.clean_text(match.group(1)) if match else None


def extract_quarter_labels(text: str) -> tuple[str | None, str | None, str | None]:
    match = re.search(
        r"(?m)^- Quarter labels:\s+`([^`]*)`\s+\|\s+`([^`]*)`\s+\|\s+`([^`]*)`",
        text,
    )
    if not match:
        return None, None, None
    return (
        stock_results_today.clean_text(match.group(1)),
        stock_results_today.clean_text(match.group(2)),
        stock_results_today.clean_text(match.group(3)),
    )


def extract_section(text: str, heading: str) -> str | None:
    match = re.search(
        rf"(?ms)^## {re.escape(heading)}\n(.*?)(?=^## |\Z)",
        text,
    )
    if not match:
        return None
    return match.group(1).strip("\n")


def parse_markdown_table(section_text: str | None) -> tuple[list[str], list[list[str]]] | None:
    if not section_text:
        return None
    lines = [line.strip() for line in section_text.splitlines() if line.strip().startswith("|")]
    if len(lines) < 2:
        return None

    def parse_row(line: str) -> list[str]:
        parts = [part.strip() for part in line.strip().strip("|").split("|")]
        return parts

    header = parse_row(lines[0])
    rows: list[list[str]] = []
    for line in lines[2:]:
        row = parse_row(line)
        if len(row) >= 2:
            rows.append(row)
    return header, rows


def parsed_metrics_from_table(table: tuple[list[str], list[list[str]]] | None) -> tuple[
    list[stock_results_today.ParsedMetric],
    str | None,
    str | None,
    str | None,
]:
    if table is None:
        return [], None, None, None

    header, rows = table
    current_label = header[1] if len(header) > 1 else None
    previous_label = header[2] if len(header) > 2 else None
    yoy_label = header[3] if len(header) > 3 else None

    parsed_metrics: list[stock_results_today.ParsedMetric] = []
    for row in rows:
        name = stock_results_today.clean_text(row[0]) if len(row) > 0 else ""
        if not name:
            continue
        current = stock_results_today.clean_text(row[1]) if len(row) > 1 else ""
        previous = stock_results_today.clean_text(row[2]) if len(row) > 2 else ""
        yoy = stock_results_today.clean_text(row[3]) if len(row) > 3 else ""
        qoq_change = stock_results_today.clean_text(row[4]) if len(row) > 4 else None
        yoy_change = stock_results_today.clean_text(row[5]) if len(row) > 5 else None
        parsed_metrics.append(
            stock_results_today.ParsedMetric(
                name=name,
                current=current,
                previous=previous,
                yoy=yoy,
                qoq_change=qoq_change or None,
                yoy_change=yoy_change or None,
            )
        )

    return parsed_metrics, current_label, previous_label, yoy_label


def choose_metric_source(
    text: str,
) -> tuple[list[stock_results_today.ParsedMetric], str | None, str | None, str | None]:
    for heading in ("Full Quarterly Table", "Poster Metrics", "Key Metrics"):
        table = parse_markdown_table(extract_section(text, heading))
        parsed_metrics, current_label, previous_label, yoy_label = parsed_metrics_from_table(table)
        if parsed_metrics:
            return parsed_metrics, current_label, previous_label, yoy_label
    return [], None, None, None


def build_prompt_context(text: str):
    company_name = stock_results_today.clean_text(
        re.sub(r"^#\s*", "", text.splitlines()[0] if text.splitlines() else "")
    )
    symbol = extract_metadata_value(text, "Symbol") or company_name
    meeting_date = extract_metadata_value(text, "Result date") or ""
    result_type = extract_metadata_value(text, "Result type") or "Results"
    unit = extract_metadata_value(text, "Reporting unit") or "Rs. Cr."

    metric_rows, header_current, header_previous, header_yoy = choose_metric_source(text)
    current_label, previous_label, yoy_label = extract_quarter_labels(text)
    current_label = current_label or header_current
    previous_label = previous_label or header_previous
    yoy_label = yoy_label or header_yoy

    result = stock_results_today.ExpectedResult(
        symbol=symbol,
        company_name=company_name or symbol,
        purpose=result_type,
        meeting_date=meeting_date,
    )
    parsed = stock_results_today.ParsedQuarterlyResult(
        source_kind="prompt_refresh",
        source_url=None,
        source_note=None,
        result_type=result_type,
        unit=unit,
        current_label=current_label,
        previous_label=previous_label,
        yoy_label=yoy_label,
        narrative_lines=[],
        metrics=metric_rows,
        raw_lines=[],
    )
    return result, parsed


def replace_prompt_section(text: str, prompt_lines: Iterable[str]) -> str:
    new_section = "## YouTube Shorts Image Prompt\n\n" + "\n".join(prompt_lines).rstrip() + "\n"
    if PROMPT_SECTION_RE.search(text):
        updated = PROMPT_SECTION_RE.sub(new_section, text, count=1)
    else:
        updated = text.rstrip() + "\n\n" + new_section
    return updated


def refresh_file(file_path: Path, *, dry_run: bool) -> bool:
    original = file_path.read_text(encoding="utf-8")
    result, parsed = build_prompt_context(original)
    prompt_lines = stock_results_today.image_prompt_lines(result, parsed)
    updated = replace_prompt_section(original, prompt_lines)

    if updated == original:
        return False

    if not dry_run:
        file_path.write_text(updated, encoding="utf-8")
    return True


def target_markdown_files(folder: Path) -> list[Path]:
    return sorted(
        path
        for path in folder.glob("*.md")
        if path.is_file() and path.name.lower() != "summary.md"
    )


def main() -> None:
    args = parse_args()
    base_dir = resolve_base_dir(args.base_dir)
    target_dirs = resolve_target_dirs(args, base_dir)

    updated_files: list[Path] = []
    scanned_files = 0
    for folder in target_dirs:
        for file_path in target_markdown_files(folder):
            scanned_files += 1
            if refresh_file(file_path, dry_run=args.dry_run):
                updated_files.append(file_path)

    print(f"Scanned markdown files: {scanned_files}")
    print(f"Prompt sections updated: {len(updated_files)}")
    for path in updated_files:
        print(path)


if __name__ == "__main__":
    main()
