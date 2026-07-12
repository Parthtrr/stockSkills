#!/usr/bin/env python3
"""Generate result poster images from prompt sections inside result markdown files."""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import tomllib
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable
from urllib import error, request
from zoneinfo import ZoneInfo


SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_CODEX_DIR = Path.home() / ".codex"
DEFAULT_OPENAI_MODEL = "gpt-image-2"
DEFAULT_OCA_MODEL = "oca/gpt5"
DEFAULT_PROVIDER = "auto"
PROMPT_SECTION_RE = re.compile(
    r"(?ms)^## (?:YouTube Shorts Image Prompt|Image Prompt)\n+(.*)\Z"
)
OPENAI_IMAGE_FLEX_MODEL = "gpt-image-2"
LEGACY_IMAGE_SIZES = {"1024x1024", "1024x1536", "1536x1024"}
RESPONSES_IMAGE_SIZES = {"auto", *LEGACY_IMAGE_SIZES}
OUTPUT_FORMATS = {"png", "webp", "jpeg"}
QUALITY_OPTIONS = {"low", "medium", "high", "auto"}


@dataclass(frozen=True)
class ImageJob:
    markdown_path: Path
    output_path: Path
    prompt: str


@dataclass(frozen=True)
class ProviderRuntime:
    name: str
    api_url: str
    api_key: str
    model: str
    headers: dict[str, str]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Find result markdown files for today (Asia/Kolkata by default), "
            "extract the final image prompt section from each file, and generate "
            "an image next to the markdown file with the same basename."
        )
    )
    parser.add_argument(
        "--date",
        help=(
            "Optional YYYY-MM-DD target. If omitted, the script uses today's "
            "date in Asia/Kolkata and checks both results/YYYY-MM-DD and "
            "legacy results_YYYY-MM-DD."
        ),
    )
    parser.add_argument(
        "--folder",
        help="Optional explicit results folder path to process.",
    )
    parser.add_argument(
        "--base-dir",
        help="Project base directory. Default: this script's directory.",
    )
    parser.add_argument(
        "--provider",
        choices=("auto", "oca", "openai"),
        default=DEFAULT_PROVIDER,
        help=(
            "API provider to use. Default: auto. "
            "Auto prefers Oracle Code Assist when ~/.codex/config.toml points to OCA."
        ),
    )
    parser.add_argument(
        "--model",
        help=(
            "Optional model override. Defaults to the detected provider model. "
            "For Oracle Code Assist this usually comes from ~/.codex/config.toml."
        ),
    )
    parser.add_argument(
        "--base-url",
        help=(
            "Optional API base URL override. For OCA this should be the provider base "
            "URL or responses endpoint. For OpenAI this should be the API base URL."
        ),
    )
    parser.add_argument(
        "--codex-config",
        help="Optional path to Codex config.toml. Default: ~/.codex/config.toml",
    )
    parser.add_argument(
        "--auth-file",
        help="Optional path to Codex auth.json. Default: ~/.codex/auth.json",
    )
    parser.add_argument(
        "--size",
        default="1024x1536",
        help="Requested output size. Default: 1024x1536.",
    )
    parser.add_argument(
        "--quality",
        default="medium",
        help="Image quality. Default: medium.",
    )
    parser.add_argument(
        "--output-format",
        default="png",
        help="Image format. One of: png, webp, jpeg. Default: png.",
    )
    parser.add_argument(
        "--output-compression",
        type=int,
        default=100,
        help=(
            "Compression level for jpeg/webp responses tool output, from 0 to 100. "
            "Default: 100."
        ),
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Regenerate images even if the sibling image file already exists.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show which files would be processed without calling the API.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional maximum number of markdown files to process.",
    )
    return parser.parse_args()


def resolve_base_dir(raw: str | None) -> Path:
    if raw:
        return Path(raw).expanduser().resolve()
    return SCRIPT_DIR


