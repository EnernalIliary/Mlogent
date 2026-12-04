#!/usr/bin/env python3
"""Verify the frozen source files in an extracted Mlogent MCP release."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def verify(root: Path) -> tuple[str, int]:
    root = root.resolve()
    manifest = root / "KNOWLEDGE-CORPUS.sha256"
    lines = manifest.read_text(encoding="utf-8").splitlines()
    headers = {}
    entries = []
    body = False
    for line in lines:
        if not line:
            body = True
            continue
        if not body:
            key, value = line.split(" ", 1)
            headers[key] = value
            continue
        digest, rel = line.split("  ", 1)
        entries.append((rel, digest))

    if headers.get("file_count") != "130" or len(entries) != 130:
        raise ValueError(f"expected 130 manifest entries; header={headers.get('file_count')} rows={len(entries)}")
    if len({rel for rel, _digest in entries}) != len(entries):
        raise ValueError("manifest contains duplicate source paths")

    for rel, expected in entries:
        path = (root / rel).resolve()
        try:
            path.relative_to(root)
        except ValueError as exc:
            raise ValueError(f"manifest path escapes release root: {rel}") from exc
        if not path.is_file():
            raise ValueError(f"manifest source is missing: {rel}")
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"source SHA-256 mismatch: {rel}")

    snapshot = hashlib.sha256("\n".join(
        f"{rel} {digest}" for rel, digest in sorted(entries)
    ).encode()).hexdigest()
    if headers.get("corpus_sha256") != snapshot:
        raise ValueError("manifest corpus SHA-256 does not match its entries")
    if headers.get("frozen_b2_sha256") != snapshot:
        raise ValueError("packaged corpus does not match the frozen B2 snapshot")
    metadata = json.loads((root / "RELEASE-METADATA.json").read_text(encoding="utf-8"))
    revision = metadata.get("source_revision")
    if (metadata.get("schema") != "mlogent-release-metadata/v1"
            or not isinstance(revision, str) or len(revision) != 40
            or any(ch not in "0123456789abcdef" for ch in revision.lower())
            or metadata.get("source_worktree_dirty") is not False
            or metadata.get("knowledge_corpus_sha256") != snapshot):
        raise ValueError("release provenance is missing, dirty, or not bound to this frozen corpus")
    return snapshot, len(entries)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1],
                        help="extracted release directory")
    args = parser.parse_args()
    try:
        digest, count = verify(args.root)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"PASS: {count} knowledge files match frozen B2 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
