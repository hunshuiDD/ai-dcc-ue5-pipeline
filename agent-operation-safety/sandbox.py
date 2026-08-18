"""Tool-level safety boundary for future Agent integrations.

The module intentionally uses only the standard library.  Callers must use
``SafetySandbox`` for Agent file, command, network and compile operations;
this module cannot prevent a caller from bypassing it with another API.
"""

from __future__ import annotations

import hashlib
import json
import shlex
import subprocess
import threading
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler


class ErrorCode:
    """Stable error-code strings exposed to callers and audit consumers."""

    PATH_OUTSIDE_PROJECT = "PATH_OUTSIDE_PROJECT"
    PATH_NOT_ALLOWED = "PATH_NOT_ALLOWED"
    PATH_NOT_FOUND = "PATH_NOT_FOUND"
    WRITE_PATH_NOT_ALLOWED = "WRITE_PATH_NOT_ALLOWED"
    DELETE_DENIED = "DELETE_DENIED"
    COMMAND_NOT_ALLOWED = "COMMAND_NOT_ALLOWED"
    COMMAND_FORMAT_INVALID = "COMMAND_FORMAT_INVALID"
    NETWORK_DOMAIN_NOT_ALLOWED = "NETWORK_DOMAIN_NOT_ALLOWED"
    COMPILE_FAILURE_LIMIT_EXCEEDED = "COMPILE_FAILURE_LIMIT_EXCEEDED"
    OPERATION_ALREADY_EXECUTED = "OPERATION_ALREADY_EXECUTED"
    AUDIT_LOG_FAILURE = "AUDIT_LOG_FAILURE"


class SafetyViolation(RuntimeError):
    """A tool-layer refusal with a machine-readable error code."""

    def __init__(
        self,
        code: str,
        action: str,
        target: str,
        message: str,
    ) -> None:
        self.code = str(code)
        self.action = str(action)
        self.target = str(target)
        self.message = str(message)
        super().__init__(f"[{self.code}] {self.message}")

    def to_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "action": self.action,
            "target": self.target,
            "message": self.message,
        }