def resolve_codex_config_path(raw: str | None) -> Path:
    if raw:
        return Path(raw).expanduser().resolve()
    return DEFAULT_CODEX_DIR / "config.toml"


def resolve_auth_path(raw: str | None) -> Path:
    if raw:
        return Path(raw).expanduser().resolve()
    return DEFAULT_CODEX_DIR / "auth.json"


def today_in_ist() -> str:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()


def resolve_target_dirs(args: argparse.Namespace, base_dir: Path) -> list[Path]:
    if args.folder:
        folder = Path(args.folder).expanduser().resolve()
        if not folder.is_dir():
            raise SystemExit(f"Folder does not exist: {folder}")
        return [folder]

    target_date = args.date or today_in_ist()
    candidates = [
        base_dir / "results" / target_date,
        base_dir / f"results_{target_date}",
    ]
    existing = [path for path in candidates if path.is_dir()]
    if not existing:
        raise SystemExit(
            f"No results folder found for {target_date}. Checked: "
            + ", ".join(str(path) for path in candidates)
        )
    return existing


def target_markdown_files(folder: Path) -> list[Path]:
    return sorted(
        path
        for path in folder.glob("*.md")
        if path.is_file() and path.name.lower() != "summary.md"
    )


def extract_prompt(markdown_text: str) -> str:
    match = PROMPT_SECTION_RE.search(markdown_text)
    if not match:
        raise ValueError(
            "Missing trailing image prompt section. Expected a section headed "
            "## YouTube Shorts Image Prompt near the end of the file."
        )
    prompt = match.group(1).strip()
    if not prompt:
        raise ValueError("Image prompt section is present but empty.")
    return prompt


def output_path_for(markdown_path: Path, output_format: str) -> Path:
    return markdown_path.with_suffix(f".{output_format}")


def parse_custom_size(size: str) -> tuple[int, int]:
    match = re.fullmatch(r"(\d+)x(\d+)", size)
    if not match:
        raise ValueError(f"Invalid size '{size}'. Expected auto or WIDTHxHEIGHT.")
    return int(match.group(1)), int(match.group(2))


def validate_output_options(quality: str, output_format: str, output_compression: int) -> None:
    if output_format not in OUTPUT_FORMATS:
        raise SystemExit(
            f"Unsupported output format '{output_format}'. Choose from: "
            + ", ".join(sorted(OUTPUT_FORMATS))
        )

    if quality not in QUALITY_OPTIONS:
        raise SystemExit(
            f"Unsupported quality '{quality}'. Choose from: "
            + ", ".join(sorted(QUALITY_OPTIONS))
        )

    if output_compression < 0 or output_compression > 100:
        raise SystemExit("--output-compression must be between 0 and 100.")


def validate_openai_image_options(model: str, size: str) -> None:
    if model == OPENAI_IMAGE_FLEX_MODEL:
        if size != "auto":
            width, height = parse_custom_size(size)
            if width > 3840 or height > 3840:
                raise SystemExit(f"{model} size must have both edges <= 3840.")
            if width % 16 != 0 or height % 16 != 0:
                raise SystemExit(f"{model} size must use edges that are multiples of 16.")
            long_edge = max(width, height)
            short_edge = min(width, height)
            if long_edge / short_edge > 3:
                raise SystemExit(f"{model} size ratio must not exceed 3:1.")
            pixels = width * height
            if pixels < 655_360 or pixels > 8_294_400:
                raise SystemExit(
                    f"{model} size must stay between 655,360 and 8,294,400 total pixels."
                )
        return

    if size == "auto":
        raise SystemExit(
            f"Model '{model}' should use one of the legacy image sizes: "
            + ", ".join(sorted(LEGACY_IMAGE_SIZES))
        )
    if size not in LEGACY_IMAGE_SIZES:
        raise SystemExit(
            f"Model '{model}' supports only these sizes: "
            + ", ".join(sorted(LEGACY_IMAGE_SIZES))
        )


