"""Project naming and collision rules shared by all ingestion surfaces."""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

_MAX_PROJECT_DIR_LEN = 80


def win_long_path(path: Path, *, force: bool = False) -> Path:
    """Return a Windows extended-length path to avoid MAX_PATH (260).

    No-op on POSIX systems. Pass force=True for directory roots that will
    be walked recursively (e.g. rglob or shutil.rmtree) so descendant
    paths exceeding 260 chars also inherit the extended-length prefix.
    """
    if os.name != "nt":
        return path
    raw = str(path)
    if raw.startswith("\\\\?\\"):
        return path
    resolved = os.path.abspath(raw)
    if not force and len(resolved) < 240:
        return path
    if resolved.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + resolved[2:])
    return Path("\\\\?\\" + resolved)


def normalize_project_name(name: str, fallback: str = "project") -> str:
    candidate = (name or "").strip() or fallback
    candidate = re.sub(r"[^A-Za-z0-9._ -]+", "_", candidate).strip(" ._")
    return candidate or "project"


def _bounded_dir_name(base_name: str) -> str:
    if len(base_name) <= _MAX_PROJECT_DIR_LEN:
        return base_name
    digest = hashlib.sha1(base_name.encode("utf-8")).hexdigest()[:8]
    prefix = base_name[: _MAX_PROJECT_DIR_LEN - 9].rstrip(" ._") or "project"
    return f"{prefix}_{digest}"


def create_unique_project_dir(upload_root: Path, project_name: str) -> Path:
    win_long_path(upload_root).mkdir(parents=True, exist_ok=True)
    base_name = _bounded_dir_name(normalize_project_name(project_name))
    candidate = upload_root / base_name
    suffix = 2
    while win_long_path(candidate).exists():
        candidate = upload_root / f"{base_name}_{suffix}"
        suffix += 1
    win_long_path(candidate).mkdir(parents=True, exist_ok=False)
    return candidate


def next_available_path(path: Path) -> Path:
    if not win_long_path(path).exists():
        return path
    suffix = 2
    while True:
        candidate = path.with_name(f"{path.stem}_{suffix}{path.suffix}")
        if not win_long_path(candidate).exists():
            return candidate
        suffix += 1


def safe_relative_path(raw: str | Path, base: Path) -> Path:
    path = Path(raw)
    if path.is_absolute():
        raise ValueError(f"Absolute path rejected: {raw!r}")
    try:
        (base / path).resolve().relative_to(base.resolve())
    except ValueError as exc:
        raise ValueError(f"Path traversal rejected: {raw!r}") from exc
    return path