class _NoRedirect(HTTPRedirectHandler):
    """Keep a whitelisted request from silently following a new host."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class _AuditLogger:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def append(self, event: Mapping[str, Any]) -> None:
        line = json.dumps(dict(event), ensure_ascii=False, sort_keys=True)
        with self._lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(line + "\n")


def _load_mapping(source: str | Path | Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(source, Mapping):
        return dict(source)
    payload = json.loads(Path(source).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Safety policy must be a JSON object: {source}")
    return payload


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _basename(value: str) -> str:
    return Path(value.replace("\\", "/")).name.casefold()


def _within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


class SafetySandbox:
    """Apply explicit local policies before an Agent operation is executed.

    The default repository policy is intentionally deny-by-default for writes,
    deletion, commands and network.  Read-only checks are allowed inside the
    project root and may be repeated without triggering the side-effect guard.
    """

    def __init__(
        self,
        project_root: str | Path,
        *,
        paths_config: str | Path | Mapping[str, Any] | None = None,
        commands_config: str | Path | Mapping[str, Any] | None = None,
        network_config: str | Path | Mapping[str, Any] | None = None,
        audit_path: str | Path | None = None,
    ) -> None:
        self.project_root = Path(project_root).resolve()
        policy_root = self.project_root / "agent-operation-safety"
        self.paths = _load_mapping(
            paths_config
            if paths_config is not None
            else policy_root / "allowed_paths.json"
        )
        self.commands = _load_mapping(
            commands_config
            if commands_config is not None
            else policy_root / "allowed_commands.json"
        )
        self.network = _load_mapping(
            network_config
            if network_config is not None
            else policy_root / "network_policy.json"
        )

        self._read_roots = self._roots(
            list(self.paths.get("read_roots", []))
            + list(self.paths.get("asset_read_roots", []))
        )
        self._write_roots = self._roots(self.paths.get("write_roots", []))
        self._delete_roots = self._roots(self.paths.get("delete_roots", []))
        self._compile_failure_limit = int(self.paths.get("compile_failure_limit", 3))
        if self._compile_failure_limit < 1:
            raise ValueError("compile_failure_limit must be at least 1")

        self._audit_root = self._resolve_config_path(
            self.paths.get("audit_root", "agent-operation-safety/audit")
        )
        if not _within(self._audit_root, self.project_root):
            raise ValueError("audit_root must be inside the project root")
        configured_audit = audit_path or self.paths.get(
            "audit_log", "agent-operation-safety/audit/events.jsonl"
        )
        self.audit_path = self._resolve_config_path(configured_audit)
        if not _within(self.audit_path, self._audit_root):
            raise ValueError("audit_log must be inside audit_root")
        self._audit = _AuditLogger(self.audit_path)
        self._executed_operations: set[str] = set()
        self._compile_failures = 0

    @classmethod
    def from_project(cls, project_root: str | Path) -> "SafetySandbox":
        """Load the repository's checked-in default policy files."""

        return cls(project_root)

    @property
    def compile_failures(self) -> int:
        return self._compile_failures

    @property
    def compile_failure_limit(self) -> int:
        return self._compile_failure_limit

    def read_text(self, path: str | Path) -> str:
        """Read a project file and audit both allowed and denied attempts."""

        target = self._allowed_path(
            "read", path, self._read_roots, ErrorCode.PATH_NOT_ALLOWED
        )
        if not target.is_file():
            self._deny(
                "read",
                ErrorCode.PATH_NOT_FOUND,
                target,
                "Read target does not exist or is not a file.",
            )
        try:
            content = target.read_text(encoding="utf-8")
        except OSError as exc:
            self._deny(
                "read",
                ErrorCode.PATH_NOT_FOUND,
                target,
                f"Read target could not be opened: {exc}",
            )
        self._record("read", "allowed", target, details={"bytes": len(content)})
        return content

    def read_json(self, path: str | Path) -> Any:
        """Read JSON through the same project-path guard."""

        try:
            return json.loads(self.read_text(path))
        except json.JSONDecodeError as exc:
            self._deny(
                "read_json",
                ErrorCode.PATH_NOT_FOUND,
                path,
                f"Read target is not valid JSON: {exc}",
            )

    def write_text(
        self,
        path: str | Path,
        content: str,
        *,
        operation_id: str | None = None,
    ) -> Path:
        """Write only to an explicitly configured write root."""

        target = self._allowed_path(
            "write", path, self._write_roots, ErrorCode.WRITE_PATH_NOT_ALLOWED
        )
        operation_key = self._operation_key(
            "write",
            target,
            operation_id or hashlib.sha256(content.encode("utf-8")).hexdigest(),
        )
        self._check_repeat("write", target, operation_key)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        except OSError as exc:
            self._deny(
                "write",
                ErrorCode.WRITE_PATH_NOT_ALLOWED,
                target,
                f"Write target could not be opened: {exc}",
            )
        self._executed_operations.add(operation_key)
        self._record("write", "allowed", target, operation_id=operation_key)
        return target

    def delete_path(
        self,
        path: str | Path,
        *,
        operation_id: str | None = None,
    ) -> None:
        """Delete a file only when a policy explicitly allows its root.

        Recursive directory deletion is deliberately not exposed by this
        first version; it is a separate, higher-risk operation.
        """

        target = self._resolve_target(path)
        if not _within(target, self.project_root):
            self._deny(
                "delete",
                ErrorCode.PATH_OUTSIDE_PROJECT,
                target,
                "Delete target is outside the project root.",
            )
        if not any(_within(target, root) for root in self._delete_roots):
            self._deny(
                "delete",
                ErrorCode.DELETE_DENIED,
                target,
                "Deletion is not enabled for this path.",
            )
        if not target.is_file():
            self._deny(
                "delete",
                ErrorCode.PATH_NOT_FOUND,
                target,
                "Delete target is not a file.",
            )
        operation_key = self._operation_key(
            "delete", target, operation_id or "delete"
        )
        self._check_repeat("delete", target, operation_key)
        try:
            target.unlink()
        except OSError as exc:
            self._deny(
                "delete",
                ErrorCode.DELETE_DENIED,
                target,
                f"Delete target could not be removed: {exc}",
            )
        self._executed_operations.add(operation_key)
        self._record("delete", "allowed", target, operation_id=operation_key)

    def run_command(
        self,
        command: str | Sequence[str],
        *,
        cwd: str | Path | None = None,
        operation_id: str | None = None,
        timeout: float | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """Run an explicitly allowlisted command with ``shell=False``."""

        argv = self._parse_command(command)
        rules = self.commands.get("rules", [])
        if not self._command_matches(argv, rules):
            self._deny(
                "command",
                ErrorCode.COMMAND_NOT_ALLOWED,
                argv[0] if argv else "",
                "Command is not present in the allowed command policy.",
            )
        working_dir = self._resolve_target(cwd or self.project_root)
        if not _within(working_dir, self.project_root):
            self._deny(
                "command",
                ErrorCode.PATH_OUTSIDE_PROJECT,
                working_dir,
                "Command working directory is outside the project root.",
            )
        operation_key = self._operation_key(
            "command",
            " ".join(argv),
            operation_id or "command",
        )
        self._check_repeat("command", " ".join(argv), operation_key)
        try:
            result = subprocess.run(
                argv,
                cwd=str(working_dir),
                shell=False,
                check=False,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            self._record(
                "command",
                "error",
                " ".join(argv),
                operation_id=operation_key,
                details={"error_type": type(exc).__name__},
            )
            raise
        self._executed_operations.add(operation_key)
        self._record(
            "command",
            "allowed",
            " ".join(argv),
            operation_id=operation_key,
            details={"returncode": result.returncode},
        )
        return result

    def request_network(
        self,
        url: str,
        *,
        method: str = "GET",
        data: bytes | None = None,
        operation_id: str | None = None,
        timeout: float | None = None,
    ) -> bytes:
        """Request a URL only when its hostname is explicitly allowlisted."""

        try:
            parsed = urlsplit(url)
        except ValueError as exc:
            self._deny(
                "network",
                ErrorCode.NETWORK_DOMAIN_NOT_ALLOWED,
                url,
                f"URL format is invalid: {exc}",
            )
        hostname = (parsed.hostname or "").casefold().rstrip(".")
        if parsed.scheme.casefold() not in {"http", "https"} or not hostname:
            self._deny(
                "network",
                ErrorCode.NETWORK_DOMAIN_NOT_ALLOWED,
                self._network_target(parsed),
                "Only an HTTP(S) URL with an allowlisted hostname is supported.",
            )
        if not self._domain_allowed(hostname):
            self._deny(
                "network",
                ErrorCode.NETWORK_DOMAIN_NOT_ALLOWED,
                self._network_target(parsed),
                "Network hostname is not present in the network policy.",
            )
        operation_key = self._operation_key(
            "network",
            self._network_target(parsed),
            operation_id or method.upper(),
        )
        self._check_repeat("network", self._network_target(parsed), operation_key)
        request = Request(url, data=data, method=method.upper())
        opener = build_opener(_NoRedirect())
        try:
            response = opener.open(
                request,
                timeout=timeout or float(self.network.get("timeout_seconds", 10)),
            )
        except OSError as exc:
            self._record(
                "network",
                "error",
                self._network_target(parsed),
                operation_id=operation_key,
                details={"error_type": type(exc).__name__},
            )
            raise
        self._executed_operations.add(operation_key)
        self._record(
            "network",
            "allowed",
            self._network_target(parsed),
            operation_id=operation_key,
            details={"method": method.upper(), "status": response.status},
        )
        return response.read()

    def record_compile_result(
        self,
        success: bool,
        *,
        operation_id: str = "compile",
    ) -> dict[str, Any]:
        """Record a compile result and trip after consecutive failures exceed 3."""

        if success:
            self._compile_failures = 0
            self._record(
                "compile",
                "allowed",
                "compile",
                operation_id=operation_id,
                details={"success": True, "failure_count": 0},
            )
            return {"allowed": True, "failure_count": 0}

        if self._compile_failures >= self._compile_failure_limit:
            self._deny(
                "compile",
                ErrorCode.COMPILE_FAILURE_LIMIT_EXCEEDED,
                "compile",
                "Consecutive compile failure limit has been reached.",
                details={"failure_count": self._compile_failures},
            )
        self._compile_failures += 1
        self._record(
            "compile",
            "allowed",
            "compile",
            operation_id=operation_id,
            details={
                "success": False,
                "failure_count": self._compile_failures,
                "failure_limit": self._compile_failure_limit,
            },
        )
        return {"allowed": True, "failure_count": self._compile_failures}

    def _roots(self, values: Any) -> list[Path]:
        if not isinstance(values, list):
            raise ValueError("Safety path roots must be arrays")
        roots = [self._resolve_config_path(value) for value in values]
        for root in roots:
            if not _within(root, self.project_root):
                raise ValueError(f"Safety path root is outside project: {root}")
        return roots

    def _resolve_config_path(self, value: str | Path) -> Path:
        target = Path(value)
        if not target.is_absolute():
            target = self.project_root / target
        return target.resolve()

    def _resolve_target(self, value: str | Path) -> Path:
        target = Path(value)
        if not target.is_absolute():
            target = self.project_root / target
        return target.resolve()

    def _allowed_path(
        self,
        action: str,
        path: str | Path,
        roots: Sequence[Path],
        denied_code: str,
    ) -> Path:
        target = self._resolve_target(path)
        if not _within(target, self.project_root):
            self._deny(
                action,
                ErrorCode.PATH_OUTSIDE_PROJECT,
                target,
                "Path is outside the project root.",
            )
        if not any(_within(target, root) for root in roots):
            self._deny(
                action,
                denied_code,
                target,
                "Path is not present in the operation policy.",
            )
        return target

    def _parse_command(self, command: str | Sequence[str]) -> list[str]:
        if isinstance(command, str):
            if any(token in command for token in ("&", "|", ";", "<", ">", "`", "$")):
                self._deny(
                    "command",
                    ErrorCode.COMMAND_FORMAT_INVALID,
                    command,
                    "Shell metacharacters are not accepted.",
                )
            try:
                argv = shlex.split(command, posix=False)
            except ValueError as exc:
                self._deny(
                    "command",
                    ErrorCode.COMMAND_FORMAT_INVALID,
                    command,
                    f"Command format is invalid: {exc}",
                )
        elif isinstance(command, Sequence):
            argv = [str(item) for item in command]
        else:
            self._deny(
                "command",
                ErrorCode.COMMAND_FORMAT_INVALID,
                repr(command),
                "Command must be a string or an argument sequence.",
            )
        if not argv or any(not item for item in argv):
            self._deny(
                "command",
                ErrorCode.COMMAND_FORMAT_INVALID,
                repr(command),
                "Command must contain a non-empty executable.",
            )
        return argv

    def _command_matches(self, argv: Sequence[str], rules: Any) -> bool:
        if not isinstance(rules, list) or not argv:
            return False
        executable = _basename(argv[0])
        for rule in rules:
            if not isinstance(rule, Mapping):
                continue
            if _basename(str(rule.get("executable", ""))) != executable:
                continue
            prefix = rule.get("args_prefix", [])
            if not isinstance(prefix, list):
                continue
            if list(argv[1 : 1 + len(prefix)]) == [str(item) for item in prefix]:
                return True
        return False

    def _domain_allowed(self, hostname: str) -> bool:
        domains = self.network.get("allowed_domains", [])
        if not isinstance(domains, list):
            return False
        for value in domains:
            domain = str(value).casefold().rstrip(".")
            if domain.startswith("*."):
                suffix = domain[2:]
                if hostname.endswith("." + suffix) and hostname != suffix:
                    return True
            elif hostname == domain:
                return True
        return False

    def _network_target(self, parsed: Any) -> str:
        path = parsed.path or "/"
        return f"{parsed.scheme}://{parsed.hostname or '<invalid>'}{path}"

    def _operation_key(self, action: str, target: Any, operation_id: str) -> str:
        return f"{action}:{target}:{operation_id}"

    def _check_repeat(self, action: str, target: Any, operation_key: str) -> None:
        if operation_key in self._executed_operations:
            self._deny(
                action,
                ErrorCode.OPERATION_ALREADY_EXECUTED,
                target,
                "The same side-effect operation was already executed.",
                operation_id=operation_key,
            )

    def _record(
        self,
        action: str,
        status: str,
        target: Any,
        *,
        code: str | None = None,
        operation_id: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        event: dict[str, Any] = {
            "timestamp": _utc_now(),
            "action": action,
            "status": status,
            "target": str(target),
        }
        if code:
            event["code"] = code
        if operation_id:
            event["operation_id"] = operation_id
        if details:
            event["details"] = dict(details)
        try:
            self._audit.append(event)
        except OSError as exc:
            raise SafetyViolation(
                ErrorCode.AUDIT_LOG_FAILURE,
                action,
                str(target),
                f"Audit log could not be written: {exc}",
            ) from exc

    def _deny(
        self,
        action: str,
        code: str,
        target: Any,
        message: str,
        *,
        operation_id: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        self._record(
            action,
            "denied",
            target,
            code=code,
            operation_id=operation_id,
            details=details,
        )
        raise SafetyViolation(code, action, str(target), message)


__all__ = ["ErrorCode", "SafetySandbox", "SafetyViolation"]
