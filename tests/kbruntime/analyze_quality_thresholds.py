"""Scan calibration-set signal thresholds; never changes runtime policy."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MANIFEST = ROOT / "tests/kbruntime/knowledge_quality_manifest.json"
FEATURES = ("top1_raw_score", "score_margin", "top1_cosine",
            "top2_cosine", "candidate_term_coverage")
NEGATIVE_LABELS = {"unsupported"}


def _wilson(successes: int, total: int, z: float = 1.96):
    if not total:
        return None
    p = successes / total
    den = 1 + z * z / total
    center = (p + z * z / (2 * total)) / den
    radius = z * ((p * (1 - p) / total + z * z / (4 * total * total)) ** 0.5) / den
    return [max(0.0, center - radius), min(1.0, center + radius)]


def analyze(report: dict, *, mode: str, minimum_per_class: int = 20,
            manifest: dict | None = None) -> dict:
    if manifest is None:
        manifest = json.loads(DEFAULT_MANIFEST.read_text(encoding="utf-8"))
    all_mode_samples = report.get("details", {}).get(mode, [])
    observed_counts = {}
    split_counts = {}
    for row in all_mode_samples:
        label = row.get("knowledge_answerability", "unlabeled")
        split = row.get("split", "unassigned")
        observed_counts[label] = observed_counts.get(label, 0) + 1
        split_counts.setdefault(split, {})
        split_counts[split][label] = split_counts[split].get(label, 0) + 1
    samples = [row for row in all_mode_samples
               if row.get("split") == "calibration"]
    answerable = [row for row in samples if row.get("knowledge_answerability") == "answerable"]
    negative = [row for row in samples if row.get("knowledge_answerability") in NEGATIVE_LABELS]
    ambiguous = [row for row in samples if row.get("knowledge_answerability") == "ambiguous"]
    out_of_scope = [row for row in samples if row.get("knowledge_answerability") == "out_of_scope"]
    label_counts = {}
    for row in samples:
        label = row.get("knowledge_answerability", "unlabeled")
        label_counts[label] = label_counts.get(label, 0) + 1
    out = {"schema": "knowledge-quality-threshold-scan/v1", "mode": mode,
           "calibration_samples": len(samples), "answerable": len(answerable),
           "unsupported": len(negative), "ambiguous_excluded": len(ambiguous),
           "out_of_scope_excluded": len(out_of_scope),
           "evaluation_scope": "binary answerable-versus-unsupported scan; ambiguous and out_of_scope remain separate and are excluded",
           "calibration_label_counts": label_counts,
           "observed_dataset_label_counts": observed_counts,
           "split_label_counts": split_counts,
           "dataset_version": manifest.get("dataset_version"),
           "manifest_frozen": bool(manifest.get("manifest_frozen")),
           "minimum_per_class": minimum_per_class, "status": "insufficient_labels",
           "features": {}}
    for feature in FEATURES:
        values = []
        for row in samples:
            value = row.get("signals", {}).get(feature)
            if isinstance(value, (int, float)):
                values.append(float(value))
        out["features"][feature] = {
            "available_samples": len(values),
            "minimum": min(values) if values else None,
            "maximum": max(values) if values else None,
            "thresholds": [],
        }
    if (not manifest.get("manifest_frozen") or
            not manifest.get("threshold_calibration_permitted")):
        out["status"] = "calibration_not_permitted"
        out["reason"] = "Threshold analysis is gated until B1 freezes an eligible dataset Manifest."
        return out
    if (len(answerable) < minimum_per_class or len(negative) < minimum_per_class or
            len(ambiguous) < minimum_per_class):
        out["reason"] = (
            "Need at least the configured number of answerable, unsupported, and ambiguous calibration labels. "
            "Ambiguous and out_of_scope are not merged into unsupported."
        )
        return out

    out["status"] = "scanned_no_policy_selected"
    for feature in FEATURES:
        values = sorted({float(row["signals"][feature]) for row in samples
                         if isinstance(row.get("signals", {}).get(feature), (int, float))})
        if not values:
            continue
        thresholds = values if len(values) <= 100 else [
            values[round(i * (len(values) - 1) / 99)] for i in range(100)]
        rows = []
        for threshold in thresholds:
            tp = fp = tn = fn = 0
            for row in answerable:
                value = row.get("signals", {}).get(feature)
                if isinstance(value, (int, float)) and value >= threshold:
                    tp += 1
                else:
                    fn += 1
            for row in negative:
                value = row.get("signals", {}).get(feature)
                if isinstance(value, (int, float)) and value >= threshold:
                    fp += 1
                else:
                    tn += 1
            accepted = tp + fp
            strata = {}
            for label in sorted(NEGATIVE_LABELS):
                cases = [row for row in samples if row.get("knowledge_answerability") == label]
                false_answers = sum(
                    isinstance(row.get("signals", {}).get(feature), (int, float))
                    and row["signals"][feature] >= threshold for row in cases)
                strata[label] = {"samples": len(cases), "false_answers": false_answers,
                                 "false_answer_rate": false_answers / len(cases) if cases else None}
            rows.append({"threshold": threshold, "tp": tp, "fp": fp, "tn": tn, "fn": fn,
                         "answer_precision": tp / accepted if accepted else None,
                         "false_answer_rate": fp / len(negative),
                         "false_refusal_rate": fn / len(answerable),
                         "coverage": accepted / (len(answerable) + len(negative)),
                         "answer_precision_95ci": _wilson(tp, accepted),
                         "false_answer_rate_95ci": _wilson(fp, len(negative)),
                         "false_refusal_rate_95ci": _wilson(fn, len(answerable)),
                         "negative_strata": strata})
        out["features"][feature]["thresholds"] = rows
    out["note"] = "Exploratory calibration-set scan only; evaluate any candidate on the independent validation split."
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path, help="JSON produced by evaluate_knowledge.py")
    parser.add_argument("--mode", default="hybrid", help="detail mode in the evaluation report")
    parser.add_argument("--minimum-per-class", type=int, default=20)
    args = parser.parse_args()
    report = json.loads(args.report.read_text(encoding="utf-8"))
    result = analyze(report, mode=args.mode, minimum_per_class=args.minimum_per_class)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
