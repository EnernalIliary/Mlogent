# Phase 2.3 Issue #5：评测工具收尾与最终答案质量评估

本记录基于 PR #4 的 `71d55dc8e99f46422a0f05974f6ba55dcaa11cf5`。本轮只修复 B2 评测器报告问题，并建立最终答案质量评估所需的最小开发切片和可审计 harness；没有修改 MCP 默认行为、知识标签、B2 Benchmark 或生产索引。

## 状态

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| B2 evaluator 无 baseline 默认路径 | PASS | 没有 baseline 时回放和逻辑差异都返回结构化 `SKIP`；显式 baseline 仍走原来的 sparse replay 与逻辑比较。 |
| 向量元数据说明 | PASS | 从索引元数据读取模型名和维数；512 维 B1 不再被描述成占位向量。逻辑比较仍明确不验证向量真实性。 |
| 当前云端 active-index 对照 | NOT RUN | 这个 checkout 不含原活动 SQLite；报告把它标为 `NOT_RUN_IN_THIS_CHECKOUT`。 |
| 本地索引验收 | PASS_REPORTED | Issue #3 评论记录真实 512 维 BAAI 模型、只读活动库完整性、Active→B1 三种模式 318 条回放无排名变化，以及真实 B2 Dense/Hybrid 评测。云端本轮没有读取本地模型或数据库文件。 |
| 云端 sparse staging | PASS / BLOCKED | B2 sparse 回放和逻辑比较由云端 staging 生成；零维 staging 不能代表 Dense/Hybrid，也不能通过真实发布门禁。 |
| 最终答案生成评测 | NOT RUN | `mlog_kb` 只检索并返回结构化事实或证据命中，没有最终答案生成链路；当前环境也没有生成模型运行时或输出。没有生成或填写模拟答案。 |
| 生产发布 | NOT RUN | 本轮没有发布、覆盖或更改活动索引。 |

本地验收的可访问证据：[Issue #3 验收评论](https://github.com/IliaryLS/Mlogent/issues/3#issuecomment-7371634414)。它报告 B2 Validation 的路由 macro-F1 为 Sparse `0.385`、Dense `0.311`、Hybrid `0.306`，ambiguous recall 分别为 `0.20`、`0.10`、`0.15`。这些是路由指标，不是最终答案正确率、置信概率或自动拒答策略通过证明。

## 最小开发切片

`tests/kbruntime/final_answer_quality_slice_v1.jsonl` 从冻结的 `knowledge-quality-b2-v1.0.0` 评分记录派生：

- 只取 Calibration 中可计分的样本，按 ID 排序，每类选择 5 条；跳过已选过的 Fact Group。
- 共 15 条：answerable、unsupported、ambiguous 各 5 条，15 个不同 Fact Group。
- 不使用 Validation，不更改标签，不复制候选答案。它是开发切片，不是独立留出集。
- 证据锚点来自冻结审核账本或歧义挑战集；缺少直接证据的 unsupported 样本保持无锚点状态。
- 切片 SHA-256、来源文件哈希、选择策略和样本计数见 `final_answer_quality_slice_v1_manifest.json`。

若后续使用这个切片来调整 prompt 或实现，所有相关判断都属于开发过程。冻结 Validation 只能在模型、prompt 和评估流程固定后做一次性留出评估；一旦结果影响开发，就要把用到的 Validation 样本及 Fact Group 标成开发数据，不能再称为独立留出。不得用模型裁判替代人工证据审核。

## Harness 的评估边界

`tests/kbruntime/final_answer_quality_eval.py` 不调用模型。提供真实答案 JSONL 和运行 Manifest 后，它分别输出：

- **Route compliance**：输出的 answer / abstain / clarify 是否符合样本允许的处置。
- **Answer correctness**：由单一人工审核者标为正确完整、正确但不完整或错误；未审核结果不计入。
- **Citation path/range/version**：确定性验证仓库内知识路径、UTF-8 文档行范围，以及是否与冻结证据锚点和版本相符。
- **Faithfulness**：逐条主张由人工标为 supported、unsupported 或 uncertain。数字、单位和版本类主张会被标记供证据复核。

确定性路径或锚点匹配不代表语义支持；语义对应关系仍需人工判断。答案正确性、引用质量和 unsupported claims 不合并为一个分数。运行 Manifest 要记录模型及 revision、prompt ID/version/hash、数据版本和 UTC 运行时间；不能放凭据。

输入格式使用 JSONL 答案行和一个 JSON run manifest。每行答案包含 `sample_id`、`final_answer`、`disposition`、`citations`、`claims`；引用包含 `path`、`line_start`、`line_end`、`game_version`；主张包含 `text`、同一答案中的 `citation_indices` 和人工审核的 `support_status`。答案级 `manual_review` 记录 `answer_correctness`、`reviewer_id` 与 `reviewed_at`。run manifest 必须提供 harness 校验的模型、prompt、slice、B2 corpus hash 和 `generated_at_utc` 字段，且不得包含 token、API key 等凭据。

当前可复现命令：

```sh
python tests/kbruntime/build_final_answer_quality_slice.py
python tests/kbruntime/final_answer_quality_eval.py
```

第二条命令生成 `final_answer_quality_eval_report.json`，当前状态为 `NOT_RUN`。有真实生成输出后，可增加 `--answers PATH --run-manifest PATH`；Harness 不会自行生成答案。

## 本轮验证

- B2 回归 + 最终答案 harness：15/15 PASS，其中 B2 evaluator 10/10、答案切片/harness 5/5。
- Knowledge Quality：6/6 PASS。
- KB Runtime：23/23 PASS；执行时出现既有 `knowledge/tools/check_en.py:28` `SyntaxWarning`，不影响通过结果。
- Repo Manifest：400/400 PASS；`git diff --check`：PASS。
- 真实生成答案质量：NOT RUN，报告计数为 0；测试用的合成记录只用于验证代码，不计入评测结果。
