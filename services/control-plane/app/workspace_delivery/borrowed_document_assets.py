"""Borrow live document assets into isolation without claiming untouched copies."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path, PurePosixPath


_DOCUMENT_BORROW_ROOTS: tuple[str, ...] = (
    "docs",
    "output",
    "assets",
    "data",
    "website/documents",
    "website",
)
_MANIFEST_FILE = ".axon-si-borrowed-assets.json"
_SHA256_HEX_LENGTH = 64


def _manifest_path(checkout: Path) -> Path:
    """Keep the baseline beside, not inside, the worker-writable checkout."""
    return checkout.parent / _MANIFEST_FILE


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _normalized_relative_path(raw: object) -> str | None:
    text = str(raw or "").strip().removeprefix("./")
    path = PurePosixPath(text)
    if (
        not text
        or path.is_absolute()
        or any(part in {"", ".", ".."} for part in path.parts)
    ):
        return None
    return path.as_posix()


def _load_manifest_entries(checkout: Path) -> dict[str, str]:
    try:
        payload = json.loads(_manifest_path(checkout).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        return {}
    raw_files = payload.get("files")
    if not isinstance(raw_files, dict):
        return {}
    entries: dict[str, str] = {}
    for raw_path, raw_digest in raw_files.items():
        relative = _normalized_relative_path(raw_path)
        digest = str(raw_digest or "").strip().lower()
        if (
            relative
            and len(digest) == _SHA256_HEX_LENGTH
            and all(character in "0123456789abcdef" for character in digest)
        ):
            entries[relative] = digest
    return entries


def _record_borrowed_asset_baseline(checkout: Path, paths: list[str]) -> None:
    if not paths:
        return
    entries = _load_manifest_entries(checkout)
    for raw_path in paths:
        relative = _normalized_relative_path(raw_path)
        if not relative:
            continue
        target = checkout / relative
        try:
            if target.is_file() and not target.is_symlink():
                entries[relative] = _file_sha256(target)
        except OSError:
            continue
    manifest_path = _manifest_path(checkout)
    try:
        manifest_path.write_text(
            json.dumps({"schema_version": 1, "files": entries}, indent=2, sort_keys=True)
            + "\n",
            encoding="utf-8",
        )
    except OSError:
        # Borrowing remains useful if bookkeeping fails. Changed-path discovery
        # then fails closed by treating the copied files as delivery candidates.
        return


def unchanged_borrowed_asset_paths(isolation_root: Path) -> set[str]:
    """Return borrowed regular files whose bytes still match the trusted baseline."""
    root = isolation_root.resolve()
    unchanged: set[str] = set()
    for relative, expected in _load_manifest_entries(isolation_root).items():
        candidate = isolation_root / relative
        try:
            if candidate.is_symlink() or not candidate.is_file():
                continue
            if not candidate.resolve().is_relative_to(root):
                continue
            if _file_sha256(candidate) == expected:
                unchanged.add(relative)
        except (OSError, ValueError):
            continue
    return unchanged


def _should_copy_borrowed_file(source: Path, target: Path) -> bool:
    if source.is_symlink() or not source.is_file() or target.is_symlink():
        return False
    if not target.exists():
        return True
    try:
        return source.stat().st_mtime > target.stat().st_mtime
    except OSError:
        return False


def ensure_document_assets_borrowed(checkout: Path, bound_root: Path) -> list[str]:
    """Copy untracked or newer live documents into an isolation checkout."""
    copied: list[str] = []
    if not checkout.is_dir() or not bound_root.is_dir():
        return copied
    checkout_root = checkout.resolve()
    bound_root_resolved = bound_root.resolve()

    for relative in _DOCUMENT_BORROW_ROOTS:
        source_root = bound_root / relative
        if not source_root.is_dir():
            continue
        for source in source_root.rglob("*"):
            if not source.is_file() or source.name.startswith(".env"):
                continue
            try:
                rel = source.relative_to(bound_root)
                if not source.resolve().is_relative_to(bound_root_resolved):
                    continue
            except ValueError:
                continue
            target = checkout / rel
            if not _should_copy_borrowed_file(source, target):
                continue
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.parent.resolve().is_relative_to(checkout_root):
                    continue
                shutil.copy2(source, target, follow_symlinks=False)
                copied.append(rel.as_posix())
            except OSError:
                continue
    _record_borrowed_asset_baseline(checkout, copied)
    return copied


__all__ = ["ensure_document_assets_borrowed", "unchanged_borrowed_asset_paths"]
