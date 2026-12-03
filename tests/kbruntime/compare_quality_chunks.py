"""Compare schema-2 Knowledge indexes read-only, ignoring vectors and raw-byte hashes."""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3


def read_index(path: Path) -> tuple[dict, list, list]:
    uri = path.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        connection.execute("PRAGMA query_only=ON")
        if connection.execute("PRAGMA integrity_check").fetchone() != ("ok",):
            raise ValueError(f"SQLite integrity check failed: {path}")
        meta = dict(connection.execute("SELECT key,value FROM index_meta"))
        chunks = []
        for *columns, encoded in connection.execute(
            "SELECT id,path,start,end,kind,heading,text,meta_json FROM chunks ORDER BY id"
        ):
            metadata = json.loads(encoded)
            metadata.pop("content_hash", None)
            chunks.append([*columns, metadata])
        sources = list(connection.execute(
            "SELECT path, count(*), content_hash FROM chunks "
            "GROUP BY path, content_hash ORDER BY path, content_hash"
        ))
    return meta, chunks, sources


def fingerprints(chunks: list) -> str:
    encoded = json.dumps(chunks, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, nargs="+")
    args = parser.parse_args()
    if len(args.database) not in (1, 2):
        parser.error("pass one database to export fingerprints or two to compare")
    results = [read_index(path) for path in args.database]
    result = [
        {"metadata": meta, "chunks": len(chunks), "sources": sources,
         "chunk_kinds": dict(Counter(chunk[4] for chunk in chunks)),
         "logical_chunks_sha256": fingerprints(chunks)}
        for meta, chunks, sources in results
    ]
    if len(results) == 1:
        print(json.dumps(result[0], ensure_ascii=False, indent=2))
        return 0
    equal = results[0][1] == results[1][1]
    print(json.dumps({"logical_chunks_equal": equal, "indexes": result},
                     ensure_ascii=False, indent=2))
    return 0 if equal else 1


if __name__ == "__main__":
    raise SystemExit(main())
