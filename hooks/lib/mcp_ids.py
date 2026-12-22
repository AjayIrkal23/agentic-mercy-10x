"""mcp_ids.py: the repository an index question is about. The ids of its indexes come from `coverage.py`."""
from __future__ import annotations

from pathlib import Path

from .code_files import git_root, is_infra_root


def project_root(path) -> "Path | None":
    """Git root of `path`, None outside a repository and for the folders that are never indexed. Never raises."""
    try:
        root = git_root(Path(path)) if path else None
        return None if root is None or is_infra_root(root) else root
    except (OSError, RuntimeError, ValueError):
        return None
