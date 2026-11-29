"""Evaluate independent knowledge retrieval modes against hand-reviewed gold paths."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
if TOOLS.as_posix() not in sys.path:
    sys.path.insert(0, str(TOOLS))
_scheduler_tmp = tempfile.TemporaryDirectory(prefix="mlog-kbeval-scheduler-")
os.environ["MLOG_RESOURCE_DB"] = str(Path(_scheduler_tmp.name) / "scheduler.sqlite3")

import kb
import structured_query

GOLD = ROOT / "tests" / "kbruntime" / "golden_knowledge.jsonl"
QUALITY_LABELS = ROOT / "tests" / "kbruntime" / "knowledge_quality_pilot.jsonl"


def _load():
    rows = [json.loads(line) for line in GOLD.read_text(encoding="utf-8").splitlines() if line.strip()]
    missing = [g["id"] for row in rows for g in row.get("gold_paths", [])
               if not (ROOT / g.split("#", 1)[0]).is_file()]
    if missing:
        raise ValueError("gold source paths are missing: " + ", ".join(missing))
    return rows


def _load_quality_labels():
    labels = [json.loads(line) for line in QUALITY_LABELS.read_text(encoding="utf-8").splitlines()
              if line.strip()]
    source_queries = {row["id"]: row["query"] for row in _load()}
    ids = [row["id"] for row in labels]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate id in knowledge quality labels")
    allowed = {"answerable", "unsupported", "out_of_scope", "ambiguous"}
    for row in labels:
        if row.get("knowledge_answerability") not in allowed:
            raise ValueError("invalid knowledge_answerability label for " + row["id"])
        if row.get("system_answerability") is not None:
            raise ValueError("knowledge retrieval evaluation cannot assign system_answerability: " + row["id"])
        if row.get("split") not in {"pilot", "calibration", "validation"}:
            raise ValueError("invalid split for " + row["id"])
        if not row.get("query") or not row.get("topic_group") or not row.get("label_reason"):
            raise ValueError("query, topic_group and label_reason are required for " + row["id"])
        if row.get("knowledge_answerability") == "answerable" and not row.get("evidence"):
            raise ValueError("answerable sample requires evidence: " + row["id"])
        if row.get("knowledge_answerability") != "answerable" and not (
                row.get("evidence_gap") or row.get("evidence")):
            raise ValueError("negative/ambiguous sample requires checked evidence or evidence_gap: " + row["id"])
        for evidence in row.get("evidence", []):
            path = evidence.get("path", "")
            if not path or not (ROOT / path.split("#", 1)[0]).is_file():
                raise ValueError("quality evidence path is missing: " + path)
        if row["id"] in source_queries and source_queries[row["id"]] != row.get("query"):
            raise ValueError("query differs from source dataset for " + row["id"])
    groups = {}
    for row in labels:
        group = row["topic_group"]
        split = row["split"]
        if group in groups and groups[group] != split:
            raise ValueError("topic group crosses splits: " + group)
        groups[group] = split
    return {row["id"]: row for row in labels}


def _metrics(samples):
    answerable = [s for s in samples if s["gold"]]
    no_gold_path = [s for s in samples if not s["gold"]]
    norm = lambda path: path.split("#", 1)[0]
    hit1 = sum(bool({norm(p) for p in s["paths"][:1]} & {norm(p) for p in s["gold"]})
               for s in answerable)
    hit6 = sum(bool({norm(p) for p in s["paths"][:6]} & {norm(p) for p in s["gold"]})
               for s in answerable)
    mrr = []
    precision, recall = [], []
    wrong_version = contaminating = 0
    returned = 0
    for s in answerable:
        gold = {norm(p) for p in s["gold"]}
        rank = next((i + 1 for i, p in enumerate(s["paths"]) if norm(p) in gold), None)
        mrr.append(1 / rank if rank else 0)
        found = len({norm(p) for p in s["paths"][:6]} & gold)
        precision.append(found / 6)
        recall.append(found / len(set(s["gold"])))
    for s in samples:
        returned += len(s["paths"])
        if s.get("version"):
            wrong_version += sum(1 for verlist in s["versions"][:6]
                                 if not any(s["version"].casefold() in str(v).casefold()
                                            for v in (verlist or [])))
        contaminating += sum(1 for p in s["paths"][:6]
                             if not (p.startswith("knowledge/") or p.startswith("00-data/")))
    abstain = sum(not s["paths"] for s in no_gold_path)
    return {
        "questions_with_gold_paths": len(answerable),
        "questions_without_retrieval_gold_paths": len(no_gold_path),
        "hit_at_1": hit1 / len(answerable) if answerable else None,
        "hit_at_6": hit6 / len(answerable) if answerable else None,
        "precision_at_6": sum(precision) / len(precision) if precision else None,
        "recall_at_6": sum(recall) / len(recall) if recall else None,
        "mrr": sum(mrr) / len(mrr) if mrr else None,
        "no_gold_path_empty_result_rate": abstain / len(no_gold_path) if no_gold_path else None,
        "wrong_version_hits_at_6": wrong_version,
        "out_of_corpus_hits_at_6": contaminating,
        "returned_hits": returned,
    }


def _signal_snapshot(query, hits, mode, *, structured=None, version=None,
                     domain=None, status=None):
    """Capture raw retrieval/evidence signals without calling them confidence."""
    top = hits[0] if hits else {}
    second = hits[1] if len(hits) > 1 else {}
    score1, score2 = top.get("score"), second.get("score")
    sim1, sim2 = top.get("sim"), second.get("sim")
    # FTS's trigram evidence can be measured directly. Sparse mode has no
    # embedding similarity; keep cosine null instead of manufacturing a value.
    try:
        terms = kb._fts_query(query).split(" OR ")
        terms = [term.strip('"') for term in terms if term]
        body = str(top.get("text") or "").casefold()
        covered = sum(1 for term in terms if term.casefold() in body)
        coverage = covered / len(terms) if terms else None
    except Exception:
        terms, covered, coverage = [], 0, None
    structured_status = (structured or {}).get("status")
    top_versions = top.get("game_version")
    if isinstance(top_versions, str):
        top_versions = [top_versions]
    if version is None:
        version_outcome = "not_requested"
    elif not hits:
        version_outcome = "no_candidate"
    else:
        version_outcome = "match" if kb._version_matches(version, top_versions or []) else "mismatch"
    domain_outcome = ("not_requested" if domain is None else
                      "no_candidate" if not hits else
                      "match" if str(top.get("domain") or "").casefold() == domain.casefold()
                      else "mismatch")
    status_outcome = ("not_requested" if status is None else
                      "no_candidate" if not hits else
                      "match" if str(top.get("status") or "").casefold() == status.casefold()
                      else "mismatch")
    return {
        "retrieval_mode": mode,
        "top1_raw_score": score1,
        "top2_raw_score": score2,
        "score_margin": round(score1 - score2, 8)
                        if score1 is not None and score2 is not None else None,
        "top1_cosine": sim1 if mode in ("dense", "hybrid", "hybrid-rerank") else None,
        "top2_cosine": sim2 if mode in ("dense", "hybrid", "hybrid-rerank") else None,
        "cosine_available": mode in ("dense", "hybrid", "hybrid-rerank")
                            and sim1 is not None,
        "candidate_term_coverage": coverage,
        "candidate_terms": len(terms),
        "covered_candidate_terms": covered,
        "version_filter": version,
        "version_filter_outcome": version_outcome,
        "domain_filter": domain,
        "domain_filter_outcome": domain_outcome,
        "status_filter": status,
        "status_filter_outcome": status_outcome,
        "source_confidence_metadata": top.get("confidence"),
        "structured_fact_status": structured_status,
        "top1_source": top.get("source") or top.get("path"),
        "top1_game_version": top.get("game_version"),
        "candidate_count": len(hits),
    }


def evaluate(database: Path, *, modes=("dense", "sparse", "hybrid", "hybrid-rerank", "mcp")):
    old_db = kb.DB_PATH
    kb.DB_PATH = database.resolve()
    questions = _load()
    quality_labels = _load_quality_labels()
    report = {"schema": "knowledge-golden-eval/v2", "database": str(database.resolve()),
              "gold_source": str(GOLD.relative_to(ROOT)), "question_count": len(questions),
              "quality_label_source": str(QUALITY_LABELS.relative_to(ROOT)),
              "quality_label_counts": {},
              "modes": {}, "details": {}}
    for label in quality_labels.values():
        key = label["split"] + ":" + label["knowledge_answerability"]
        report["quality_label_counts"][key] = report["quality_label_counts"].get(key, 0) + 1
    try:
        for requested in modes:
            actual_mode = "hybrid" if requested == "hybrid-rerank" else requested
            rerank = requested == "hybrid-rerank"
            samples = []
            for row in questions:
                structured = structured_query.lookup(row["query"], version=row.get("version"))
                if requested == "mcp":
                    import mlog_mcp
                    result = mlog_mcp.HANDLERS["mlog_kb"]({
                        "query": row["query"], "k": 6, "version": row.get("version")})
                    if result.get("mode") == "structured" and result.get("status") == "found":
                        paths = [result["source"]]
                        vers = [[result.get("game_version")]]
                        feature_hits = [{"source": result.get("source"),
                                         "game_version": result.get("game_version"),
                                         "score": None, "sim": None,
                                         "confidence": result.get("confidence"),
                                         "text": result.get("value")}]
                        feature_mode = "structured"
                    else:
                        feature_hits = result.get("hits", [])
                        paths = [h.get("path", "") for h in feature_hits]
                        vers = [h.get("game_version", []) for h in feature_hits]
                        feature_mode = result.get("mode", "mcp")
                else:
                    hits = kb.search(row["query"], k=6, version=row.get("version"),
                                     mode=actual_mode, rerank=rerank)
                    paths = [h["path"] for h in hits]
                    vers = [h.get("game_version", []) for h in hits]
                    feature_hits = hits
                    feature_mode = actual_mode
                annotation = quality_labels.get(row["id"], {})
                sample = {"id": row["id"], "gold": row.get("gold_paths", []),
                          "paths": paths, "versions": vers, "version": row.get("version"),
                          "knowledge_answerability": annotation.get("knowledge_answerability", "unlabeled"),
                          "system_answerability": annotation.get("system_answerability"),
                          "system_evidence_routes": annotation.get("system_evidence_routes", []),
                          "topic_group": annotation.get("topic_group"),
                          "split": annotation.get("split"),
                          "evidence_paths": [e.get("path", "") for e in annotation.get("evidence", [])],
                          "signals": _signal_snapshot(
                              row["query"], feature_hits, feature_mode,
                              structured=structured, version=row.get("version"))}
                samples.append(sample)
            report["modes"][requested] = _metrics(samples)
            report["details"][requested] = samples
        return report
    finally:
        kb.DB_PATH = old_db


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("database", type=Path, help="temporary, staged, or explicitly selected KB SQLite file")
    parser.add_argument("--modes", default="dense,sparse,hybrid,hybrid-rerank,mcp",
                        help="comma-separated modes; choose sparse for a lightweight signal pass")
    args = parser.parse_args()
    modes = tuple(mode.strip() for mode in args.modes.split(",") if mode.strip())
    invalid = set(modes) - {"dense", "sparse", "hybrid", "hybrid-rerank", "mcp"}
    if invalid:
        parser.error("unknown modes: " + ", ".join(sorted(invalid)))
    result = evaluate(args.database, modes=modes)
    print(json.dumps(result, ensure_ascii=True))
