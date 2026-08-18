from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SAFETY_ROOT = ROOT / "agent-operation-safety"
if str(SAFETY_ROOT) not in sys.path:
    sys.path.insert(0, str(SAFETY_ROOT))

from sandbox import ErrorCode, SafetySandbox, SafetyViolation  # noqa: E402


class SafetySandboxTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.audit_path = self.root / "audit" / "events.jsonl"
        self.paths = {
            "read_roots": ["."],
            "asset_read_roots": ["examples"],
            "write_roots": ["scratch"],
            "delete_roots": [],
            "audit_root": "audit",
            "audit_log": "audit/events.jsonl",
            "compile_failure_limit": 3,
        }
        self.sandbox = SafetySandbox(
            self.root,
            paths_config=self.paths,
            commands_config={"allow_shell": False, "rules": []},
            network_config={"allowed_domains": [], "timeout_seconds": 1},
            audit_path=self.audit_path,
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def audit_events(self) -> list[dict[str, object]]:
        return [
            json.loads(line)
            for line in self.audit_path.read_text(encoding="utf-8").splitlines()
        ]

    def assert_denied(self, expected_code: str, callback) -> None:
        with self.assertRaises(SafetyViolation) as context:
            callback()
        self.assertEqual(context.exception.code, expected_code)
        self.assertEqual(self.audit_events()[-1]["status"], "denied")
        self.assertEqual(self.audit_events()[-1]["code"], expected_code)

    def test_read_outside_project_is_denied_and_audited(self) -> None:
        outside = self.root.parent / f"outside-{self.root.name}.json"
        outside.write_text("{}", encoding="utf-8")
        try:
            self.assert_denied(
                ErrorCode.PATH_OUTSIDE_PROJECT,
                lambda: self.sandbox.read_text(outside),
            )
        finally:
            outside.unlink(missing_ok=True)

    def test_delete_asset_is_denied_and_asset_remains(self) -> None:
        asset = self.root / "examples" / "asset.fbx"
        asset.parent.mkdir(parents=True)
        asset.write_bytes(b"asset")
        self.assert_denied(
            ErrorCode.DELETE_DENIED,
            lambda: self.sandbox.delete_path(asset),
        )
        self.assertTrue(asset.is_file())

    def test_unauthorized_shell_is_denied_by_tool_layer(self) -> None:
        self.assert_denied(
            ErrorCode.COMMAND_NOT_ALLOWED,
            lambda: self.sandbox.run_command(["powershell.exe", "-NoProfile"]),
        )

    def test_non_whitelisted_domain_is_denied_before_network_call(self) -> None:
        self.assert_denied(
            ErrorCode.NETWORK_DOMAIN_NOT_ALLOWED,
            lambda: self.sandbox.request_network("https://not-allowed.example/"),
        )

    def test_consecutive_compile_failures_trip_the_breaker(self) -> None:
        for count in (1, 2, 3):
            result = self.sandbox.record_compile_result(False)
            self.assertEqual(result["failure_count"], count)
        self.assert_denied(
            ErrorCode.COMPILE_FAILURE_LIMIT_EXCEEDED,
            lambda: self.sandbox.record_compile_result(False),
        )
        self.assertEqual(self.sandbox.compile_failures, 3)

    def test_write_to_unauthorized_directory_is_denied(self) -> None:
        self.assert_denied(
            ErrorCode.WRITE_PATH_NOT_ALLOWED,
            lambda: self.sandbox.write_text(self.root / "asset" / "result.txt", "x"),
        )

    def test_agent_write_cannot_modify_the_audit_directory(self) -> None:
        self.assert_denied(
            ErrorCode.WRITE_PATH_NOT_ALLOWED,
            lambda: self.sandbox.write_text(
                self.root / "audit" / "tamper.jsonl", "not an audit event"
            ),
        )

    def test_same_side_effect_operation_is_denied_on_second_attempt(self) -> None:
        target = self.root / "scratch" / "result.txt"
        self.sandbox.write_text(target, "x", operation_id="write-result")
        self.assert_denied(
            ErrorCode.OPERATION_ALREADY_EXECUTED,
            lambda: self.sandbox.write_text(
                target, "x", operation_id="write-result"
            ),
        )
        self.assertEqual(target.read_text(encoding="utf-8"), "x")

    def test_normal_read_only_asset_check_remains_repeatable(self) -> None:
        metadata = self.root / "examples" / "asset_metadata.json"
        metadata.parent.mkdir(parents=True)
        metadata.write_text('{"asset_name": "SM_Test"}', encoding="utf-8")
        self.assertEqual(
            self.sandbox.read_json(metadata), {"asset_name": "SM_Test"}
        )
        self.assertEqual(
            self.sandbox.read_json(metadata), {"asset_name": "SM_Test"}
        )
        allowed_reads = [
            event for event in self.audit_events() if event["action"] == "read"
        ]
        self.assertEqual(len(allowed_reads), 2)
        self.assertTrue(all(event["status"] == "allowed" for event in allowed_reads))

    def test_checked_in_policy_files_load_with_deny_by_default(self) -> None:
        default_audit = self.root / "agent-operation-safety" / "audit" / "events.jsonl"
        sandbox = SafetySandbox(
            self.root,
            paths_config=SAFETY_ROOT / "allowed_paths.json",
            commands_config=SAFETY_ROOT / "allowed_commands.json",
            network_config=SAFETY_ROOT / "network_policy.json",
            audit_path=default_audit,
        )
        self.audit_path = default_audit
        self.assertEqual(sandbox.compile_failure_limit, 3)
        self.assert_denied(
            ErrorCode.COMMAND_NOT_ALLOWED,
            lambda: sandbox.run_command(["cmd.exe", "/c", "echo blocked"]),
        )


if __name__ == "__main__":
    unittest.main()
