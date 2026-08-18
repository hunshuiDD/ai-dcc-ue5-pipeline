"""Internal Responses-compatible client, configured for DeepSeek by default."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen

from shared.contracts import validate_report

from .explain_report import _report_data


DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-v4-flash"
_KEY_ENV = "DEEPSEEK_API_KEY"
_MODEL_ENV = "ART_PIPELINE_DEEPSEEK_MODEL"
_BASE_URL_ENV = "ART_PIPELINE_DEEPSEEK_BASE_URL"
_LEGACY_KEY_ENV = "OPENAI_API_KEY"
_LEGACY_MODEL_ENV = "ART_PIPELINE_OPENAI_MODEL"
_LEGACY_BASE_URL_ENV = "ART_PIPELINE_OPENAI_BASE_URL"
DEFAULT_TIMEOUT_SECONDS = 30
_PROMPT_DIRECTORY = Path(__file__).resolve().parent / "prompts"
_PATH_PATTERN = re.compile(r"(?:[A-Za-z]:)?[\\/][^\s\"']+")
_ISSUE_FIELDS = (
    "rule_id",
    "severity",
    "category",
    "message",
    "current_value",
    "expected_value",
    "fix_level",
)


class ProviderConfigurationError(RuntimeError):
    """Raised before a request when the local provider setup is incomplete."""


class ProviderRequestError(RuntimeError):
    """Raised when the model provider cannot return usable report text."""


def _redact_paths(value: Any) -> Any:
    if isinstance(value, str):
        return _PATH_PATTERN.sub("[local-path]", value)
    if isinstance(value, Mapping):
        return {str(key): _redact_paths(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_redact_paths(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return _redact_paths(str(value))


def allowlisted_report(report: Any) -> dict[str, Any]:
    """Return the report fields that are safe to send to the model provider."""

    data = _report_data(report)
    errors = validate_report(data)
    if errors:
        raise ValueError("Invalid validation report: " + "; ".join(errors))

    issues = data.get("issues", [])
    safe_issues = []
    for issue in issues if isinstance(issues, list) else []:
        if isinstance(issue, Mapping):
            safe_issues.append(
                {field: _redact_paths(issue.get(field)) for field in _ISSUE_FIELDS}
            )
    return {
        "asset_name": _redact_paths(data.get("asset_name")),
        "source": _redact_paths(data.get("source")),
        "platform": _redact_paths(data.get("platform")),
        "passed": bool(data.get("passed")),
        "summary": _redact_paths(data.get("summary", {})),
        "issues": safe_issues,
    }


def build_provider_prompt(report: Any, mode: str = "explanation") -> str:
    """Build a provider prompt from an allowlisted report summary only."""

    prompt_name = {
        "explanation": "issue_explanation.txt",
        "manual": "manual_generation.txt",
    }.get(mode)
    if prompt_name is None:
        raise ValueError("mode must be 'explanation' or 'manual'")
    template = (_PROMPT_DIRECTORY / prompt_name).read_text(encoding="utf-8")
    report_json = json.dumps(allowlisted_report(report), ensure_ascii=False, sort_keys=True)
    return template.replace("{{REPORT_JSON}}", report_json)


def _response_text(payload: Mapping[str, Any]) -> str:
    direct = payload.get("output_text")
    if isinstance(direct, str) and direct.strip():
        return direct.strip()
    for output in payload.get("output", []):
        if not isinstance(output, Mapping):
            continue
        for content in output.get("content", []):
            if not isinstance(content, Mapping):
                continue
            text = content.get("text")
            if content.get("type") in {"output_text", "text"} and isinstance(text, str):
                if text.strip():
                    return text.strip()
    raise ProviderRequestError("Model provider response did not include text output")


def responses_api_url(base_url: str | None = None) -> str:
    """Return one HTTPS Responses endpoint from the official or configured base URL."""

    selected_base = (
        base_url
        or os.environ.get(_BASE_URL_ENV)
        or os.environ.get(_LEGACY_BASE_URL_ENV)
        or DEFAULT_BASE_URL
    )
    parsed = urlsplit(selected_base.strip())
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ProviderConfigurationError(
            f"{_BASE_URL_ENV} must be an HTTPS API base URL without credentials"
        )
    path = parsed.path.rstrip("/")
    if "/responses/" in path:
        raise ProviderConfigurationError(
            f"{_BASE_URL_ENV} must end at the API base or /responses"
        )
    if path.endswith("/responses"):
        endpoint_path = path
    elif path:
        endpoint_path = f"{path}/responses"
    else:
        endpoint_path = "/responses"
    return urlunsplit((parsed.scheme, parsed.netloc, endpoint_path, "", ""))


def request_provider_text(
    prompt: str,
    *,
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    opener: Callable[..., Any] = urlopen,
) -> str:
    """Send one text-only request without writing reports or assets."""

    key = (
        (os.environ.get(_KEY_ENV) or os.environ.get(_LEGACY_KEY_ENV))
        if api_key is None
        else api_key
    )
    if not key:
        raise ProviderConfigurationError(
            f"{_KEY_ENV} is not configured (legacy {_LEGACY_KEY_ENV} is also accepted)"
        )
    selected_model = (
        model
        or os.environ.get(_MODEL_ENV)
        or os.environ.get(_LEGACY_MODEL_ENV)
        or DEFAULT_MODEL
    )
    request_body = json.dumps(
        {
            "model": selected_model,
            "input": prompt,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    request = Request(
        responses_api_url(base_url),
        data=request_body,
        method="POST",
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
        },
    )
    try:
        with opener(request, timeout=DEFAULT_TIMEOUT_SECONDS) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise ProviderRequestError(f"Model provider request failed with HTTP {exc.code}") from exc
    except URLError as exc:
        raise ProviderRequestError("Model provider network request failed") from exc
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProviderRequestError("Model provider response could not be read") from exc
    if not isinstance(payload, Mapping):
        raise ProviderRequestError("Model provider response was not an object")
    return _response_text(payload)


def explain_with_deepseek(
    report: Any,
    *,
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    opener: Callable[..., Any] = urlopen,
) -> str:
    """Generate a read-only artist-facing report explanation."""

    return request_provider_text(
        build_provider_prompt(report, "explanation"),
        api_key=api_key,
        model=model,
        base_url=base_url,
        opener=opener,
    )


def generate_manual_with_deepseek(
    report: Any,
    *,
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    opener: Callable[..., Any] = urlopen,
) -> str:
    """Generate a read-only handoff manual from one report."""

    return request_provider_text(
        build_provider_prompt(report, "manual"),
        api_key=api_key,
        model=model,
        base_url=base_url,
        opener=opener,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Use DeepSeek to explain one validation report")
    parser.add_argument("report", help="validation_report.json path")
    parser.add_argument("--mode", choices=("explanation", "manual"), default="explanation")
    parser.add_argument("--model", help="Optional DeepSeek model override")
    args = parser.parse_args(argv)
    report = json.loads(Path(args.report).read_text(encoding="utf-8"))
    try:
        result = (
            explain_with_deepseek(report, model=args.model)
            if args.mode == "explanation"
            else generate_manual_with_deepseek(report, model=args.model)
        )
    except (ProviderConfigurationError, ProviderRequestError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
