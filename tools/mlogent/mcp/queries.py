"""Knowledge retrieval and simulator capability queries for MCP."""

def fidelity(args):
    import fidelity as _fid
    action = args.get("action") or "list"
    if action == "show":
        name = args.get("capability")
        got = _fid.lookup(name or "")
        if got is None:
            raise ValueError("unknown capability %r (action=list shows the names)" % name)
        return got
    if action == "explain":
        diff = args.get("difference") or {}
        if not isinstance(diff, dict):
            raise ValueError("difference must be an object {path,left,right}")
        line = _fid.annotate(diff)
        if line is None:
            return {"capability": None, "explained": False,
                    "note": "no known boundary covers this difference: treat it as real"}
        name = str(line).split(" (", 1)[0]
        return {"capability": name, "explained": True, "line": line,
                "detail": _fid.lookup(name)}
    table = _fid.load()
    rows = table.get("entries") or []
    counts: dict[str, int] = {}
    for row in rows:
        v = row.get("verdict") or "unknown"
        counts[v] = counts.get(v, 0) + 1
    return {"count": len(rows), "counts": counts,
            "capabilities": [{"name": r.get("id"), "verdict": r.get("verdict"),
                              "scope": r.get("scope"), "note": r.get("note")}
                             for r in rows]}


def knowledge(args):
    """Use exact structured facts first, then the unified knowledge retriever."""
    import json
    from pathlib import Path
    import kb_grep
    import official_terms
    query = (args.get("query") or "").strip()
    if not query:
        raise ValueError("query is required")
    k = max(1, min(int(args.get("k") or 6), 20))
    kind = args.get("kind") or "knowledge"
    version = args.get("version")
    domain = args.get("domain")
    status = args.get("status")
    rerank = args.get("rerank", False)
    if version is not None and (not isinstance(version, str) or not version.strip()):
        raise ValueError("version must be a non-empty string")
    if domain is not None and (not isinstance(domain, str) or not domain.strip()):
        raise ValueError("domain must be a non-empty string")
    if status is not None and (not isinstance(status, str) or not status.strip()):
        raise ValueError("status must be a non-empty string")
    if type(rerank) is not bool:
        raise ValueError("rerank must be a boolean")

    try:
        import structured_query
        fact = structured_query.lookup(query, version=version)
    except (ImportError, OSError, ValueError):
        fact = None
    if fact is not None:
        if domain and domain.casefold() != fact.get("domain", "data").casefold():
            return {"mode": "structured", "status": "unknown", "entity": fact.get("entity"),
                    "field": fact.get("field"), "message": "精确数值属于 data 域，不符合请求的领域过滤。"}
        if status and status.casefold() != "active":
            return {"mode": "structured", "status": "unknown", "entity": fact.get("entity"),
                    "field": fact.get("field"), "message": "精确数值数据状态为 active，不符合请求的状态过滤。"}
        return fact

    names = official_terms.lookup(query, include_turrets=any(w in query for w in ("炮台", "炮塔")))
    extra_ids = [row['id'] for row in names if row['id'] in query or row['zh_CN'] in query]
    expanded = " ".join([query, *extra_ids])

    # The product path uses the same scoped dense + FTS + RRF runtime as the
    # CLI whenever a built index is installed. Bare packages keep a stdlib-only
    # lexical fallback; absence of optional models degrades to indexed FTS.
    try:
        import kb
        if kb.DB_PATH.is_file():
            mode = "sparse"
            cached_model = any(kb.MODELS.glob("models--*bge-small-zh*"))
            if cached_model and kb.LIBS.is_dir():
                mode = "hybrid"
            try:
                hits = kb.search(expanded, k=k, scope=kind, version=version,
                                 domain=domain, status=status, mode=mode, rerank=rerank)
            except Exception:
                if mode != "hybrid":
                    raise
                mode = "sparse"
                hits = kb.search(expanded, k=k, scope=kind, version=version,
                                 domain=domain, status=status, mode=mode, rerank=rerank)
            return {"count": len(hits), "mode": mode,
                    "note": "Dense + SQLite FTS5 fused with RRF." if mode == "hybrid"
                            else "SQLite FTS5 only; embedding runtime is unavailable.",
                    "hits": hits,
                    "official_terms": names,
                    "terminology_source": official_terms.SOURCE,
                    "terminology_policy": "Use zh_CN for vanilla prose; preserve IDs in code. "
                                          "Aliases are search aids, not official translations. "
                                          "Mod content needs its own matching locale bundle."}
    except (ImportError, OSError, ValueError, SystemExit):
        pass

    hits = kb_grep.search(expanded, k=max(k, 20), include_docs=(kind == "all"))
    # Apply the same version/domain/status filters to the no-index fallback.
    try:
        import kb
        metadata = kb._corpus_metadata()
    except Exception:
        metadata = {}
    filtered = []
    for hit in hits:
        meta = metadata.get(hit.get("path", ""), {})
        versions = meta.get("game_version", [])
        if isinstance(versions, str):
            versions = [versions]
        if version and not kb._version_matches(version, versions):
            continue
        if domain and str(meta.get("domain", "")).casefold() != domain.casefold():
            continue
        if status and str(meta.get("status", "")).casefold() != status.casefold():
            continue
        filtered.append({**hit, **{k: meta.get(k) for k in
                                   ("document_id", "title", "domain", "status",
                                    "confidence", "game_version", "src")}})
        if len(filtered) >= k:
            break
    return {"count": len(filtered), "mode": "keyword",
            "note": "Dependency-free lexical fallback; indexed hybrid retrieval is not installed.",
            "hits": filtered,
            "official_terms": names,
            "terminology_source": official_terms.SOURCE,
            "terminology_policy": "Use zh_CN for vanilla prose; preserve IDs in code. "
                                  "Aliases are search aids, not official translations. "
                                  "Mod content needs its own matching locale bundle."}


