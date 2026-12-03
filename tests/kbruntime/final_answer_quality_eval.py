"""Auditable final-answer evaluation harness; it never calls a generation model."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/kbruntime"))
from build_final_answer_quality_slice import (  # noqa: E402
    MANIFEST_OUTPUT,
    OUTPUT as SLICE_OUTPUT,
    SLICE_VERSION,
)

REPORT_OUTPUT = ROOT / "tests/kbruntime/final_answer_quality_eval_report.json"
CORRECTNESS_LABELS = {"correct_complete", "correct_incomplete", "incorrect"}
CLAIM_SUPPORT_LABELS = {"supported", "unsupported", "uncertain"}
DISPOSITIONS = {"answer", "abstain", "clarify"}
SENSITIVE_KEYS = {
    "api_key", "apikey", "access_token", "refreshtoken", "refresh_token", "token",
    "secret", "password", "authorization", "credential",
}
HIGH_RISK_PATTERN = re.compile(
    r"(?:\d+(?:\.\d+)?\s*(?:%|ms|s|tick|ticks|\u00b0c|\u00b0f)?\b|"
    r"v\d+(?:\.\d+)+(?:_[a-z0-9]+)?)",
    re.IGNORECASE,
)


def _read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _has_sensitive_key(value: object) -> bool:
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = str(key).casefold().replace("-", "_")
            if (normalized in SENSITIVE_KEYS
                    or any(normalized.endswith("_" + part) for part in SENSITIVE_KEYS)
                    or _has_sensitive_key(child)):
                return True
    elif isinstance(value, list):
        return any(_has_sensitive_key(child) for child in value)
    return False


def _version_tokens(value: object) -> set[str]:
    if not isinstance(value, str):
        return set()
    return {part.strip() for part in value.split("+") if part.strip()}


def _ranges_overlap(start: int, end: int, ranges: list[list[int]]) -> bool:
    return any(start <= ref_end and end >= ref_start for ref_start, ref_end in ranges)


def _safe_document_path(value: object, root: Path) -> tuple[Path | None, str | None]:
    if not isinstance(value, str) or not value.startswith("knowledge/"):
        return None, "citation path must be a repository-relative knowledge/ path"
    relative = Path(value)
    if relative.is_absolute() or ".." in relative.parts:
        return None, "citation path escapes the repository"
    base = root.resolve()
    target = (base / relative).resolve()
    try:
        target.relative_to(base)
    except ValueError:
        return None, "citation path resolves outside the repository"
    if not target.is_file():
        return None, "citation file does not exist"
    return target, None


def _validate_citation(citation: dict, sample: dict, root: Path) -> dict:
    path = citation.get("path")
    target, path_error = _safe_document_path(path, root)
    start, end = citation.get("line_start"), citation.get("line_end")
    if type(start) is not int or type(end) is not int or start < 1 or end < start:
        range_valid = False
        range_error = "line_start/line_end must be positive ordered integers"
    elif target is None:
        range_valid = False
        range_error = path_error
    else:
        try:
            line_count = len(target.read_text(encoding="utf-8").splitlines())
            range_valid = end <= line_count
            range_error = None if range_valid else f"line_end exceeds document line count ({line_count})"
        except (OSError, UnicodeError) as exc:
            range_valid = False
            range_error = f"document could not be read as UTF-8: {type(exc).__name__}"

    version = citation.get("game_version")
    version_present = isinstance(version, str) and bool(version.strip())
    evidence_refs = [ref for ref in sample.get("evidence_refs", []) if ref.get("path") == path]
    overlapping = [ref for ref in evidence_refs if _ranges_overlap(
        start if type(start) is int else -1,
        end if type(end) is int else -1,
        ref.get("line_ranges", []),
    )]
    version_tokens = _version_tokens(version)
    version_match = any(version_tokens & _version_tokens(ref.get("game_version")) for ref in overlapping)
    if not evidence_refs:
        reference_status = "NOT_IN_SLICE_EVIDENCE"
    elif not overlapping:
        reference_status = "ANCHOR_NOT_IN_SLICE_EVIDENCE"
    elif not version_present or not version_match:
        reference_status = "VERSION_MISMATCH"
    else:
        reference_status = "MATCH"
    return {
        "path": path,
        "line_start": start,
        "line_end": end,
        "game_version": version,
        "path_exists": target is not None,
        "line_range_valid": range_valid,
        "path_range_error": path_error or range_error,
        "reference_status": reference_status,
        "anchor_overlaps_frozen_evidence": bool(overlapping),
        "version_matches_frozen_evidence": bool(version_match),
    }


def _validate_run_manifest(manifest: dict, slice_manifest: dict) -> None:
    if _has_sensitive_key(manifest):
        raise ValueError("run manifest contains a credential-like field; store no credentials here")
    required = (
        "model_id", "model_revision", "prompt_id", "prompt_version", "prompt_sha256",
        "dataset_version", "slice_version", "parent_b2_corpus_sha256", "generated_at_utc",
    )
    missing = [key for key in required if not manifest.get(key)]
    if missing:
        raise ValueError("run manifest is missing required fields: " + ", ".join(missing))
    if manifest["slice_version"] != slice_manifest.get("slice_version"):
        raise ValueError("run manifest slice_version does not match the supplied slice")
    if manifest["dataset_version"] != slice_manifest.get("dataset_version"):
        raise ValueError("run manifest dataset_version does not match the supplied slice")
    if manifest["parent_b2_corpus_sha256"] != slice_manifest.get("parent_b2_corpus_sha256"):
        raise ValueError("run manifest B2 corpus digest does not match the supplied slice")
    if not re.fullmatch(r"[0-9a-f]{64}", str(manifest["prompt_sha256"])):
        raise ValueError("prompt_sha256 must be a lowercase SHA-256 hex digest")


def evaluate_records(
    samples: list[dict],
    answers: list[dict] | None,
    run_manifest: dict | None,
    slice_manifest: dict,
    *,
    root: Path = ROOT,
) -> dict:
    sample_by_id = {row["sample_id"]: row for row in samples}
    if len(sample_by_id) != len(samples):
        raise ValueError("slice contains duplicate sample_id values")
    if any(row.get("source_split") != "calibration" or row.get("evaluation_role") != "development_slice"
           for row in samples):
        raise ValueError("this harness accepts the Calibration development slice only")
    if answers is None:
        if run_manifest is not None:
            raise ValueError("a run manifest without actual answer outputs cannot be evaluated")
        return {
            "schema": "final-answer-quality-evaluation/v1",
            "status": "NOT_RUN",
            "slice_version": slice_manifest.get("slice_version"),
            "slice_sha256": slice_manifest.get("slice_sha256"),
            "parent_b2_corpus_sha256": slice_manifest.get("parent_b2_corpus_sha256"),
            "sample_count": len(samples),
            "answer_count": 0,
            "reason": "No real final-answer generation outputs were supplied; no outputs were simulated.",
            "metrics": {
                "route_compliance": {"status": "NOT_RUN"},
                "answer_correctness": {"status": "NOT_RUN"},
                "citation_path_range_and_anchor": {"status": "NOT_RUN"},
                "faithfulness_unsupported_claims": {"status": "NOT_RUN"},
            },
            "model_judge": "not used; human evidence review is required",
            "items": [],
        }
    if run_manifest is None:
        raise ValueError("run_manifest is required when real answer outputs are supplied")
    _validate_run_manifest(run_manifest, slice_manifest)

    answer_by_id = {}
    for answer in answers:
        sample_id = answer.get("sample_id")
        if sample_id not in sample_by_id:
            raise ValueError("answer output references a sample outside this slice: " + str(sample_id))
        if sample_id in answer_by_id:
            raise ValueError("answer outputs contain a duplicate sample_id: " + str(sample_id))
        if answer.get("disposition") not in DISPOSITIONS:
            raise ValueError("answer disposition must be answer, abstain, or clarify")
        if not isinstance(answer.get("final_answer"), str):
            raise ValueError("answer output must contain final_answer text")
        if not isinstance(answer.get("citations", []), list) or not isinstance(answer.get("claims", []), list):
            raise ValueError("citations and claims must be arrays")
        answer_by_id[sample_id] = answer

    items = []
    reviewers = set()
    correctness_counts = Counter()
    route_counts = Counter()
    citation_count = 0
    valid_path_range_count = 0
    aligned_count = 0
    claim_counts = Counter()
    reviewed_claim_count = 0
    for sample_id, answer in answer_by_id.items():
        sample = sample_by_id[sample_id]
        disposition = answer["disposition"]
        expected = sample.get("expected_dispositions", [])
        route_match = disposition in expected
        route_counts["matched" if route_match else "mismatched"] += 1
        citations = [_validate_citation(item, sample, root) for item in answer.get("citations", [])]
        citation_count += len(citations)
        valid_path_range_count += sum(item["path_exists"] and item["line_range_valid"] for item in citations)
        aligned_count += sum(item["reference_status"] == "MATCH" for item in citations)

        review = answer.get("manual_review") or {}
        correctness = review.get("answer_correctness", "unreviewed")
        if correctness not in CORRECTNESS_LABELS | {"unreviewed"}:
            raise ValueError("answer_correctness must be correct_complete, correct_incomplete, incorrect, or unreviewed")
        raw_claims = answer.get("claims", [])
        has_reviewed_claim = any(
            claim.get("support_status", "unreviewed") in CLAIM_SUPPORT_LABELS for claim in raw_claims
        )
        if correctness in CORRECTNESS_LABELS or has_reviewed_claim:
            reviewer_id = review.get("reviewer_id")
            reviewed_at = review.get("reviewed_at")
            if not reviewer_id or not reviewed_at:
                raise ValueError("completed manual review requires reviewer_id and reviewed_at")
            reviewers.add(reviewer_id)
        if correctness in CORRECTNESS_LABELS:
            correctness_counts[correctness] += 1

        claims = []
        for claim in raw_claims:
            indices = claim.get("citation_indices", [])
            if not isinstance(indices, list) or any(type(index) is not int or index < 0 or index >= len(citations)
                                                    for index in indices):
                raise ValueError("claim citation_indices must refer to citations in the same answer")
            support = claim.get("support_status", "unreviewed")
            if support not in CLAIM_SUPPORT_LABELS | {"unreviewed"}:
                raise ValueError("claim support_status must be supported, unsupported, uncertain, or unreviewed")
            if support in CLAIM_SUPPORT_LABELS:
                claim_counts[support] += 1
                reviewed_claim_count += 1
            claim_text = str(claim.get("text", ""))
            claims.append({
                "text": claim_text,
                "citation_indices": indices,
                "has_citation": bool(indices),
                "numeric_or_version_claim": bool(HIGH_RISK_PATTERN.search(claim_text)),
                "support_status": support,
            })

        items.append({
            "sample_id": sample_id,
            "route_compliance": "PASS" if route_match else "FAIL",
            "expected_dispositions": expected,
            "actual_disposition": disposition,
            "answer_correctness": correctness,
            "citations": citations,
            "claims": claims,
        })

    if len(reviewers) > 1:
        raise ValueError("single-reviewer policy violation: answer outputs contain multiple reviewers")
    missing_ids = sorted(set(sample_by_id) - set(answer_by_id))
    answer_count = len(answer_by_id)
    correctness_total = sum(correctness_counts.values())
    citation_rate = lambda count: count / citation_count if citation_count else None
    return {
        "schema": "final-answer-quality-evaluation/v1",
        "status": "RUN" if not missing_ids else "INCOMPLETE",
        "slice_version": slice_manifest.get("slice_version"),
        "slice_sha256": slice_manifest.get("slice_sha256"),
        "parent_b2_corpus_sha256": slice_manifest.get("parent_b2_corpus_sha256"),
        "sample_count": len(samples),
        "answer_count": answer_count,
        "missing_sample_ids": missing_ids,
        "run_manifest": {
            key: run_manifest.get(key) for key in (
                "model_id", "model_revision", "prompt_id", "prompt_version", "prompt_sha256",
                "generated_at_utc",
            )
        },
        "metrics": {
            "route_compliance": {
                "status": "RUN" if answer_count else "NOT_RUN",
                "evaluated_count": answer_count,
                "matched": route_counts["matched"],
                "mismatched": route_counts["mismatched"],
                "accuracy": route_counts["matched"] / answer_count if answer_count else None,
            },
            "answer_correctness": {
                "status": "RUN" if correctness_total else "NOT_REVIEWED",
                "reviewed_count": correctness_total,
                "correct_complete": correctness_counts["correct_complete"],
                "correct_incomplete": correctness_counts["correct_incomplete"],
                "incorrect": correctness_counts["incorrect"],
            },
            "citation_path_range_and_anchor": {
                "status": "RUN" if citation_count else "NO_CITATIONS",
                "citation_count": citation_count,
                "path_and_line_range_valid_count": valid_path_range_count,
                "path_and_line_range_valid_rate": citation_rate(valid_path_range_count),
                "frozen_evidence_anchor_and_version_match_count": aligned_count,
                "frozen_evidence_anchor_and_version_match_rate": citation_rate(aligned_count),
                "semantic_claim_support": "requires manual single-reviewer assessment",
            },
            "faithfulness_unsupported_claims": {
                "status": "RUN" if reviewed_claim_count else "NOT_REVIEWED",
                "reviewed_claim_count": reviewed_claim_count,
                "supported": claim_counts["supported"],
                "unsupported": claim_counts["unsupported"],
                "uncertain": claim_counts["uncertain"],
                "numeric_or_version_claims_require_evidence_review": True,
            },
        },
        "manual_reviewer_count": len(reviewers),
        "model_judge": "not used; it cannot replace evidence or the single human reviewer",
        "items": items,
    }


def evaluate_files(
    slice_path: Path = SLICE_OUTPUT,
    slice_manifest_path: Path = MANIFEST_OUTPUT,
    answers_path: Path | None = None,
    run_manifest_path: Path | None = None,
    *,
    root: Path = ROOT,
) -> dict:
    samples = _read_jsonl(slice_path)
    slice_manifest = json.loads(slice_manifest_path.read_text(encoding="utf-8"))
    if slice_manifest.get("slice_version") != SLICE_VERSION:
        raise ValueError("slice manifest version does not match this harness")
    if answers_path is None:
        answers = None
        run_manifest = None
    else:
        answers = _read_jsonl(answers_path)
        run_manifest = json.loads(run_manifest_path.read_text(encoding="utf-8")) if run_manifest_path else None
    return evaluate_records(samples, answers, run_manifest, slice_manifest, root=root)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slice", type=Path, default=SLICE_OUTPUT)
    parser.add_argument("--slice-manifest", type=Path, default=MANIFEST_OUTPUT)
    parser.add_argument("--answers", type=Path)
    parser.add_argument("--run-manifest", type=Path)
    parser.add_argument("--out", type=Path, default=REPORT_OUTPUT)
    args = parser.parse_args()
    report = evaluate_files(args.slice, args.slice_manifest, args.answers, args.run_manifest)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": report["status"],
        "slice_version": report["slice_version"],
        "sample_count": report["sample_count"],
        "answer_count": report["answer_count"],
        "out": str(args.out),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
