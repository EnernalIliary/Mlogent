"""Tests for the auditable harness; fixtures below are synthetic and not eval results."""
from __future__ import annotations

from collections import Counter
import hashlib
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/kbruntime"))
import build_final_answer_quality_slice as slice_builder  # noqa: E402
import final_answer_quality_eval as evaluator  # noqa: E402


class FinalAnswerQualityEvalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples, cls.slice_manifest = slice_builder.build_slice()

    def test_slice_is_calibration_only_stratified_and_fact_group_isolated(self):
        counts = Counter(row["knowledge_answerability"] for row in self.samples)
        self.assertEqual(len(self.samples), 15)
        self.assertEqual(counts, {"answerable": 5, "unsupported": 5, "ambiguous": 5})
        self.assertEqual(len({row["fact_group_id"] for row in self.samples}), 15)
        self.assertTrue(all(row["source_split"] == "calibration" for row in self.samples))
        self.assertTrue(all(row["validation_used"] is False for row in self.samples))
        self.assertTrue(all("candidate_answer" not in row for row in self.samples))
        self.assertEqual(self.slice_manifest["validation_rows_used"], 0)
        repeated_samples, repeated_manifest = slice_builder.build_slice()
        self.assertEqual(repeated_samples, self.samples)
        self.assertEqual(repeated_manifest["slice_sha256"], self.slice_manifest["slice_sha256"])

    def test_missing_generation_outputs_are_explicitly_not_run(self):
        report = evaluator.evaluate_records(
            self.samples, None, None, self.slice_manifest, root=ROOT
        )
        self.assertEqual(report["status"], "NOT_RUN")
        self.assertEqual(report["answer_count"], 0)
        self.assertEqual(report["metrics"]["answer_correctness"]["status"], "NOT_RUN")
        self.assertEqual(report["items"], [])

    def test_correctness_citations_and_unsupported_claims_stay_separate(self):
        sample = next(row for row in self.samples if row["knowledge_answerability"] == "answerable")
        ref = sample["evidence_refs"][0]
        start, end = ref["line_ranges"][0]
        # This fixture is synthetic test data only, not a model output or a measured result.
        answer = {
            "sample_id": sample["sample_id"],
            "final_answer": "Synthetic fixture answer.",
            "disposition": "answer",
            "citations": [{
                "path": ref["path"], "line_start": start, "line_end": end,
                "game_version": ref["game_version"],
            }],
            "claims": [{
                "text": "Synthetic claim: 19.2°C on v159.3_src.",
                "citation_indices": [0],
                "support_status": "unsupported",
            }],
            "manual_review": {
                "answer_correctness": "incorrect",
                "reviewer_id": "reviewer-01",
                "reviewed_at": "2026-12-03T00:00:00Z",
            },
        }
        run_manifest = {
            "model_id": "synthetic-fixture-only",
            "model_revision": "test-only",
            "prompt_id": "synthetic-fixture-only",
            "prompt_version": "test-only",
            "prompt_sha256": hashlib.sha256(b"fixture").hexdigest(),
            "dataset_version": self.slice_manifest["dataset_version"],
            "slice_version": self.slice_manifest["slice_version"],
            "parent_b2_corpus_sha256": self.slice_manifest["parent_b2_corpus_sha256"],
            "generated_at_utc": "2026-12-03T00:00:00Z",
        }
        report = evaluator.evaluate_records(
            [sample], [answer], run_manifest, self.slice_manifest, root=ROOT
        )
        metrics = report["metrics"]
        self.assertEqual(metrics["answer_correctness"]["incorrect"], 1)
        self.assertEqual(metrics["citation_path_range_and_anchor"]["path_and_line_range_valid_count"], 1)
        self.assertEqual(
            metrics["citation_path_range_and_anchor"]["frozen_evidence_anchor_and_version_match_count"], 1
        )
        self.assertEqual(metrics["faithfulness_unsupported_claims"]["unsupported"], 1)
        self.assertTrue(report["items"][0]["claims"][0]["numeric_or_version_claim"])

    def test_second_manual_reviewer_is_rejected(self):
        samples = [
            row for row in self.samples
            if row["knowledge_answerability"] == "answerable"
        ][:2]
        answers = []
        for index, (sample, reviewer) in enumerate(zip(samples, ("reviewer-01", "reviewer-02"))):
            answers.append({
                "sample_id": sample["sample_id"], "final_answer": "fixture",
                "disposition": "answer", "citations": [], "claims": [],
                "manual_review": {
                    "answer_correctness": "correct_complete", "reviewer_id": reviewer,
                    "reviewed_at": f"2026-12-03T00:00:0{index}Z",
                },
            })
        run_manifest = {
            "model_id": "synthetic-fixture-only", "model_revision": "test-only",
            "prompt_id": "synthetic-fixture-only", "prompt_version": "test-only",
            "prompt_sha256": hashlib.sha256(b"fixture").hexdigest(),
            "dataset_version": self.slice_manifest["dataset_version"],
            "slice_version": self.slice_manifest["slice_version"],
            "parent_b2_corpus_sha256": self.slice_manifest["parent_b2_corpus_sha256"],
            "generated_at_utc": "2026-12-03T00:00:00Z",
        }
        with self.assertRaisesRegex(ValueError, "single-reviewer policy"):
            evaluator.evaluate_records(samples, answers, run_manifest, self.slice_manifest, root=ROOT)

    def test_run_manifest_rejects_credential_fields(self):
        manifest = {
            "model_id": "fixture", "model_revision": "fixture", "prompt_id": "fixture",
            "prompt_version": "fixture", "prompt_sha256": hashlib.sha256(b"x").hexdigest(),
            "dataset_version": self.slice_manifest["dataset_version"],
            "slice_version": self.slice_manifest["slice_version"],
            "parent_b2_corpus_sha256": self.slice_manifest["parent_b2_corpus_sha256"],
            "generated_at_utc": "2026-12-03T00:00:00Z", "api_key": "never-store",
        }
        with self.assertRaisesRegex(ValueError, "credential-like"):
            evaluator._validate_run_manifest(manifest, self.slice_manifest)


if __name__ == "__main__":
    unittest.main()
