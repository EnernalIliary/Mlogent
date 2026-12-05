# Issue #7: C2 semantics and Sparse cross-language evaluation

Date: 2026-12-05

## Scope and source snapshot

This is an offline evaluation of the Issue #7 code change. It did not call the
production MCP endpoint, change the production Hybrid setting, publish an
index, or restart a service.

The local staging index identifies source revision
`40f0e2cef5e057b31061385d6f4bd705a34a3f4f`, a clean source tree, and corpus
SHA-256
`6319a0a6bb8a73068c811074a972de7d37cb3182b7b4fa70a1b715b5aeb41e99`.
That corpus hash matches the frozen B2 manifest. The 15-row C2 JSONL retains
SHA-256
`4c3557cef88d1c97999fa4f3a77db674d019e4827bf682a0786ad4ecb90e3d1e`.
The frozen slice and B2 manifests were not edited.

The B2 ledger contains 132 raw Calibration rows; one exact duplicate is
excluded by its existing eligibility rule, leaving 131 scored rows. Validation
rows were not evaluated. The comparison changes only the controlled query
expansion; both sides use the same local SQLite index and retrieval settings.

## Full Calibration path recall

Metrics compare retrieved file paths with the frozen adjudicated evidence
paths. `Hit@k` is the share of target rows with at least one matching path in
the first *k* results. `P@k` divides matching unique paths by *k*; `R@k`
divides matching paths by each row's distinct target path count. MRR is the
mean reciprocal rank of the first matching path.

| Metric | Existing expansion | Controlled terms | Change |
| --- | ---: | ---: | ---: |
| Hit@1 | 41.86% | 43.41% | +1.55 pp |
| P@1 | 41.86% | 43.41% | +1.55 pp |
| R@1 | 37.60% | 39.15% | +1.55 pp |
| Hit@3 | 68.99% | 70.54% | +1.55 pp |
| P@3 | 26.87% | 27.39% | +0.52 pp |
| R@3 | 63.44% | 64.99% | +1.55 pp |
| Hit@6 | 83.72% | 85.27% | +1.55 pp |
| P@6 | 16.67% | 16.93% | +0.26 pp |
| R@6 | 78.04% | 79.59% | +1.55 pp |
| MRR | 0.5711 | 0.5866 | +0.0155 |

At `k=6`, 2 of 20 ambiguous rows are newly covered, with no previously
covered target row regressing. Ambiguous `Hit@6` rises from 75% to 85%;
answerable remains 87.5%, and unsupported context-path coverage remains
79.31%.

The runner-up noise check is intentionally conservative. Results outside a
row's adjudicated paths are counted as **unmatched candidates**, not confirmed
semantic false positives. Their count changes from 533/662 (80.51%) to
543/674 (80.56%), a +0.05 pp increase. An existing no-target row,
`BENCH.0218`, still returns candidates on both sides and remains unadjudicated.
During ablation, the generic `工厂` alias added six unmatched candidates for
`BENCH.0233` without finding its target; that alias was removed. The final
allowlist also omits single-character `热` and bare `矿渣` / `加热器` aliases.

## W05-heat diagnosis

The reviewed W05 article was already in the FTS index. The frozen Chinese
question produced no FTS candidate before translation; appending the controlled
aliases `熔渣加热器 → slag-heater`, `贴着 / 相邻 → adjacent`, and
`同队 → same-team` retrieves `knowledge/02-world/W05-heat.md` at rank 1. The
local result range is lines 47–219 and contains the adjudicated range 49–64.
The same aliases also recover the second Calibration heat interpretation
sample, `AMB-V1-006`.

## Frozen C2 slice and existing benchmark

Local top-3 Search path/range checking covers 11 of the slice's 14
expected-evidence rows, up from 10 before the change. `AMB-V1-005` is recovered.
Three other expected-evidence rows remain uncovered:

- `BENCH.0010`
- `BENCH.0100`
- `AMB-V1-002`

`BENCH.0084` has no adjudicated evidence and no local Sparse hit, which is the
expected abstention behavior. This local check does not perform MCP Read, so it
is not a Search → Read acceptance and cannot pass C2. The updated remote runner
will report the coverage and the three remaining misses separately from Read
integrity.

The existing 26-question `golden_knowledge` benchmark is unchanged by the
controlled terms. Its official version-filtered Sparse metrics remain: 25
questions with gold paths, one without; Hit@1 28%; Hit@6 and R@6 64%; P@6
10.67%; MRR 0.3933; zero wrong-version and out-of-corpus hits. The one
no-gold-path question still returns candidates, so it remains an
unadjudicated retrieval result rather than a validated false positive.

## Reproduction

Run the comparison against a local staging index whose metadata is bound to the
frozen B2 corpus:

```powershell
python tests/kbruntime/evaluate_sparse_calibration_recall.py `
  --database <path-to-local-staging-kb.sqlite3> `
  --output out/issue7-sparse-recall-eval.json
```

The machine-readable report is
[`phase2.3c-sparse-recall-evaluation.json`](phase2.3c-sparse-recall-evaluation.json).
