#!/usr/bin/env python3
"""Compare controlled Chinese-English aliases on frozen B2 Calibration only."""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests" / "kbruntime"))

import cjken  # noqa: E402
import kb  # noqa: E402
import evaluate_knowledge  # noqa: E402
import run_mcp_remote_acceptance as remote  # noqa: E402
import run_knowledge_quality_b2 as b2  # noqa: E402


def _index_metadata(database: Path) -> dict[str, str]:
    uri = database.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as conn:
        return dict(conn.execute("SELECT key, value FROM index_meta"))


def _metrics(rows: list[dict]) -> tuple[dict, list[dict]]:
    details = []
    for row in rows:
        hits = kb._search_unlocked(row["query"], k=6, scope="knowledge", mode="sparse")
        paths = [hit.get("path") for hit in hits if isinstance(hit.get("path"), str)]
        targets = set(row.get("evidence_paths") or [])
        rank = next((index + 1 for index, path in enumerate(paths) if path in targets), None)
        details.append({"id": row["id"], "label": row["label"], "paths": paths,
                        "targets": targets, "rank": rank})

    target_rows = [row for row in details if row["targets"]]
    result = {"row_count": len(details), "target_row_count": len(target_rows),
              "no_target_row_count": len(details) - len(target_rows)}
    for k in (1, 3, 6):
        result[f"hit_at_{k}"] = (
            sum(bool(set(row["paths"][:k]) & row["targets"]) for row in target_rows)
            / len(target_rows) if target_rows else None)
        result[f"precision_at_{k}"] = (
            sum(len(set(row["paths"][:k]) & row["targets"]) / k for row in target_rows)
            / len(target_rows) if target_rows else None)
        result[f"recall_at_{k}"] = (
            sum(len(set(row["paths"][:k]) & row["targets"]) / len(row["targets"])
                for row in target_rows) / len(target_rows) if target_rows else None)
    result["mrr"] = (
        sum(1 / row["rank"] if row["rank"] else 0 for row in target_rows)
        / len(target_rows) if target_rows else None)
    result["retrieved_path_candidates_at_6"] = sum(len(row["paths"][:6]) for row in details)
    result["unmatched_path_candidates_at_6"] = sum(
        sum(path not in row["targets"] for path in row["paths"][:6]) for row in details)
    candidate_count = result["retrieved_path_candidates_at_6"]
    result["unmatched_candidate_rate_at_6"] = (
        result["unmatched_path_candidates_at_6"] / candidate_count if candidate_count else None)
    result["no_target_rows_with_hits"] = [
        row["id"] for row in details if not row["targets"] and row["paths"]]
    result["per_label"] = {}
    for label in ("answerable", "unsupported", "ambiguous"):
        group = [row for row in target_rows if row["label"] == label]
        result["per_label"][label] = {
            "target_row_count": len(group),
            "hit_at_6": (sum(bool(set(row["paths"][:6]) & row["targets"])
                              for row in group) / len(group) if group else None),
            "recall_at_6": (sum(len(set(row["paths"][:6]) & row["targets"])
                                / len(row["targets"]) for row in group) / len(group)
                            if group else None),
        }
    return result, details


def _calibration_only(database: Path, rows: list[dict], controlled: bool) -> tuple[dict, list[dict]]:
    old_terms = cjken._CONTROLLED_TERMS
    try:
        if not controlled:
            cjken._CONTROLLED_TERMS = ()
        cjken.table(force=True)
        kb.cjken = cjken
        kb.DB_PATH = database.resolve()
        kb.ONLY_KNOWLEDGE = True
        return _metrics(rows)
    finally:
        cjken._CONTROLLED_TERMS = old_terms
        cjken.table(force=True)


