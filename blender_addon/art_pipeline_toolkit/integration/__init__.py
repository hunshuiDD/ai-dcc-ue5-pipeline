"""Integration entry points for the merged DCC-to-UE5 workflow."""

from .legacy import preflight_issues, write_shared_artifacts

__all__ = ["preflight_issues", "write_shared_artifacts"]