def validate_oca_responses_options(size: str) -> None:
    if size not in RESPONSES_IMAGE_SIZES:
        raise SystemExit(
            "Oracle Code Assist image generation via the Responses API expects "
            "one of these sizes: " + ", ".join(sorted(RESPONSES_IMAGE_SIZES))
        )


def collect_jobs(
    folders: Iterable[Path],
    *,
    output_format: str,
    overwrite: bool,
    limit: int | None,
) -> tuple[list[ImageJob], list[str]]:
    jobs: list[ImageJob] = []
    errors: list[str] = []

    for folder in folders:
        for markdown_path in target_markdown_files(folder):
            try:
                prompt = extract_prompt(markdown_path.read_text(encoding="utf-8"))
            except Exception as exc:
                errors.append(f"{markdown_path}: {exc}")
                continue

            output_path = output_path_for(markdown_path, output_format)
            if output_path.exists() and not overwrite:
                continue

            jobs.append(
                ImageJob(
                    markdown_path=markdown_path,
                    output_path=output_path,
                    prompt=prompt,
                )
            )
            if limit is not None and len(jobs) >= limit:
                return jobs, errors

    return jobs, errors


def load_toml_file(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    return tomllib.loads(path.read_text(encoding="utf-8"))


def load_json_file(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def normalize_api_key(candidate: str | None) -> str:
    value = (candidate or "").strip()
    if not value:
        return ""
    if "codex login" in value or "\n" in value:
        return ""
    return value


def detect_provider(
    explicit_provider: str,
    config_payload: dict[str, Any],
    auth_payload: dict[str, Any],
) -> str:
    if explicit_provider != "auto":
        return explicit_provider

    if os.environ.get("OCA_API_KEY"):
        return "oca"

    model_provider = config_payload.get("model_provider")
    if isinstance(model_provider, str) and model_provider == "oca":
        return "oca"

    auth_key = normalize_api_key(
        auth_payload.get("OCA_API_KEY") or auth_payload.get("OPENAI_API_KEY")
    )
    if auth_key and config_payload:
        return "oca"

    return "openai"


def resolve_openai_api_key() -> str:
    api_key = normalize_api_key(os.environ.get("OPENAI_API_KEY"))
    if api_key:
        return api_key
    raise SystemExit(
        "OPENAI_API_KEY is not set. Export it in your shell before running live image generation."
    )


def openai_base_url(base_url_override: str | None) -> str:
    base = (
        base_url_override
        or os.environ.get("OPENAI_BASE_URL")
        or os.environ.get("OPENAI_API_BASE")
        or "https://api.openai.com/v1"
    ).rstrip("/")
    if base.endswith("/images/generations"):
        return base
    return f"{base}/images/generations"


def resolve_openai_runtime(args: argparse.Namespace) -> ProviderRuntime:
    model = args.model or DEFAULT_OPENAI_MODEL
    validate_openai_image_options(model, args.size)
    return ProviderRuntime(
        name="openai",
        api_url=openai_base_url(args.base_url),
        api_key=resolve_openai_api_key(),
        model=model,
        headers={},
    )


def extract_provider_config(config_payload: dict[str, Any], provider_name: str) -> dict[str, Any]:
    providers = config_payload.get("model_providers")
    if isinstance(providers, dict):
        provider_config = providers.get(provider_name)
        if isinstance(provider_config, dict):
            return provider_config
    return {}


def extract_profile_config(config_payload: dict[str, Any], profile_name: str | None) -> dict[str, Any]:
    if not profile_name:
        return {}
    profiles = config_payload.get("profiles")
    if isinstance(profiles, dict):
        profile_config = profiles.get(profile_name)
        if isinstance(profile_config, dict):
            return profile_config
    return {}


def resolve_oca_model(config_payload: dict[str, Any], explicit_model: str | None) -> str:
    if explicit_model:
        return explicit_model

    env_model = os.environ.get("OCA_MODEL")
    if env_model:
        return env_model.strip()

    provider_config = extract_provider_config(config_payload, "oca")
    provider_model = provider_config.get("model")
    if isinstance(provider_model, str) and provider_model:
        return provider_model

    top_level_model = config_payload.get("model")
    if isinstance(top_level_model, str) and top_level_model.startswith("oca/"):
        return top_level_model

    profile_name = config_payload.get("profile")
    if isinstance(profile_name, str):
        profile_config = extract_profile_config(config_payload, profile_name)
        profile_model = profile_config.get("model")
        if isinstance(profile_model, str) and profile_model.startswith("oca/"):
            return profile_model

    return DEFAULT_OCA_MODEL


def append_responses_endpoint(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/responses"):
        return base
    return f"{base}/responses"


def resolve_oca_base_url(config_payload: dict[str, Any], base_url_override: str | None) -> str:
    if base_url_override:
        return append_responses_endpoint(base_url_override)

    if os.environ.get("OCA_BASE_URL"):
        return append_responses_endpoint(os.environ["OCA_BASE_URL"])

    provider_config = extract_provider_config(config_payload, "oca")
    provider_base_url = provider_config.get("base_url")
    if isinstance(provider_base_url, str) and provider_base_url:
        return append_responses_endpoint(provider_base_url)

    raise SystemExit(
        "Could not resolve the Oracle Code Assist base URL. "
        "Set it in ~/.codex/config.toml or pass --base-url."
    )


def resolve_oca_api_key(
    config_payload: dict[str, Any],
    auth_payload: dict[str, Any],
) -> str:
    provider_config = extract_provider_config(config_payload, "oca")

    env_key_name = provider_config.get("env_key")
    if isinstance(env_key_name, str):
        env_key = normalize_api_key(os.environ.get(env_key_name))
        if env_key:
            return env_key

    env_key = normalize_api_key(os.environ.get("OCA_API_KEY"))
    if env_key:
        return env_key

    openai_env_key = normalize_api_key(os.environ.get("OPENAI_API_KEY"))
    if openai_env_key:
        return openai_env_key

    auth_mode = auth_payload.get("auth_mode")
    if auth_mode in (None, "apikey"):
        auth_key = normalize_api_key(
            auth_payload.get("OCA_API_KEY") or auth_payload.get("OPENAI_API_KEY")
        )
        if auth_key:
            return auth_key

    raise SystemExit(
        "Could not find an Oracle Code Assist API key. "
        "Run `codex login --with-api-key`, or store the key in ~/.codex/auth.json, "
        "or export OCA_API_KEY."
    )


def resolve_oca_headers(config_payload: dict[str, Any]) -> dict[str, str]:
    headers: dict[str, str] = {}
    provider_config = extract_provider_config(config_payload, "oca")
    raw_headers = provider_config.get("http_headers")
    if isinstance(raw_headers, dict):
        for key, value in raw_headers.items():
            if isinstance(key, str) and isinstance(value, str):
                headers[key] = value
    return headers


def resolve_oca_runtime(
    args: argparse.Namespace,
    config_payload: dict[str, Any],
    auth_payload: dict[str, Any],
) -> ProviderRuntime:
    model = resolve_oca_model(config_payload, args.model)
    validate_oca_responses_options(args.size)
    return ProviderRuntime(
        name="oca",
        api_url=resolve_oca_base_url(config_payload, args.base_url),
        api_key=resolve_oca_api_key(config_payload, auth_payload),
        model=model,
        headers=resolve_oca_headers(config_payload),
    )


def parse_error_message(body: str) -> str:
    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        return body.strip() or "Unknown API error"
    if not isinstance(payload, dict):
        return body.strip() or "Unknown API error"

    err = payload.get("error")
    if isinstance(err, dict):
        pieces = [str(err.get(key)).strip() for key in ("message", "type", "code") if err.get(key)]
        if pieces:
            return " | ".join(pieces)

    top_level_pieces = [
        str(payload.get(key)).strip()
        for key in ("message", "code")
        if payload.get(key)
    ]
    if top_level_pieces:
        return " | ".join(top_level_pieces)

    return body.strip() or "Unknown API error"


def post_json(
    *,
    url: str,
    payload: dict[str, Any],
    api_key: str,
    extra_headers: dict[str, str] | None = None,
) -> tuple[dict[str, Any], str | None, str]:
    client_request_id = str(uuid.uuid4())
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-Client-Request-Id": client_request_id,
    }
    if extra_headers:
        headers.update(extra_headers)

    organization = os.environ.get("OPENAI_ORGANIZATION") or os.environ.get("OPENAI_ORG")
    project = os.environ.get("OPENAI_PROJECT")
    if organization:
        headers["OpenAI-Organization"] = organization
    if project:
        headers["OpenAI-Project"] = project

    req = request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    try:
        with request.urlopen(req, timeout=600) as response:
            raw_body = response.read().decode("utf-8")
            request_id = response.headers.get("x-request-id") or response.headers.get("opc-request-id")
    except error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        message = parse_error_message(body)
        request_id = None
        if exc.headers:
            request_id = exc.headers.get("x-request-id") or exc.headers.get("opc-request-id")
        request_id_text = f", request_id={request_id}" if request_id else ""
        raise RuntimeError(f"HTTP {exc.code}: {message}{request_id_text}") from exc
    except error.URLError as exc:
        raise RuntimeError(f"Network error: {exc.reason}") from exc

    try:
        parsed_payload = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        preview = raw_body.strip().replace("\r", "\\r").replace("\n", "\\n")
        if len(preview) > 400:
            preview = preview[:400] + "...<truncated>"
        raise RuntimeError(f"API returned invalid JSON: {preview or '<empty body>'}") from exc

    if not isinstance(parsed_payload, dict):
        raise RuntimeError("API returned an unexpected JSON payload.")

    return parsed_payload, request_id, client_request_id


def stream_sse_image_result(
    *,
    url: str,
    payload: dict[str, Any],
    api_key: str,
    extra_headers: dict[str, str] | None = None,
) -> tuple[str, str | None, str]:
    client_request_id = str(uuid.uuid4())
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
        "Cache-Control": "no-cache",
        "X-Client-Request-Id": client_request_id,
    }
    if extra_headers:
        headers.update(extra_headers)

    req = request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    try:
        with request.urlopen(req, timeout=600) as response:
            request_id = response.headers.get("x-request-id") or response.headers.get("opc-request-id")
            partial_image_b64: str | None = None
            raw_event_lines: list[str] = []

            def flush_event() -> str | None:
                nonlocal partial_image_b64
                event = parse_sse_event(raw_event_lines)
                raw_event_lines.clear()
                if not event:
                    return None
                if event.get("type") == "[DONE]":
                    return None

                event_type = event.get("type")
                if event_type == "response.image_generation_call.partial_image":
                    candidate = event.get("partial_image_b64")
                    if isinstance(candidate, str) and candidate:
                        partial_image_b64 = candidate
                    return None

                if event_type == "response.output_item.done":
                    result = extract_image_result_from_output_item(event.get("item"))
                    if result:
                        return result
                    return None

                if event_type == "response.completed":
                    result = extract_image_result_from_response(event.get("response"))
                    if result:
                        return result
                    return None

                if event_type in {"response.failed", "response.incomplete"}:
                    raise RuntimeError(extract_response_error(event.get("response")))

                return None

            for raw_bytes in response:
                line = raw_bytes.decode("utf-8", errors="replace")
                if line in ("\n", "\r\n"):
                    result = flush_event()
                    if result:
                        return result, request_id, client_request_id
                    continue
                raw_event_lines.append(line)

            result = flush_event()
            if result:
                return result, request_id, client_request_id
    except error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        message = parse_error_message(body)
        request_id = None
        if exc.headers:
            request_id = exc.headers.get("x-request-id") or exc.headers.get("opc-request-id")
        request_id_text = f", request_id={request_id}" if request_id else ""
        raise RuntimeError(f"HTTP {exc.code}: {message}{request_id_text}") from exc
    except error.URLError as exc:
        raise RuntimeError(f"Network error: {exc.reason}") from exc

    if partial_image_b64:
        return partial_image_b64, request_id, client_request_id

    raise RuntimeError("Streaming responses payload did not include an image_generation_call result.")


def parse_sse_event(raw_event_lines: list[str]) -> dict[str, Any] | None:
    if not raw_event_lines:
        return None

    data_lines: list[str] = []
    event_type: str | None = None
    for raw_line in raw_event_lines:
        line = raw_line.rstrip("\r\n")
        if not line:
            continue
        if line.startswith("data:"):
            data_lines.append(line[5:].lstrip())
        elif line.startswith("event:"):
            event_type = line[6:].strip()

    if not data_lines:
        return None

    body = "\n".join(data_lines).strip()
    if body == "[DONE]":
        return {"type": "[DONE]"}

    try:
        payload = json.loads(body)
    except json.JSONDecodeError as exc:
        preview = body.replace("\r", "\\r").replace("\n", "\\n")
        if len(preview) > 400:
            preview = preview[:400] + "...<truncated>"
        raise RuntimeError(f"Streaming response included invalid JSON: {preview}") from exc

    if not isinstance(payload, dict):
        raise RuntimeError("Streaming response included a non-object event payload.")

    if event_type and "type" not in payload:
        payload["type"] = event_type
    return payload


def generate_image_bytes_via_openai_images(
    *,
    runtime: ProviderRuntime,
    prompt: str,
    size: str,
    quality: str,
    output_format: str,
) -> tuple[bytes, str | None, str]:
    payload = {
        "model": runtime.model,
        "prompt": prompt,
        "size": size,
        "quality": quality,
        "output_format": output_format,
        "stream": False,
    }
    response_payload, request_id, client_request_id = post_json(
        url=runtime.api_url,
        payload=payload,
        api_key=runtime.api_key,
        extra_headers=runtime.headers,
    )

    images = response_payload.get("data")
    if not isinstance(images, list) or not images:
        raise RuntimeError("API response did not include image data.")
    first = images[0]
    if not isinstance(first, dict) or not first.get("b64_json"):
        raise RuntimeError("API response did not include base64 image bytes.")

    try:
        image_bytes = base64.b64decode(first["b64_json"])
    except Exception as exc:
        raise RuntimeError("Failed to decode the returned image bytes.") from exc

    return image_bytes, request_id, client_request_id


def generate_image_bytes_via_responses_tool(
    *,
    runtime: ProviderRuntime,
    prompt: str,
    size: str,
    quality: str,
    output_format: str,
    output_compression: int,
) -> tuple[bytes, str | None, str]:
    image_tool: dict[str, Any] = {
        "type": "image_generation",
        "action": "generate",
        "partial_images": 0,
        "size": size,
        "quality": quality,
        "output_format": output_format,
    }
    if output_format in {"jpeg", "webp"}:
        image_tool["output_compression"] = output_compression

    payload = {
        "model": runtime.model,
        "input": prompt,
        "tools": [image_tool],
        "tool_choice": {"type": "image_generation"},
        "stream": True,
    }
    image_b64, request_id, client_request_id = stream_sse_image_result(
        url=runtime.api_url,
        payload=payload,
        api_key=runtime.api_key,
        extra_headers=runtime.headers,
    )
    return base64.b64decode(image_b64), request_id, client_request_id


def extract_image_result_from_output_item(item: Any) -> str | None:
    if not isinstance(item, dict):
        return None
    if item.get("type") != "image_generation_call":
        return None
    result = item.get("result")
    if isinstance(result, str) and result:
        return result
    return None


def extract_image_result_from_response(response_payload: Any) -> str | None:
    if not isinstance(response_payload, dict):
        return None
    output_items = response_payload.get("output")
    if not isinstance(output_items, list):
        return None
    for item in output_items:
        result = extract_image_result_from_output_item(item)
        if result:
            return result
    return None


def extract_response_error(response_payload: Any) -> str:
    if not isinstance(response_payload, dict):
        return "Response stream finished without a usable image."
    error_payload = response_payload.get("error")
    if isinstance(error_payload, dict):
        message = error_payload.get("message")
        code = error_payload.get("code")
        if message and code:
            return f"{message} | {code}"
        if message:
            return str(message)
    incomplete_details = response_payload.get("incomplete_details")
    if isinstance(incomplete_details, dict) and incomplete_details.get("reason"):
        return f"Response incomplete: {incomplete_details['reason']}"
    status = response_payload.get("status")
    if status:
        return f"Response finished with status {status} and no image result."
    return "Response stream finished without a usable image."


def main() -> int:
    args = parse_args()
    base_dir = resolve_base_dir(args.base_dir)
    codex_config_path = resolve_codex_config_path(args.codex_config)
    auth_path = resolve_auth_path(args.auth_file)
    config_payload = load_toml_file(codex_config_path)
    auth_payload = load_json_file(auth_path)

    provider_name = detect_provider(args.provider, config_payload, auth_payload)
    validate_output_options(args.quality, args.output_format, args.output_compression)

    if provider_name == "oca":
        runtime = resolve_oca_runtime(args, config_payload, auth_payload)
    else:
        runtime = resolve_openai_runtime(args)

    target_dirs = resolve_target_dirs(args, base_dir)
    jobs, parse_errors = collect_jobs(
        target_dirs,
        output_format=args.output_format,
        overwrite=args.overwrite,
        limit=args.limit,
    )

    print(f"Provider: {runtime.name}")
    print(f"Model: {runtime.model}")
    print(f"Endpoint: {runtime.api_url}")
    print("Target folders:")
    for folder in target_dirs:
        print(f"- {folder}")

    if parse_errors:
        print(f"Prompt extraction issues: {len(parse_errors)}")
        for issue in parse_errors:
            print(f"! {issue}")

    print(f"Queued image jobs: {len(jobs)}")
    for job in jobs:
        print(f"- {job.markdown_path.name} -> {job.output_path.name}")

    if args.dry_run:
        return 1 if parse_errors else 0

    if not jobs:
        return 1 if parse_errors else 0

    created = 0
    failures: list[str] = []
    for job in jobs:
        try:
            if runtime.name == "oca":
                image_bytes, request_id, client_request_id = generate_image_bytes_via_responses_tool(
                    runtime=runtime,
                    prompt=job.prompt,
                    size=args.size,
                    quality=args.quality,
                    output_format=args.output_format,
                    output_compression=args.output_compression,
                )
            else:
                image_bytes, request_id, client_request_id = generate_image_bytes_via_openai_images(
                    runtime=runtime,
                    prompt=job.prompt,
                    size=args.size,
                    quality=args.quality,
                    output_format=args.output_format,
                )
            job.output_path.write_bytes(image_bytes)
            created += 1
            request_suffix = f" request_id={request_id}" if request_id else ""
            print(
                f"Created {job.output_path} from {job.markdown_path.name}"
                f"{request_suffix} client_request_id={client_request_id}"
            )
        except Exception as exc:
            failures.append(f"{job.markdown_path}: {exc}")
            print(f"Failed {job.markdown_path}: {exc}", file=sys.stderr)

    print(f"Images created: {created}")
    print(f"Failures: {len(failures) + len(parse_errors)}")
    for issue in failures:
        print(f"! {issue}")

    return 1 if failures or parse_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
