# Issue #3 与 B2 验收报告

日期：2026-12-03。此报告对应 B2 评分视图 `knowledge-quality-b2-v1.0.0`，不更改 MCP 默认检索或拒答行为，也不重写 B1 标签、候选题或审核历史。

## P0：语料快照与 staging

基线是 B1 冻结的 Git Blob 语料：revision `47969b3b71f84edbf1a882ce886f68e88536c19a`，SHA-256 `eb6a94e90ae444d2918fc672fb2be48b469b55618ff20abac02791c822c3cc25`。B2 使用相同的 130 条构建输入路径及相同的原始字节摘要算法，输入为仓库相对 POSIX 路径和每个文件的原始字节 SHA-256，按路径排序后逐行拼接并计算 SHA-256。换行归一化不用于摘要。

| 构建输入 | B1 SHA-256 | B2 SHA-256 | 结论 |
| --- | --- | --- | --- |
| `knowledge/06-mlog/M02-变量与作用域.md` | `506d0459b1a1cc336c2ad9b356e093595362f73ad3780e9c30eab65c88601007` | `ffdaf64199294838eca7b1b8b42bf2485f1766e56db6c95750acc06081f950aa` | 内容修正 |
| `knowledge/06-mlog/M05-绘制与文本.md` | `eeda887b64195635bf62c430098109ecef477fefe14feef038bc06c09c427edd` | `f56d7be1d4d2f7f441b3faa8c45abb89946e0147ee32be3810c85ac3002a183b` | 内容修正 |
| `knowledge/06-mlog/M08-性能与限制.md` | `9e863f03c96255f104d89da4776d86595a3546f2d9ec694fb0d905ffa45fec4b` | `5f6858aead6e6f687cbf0de46197a87adfab1b44b7d38592db9107c5d84cd737` | 内容修正 |
| 其余输入 | 一致 | 一致 | 127 个路径的逻辑 Chunk 与元数据一致 |

B2 正式语料摘要为 `6319a0a6bb8a73068c811074a972de7d37cb3182b7b4fa70a1b715b5aeb41e99`。不是把 B1 摘要替换成新摘要，也没有将两个快照声明为等价。原活动 SQLite 不在云端，所以不能对原活动索引的 Dense/Hybrid 结果作等价判断。逐路径摘要、B1/B2 逻辑 Chunk 指纹、staging 元数据和逐查询结果保存在同目录的 B2 JSON 报告中；staging 的来源 revision 以报告和 Manifest 内记录为准。

三处有限修正均锚定到 Mindustry v159.3 源码：

- `@thisx/@thisy` 由 `World.conv(x/y)` 初始化，表示瓦片中心坐标；`@counter` 可写，因此不属于 33 项只读变量。
- 处理器本地 graphics buffer 上限为 256 条命令；LogicDisplay 队列上限为 1024 条。`drawflush` 只传输队列剩余容量并清空处理器缓冲区。
- 对应的 v160.7 运行时事实没有据此推断或声称。

隔离 Sparse staging：SQLite `integrity_check=ok`，2160 chunks 与 2160 FTS 行一致，覆盖 130 个输入路径和 20 个结构化数据表。与 B1 逻辑 staging 比较，Chunk 数由 2159 变为 2160；逻辑内容变化仅落在上述三条路径。比较忽略 SQLite 行 ID、原始来源哈希和向量。旧 B1 对照库虽然带有模型名元数据，但其中是一维占位向量，不是可供 Dense/Hybrid 验收的真实模型索引。

318 条查询重放在两个隔离 Sparse staging 之间完成：32 条 Top-6 排序发生变化，2 条首位路径变化，前后各有 11 条无命中。该重放基线是 B1 逻辑 staging，不是原活动库；不能据此声称检索质量或原活动索引等价。

## P1：评分、审核与泄漏

B1 原始 300 条候选均有终态，仍保持 259 条有效原题标签和已有 15 条歧义挑战样本。单审核者 `reviewer-01` 制度不变。B1 的全量语义复核记录比较过 16,758 个跨 split 计分题配对，对文本相似度不低于 0.44 的 92 对作人工复核，没有发现其余跨 split 重叠；28 条同 split 重复/事实重叠和 4 条跨 split 重叠按原账本处置。B2 保留这些审核结论，并再次检查所有 274 个有效计分项的 Fact Group 不跨 Calibration、Validation 或语料变更 holdout。

