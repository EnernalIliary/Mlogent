"""Build the release assets: four packages plus a checksum file.

Why packages instead of one zip
-------------------------------
The audiences do not overlap.  An agent harness wants the *skills* (a drop-in
directory).  A person writing mlog wants the *toolchain* (pure Python, runs
offline).  Someone quoting a fact wants the *knowledge* base (mother document +
data tables + evidence).  Someone deploying the MCP server wants neither tests
nor docs, but does want the service files.  Shipping one 6 MB zip makes all four
people download the other three audiences' files.

What is deliberately not in any package
---------------------------------------
* `logic-corpus/` (12.8 MB) and the vendored `Mindustry-Source/` / `Arc-Source/`
  trees: they are reference material for the anchors, and the toolchain works
  without them (`claims.py` treats them as external and only checks the shape).
* The Mindustry server jar and a JRE: licensing plus 150 MB.  `mlogsim` explains
  how to point at your own (`MLOGSIM_JAR` / `MLOGSIM_JAVA`).
* Private notes and personal data (`docs/联机调试世界.md`, `Mlog辅助-*`,
  `maps/大肥鱼的调试世界.msav`): not ours to publish.

Every file comes from `git ls-files`, so a package can never contain an
untracked leftover, and zips are written with a fixed timestamp so two builds of
the same commit produce the same bytes.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist", "release")
EPOCH = (2026, 11, 18, 0, 0, 0)


def tracked() -> list[str]:
    out = subprocess.run(["git", "-C", ROOT, "ls-files", "-z"],
                         stdout=subprocess.PIPE, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def keep_dev(rel: str) -> bool:
    """`tools/dev/` holds one-off probes; only the tools that ship are kept."""
    if not rel.startswith("tools/dev/"):
        return True
    return rel in ("tools/dev/README.md", "tools/dev/dump_game.py",
                   "tools/dev/bench.py", "tools/dev/fix_skill_links.py")


PACKAGES = {
    "toolchain": {
        "title": "mlog toolchain (pure Python)",
        "summary": "Static analysis, decoding, generation, scenario runs, differential "
                   "checks and the benchmark harness. No game install, no jar, no "
                   "third-party packages: `python gate.py` should pass everything that "
                   "does not need the Java executor.",
        "pick": lambda rel: (
            rel.startswith(("tools/", "rules/", "data/", "tests/", "docs/",
                            "scenes/", "bench/", "deploy/"))
            or rel in ("README.md", "README.zh-CN.md", "LICENSE", "CHANGELOG.md", "gate.py",
                       "MANIFEST.repo.sha256", ".gitattributes", ".dockerignore")
        ) and keep_dev(rel),
    },
    "knowledge": {
        "title": "mlog knowledge base",
        "summary": "The mother document for Mindustry mlog facts: 130+ articles, 12 "
                   "canonical data tables, 85 claims with anchored evidence, plus the "
                   "game data tables the generators read. Point `tools/kb.py` at this "
                   "directory to build a local index.",
        "pick": lambda rel: rel.startswith(("knowledge/", "data/game/")),
    },
    "skills": {
        "title": "agent skills (drop-in)",
        "summary": "Two skill packs for a DSH-style harness. Copy `mlog-agentskill/` "
                   "and `mindustry-blueprint/` into `~/.dsh/skills/` and the tools "
                   "inside each are self-contained.",
        "pick": lambda rel: rel.startswith(".dsh/skills/"),
        "strip": ".dsh/skills/",
    },
    "mcp": {
        "title": "MCP server (deployable)",
        "summary": "The HTTP form of the MCP server plus everything it reads: `tools/`, "
                   "`rules/`, `data/`, `knowledge/` (for `mlog_kb`), and the systemd "
                   "unit / Dockerfile / reverse-proxy notes under `deploy/`. No tests: a "
                   "server needs the interpreter and its data, and `mlog_doctor` says "
                   "what is missing. "
                   "Start with `python tools/mlog_mcp_http.py --port 8765 --token ...`.",
        # knowledge/ is here because `mlog_kb` reads it: a server that answers
        # "what is core-shard called in Chinese" needs the articles, and the
        # whole base is 1.35 MB -- cheaper than a tool that always returns zero.
        "pick": lambda rel: (
            rel.startswith(("tools/", "rules/", "data/", "deploy/", "knowledge/", "docs/",
                            "Logic/", "dsh-preset-mlog/", "mindustry-blueprint/"))
            or rel in ("README.md", "README.zh-CN.md", "LICENSE", "CHANGELOG.md", "SECURITY.md",
                       "docs/MCP部署.md", ".dockerignore")
        ) and keep_dev(rel),
    },
}


SCRUB = [
    ("F:\\OneDrive\\桌面\\AtomicStates", "<repo>"),
    ("F:/OneDrive/桌面/AtomicStates", "<repo>"),
    ("F:\\OneDrive\\文档\\deepseek-harness\\default-workspace\\kb-stage", "<stage>"),
    ("F:/OneDrive/文档/deepseek-harness/default-workspace/kb-stage", "<stage>"),
    ("F:\\\\OneDrive\\\\桌面\\\\AtomicStates", "<repo>"),
    ("F:\\\\OneDrive\\\\文档\\\\deepseek-harness\\\\default-workspace\\\\kb-stage",
     "<stage>"),
    ("C:\\\\Users\\\\lliary", "<home>"),
    ("F:/nonexistent-corpus", "<no-corpus>"),
    ("C:\\Users\\lliary", "<home>"),
    ("C:/Users/lliary", "<home>"),
]


def scrub(text: str) -> str:
    for old, new in SCRUB:
        text = text.replace(old, new)
    return text


def write(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def knowledge_source_records() -> list[tuple[str, str]]:
    """Return the exact 130-file source manifest used by the KB indexer."""
    from pathlib import Path
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import kb

    records = []
    for path, _kind in kb._corpus():
        records.append((kb._rel(path), hashlib.sha256(path.read_bytes()).hexdigest()))
    index = json.loads((kb.KNOWLEDGE_DIR / "index.json").read_text(encoding="utf-8"))
    for entry in index.get("data", []):
        rel = entry.get("path")
        path = Path(ROOT) / rel if isinstance(rel, str) else None
        if path is None or not path.is_file():
            raise SystemExit(f"knowledge index data source is missing: {rel!r}")
        records.append((rel, hashlib.sha256(path.read_bytes()).hexdigest()))
    records.sort()
    if len(records) != 130 or len({path for path, _digest in records}) != 130:
        raise SystemExit(f"knowledge corpus must contain exactly 130 unique files; got {len(records)}")
    frozen = json.loads(Path(ROOT, "tests/kbruntime/knowledge_quality_b2_manifest.json")
                        .read_text(encoding="utf-8"))
    expected = frozen.get("knowledge_snapshot", {}).get("corpus_sha256")
    actual = hashlib.sha256(
        "\n".join(f"{path} {digest}" for path, digest in records).encode()).hexdigest()
    if not expected or actual != expected:
        raise SystemExit(f"MCP source corpus is not the frozen B2 snapshot: {actual} != {expected}")
    return records


def write_knowledge_manifest(stage: str, records: list[tuple[str, str]],
                             frozen_b2_sha256: str) -> str:
    """Write a manifest bound to the bytes actually shipped in the MCP package."""
    lines = [f"{digest}  {path}" for path, digest in records]
    manifest = "\n".join(lines) + "\n"
    snapshot = hashlib.sha256("\n".join(f"{path} {digest}" for path, digest in records).encode()).hexdigest()
    if snapshot != frozen_b2_sha256:
        raise SystemExit(f"packaged source corpus differs from frozen B2: {snapshot} != {frozen_b2_sha256}")
    write(os.path.join(stage, "KNOWLEDGE-CORPUS.sha256"),
          f"corpus_sha256 {snapshot}\nfile_count {len(records)}\nfrozen_b2_sha256 {frozen_b2_sha256}\n\n{manifest}")
    return snapshot


def source_revision() -> tuple[str, bool]:
    revision = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"],
                              check=True, capture_output=True, text=True,
                              encoding="utf-8", errors="replace").stdout.strip()
    dirty = bool(subprocess.run(["git", "-C", ROOT, "status", "--porcelain"],
                                check=True, capture_output=True, text=True,
                                encoding="utf-8", errors="replace").stdout.strip())
    if len(revision) != 40 or any(ch not in "0123456789abcdef" for ch in revision.lower()):
        raise SystemExit(f"release source revision is not a full Git object ID: {revision!r}")
    return revision, dirty


def write_release_metadata(stage: str, revision: str, dirty: bool, corpus_sha256: str) -> None:
    metadata = {
        "schema": "mlogent-release-metadata/v1",
        "source_revision": revision,
        "source_worktree_dirty": dirty,
        "knowledge_corpus_sha256": corpus_sha256,
    }
    write(os.path.join(stage, "RELEASE-METADATA.json"),
          json.dumps(metadata, ensure_ascii=False, indent=2) + "\n")


def verify_knowledge_tree(root: str, records: list[tuple[str, str]], expected_snapshot: str) -> None:
    """Check manifest hashes and every file/directory reference in index.json."""
    from pathlib import Path
    base = Path(root).resolve()
    expected = dict(records)
    manifest_lines = (base / "KNOWLEDGE-CORPUS.sha256").read_text(encoding="utf-8").splitlines()
    expected_headers = [f"corpus_sha256 {expected_snapshot}", f"file_count {len(records)}",
                        f"frozen_b2_sha256 {expected_snapshot}"]
    if manifest_lines[:3] != expected_headers:
        raise SystemExit("MCP package knowledge corpus manifest does not match frozen B2")
    listed = [line for line in manifest_lines[4:] if line]
    if listed != [f"{digest}  {rel}" for rel, digest in records]:
        raise SystemExit("MCP package knowledge corpus manifest rows do not match source files")
    metadata = json.loads((base / "RELEASE-METADATA.json").read_text(encoding="utf-8"))
    revision = metadata.get("source_revision")
    if (metadata.get("schema") != "mlogent-release-metadata/v1"
            or not isinstance(revision, str) or len(revision) != 40
            or any(ch not in "0123456789abcdef" for ch in revision.lower())
            or metadata.get("source_worktree_dirty") is not False
            or metadata.get("knowledge_corpus_sha256") != expected_snapshot):
        raise SystemExit("MCP release provenance is missing, dirty, or not bound to the frozen corpus")
    for rel, digest in records:
        path = base / rel
        if not path.is_file():
            raise SystemExit(f"MCP package omitted indexed knowledge source: {rel}")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise SystemExit(f"MCP package changed indexed knowledge source: {rel}")
    index_path = base / "knowledge/index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    articles = [article.get("path") for domain in index.get("domains", [])
                for article in domain.get("articles", []) if isinstance(article.get("path"), str)]
    data_paths = [entry.get("path") for entry in index.get("data", [])
                  if isinstance(entry.get("path"), str)]
    for rel in articles + data_paths:
        if rel not in expected or not (base / rel).is_file():
            raise SystemExit(f"MCP package has a missing or unmanifested index reference: {rel}")
    for key in ("evidence",):
        for entry in index.get(key, []):
            rel = entry.get("path") if isinstance(entry, dict) else None
            if isinstance(rel, str) and not (base / rel).is_file():
                raise SystemExit(f"MCP package has a missing {key} reference: {rel}")
    for entry in index.get("evidence_dirs", []):
        rel = entry.get("path") if isinstance(entry, dict) else None
        if isinstance(rel, str) and not (base / rel).is_dir():
            raise SystemExit(f"MCP package has a missing evidence directory: {rel}")


def verify_mcp_archive(archive: str, records: list[tuple[str, str]], expected_snapshot: str) -> None:
    """Verify archive names, UTF-8 entries, source hashes, and extracted paths."""
    from pathlib import Path
    expected = dict(records)
    with tempfile.TemporaryDirectory(prefix="mcp-archive-verify-") as tmp:
        with zipfile.ZipFile(archive) as zf:
            bad = zf.testzip()
            if bad:
                raise SystemExit(f"MCP archive CRC failure: {bad}")
            names = set(zf.namelist())
            absent = sorted(set(expected) - names)
            if absent:
                raise SystemExit(f"MCP archive is missing corpus files: {absent[:8]}")
            for name, digest in records:
                info = zf.getinfo(name)
                if any(ord(char) > 127 for char in name) and not (info.flag_bits & 0x800):
                    raise SystemExit(f"MCP archive lacks UTF-8 filename flag: {name!r}")
                if hashlib.sha256(zf.read(info)).hexdigest() != digest:
                    raise SystemExit(f"MCP archive corpus hash mismatch: {name}")
            zf.extractall(tmp)
        for name, digest in records:
            path = Path(tmp, name)
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise SystemExit(f"MCP extracted corpus mismatch: {name}")
        verify_knowledge_tree(tmp, records, expected_snapshot)
        manifest_path = Path(tmp, "KNOWLEDGE-CORPUS.sha256")
        manifest_lines = manifest_path.read_text(encoding="utf-8").splitlines()
        if manifest_lines[:3] != [f"corpus_sha256 {expected_snapshot}", f"file_count {len(records)}",
                                  f"frozen_b2_sha256 {expected_snapshot}"]:
            raise SystemExit("MCP archive knowledge corpus manifest mismatch")
        actual_manifest = [line for line in manifest_lines[4:] if line]
        expected_manifest = [f"{digest}  {path}" for path, digest in records]
        if actual_manifest != expected_manifest:
            raise SystemExit("MCP archive per-file knowledge manifest mismatch")


def build(name: str, spec: dict, version: str, vdir: str, files: list[str]) -> str:
    picked = [f for f in files if spec["pick"](f)]
    if not picked:
        raise SystemExit("package %s is empty -- the filter is wrong" % name)
    stage = tempfile.mkdtemp(prefix="rel-%s-" % name)
    try:
        corpus_records = knowledge_source_records() if name == "mcp" else []
        corpus_paths = {path for path, _digest in corpus_records}
        corpus_digests = dict(corpus_records)
        if name == "skills":
            from pathlib import Path
            sys.path.insert(0, os.path.join(ROOT, "tools"))
            import build_skills
            generated = Path(stage) / "generated"
            build_skills.build(generated)
            build_skills.verify(generated)
            for child in generated.iterdir():
                shutil.move(str(child), os.path.join(stage, child.name))
            generated.rmdir()
            picked = []
        prefix = spec.get("strip", "")
        for rel in picked:
            src = os.path.join(ROOT, rel)
            dst = os.path.join(stage, rel[len(prefix):] if prefix and rel.startswith(prefix) else rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            data = open(src, "rb").read()
            if b"\0" not in data[:4096]:
                try:
                    text = data.decode("utf-8")
                except UnicodeDecodeError:
                    pass
                else:
                    # Source manifests are content-addressed. Rewriting a path
                    # inside a corpus document would make the packaged corpus
                    # disagree with its SQLite index.
                    fixed = text if rel in corpus_paths else scrub(text)
                    if fixed != text:
                        data = fixed.encode("utf-8")
            with open(dst, "wb") as fh:
                fh.write(data)
        # Path scrubbing changes exported bytes; its integrity manifest must
        # describe the exported tree, rather than the original source checkout.
        if os.path.isfile(os.path.join(stage, 'MANIFEST.repo.sha256')):
            from pathlib import Path
            sys.path.insert(0, os.path.join(ROOT, 'tools'))
            import check_manifest
            write(os.path.join(stage, 'MANIFEST.repo.sha256'),
                  check_manifest.build(Path(stage)))
        expected_snapshot = None
        if name == "mcp":
            from pathlib import Path
            frozen_path = Path(ROOT, "tests/kbruntime/knowledge_quality_b2_manifest.json")
            frozen = json.loads(frozen_path.read_text(encoding="utf-8"))
            expected_snapshot = frozen["knowledge_snapshot"]["corpus_sha256"]
            write_knowledge_manifest(stage, corpus_records, expected_snapshot)
            revision, dirty = source_revision()
            write_release_metadata(stage, revision, dirty, expected_snapshot)
            verify_knowledge_tree(stage, corpus_records, expected_snapshot)
            for rel, _digest in corpus_records:
                staged = os.path.join(stage, rel)
                if not os.path.isfile(staged):
                    raise SystemExit(f"MCP package omitted indexed knowledge source: {rel}")
                if hashlib.sha256(open(staged, "rb").read()).hexdigest() != corpus_digests[rel]:
                    raise SystemExit(f"MCP package changed indexed knowledge source: {rel}")
        file_count = sum(len(names) for _, _, names in os.walk(stage))
        write(os.path.join(stage, "PACKAGE.txt"),
              "package : %s\nversion : %s\ntitle   : %s\nfiles   : %d\n\n%s\n\n"
              "verify  : sha256sum -c SHA256SUMS.txt   (from the download directory)\n"
              "note    : local paths in the evidence logs are rewritten to <repo>/<home>/<stage>\n"
              "repo    : https://github.com/EnernalIliary/Mlogent\n"
              % (name, version, spec["title"], file_count, spec["summary"]))
        out = os.path.join(vdir, "mlog-agent-%s-%s.zip" % (version, name))
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
            for dirpath, _dirs, names in os.walk(stage):
                _dirs.sort()
                for fn in sorted(names):
                    full = os.path.join(dirpath, fn)
                    rel = os.path.relpath(full, stage).replace("\\", "/")
                    info = zipfile.ZipInfo(rel, date_time=EPOCH)
                    info.compress_type = zipfile.ZIP_DEFLATED
                    info.external_attr = 0o644 << 16
                    with open(full, "rb") as fh:
                        zf.writestr(info, fh.read())
        if name == "mcp":
            verify_mcp_archive(out, corpus_records, expected_snapshot)
        return out
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def main(argv: list[str]) -> int:
    from pathlib import Path
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import check_manifest
    if check_manifest.verify(Path(ROOT)):
        return 1
    revision, dirty = source_revision()
    if dirty:
        print("refusing to build release from a dirty worktree", file=sys.stderr)
        return 1
    version = argv[1] if len(argv) > 1 else "0.0.0"
    vdir = os.path.join(DIST, "v%s" % version)
    os.makedirs(vdir, exist_ok=True)
    files = tracked()
    built = []
    for name, spec in PACKAGES.items():
        path = build(name, spec, version, vdir, files)
        built.append(path)
        print("%-40s %8.1f KB" % (os.path.basename(path), os.path.getsize(path) / 1024.0))
    lines = []
    for path in built:
        digest = hashlib.sha256(open(path, "rb").read()).hexdigest()
        lines.append("%s  %s" % (digest, os.path.basename(path)))
    write(os.path.join(vdir, "SHA256SUMS.txt"), "\n".join(lines) + "\n")
    print("wrote", os.path.join(vdir, "SHA256SUMS.txt"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
