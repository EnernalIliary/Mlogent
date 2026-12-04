"""Small, separate Python repository symbol index used by ``kb search --kind code``.

This is deliberately not a knowledge retriever: it records Python AST symbols,
imports and statically visible calls. Mindcode and mlog call graphs are not
claimed until their parsers are authoritative.
"""
from __future__ import annotations

import ast
from functools import lru_cache
import hashlib
import os
from pathlib import Path
import subprocess


def _files(root: Path) -> list[Path]:
    root = Path(root).resolve()
    try:
        raw = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--", "*.py"],
                            check=True, capture_output=True).stdout
        rels = [p for p in raw.decode("utf-8", "replace").split("\0") if p]
    except (OSError, subprocess.CalledProcessError):
        rels = [p.relative_to(root).as_posix() for p in root.rglob("*.py")
                if not any(x in {".git", "out", "__pycache__"} for x in p.parts)]
    excluded = {".git", "out", "tests", "__pycache__", ".venv", "venv"}
    files = []
    for rel in rels:
        relative = Path(rel)
        if (relative.is_absolute() or not relative.parts
                or any(part in ("", ".", "..") for part in relative.parts)
                or any(part.casefold() in excluded for part in relative.parts)):
            continue
        path = root / relative
        current = root
        try:
            # Reject a file or directory symlink before asking whether the
            # final path is a file, since Path.is_file() follows symlinks.
            has_symlink = False
            for part in relative.parts:
                current = current / part
                if current.is_symlink():
                    has_symlink = True
                    break
            if has_symlink:
                continue
            resolved = path.resolve(strict=True)
        except OSError:
            continue
        if resolved.is_file() and (resolved == root or root in resolved.parents):
            files.append(path)
    return files


def _stamp(root: Path) -> tuple:
    """Fingerprint indexed source bytes, independent of filesystem timestamps."""
    rows = []
    for path in _files(root):
        try:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            rows.append((path.as_posix(), digest))
        except OSError:
            pass
    return tuple(rows)


def _name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return _name(node.value) + "." + node.attr
    if isinstance(node, ast.Call):
        return _name(node.func)
    return ""


@lru_cache(maxsize=4)
def _index(root_text: str, stamp: tuple) -> tuple[list[dict], dict]:
    del stamp
    root = Path(root_text)
    symbols, files = [], {}
    for path in _files(root):
        rel = path.relative_to(root).as_posix()
        try:
            source = path.read_text(encoding="utf-8-sig")
            tree = ast.parse(source, filename=rel)
        except (OSError, SyntaxError, UnicodeError):
            continue
        files[rel] = source.splitlines()
        module = Path(rel).with_suffix("").as_posix().replace("/", ".")
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                end = getattr(node, "end_lineno", node.lineno)
                text = "\n".join(files[rel][node.lineno - 1:end])
                calls = sorted({_name(n.func) for n in ast.walk(node)
                                if isinstance(n, ast.Call) and _name(n.func)})
                symbols.append({"name": node.name, "kind": "class" if isinstance(node, ast.ClassDef) else "function",
                                "path": rel, "start": node.lineno, "end": end,
                                "module": module, "calls": calls, "text": text})
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                names = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                         else [node.module or ""])
                symbols.append({"name": " ".join(names), "kind": "import", "path": rel,
                                "start": node.lineno, "end": node.lineno,
                                "module": module, "calls": [],
                                "text": "\n".join(files[rel][node.lineno - 1:node.lineno])})
    return symbols, files


def search(query: str, k: int = 6, *, root: str | os.PathLike) -> list[dict]:
    """Search Python symbols and return source locations; never invent call edges."""
    root_path = Path(root).resolve()
    stamp = _stamp(root_path)
    symbols, _ = _index(str(root_path), stamp)
    terms = [t.casefold() for t in __import__("re").findall(r"[A-Za-z_][A-Za-z0-9_]*", query)]
    if not terms:
        return []
    hits = []
    for item in symbols:
        text = " ".join((item["name"], item["kind"], item["module"],
                         " ".join(item["calls"]), item["text"])).casefold()
        name = item["name"].casefold()
        matched = sum(1 for t in set(terms) if t in text)
        if not matched:
            continue
        score = matched + (2 if any(t == name for t in terms) else 0)
        hits.append((score, item))
    hits.sort(key=lambda pair: (-pair[0], pair[1]["path"], pair[1]["start"]))
    return [{**item, "score": score, "language": "python", "parser": "python-ast"}
            for score, item in hits[:max(1, min(int(k), 50))]]