旧审核时间保持原样。当前账本有 41 条记录保留 `historical_review_time_not_recorded` 历史项，其中 30 条进入有效评分标签；原 `recorded_at: null` 未补造。此前交付日志中的“31 条历史记录”是当时待复核工作项数量，与当前账本中所有含历史未知时间的记录数不是同一口径。B2 影响复核时间另行记录，不覆盖历史值。

| B2 角色 | answerable | unsupported | ambiguous | 有效计分数 |
| --- | ---: | ---: | ---: | ---: |
| Calibration | 80 | 31 | 20 | 131 |
| Validation | 96 | 21 | 20 | 137 |
| corpus-change holdout | 5 | 0 | 0 | 5 |

Validation 中 5 条受语料改动影响的事实组单独进入 holdout，不参与阈值选择；Calibration 中一条同 split 完全重复题 `BENCH.0255` 与 canonical `BENCH.0210` 只保留一次评分。B2 重新绑定 `BENCH.0026`、`BENCH.0049`、`BENCH.0050` 的当前证据，其中 `BENCH.0049` 从 unsupported 改为 answerable，因为修正后的 M02:65 直接回答了问题。其余标签与原审核历史保持分离。

Calibration 仅用于离线阈值扫描，选中信号为 `candidate_term_coverage`。Sparse Validation 结果：准确率 0.482、宏 F1 0.385、balanced accuracy 0.418；ambiguous F1 0.143、recall 0.20。这是实测结果，不是上线质量承诺，也没有写入运行时策略。

## 验收状态

| 项目 | 结果 | 说明 |
| --- | --- | --- |
| B2 274 样本 Manifest 与类别配额 | PASS | 去重及 5 条语料变更 holdout 后仍满足各类最低数和 split 隔离 |
| 单审核者与历史时间完整性 | PASS | 历史 unknown 时间仍为空；B2 复核单独计时 |
| Fact Group 泄漏 | PASS | 0 个 Fact Group 跨 B2 评估角色 |
| B1/B2 逻辑 Chunk 与 318 条 Sparse 重放 | PASS | 差异已逐项记录，基线不包含真实向量或原活动库 |
| `knowledge/index.json` 生成一致性 | PASS | 已按当前语料重新生成并通过 `build_index.py --check` |
| Dense / Hybrid 真实模型验收 | SKIP | 当前环境没有 `BAAI/bge-small-zh-v1.5` 权重/缓存 |
| 原活动 SQLite 对照 | SKIP | `out/_kb/kb.sqlite3` 不在当前工作区 |
| 正式数据库发布门禁 | BLOCKED | staging 为 Sparse-only，`embedding_dimensions=0`；发布器要求正维度并逐 Chunk 校验向量长度 |
| 生产知识库更新 | 未执行 | 没有发布绕过；当前 active 数据库未被覆盖或替换 |

## 测试

- B2 结构回归：7/7 PASS。
- Knowledge Quality：6/6 PASS。
- KB Runtime：23/23 PASS。
- Resource Scheduler：14/14 PASS；Workflow DB：13/13 PASS。
- `python gate.py`：PASS，57/67 passed、9 SKIP（外部项目/工具缺失）、1 WARN（当前工作区没有 active SQLite）；无 FAIL。
- `knowledge/tools/check_kb.py --strict`：PASS，0 errors、333 warnings。
- `knowledge/tools/build_index.py --check --quiet`：PASS。
- Repo Manifest：PASS，395 个文件与 `MANIFEST.repo.sha256` 一致。
- `git diff --check`：提交前核验。

## 发布阻塞与最小解除材料

正式发布仍被真实性门禁阻断。需要提供可校验的 `BAAI/bge-small-zh-v1.5` 本地模型缓存/文件（含模型权重、配置和 tokenizer 文件），以及原活动 `out/_kb/kb.sqlite3` 或其完整只读导出。之后在隔离 staging 中用真实模型重建，运行 Dense/Hybrid 与原活动索引对照，确认每条向量尺寸匹配，再执行发布器；当前环境不得将一维占位库或 Sparse-only 库发布为正式知识库。
