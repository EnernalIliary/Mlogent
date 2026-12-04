"""Prepare a review queue from the repository's existing 300 source-grounded QA set.

The output is deliberately unlabeled. A source citation alone does not prove that
the current knowledge article contains enough evidence to answer the question.
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "knowledge/08-evidence/bench/questions.jsonl"
DEST = ROOT / "tests/kbruntime/knowledge_quality_candidate_pool.jsonl"

# Curator-reviewed semantic groups override source-file grouping. Every listed
# relation must remain inside one split even when its source path differs.
FACT_GROUP_OVERRIDES = {
    "BENCH.0001": "FACT-EXECUTOR-INSTRUCTION-CAP",
    "BENCH.0176": "FACT-EXECUTOR-INSTRUCTION-CAP",
    "BENCH.0003": "FACT-LOGICBLOCK-MAX-INSTRUCTION-SCALE",
    "BENCH.0178": "FACT-LOGICBLOCK-MAX-INSTRUCTION-SCALE",
    "BENCH.0004": "FACT-LOGICBLOCK-MAX-INSTRUCTIONS-PER-TICK",
    "BENCH.0179": "FACT-LOGICBLOCK-MAX-INSTRUCTIONS-PER-TICK",
    "BENCH.0008": "FACT-END-STOP-COUNTER-SEMANTICS",
    "BENCH.0009": "FACT-END-STOP-COUNTER-SEMANTICS",
    "BENCH.0039": "FACT-END-STOP-COUNTER-SEMANTICS",
    "BENCH.0059": "FACT-END-STOP-COUNTER-SEMANTICS",
    "BENCH.0142": "FACT-SYNC-SINGLEPLAYER-BEHAVIOR",
    "BENCH.0199": "FACT-DISPLAY-MULTIPROCESSOR-FLUSH",
    "BENCH.0103": "FACT-EXECUTOR-TEXT-BUFFER-CAP",
    "BENCH.0180": "FACT-EXECUTOR-TEXT-BUFFER-CAP",
    "BENCH.0025": "FACT-BUILTIN-WRITABILITY",
    "BENCH.0027": "FACT-BUILTIN-WRITABILITY",
    "BENCH.0210": "FACT-CONDUIT-LIQUID-CAPACITY",
    "BENCH.0255": "FACT-CONDUIT-LIQUID-CAPACITY",
    "BENCH.0253": "FACT-LIQUID-HEAT-CAPACITY-DEFAULT-VS-WATER",
    "BENCH.0257": "FACT-LIQUID-HEAT-CAPACITY-DEFAULT-VS-WATER",
    "BENCH.0266": "FACT-LIQUID-VISCOSITY-PIPE-FLOW",
    "BENCH.0270": "FACT-LIQUID-VISCOSITY-PIPE-FLOW",
    "BENCH.0274": "FACT-LIQUID-TEMPERATURE-SEMANTICS",
    "BENCH.0258": "FACT-LIQUID-CRYOFLUID-TEMP-HEATCAP",
    "BENCH.0259": "FACT-LIQUID-SLAG-TEMP-VISCOSITY",
    "BENCH.0260": "FACT-LIQUID-OIL-FLAMMABILITY-EXPLOSIVENESS",
    "BENCH.0265": "FACT-GAS-LIQUID-PROPERTIES",
    "BENCH.0272": "FACT-GAS-LIQUID-PROPERTIES",
    "BENCH.0273": "FACT-GALLIUM-COOLANT-FLAG",
    "BENCH.0212": "FACT-BLOCKS-HEALTH-FIELD-COVERAGE",
    "BENCH.0214": "FACT-BLOCKS-ID-NAME-PROJECTION-SCOPE",
    "BENCH.0221": "FACT-TURRET-RANGE-RELOAD-DAMAGE-FIELDS",
    "BENCH.0223": "FACT-BLOCK-ATTRS-REQUIREMENTS-PROJECTION",
    "BENCH.0224": "FACT-BLOCK-RECIPE-CONSUMERS-OUTPUTS",
    "BENCH.0225": "FACT-BLOCK-HASPOWER-MODULE-SEMANTICS",
    "BENCH.0119": "FACT-DRAWFLUSH-EMPTY-FRAME-STATE",
    "BENCH.0120": "FACT-DRAWI-HEADLESS-SKIP",
    "BENCH.0121": "FACT-GRAPHICS-BUFFER-OVERFLOW",
    "BENCH.0197": "FACT-GRAPHICS-BUFFER-OVERFLOW",
}


def canonical_source(raw: str) -> tuple[str, str]:
    value = raw.split("#", 1)[0].replace("\\", "/")
    value = re.sub(r":\d+(?:-\d+)?$", "", value)
    path = Path(value)
    return value, path.name


def prepare() -> list[dict]:
    rows = [json.loads(line) for line in SOURCE.read_text(encoding="utf-8").splitlines()
            if line.strip()]
    groups: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        source_refs = row.get("srcs") or [row["src"]]
        # Conservatively use all source files as the topic group. If future rows
        # cite several files, all connected references must stay in one split.
        keys = sorted({canonical_source(ref)[0] for ref in source_refs})
        group = "source-set:" + hashlib.sha256("\n".join(keys).encode("utf-8")).hexdigest()[:16]
        groups[group].append(row)

    # Join source-overlap sets and curator semantic fact groups before splitting.
    parent = {key: key for key in groups}

    def find(key: str) -> str:
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    def union(left: str, right: str) -> None:
        a, b = find(left), find(right)
        if a != b:
            parent[max(a, b)] = min(a, b)

    fact_sources: dict[str, list[str]] = defaultdict(list)
    for group, members in groups.items():
        for row in members:
            fact_id = FACT_GROUP_OVERRIDES.get(row["id"])
            if fact_id:
                fact_sources[fact_id].append(group)
    for related_groups in fact_sources.values():
        for group in related_groups[1:]:
            union(related_groups[0], group)

    split_groups: dict[str, list[dict]] = defaultdict(list)
    for group, members in groups.items():
        split_groups[find(group)].extend(members)

    # Stable greedy partition keeps connected fact groups together while
    # balancing the two review queues.
    assignment: dict[str, str] = {}
    totals = {"calibration": 0, "validation": 0}
    order = sorted(split_groups, key=lambda g: (-len(split_groups[g]), g))
    for group in order:
        split = min(totals, key=lambda name: (totals[name], name))
        assignment[group] = split
        totals[split] += len(split_groups[group])

    tools = str(ROOT / "tools")
    if tools not in sys.path:
        sys.path.insert(0, tools)
    import kb
    # Reuse the exact source selection rules of the production index builder;
    # never let generated knowledge/_report artifacts become evidence hits.
    corpus = []
    for path, _kind in kb._corpus():
        try:
            corpus.append((path, path.read_text(encoding="utf-8-sig", errors="ignore")))
        except OSError:
            continue
    for rel, text in kb._data_summaries():
        corpus.append((ROOT / "knowledge" / rel, text))

    out = []
    for group in sorted(groups):
        split = assignment[find(group)]
        for row in groups[group]:
            q = row["q"]
            if row.get("type") == "mc":
                q = re.split(r"\n\s*A\s*[)）．.、]", q, maxsplit=1)[0].strip()
            refs = row.get("srcs") or [row["src"]]
            sources = []
            source_basenames = set()
            for ref in refs:
                path, _basename = canonical_source(ref)
                source_basenames.add(_basename.casefold())
                range_match = re.search(r":(\d+(?:-\d+)?)$", ref.split("#", 1)[0])
                source_path = ROOT / path
                if source_path.is_dir():
                    entries = sorted(item.name for item in source_path.glob("*.java") if item.is_file())
                    sources.append({
                        "path": path,
                        "range": {"type": "directory_inventory", "value": "*.java"},
                        "exists_in_workspace": True,
                        "inventory": {
                            "glob": "*.java",
                            "count": len(entries),
                            "entries": entries,
                            "sha256": hashlib.sha256("\n".join(entries).encode("utf-8")).hexdigest(),
                        },
                    })
                else:
                    sources.append({
                        "path": path,
                        "range": {"type": "line_range", "value": range_match.group(1)}
                                 if range_match else {"type": "file", "value": "whole source"},
                        "exists_in_workspace": source_path.is_file(),
                    })
            answer_text = re.sub(r"^[A-D][)）.、]\s*", "",
                                 str(row.get("answer") or "").strip(), flags=re.IGNORECASE)
            evidence_docs = []
            for path, body in corpus:
                if any(name in body.casefold() for name in source_basenames):
                    exact_answer = bool(answer_text) and answer_text.casefold() in body.casefold()
                    if exact_answer:
                        evidence_docs.append(path.relative_to(ROOT).as_posix())
            out.append({
                "id": row["id"], "query": q, "candidate_answer": row.get("answer"),
                "candidate_reason": row.get("why"),
                "knowledge_answerability": None,
                "system_answerability": None,
                "system_evidence_routes": [],
                "system_review_status": "not_assessed",
                "challenge_type": "source_grounded_benchmark_candidate",
                "scope": "mindustry_knowledge_candidate", "game_version": row.get("ver"),
                "environment_context": {
                    "basis": "vanilla_source_baseline",
                    "datapack_context": "not_evaluated",
                    "runtime_override_possible": None,
                    "note": "DP content packs may override block JavaScript data, including IPT; source defaults do not establish map-specific runtime values.",
                },
                "topic_group": group,
                "fact_group_id": FACT_GROUP_OVERRIDES.get(row["id"], group),
                "split_candidate": split,
                "source_evidence_candidates": sources,
                "automated_triage": {
                    "knowledge_docs_citing_source_basename": sorted({
                        path.relative_to(ROOT).as_posix() for path, body in corpus
                        if any(name in body.casefold() for name in source_basenames)}),
                    "docs_containing_exact_candidate_answer": sorted(set(evidence_docs)),
                    "warning": "Heuristic only; exact text and a source citation do not replace curator evidence review.",
                },
                "review_status": "pending_evidence_review",
                "review_note": "Verify current knowledge-corpus passage, version, and whether the claim is a vanilla source default or map/DP-specific runtime value before assigning a label.",
                "provenance": {"dataset": "knowledge/08-evidence/bench/questions.jsonl",
                               "source_id": row["id"], "type": row.get("type"),
                               "domain": row.get("domain")},
            })
    return sorted(out, key=lambda row: row["id"])


if __name__ == "__main__":
    candidates = prepare()
    DEST.write_text("".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"
                                 for row in candidates), encoding="utf-8")
    counts = defaultdict(int)
    for row in candidates:
        counts[row["split_candidate"]] += 1
    print(json.dumps({"candidate_count": len(candidates), "split_candidate_counts": dict(counts),
                      "labels_assigned": 0, "output": DEST.relative_to(ROOT).as_posix()},
                     ensure_ascii=False))
