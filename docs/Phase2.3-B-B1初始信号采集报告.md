# Phase 2.3-B B1：初始信号采集报告

日期：2026-11-29
阶段：B1 评测语料与信号采集
状态：初始采集完成；正式校准/验证集仍待扩充

## 实施内容

- 新增 `tests/kbruntime/knowledge_quality_pilot.jsonl`，将现有 26 题 retrieval gold 的可回答性标注单独保存，避免把空 `gold_paths` 等同于无答案。
- 新增 `tests/kbruntime/knowledge_quality_candidate_pool.jsonl`，从现有 300 题真源驱动 benchmark 建立待核证候选池；去除多选题选项以免把答案直接放进 query。
- 候选题按引用源文件集合整体切分为 150 条 calibration 候选和 150 条 validation 候选，当前都保持 `knowledge_answerability: null`、`system_answerability: null` / `pending_evidence_review`，不计入正式数据集样本数。两种可回答性是不同评测对象。
- 自动 triage 发现 300 题都能在某些知识文件中找到源文件名引用；按活动索引构建器实际收录的语料过滤后，59 题的候选答案文本也出现在包含该引用的文档里。这只是人工复核排序线索，仍未把任何候选自动标成 `answerable`。
- 新增 `tests/kbruntime/evaluate_knowledge.py` 信号字段：检索模式、Top-1/Top-2 原始分数、分数间隔、Dense/Hybrid cosine、候选词覆盖、版本/领域/状态过滤条件、来源置信元数据、结构化事实状态、来源与版本。
- Sparse 的 `top1_cosine`、`top2_cosine` 明确为 `null`；不伪造向量相似度。
- 新增 `tests/kbruntime/analyze_quality_thresholds.py`，只读扫描校准集信号，不会选择或部署运行阈值；样本不足时返回 `insufficient_labels`。
- evaluator 检查标签、证据路径、重复 ID，并禁止同一 `topic_group` 跨 split。
- 新增 `tests/kbruntime/build_quality_manifest.py`，生成 pilot/candidate 的摘要、SHA-256、source revision、split 计数和完成门槛状态。

## Pilot 标注审计

现有 26 题组成 pilot：26 条 `answerable`，其中 25 条有 retrieval gold path，1 条没有。KGR-025 查询不存在的 `quantum-compressor-9000` 方块；完整结构化方块表可支持“不存在”的否定事实，所以它在可回答性任务中是 `answerable`，而不是 `unsupported`。这也说明检索 gold 与回答充分性必须分开标注。

该 pilot 只有单人复核，且没有 `unsupported`、`out_of_scope` 或 `ambiguous` 样本；它只适合作为信号管线试运行，不能用于选择拒答阈值。

300 题候选池只是来源线索。候选按源文件集合隔离，当前 39 个 source-set 组没有跨候选 split；这只能防止同一引用源文件集合跨区，不能代替对事实主题近重复的人工审查。逐题知识文章证据、版本适用性和分组仍需核证；存在一个候选源文件在当前工作树中缺失，也需检查其是否由知识文章中的权威引用覆盖。自动 triage 标出的 59 题可优先复核，但其字符串命中也不是证据充分的最终判定。

更正记录：最初按整个 `knowledge/` 目录扫描得到 74 题，复核后发现其中包含 `knowledge/_report/` 生成评测报告，不属于活动知识索引语料。改用 `kb.py` 的实际语料选择规则后，命中数为 59；本轮复核清单和 Manifest 均以 59 为准。

## 只读信号结果

评测读取已发布活动索引，没有写入索引。索引元数据：

- `source_revision`: `47969b3b71f84edbf1a882ce886f68e88536c19a`
- `corpus_manifest_sha256`: `ba04fdff967080f0236fc967dc86c752ded693cc384aac155d30479883c66e14`
- `source_worktree_dirty`: `0`

| 模式 | 检索 Hit@1 | Hit@6 | MRR | Top-1 分数范围/样本数 | Top-1 cosine 范围/样本数 | 词覆盖范围 |
|---|---:|---:|---:|---|---|---|
| Dense | 0.40 | 0.76 | 0.535 | 0.0135–0.0146 / 26 | 0.529–0.739 / 26 | 0–0.429 |
| Sparse FTS | 0.28 | 0.64 | 0.393 | 0.0195–0.0417 / 24 | 不适用 / 0 | 0–0.429 |
| Hybrid | 0.44 | 0.84 | 0.581 | 0.0143–0.0417 / 26 | 0.403–0.674 / 26 | 0–0.571 |

分数是各模式原始检索/融合排序信号；范围跨模式不可直接比较。Hybrid 的 RRF `score` 与 cosine 信号分布也明显不同，不能把其中任一个未经校准地叫作回答概率。

阈值扫描器在当前 pilot 上对 `calibration` split 返回 `insufficient_labels`：校准样本 0、正类 0、负类 0。这里的 0 指 pilot 尚未分配到 calibration split，不表示没有 pilot 标签。

## 结论与限制

1. 信号采集管线已可运行，Sparse 与 Dense/Hybrid 字段语义分离。
2. 本次数据只能说明检索模式之间的排序行为，不说明候选证据足以支持回答。
3. 现有 26 题不足以校准置信度；目前没有拒答阈值、概率或 MCP 行为变更。
4. 新建 300 题 review queue，按来源组候选切为 150/150，但未标注证据充分性，故不满足 calibration/validation 的有效样本数。下一步需逐题映射知识文章证据、细化事实主题组，并增加逐条复核的负样本与歧义题。
5. 正式阈值扫描须等 calibration 集同时含足量正负样本后再运行；验证集保持独立，不参与阈值选择。

## 可复现命令

```powershell
python tests/kbruntime/evaluate_knowledge.py out/_kb/kb.sqlite3 --modes sparse
python tests/kbruntime/evaluate_knowledge.py out/_kb/kb.sqlite3 --modes dense,hybrid
python tests/kbruntime/analyze_quality_thresholds.py <eval-report.json> --mode hybrid
```

本报告对应的机器报告在本机忽略目录 `out/_kb/phase23b_b1_sparse_eval.json` 与 `out/_kb/phase23b_b1_dense_hybrid_eval.json`。它们可从活动索引和上述命令重建，不作为仓库跟踪数据提交。

数据 fingerprint 由 `tests/kbruntime/knowledge_quality_manifest.json` 记录；当前状态明确为 `pilot_incomplete`，不足以进入 B2。

本轮回归：`python tests/kbruntime/run_kb_runtime_tests.py` 18/18 通过；`python tools/check_manifest.py` 对 384 个当前已跟踪文件通过；`git diff --check` 通过。阈值扫描输出校准集标签数、pilot 观察标签数与 split 标签数，当前仍明确显示 pilot 26 条全为 `answerable`、calibration/validation 正式标签数为 0。
