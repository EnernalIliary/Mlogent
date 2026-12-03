"""Structural regression tests for the frozen B2 scoring view."""
from __future__ import annotations

from collections import Counter, defaultdict
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/kbruntime"))
import run_knowledge_quality_b2 as b2  # noqa: E402


class KnowledgeQualityB2Tests(unittest.TestCase):
    def test_frozen_score_population_and_roles(self):
        samples = b2.load_samples()
        self.assertEqual(len(samples), 274)
        self.assertEqual(len({row["id"] for row in samples}), 274)
        self.assertEqual(Counter(row["role"] for row in samples), {
            "calibration": 132,
            "validation": 137,
            "corpus_change_holdout": 5,
        })

    def test_metric_population_keeps_b2_holdout_and_exact_dedup_out(self):
        samples = b2.load_samples()
        eligible = [row for row in samples if row["metric_eligible"]]
        self.assertEqual(len(eligible), 268)
        self.assertEqual({row["id"] for row in samples if not row["metric_eligible"]},
                         b2.HOLDOUT_IDS | {"BENCH.0255"})
        duplicate = next(row for row in samples if row["id"] == "BENCH.0255")
        self.assertEqual(duplicate["dedup_canonical_id"], "BENCH.0210")

    def test_fact_groups_do_not_cross_evaluation_roles(self):
        groups = defaultdict(set)
        for row in b2.load_samples():
            groups[row["fact_group_id"]].add(row["role"])
        self.assertTrue(all(len(roles) == 1 for roles in groups.values()))

    def test_rechecked_evidence_is_versioned_and_keeps_b1_history(self):
        samples = {row["id"]: row for row in b2.load_samples()}
        self.assertEqual(samples["BENCH.0049"]["b1_label"], "unsupported")
        self.assertEqual(samples["BENCH.0049"]["label"], "answerable")
        self.assertEqual(samples["BENCH.0049"]["b2_evidence_ref"]["version"], "v159.3_src")
        self.assertEqual(samples["BENCH.0026"]["label"], "answerable")
        self.assertEqual(samples["BENCH.0050"]["b1_label"], "answerable")
        self.assertEqual(samples["BENCH.0050"]["b2_evidence_ref"]["range"], "65-71")

    def test_current_formal_corpus_snapshot_is_frozen(self):
        snapshot = b2.corpus_snapshot()
        self.assertEqual(snapshot["input_count"], 130)
        self.assertEqual(snapshot["corpus_sha256"],
                         "6319a0a6bb8a73068c811074a972de7d37cb3182b7b4fa70a1b715b5aeb41e99")

    def test_legacy_unknown_review_times_are_not_fabricated(self):
        ledger = b2._load_jsonl(b2.LEDGER)
        unknown_rows = [
            row for row in ledger
            if any(entry.get("timestamp_status") == "historical_review_time_not_recorded"
                   for entry in row.get("adjudication_history", []))
        ]
        self.assertEqual(len(unknown_rows), 41)
        self.assertEqual(sum(row["knowledge_answerability"] in b2.LABELS for row in unknown_rows), 30)
        for row in unknown_rows:
            for entry in row.get("adjudication_history", []):
                if entry.get("timestamp_status") == "historical_review_time_not_recorded":
                    self.assertIsNone(entry.get("recorded_at"))

    def test_full_candidate_dedup_history_is_frozen(self):
        import json

        manifest = json.loads(b2.B1_MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(manifest["curator_review_ledger_count"], 300)
        self.assertEqual(manifest["curator_review_explicit_disposition_count"], 300)
        self.assertEqual(manifest["curator_review_disposition_counts"]["duplicate_or_topic_overlap"], 28)
        self.assertEqual(manifest["curator_review_disposition_counts"]["cross_split_overlap_excluded"], 4)


if __name__ == "__main__":
    unittest.main()
