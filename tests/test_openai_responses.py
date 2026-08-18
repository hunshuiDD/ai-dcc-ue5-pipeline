from __future__ import annotations

import json
import os
import sys
import unittest
from unittest.mock import patch
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai_tools.openai_responses import (  # noqa: E402
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    ProviderConfigurationError,
    allowlisted_report,
    explain_with_deepseek,
    responses_api_url,
)
from shared.contracts import read_json  # noqa: E402


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self._payload).encode("utf-8")


class DeepSeekResponsesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.report = read_json(ROOT / "examples/invalid_asset/validation_report.json")

    def test_missing_key_does_not_open_network(self) -> None:
        def opener(*args, **kwargs):
            raise AssertionError("network opener must not be called")

        with self.assertRaises(ProviderConfigurationError):
            explain_with_deepseek(self.report, api_key="", opener=opener)

    def test_request_uses_allowlisted_redacted_report_and_returns_text(self) -> None:
        report = dict(self.report)
        report["metadata"] = {"source_file": r"B:\private\scene.blend"}
        report["issues"] = [dict(self.report["issues"][0])]
        report["issues"][0]["message"] = r"Inspect B:\private\asset.fbx before export"
        captured = {}

        def opener(request, timeout):
            captured["request"] = request
            captured["timeout"] = timeout
            return _FakeResponse(
                {"output": [{"content": [{"type": "output_text", "text": "人工确认材质槽。"}]}]}
            )

        result = explain_with_deepseek(report, api_key="test-key", opener=opener)
        body = json.loads(captured["request"].data.decode("utf-8"))

        self.assertEqual(result, "人工确认材质槽。")
        self.assertEqual(captured["request"].get_header("Authorization"), "Bearer test-key")
        self.assertNotIn("metadata", body["input"])
        self.assertNotIn("source_file", body["input"])
        self.assertNotIn(r"B:\private", body["input"])
        self.assertIn("[local-path]", body["input"])

    def test_allowlisted_report_excludes_metadata_and_exports(self) -> None:
        payload = allowlisted_report(self.report)

        self.assertEqual(set(payload), {"asset_name", "source", "platform", "passed", "summary", "issues"})
        self.assertNotIn("metadata", payload)
        self.assertNotIn("exports", payload)

    def test_configured_responses_base_url_is_used(self) -> None:
        captured = {}

        def opener(request, timeout):
            captured["url"] = request.full_url
            return _FakeResponse({"output_text": "中转站结果"})

        result = explain_with_deepseek(
            self.report,
            api_key="test-key",
            base_url="https://relay.example.com/v1/",
            opener=opener,
        )

        self.assertEqual(result, "中转站结果")
        self.assertEqual(captured["url"], "https://relay.example.com/v1/responses")

    def test_rejects_insecure_or_credentialed_base_url(self) -> None:
        for value in (
            "http://relay.example.com/v1",
            "https://key@relay.example.com/v1",
            "https://relay.example.com/v1/responses/extra",
        ):
            with self.subTest(value=value):
                with self.assertRaises(ProviderConfigurationError):
                    responses_api_url(value)

    def test_deepseek_defaults_and_environment_overrides(self) -> None:
        captured = {}

        def opener(request, timeout):
            captured["url"] = request.full_url
            captured["body"] = json.loads(request.data.decode("utf-8"))
            return _FakeResponse({"output_text": "DeepSeek 结果"})

        with patch.dict(
            os.environ,
            {
                "DEEPSEEK_API_KEY": "deepseek-key",
                "ART_PIPELINE_DEEPSEEK_MODEL": "custom-deepseek-model",
            },
            clear=True,
        ):
            result = explain_with_deepseek(self.report, opener=opener)

        self.assertEqual(result, "DeepSeek 结果")
        self.assertEqual(DEFAULT_BASE_URL, "https://api.deepseek.com")
        self.assertEqual(DEFAULT_MODEL, "deepseek-v4-flash")
        self.assertEqual(captured["url"], "https://api.deepseek.com/responses")
        self.assertEqual(captured["body"]["model"], "custom-deepseek-model")


if __name__ == "__main__":
    unittest.main()