def _slice_check(database: Path) -> dict:
    samples, _raw = remote.load_samples(remote.DEFAULT_SLICE, remote.FROZEN_SAMPLE_COUNT)
    kb.DB_PATH = database.resolve()
    kb.ONLY_KNOWLEDGE = True
    expected_rows = [sample for sample in samples
                     if remote._expected_evidence_references(sample)]
    covered_ids, missing_ids = [], []
    no_evidence = []
    for sample in samples:
        refs = remote._expected_evidence_references(sample)
        hits = kb._search_unlocked(sample["query"], k=3, scope="knowledge", mode="sparse")
        if refs:
            matched = any(
                remote._expected_evidence_match({
                    "path": hit.get("path"),
                    "line_range": {"start": hit.get("start"), "end": hit.get("end"),
                                   "unit": "source_line"},
                }, reference)
                for hit in hits for reference in refs)
            (covered_ids if matched else missing_ids).append(sample["sample_id"])
        elif remote._expected_no_evidence(sample, refs):
            no_evidence.append({"sample_id": sample["sample_id"],
                                "status": "unadjudicated_hit" if hits else "expected_no_hit",
                                "hit_count": len(hits)})
    return {
        "slice_sha256": remote._sha256(remote.DEFAULT_SLICE.read_bytes()),
        "sample_count": len(samples),
        "expected_evidence_sample_count": len(expected_rows),
        "search_path_range_covered_count": len(covered_ids),
        "search_path_range_covered_ids": covered_ids,
        "search_path_range_missing_ids": missing_ids,
        "expected_no_evidence": no_evidence,
        "read_integrity": "NOT_RUN; local index search only",
    }


def _golden_metrics(database: Path, controlled: bool) -> dict:
    old_terms = cjken._CONTROLLED_TERMS
    try:
        if not controlled:
            cjken._CONTROLLED_TERMS = ()
        cjken.table(force=True)
        kb.cjken = cjken
        kb.DB_PATH = database.resolve()
        return evaluate_knowledge.evaluate(database, modes=("sparse",))["modes"]["sparse"]
    finally:
        cjken._CONTROLLED_TERMS = old_terms
        cjken.table(force=True)


def evaluate(database: Path) -> dict:
    metadata = _index_metadata(database)
    b2_manifest_path = ROOT / "tests" / "kbruntime" / "knowledge_quality_b2_manifest.json"
    b2_manifest = json.loads(b2_manifest_path.read_text(encoding="utf-8"))
    expected_corpus = b2_manifest.get("knowledge_snapshot", {}).get("corpus_sha256")
    if metadata.get("corpus_manifest_sha256") != expected_corpus:
        raise ValueError("database corpus hash does not match the frozen B2 snapshot")
    if metadata.get("source_worktree_dirty") != "0":
        raise ValueError("database source revision was not built from a clean worktree")
    if re.fullmatch(r"[0-9a-f]{40}", metadata.get("source_revision", "")) is None:
        raise ValueError("database does not identify a full Git source revision")

    all_samples = b2.load_samples()
    calibration = [row for row in all_samples
                   if row["role"] == "calibration" and row["metric_eligible"]]
    raw_calibration_count = sum(row["role"] == "calibration" for row in all_samples)
    baseline, baseline_rows = _calibration_only(database, calibration, controlled=False)
    controlled, controlled_rows = _calibration_only(database, calibration, controlled=True)
    changes = []
    for before, after in zip(baseline_rows, controlled_rows):
        if before["paths"] != after["paths"]:
            changes.append({
                "sample_id": before["id"], "label": before["label"],
                "target_hit_before": bool(set(before["paths"]) & before["targets"]),
                "target_hit_after": bool(set(after["paths"]) & after["targets"]),
                "added_paths": [path for path in after["paths"] if path not in before["paths"]],
                "dropped_paths": [path for path in before["paths"] if path not in after["paths"]],
            })

    golden_baseline = _golden_metrics(database, controlled=False)
    golden_controlled = _golden_metrics(database, controlled=True)
    return {
        "schema": "mlogent-sparse-calibration-recall-evaluation/v1",
        "database_metadata": {key: metadata.get(key) for key in (
            "source_revision", "source_worktree_dirty", "corpus_manifest_sha256",
            "embedding_model", "embedding_dimensions", "schema_version")},
        "scope": {"evaluation_split": "calibration", "validation_evaluated": False,
                  "calibration_raw_count": raw_calibration_count,
                  "calibration_metric_eligible_count": len(calibration)},
        "calibration_sparse_path_metrics": {
            "baseline_without_controlled_terms": baseline,
            "with_controlled_terms": controlled,
            "changed_rows": changes,
        },
        "existing_golden_benchmark_sparse_metrics": {
            "baseline_without_controlled_terms": golden_baseline,
            "with_controlled_terms": golden_controlled,
        },
        "frozen_c2_slice_offline_search_check": _slice_check(database),
        "limitations": [
            "Path overlap is a retrieval coverage measure, not an answerability judgment.",
            "Unmatched paths are unadjudicated candidates, not confirmed semantic false positives.",
            "The local slice check does not call remote MCP or validate Read integrity.",
            "No production database, index, configuration, or service is changed.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    report = json.dumps(evaluate(args.database), ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report, encoding="utf-8")
    else:
        sys.stdout.write(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
