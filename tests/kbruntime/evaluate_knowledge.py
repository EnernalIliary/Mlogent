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


def _load():
    rows = [json.loads(line) for line in GOLD.read_text(encoding="utf-8").splitlines() if line.strip()]
    missing = [g["id"] for row in rows for g in row.get("gold_paths", [])
               if not (ROOT / g.split("#", 1)[0]).is_file()]
    if missing:
        raise ValueError("gold source paths are missing: " + ", ".join(missing))
    return rows


def _metrics(samples):
    answerable = [s for s in samples if s["gold"]]
    no_answer = [s for s in samples if not s["gold"]]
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
    abstain = sum(not s["paths"] for s in no_answer)
    return {
        "answerable_questions": len(answerable), "no_answer_questions": len(no_answer),
        "hit_at_1": hit1 / len(answerable) if answerable else None,
        "hit_at_6": hit6 / len(answerable) if answerable else None,
        "precision_at_6": sum(precision) / len(precision) if precision else None,
        "recall_at_6": sum(recall) / len(recall) if recall else None,
        "mrr": sum(mrr) / len(mrr) if mrr else None,
        "no_answer_abstention_accuracy": abstain / len(no_answer) if no_answer else None,
        "wrong_version_hits_at_6": wrong_version,
        "out_of_corpus_hits_at_6": contaminating,
        "returned_hits": returned,
    }


def evaluate(database: Path, *, modes=("dense", "sparse", "hybrid", "hybrid-rerank", "mcp")):
    old_db = kb.DB_PATH
    kb.DB_PATH = database.resolve()
    questions = _load()
    report = {"schema": "knowledge-golden-eval/v1", "database": str(database.resolve()),
              "gold_source": str(GOLD.relative_to(ROOT)), "question_count": len(questions),
              "modes": {}, "details": {}}
    try:
        for requested in modes:
            actual_mode = "hybrid" if requested == "hybrid-rerank" else requested
            rerank = requested == "hybrid-rerank"
            samples = []
            for row in questions:
                if requested == "mcp":
                    import mlog_mcp
                    result = mlog_mcp.HANDLERS["mlog_kb"]({
                        "query": row["query"], "k": 6, "version": row.get("version")})
                    if result.get("mode") == "structured" and result.get("status") == "found":
                        paths = [result["source"]]
                        vers = [[result.get("game_version")]]
                    else:
                        paths = [h.get("path", "") for h in result.get("hits", [])]
                        vers = [h.get("game_version", []) for h in result.get("hits", [])]
                elif row.get("structured_fact") and requested == "mcp":
                    fact = structured_query.lookup(row["query"], version=row.get("version"))
                    paths = [fact["source"]] if fact and fact.get("status") == "found" else []
                    vers = [[fact.get("game_version")]] if paths else []
                else:
                    hits = kb.search(row["query"], k=6, version=row.get("version"),
                                     mode=actual_mode, rerank=rerank)
                    paths = [h["path"] for h in hits]
                    vers = [h.get("game_version", []) for h in hits]
                sample = {"id": row["id"], "gold": row.get("gold_paths", []),
                          "paths": paths, "versions": vers, "version": row.get("version")}
                samples.append(sample)
            report["modes"][requested] = _metrics(samples)
            report["details"][requested] = samples
        return report
    finally:
        kb.DB_PATH = old_db


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: evaluate_knowledge.py <temporary-or-staged-kb.sqlite3>")
    result = evaluate(Path(sys.argv[1]))
    print(json.dumps(result, ensure_ascii=True))
