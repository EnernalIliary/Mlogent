from __future__ import annotations

import sqlite3
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import cjken  # noqa: E402
import kb  # noqa: E402


class SparseCrossLanguageRecallTest(unittest.TestCase):
    def test_reviewed_top3_queries_expand_only_to_their_controlled_terms(self):
        cases = {
            "wait 语句的参数单位是什么？": {"参数单位": ["seconds"]},
            "想在多人游戏中同步一个变量给其他玩家，用哪条语句？": {
                "同步": ["clientdata"], "其他玩家": ["clientdata"]},
            "挡路的石头能被单位撞碎吗？": {
                "撞碎": ["unitMoveBreakable", "smashed"]},
        }
        for query, expected in cases.items():
            with self.subTest(query=query):
                expanded, matches = cjken.expand(query)
                matched = {term: aliases for term, aliases in matches}
                for term, aliases in expected.items():
                    self.assertEqual(matched.get(term), aliases)
                    for alias in aliases:
                        self.assertIn(alias, expanded)

    def test_chinese_heat_query_matches_the_reviewed_english_passage(self):
        query = "一个满热的 3×3 熔渣加热器贴着同队工厂，能给它多少热？"
        source = (ROOT / "knowledge/02-world/W05-heat.md").read_text(encoding="utf-8")
        passage = "\n".join(source.splitlines()[46:64])
        conn = sqlite3.connect(":memory:")
        try:
            conn.execute(
                "CREATE VIRTUAL TABLE fts USING fts5(text, heading, path, tokenize='trigram')")
            conn.execute("INSERT INTO fts(text,heading,path) VALUES(?,?,?)",
                         (passage, "Reviewed W05 heat transfer", "knowledge/02-world/W05-heat.md"))

            original_terms = kb._fts_query(query)
            original = conn.execute(
                "SELECT path FROM fts WHERE fts MATCH ?", (original_terms,)).fetchall()
            self.assertEqual(original, [], "the Chinese-only FTS terms should reproduce the miss")

            expanded, matched_terms = cjken.expand(query)
            expanded_terms = kb._fts_query(expanded)
            results = conn.execute(
                "SELECT path FROM fts WHERE fts MATCH ?", (expanded_terms,)).fetchall()
            self.assertTrue(any(path == "knowledge/02-world/W05-heat.md"
                                for (path,) in results),
                            "controlled English aliases should retrieve the reviewed W05 passage")
            self.assertTrue(any(term == "熔渣加热器" for term, _aliases in matched_terms))
            self.assertTrue(any(term == "同队" for term, _aliases in matched_terms))
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
