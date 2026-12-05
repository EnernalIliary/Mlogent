#!/usr/bin/env python3
"""Release gate: the MCP archive must preserve the frozen 130-file B2 corpus."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import tempfile
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("build_release", ROOT / "tools" / "build_release.py")
assert SPEC and SPEC.loader
build_release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build_release)


def main() -> int:
    records = build_release.knowledge_source_records()
    frozen = json.loads((ROOT / "tests/kbruntime/knowledge_quality_b2_manifest.json").read_text(encoding="utf-8"))
    expected_snapshot = frozen["knowledge_snapshot"]["corpus_sha256"]
    assert len(records) == 130
    actual_snapshot = hashlib.sha256(
        "\n".join(f"{path} {digest}" for path, digest in records).encode()
    ).hexdigest()
    assert actual_snapshot == expected_snapshot

    with tempfile.TemporaryDirectory(prefix="mcp-corpus-release-gate-") as tmp:
        archive = build_release.build(
            "mcp", build_release.PACKAGES["mcp"], "corpus-gate", tmp,
            build_release.tracked(),
        )
        build_release.verify_mcp_archive(archive, records, expected_snapshot)
        import verify_knowledge_corpus
        with zipfile.ZipFile(archive) as zf:
            names = set(zf.namelist())
            for required in (
                "Logic/逻辑代码规范.md",
                "dsh-preset-mlog/README.md",
                "mindustry-blueprint/EMULATOR-CROSSCHECK.md",
                "mindustry-blueprint/REFERENCE.md",
                "mindustry-blueprint/SKILL.md",
            ):
                assert required in names, f"missing source document: {required}"
            frozen_index = json.loads(zf.read("knowledge/index.json"))
            article_paths = [article["path"] for domain in frozen_index.get("domains", [])
                             for article in domain.get("articles", [])]
            chinese = [path for path in article_paths if any(ord(ch) > 127 for ch in path)]
            assert len(chinese) == 15

            extracted = Path(tmp) / "extracted"
            extracted.mkdir()
            zf.extractall(extracted)
            assert verify_knowledge_corpus.verify(extracted) == (expected_snapshot, 130)

            # A damaged archive missing one Unicode source path must fail the gate.
            damaged = Path(tmp) / "missing-source.zip"
            missing = chinese[0]
            with zipfile.ZipFile(damaged, "w", zipfile.ZIP_DEFLATED) as out:
                for info in zf.infolist():
                    if info.filename != missing:
                        out.writestr(info, zf.read(info.filename))
            try:
                build_release.verify_mcp_archive(str(damaged), records, expected_snapshot)
            except SystemExit as exc:
                assert "missing corpus files" in str(exc)
            else:
                raise AssertionError("release gate accepted an archive missing a Unicode source file")

            damaged = Path(tmp) / "changed-source.zip"
            changed = records[0][0]
            with zipfile.ZipFile(archive) as original, zipfile.ZipFile(damaged, "w", zipfile.ZIP_DEFLATED) as out:
                for info in original.infolist():
                    payload = original.read(info.filename)
                    if info.filename == changed:
                        payload += b"tampered"
                    out.writestr(info, payload)
            try:
                build_release.verify_mcp_archive(str(damaged), records, expected_snapshot)
            except SystemExit as exc:
                assert "hash mismatch" in str(exc)
            else:
                raise AssertionError("release gate accepted a source file with a changed SHA-256")

        print(f"PASS: {len(records)} frozen corpus files; {len(chinese)} UTF-8 paths; archive extraction and hashes verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
