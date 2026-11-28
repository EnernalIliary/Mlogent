# Phase 2.2 数据持久化实施计划

状态：Phase 2.2-A Revision 1 已冻结；B0 已提交；B1 Task State CAS 已实施并通过针对性回归，等待独立提交与评审。B1 只迁移 Task State，不迁移 Job/Chat，不改 Scheduler 调度算法。

## 1. 目标和基线

把 JSON 文件式 Job/Task/Chat 的进程间竞争改为 Workflow DB 中的事务、revision CAS、幂等和事件记录；保持 Scheduler DB 的热路径独立；建立可验证的 Artifact 引用和长期 Experiment/TestRun 闭环；知识检索与代码符号检索分开构建。

Phase 2.1 参照数据：4/8 路混合吞吐 0.333/0.656 req/s；16 路轻请求 P95 0.937s；单槽模拟 P95 24.700s（排队后全部完成）；Scheduler 最大等待/持有、队列深度及资源快照见《Phase2.1性能对比与风险报告.md》。不把不同工作量、模拟器耗时混为数据库性能对比。每个数据库阶段采用相同输入、重复轮次和同一指标定义，并同时报告数据库事务延迟和端到端 MCP 延迟。

## 2. 分阶段范围与依赖

### Phase 2.2-B0：Schema / DB 基础

交付：Workflow DB 单一配置路径、schema migration runner / immutable checksum 规则、connection factory（`foreign_keys=ON`、busy timeout、WAL 验证）、SQLite Backup API backup/restore、health/status 命令和只读 schema inspect。Workflow DB 建新账本；不迁移 Job/Task/Chat，不接触 Scheduler DB、Knowledge DB 或 Repository Index DB。Scheduler DB schema version 治理单独设计，不能借 B0 改调度核心；KB schema/build 发布接在 B6。

Workflow DB 版本规则：`schema_migrations(version, applied_at, checksum)` 是唯一权威；checksum 为 migration UTF-8 内容统一 LF 后的 SHA-256；`PRAGMA user_version = MAX(version)` 是同一事务更新的镜像。版本或 checksum 不一致时拒绝启动迁移，不能自动删表/降级/修账本。已发布 migration 不可修改，只能追加版本。该 runner 可以为后续数据库复用；B0 只应用于 Workflow DB。

验收：空库创建、升级重复执行、迁移 checksum 漂移拒绝、两个独立进程同时初始化、账本与 `user_version` 不匹配时 fail closed、外键启用、连接清理、备份恢复摘要一致、错误路径健康检查失败、WAL 不支持或文件系统未验证时拒绝报告健康。全部使用临时文件数据库；不创建或迁移仓库默认 `out/workflow.sqlite3`。

收益：后续功能共用可靠的 schema/transaction 基础。风险：DB 路径默认错误或多个进程配置到不同文件会造成“双主”；启动时记录 resolved path 并健康检查路径/身份。

### Phase 2.2-B1：Task State CAS（最小一致性切片）

实现 `tasks` / `task_events` / `task_imports`，revision CAS、旧 Task schema 校验、完整 `source_sha256`。保留 `task_id` 与 `resume` 返回协议，通过现有 taskstate facade 避免 caller 直连存储结构。实现细节与证据见《Phase 2.2-B1 Task State CAS 交付报告.md》。

`begin` / `record` / `note` / `resume(source=...)` 的每次状态变更，在一个短事务中以预期 revision 执行 compare-and-swap 并追加事件；CAS 失败不得写事件。Task event 表由触发器保护为 append-only。`clear` 只做逻辑归档，保留事件。两个独立进程屏障测试必须得到一个成功、一个 conflict，且数据库中只有赢家状态及事件。

迁移由 `python tools/taskstate.py migrate-json` 显式触发；迁移前要求停掉 Task State 写入者，并让进程共享同一个 `MLOG_WORKFLOW_DB`。迁移为旧 JSON 生成校验摘要快照，在同一 DB 事务导入 Task 和 `legacy_import` 事件。原 JSON 和快照由应用视为只读；事务失败时原目录不变、已验证快照保留、导入行全部回滚。检测到未导入的 JSON 时，强制切 SQLite 会拒绝启动。

收益：先验证 Workflow DB 的 CAS 语义，任务状态体量小，迁移风险低。依赖 B0。风险：当前 Task 的 store lease 使用 canonical path，未来旧/新 store 配置可能并行写；迁移窗口须单写入者。

### Phase 2.2-B2：Job Queue 原子 claim / 执行恢复

加入 `jobs`、`job_attempts`、执行记录、`idempotency_key`、`attempt_count`、claim owner/expiry 与 `claim_epoch`。Job Claim Epoch 由 Workflow DB 管理，每次新 claim 原子递增；Scheduler 的 Resource Fencing Generation 是另一独立 token，由 Scheduler DB 新增的 `resource_generations` 持久单调计数，并存入 active write lease 记录，二者不可互用。实现创建去重、`BEGIN IMMEDIATE` 领取队列、claim 延期、取消、重试、终结的 CAS 状态机。Worker 执行和 provider 请求必须在事务外。

状态至少包括 `queued`、`claimed`、`running`、`retry_wait`、`recovery_pending`、`unknown_outcome` 及终态。已 claim 但确认尚未外呼的失联尝试可进入 `retry_wait`；运行中 worker 丢失而外部结果未知的进入 `recovery_pending`；对账后若仍无法判定则进入 `unknown_outcome`，禁止自动重试。只有外部确认成功可写 `done`；能证明安全重试或 provider 支持稳定幂等 key 时才可进入 `retry_wait`。B2 只建立并验证 Resource Fencing Generation 的持久递增/传播；World Runtime 的接收端校验仍属于 B7，在端到端验证前不开放世界写入的 lease-expiry 自动重试。

至少一次尝试是现实边界；如果 provider 不支持查询/幂等，外部生成已发生而本地未记账时无法保证 exactly-once。启动时不得无条件把所有 running/claimed 任务改回 queued。每个状态转换须校验 Job Claim Epoch；资源写入还须由执行端独立校验 Resource Fencing Generation。

验收：两个独立进程争抢同一队列可保证每个 job 只有一个有效 claim；Job Claim Epoch 每次 claim 单调递增，旧 epoch 的 worker 不能提交 Job 状态；Scheduler Resource Fencing Generation 在 lease release/expiry 后仍保留并在下一 write grant 单调递增。两个 token 分开测试和记录，不得用资源 generation 替代 Job CAS。B7 再验证旧 resource token 在 World mutation receiver 被拒绝，以及 expired active-lease 与新 grant 的边界竞争。崩溃点注入覆盖领取后、调用前、外部成功后/本地提交前、完成提交后；验证 `unknown_outcome` 不会自动再执行。

### Phase 2.2-B3：Chat 元数据与追加式消息

加入 `chats` / `chat_messages`；chat 元数据、state、revision、message sequence 与工具调用状态一致性进入 SQLite。消息追加使用每 chat sequence 与 idempotency key。大 tool output 用 Artifact 引用，不在每轮重写整个消息数组。

迁移前梳理对 `tools/chats.py` 内部 JSON dict 的调用方，提供 API facade。明确并发策略：同一 chat 的 append 串行化/乐观冲突；不同 chat 可独立事务。后台 provider call 不持有 DB transaction。保留归档/删除语义与 ownership ACL。

验收：并发追加无丢消息、sequence 唯一且递增；响应丢失后的同 idempotency key 重试不重复插入；一个长会话不阻塞其他会话状态转换；tool call/result 配对恢复正确。

### Phase 2.2-B4：Artifact metadata 与 content-addressed storage

先做文件存储 API：put/open/stat/verify/ref/unref/dry-run GC。模型拆为按 digest 去重的 `artifact_objects`（物理对象）、具有 owner/kind/metadata 独立身份的 `artifacts`（逻辑资产）和使用方关系 `artifact_refs`。不同用户/用途可有独立逻辑 Artifact 指向同一物理 object；授权始终检查逻辑 Artifact owner/ACL。

使用唯一临时路径、hash 校验、同盘原子 rename、权限继承/owner check。然后迁移 `mlog_fetch` 输出引用和蓝图 revision metadata。用 Artifact bytes 保存大正文、blueprint snapshots、trace 与大型 logs。小型 preview 保持普通 JSON response。

验收：相同 bytes digest 一致且不覆写；并行同内容写者得到完整同一物理对象、独立逻辑身份；删除一个逻辑 Artifact 不删除其他 owner 的引用对象；DB commit 前失败仅留下可回收 orphan；文件缺失/摘要不符会 health failure；GC 在 grace 后重新检查所有 refs/retention，遇到并发新引用不会删对象；权限检查在下载时执行。

### Phase 2.2-B5：Experiment / TestRun 闭环

Experiment 保存可比较配置定义；每个 TestRun 固定 source commit/hash、Mindcode/Mlogent/游戏/模拟器版本、模型与参数、环境摘要、开始/结束、结果、失败分类、token usage（若可用）和 Artifact refs。每次运行单独保留，不覆盖上一轮。将 Agent/provider/model、agent version、job/attempt/claim epoch、execution、source revision/hash、resource type/instance/generation、TestRun、Artifact refs、failure reason、tool call counts、token usage/cost（若能安全获取）串成生命周期查询链。Claim/evidence 仍由 Knowledge Git 源管理；Run 可以引用 claim/evidence ID，不与 Knowledge DB 建跨库 FK。

收益：从“一个 JSONL 行”提升为可查询、可比对、可复现的实验事实。依赖 Workflow、Artifact。风险：环境快照含 secrets；采集必须做 allowlist/redaction。

### Phase 2.2-B6：知识/代码索引治理（四条独立验收线）

不能把统一两个 `kb.py` 当成 MCP 检索改造的完成。分别验收：

1. **Knowledge DB 构建**：统一两份 `kb.py` 的 core/CLI/publish；冻结 knowledge corpus；记录 schema/chunker/model/source revision；staging 构建与回滚。
2. **Dense/FTS 混合检索**：对 dense 与 FTS 都在候选排序和 limit 之前应用同一范围条件；独立知识 golden set 测 Hit@1/Hit@6 和候选污染。
3. **MCP 外部知识查询**：当前 `mlog_kb` 走 `tools/kb_grep.py` 词法检索，不是 `kb.py` Dense+FTS 服务。独立定义其知识范围、数据源、排序、响应/引用格式和 golden set；评估是否复用/替换后再改 MCP 路由。
4. **代码符号检索**：新建 Repository Index DB，先 Python AST，之后按 parser 能力加入 Mindcode/mlog 定位；与领域知识检索分库、分测试集。

验收：重复 build 的 manifest 与统计一致；发布失败旧库仍可查；范围过滤在 FTS 截断前执行；`Hit@1/Hit@6` 按 Knowledge、MCP lexical 和 Code 三套独立 golden set 报告；符号定位需核对文件、名称和行号。

### Phase 2.2-B7：World Fencing 集成

先定义 Scheduler Resource Fencing Generation、active lease/expiry 校验和 worker owner/cancellation 契约，再修改调度器发资源 generation；Workflow job commit 另以 Job Claim Epoch + claim owner 做 CAS。最终修改 World adapter/game-side executor 接受资源 generation，并在 mutation 线性化点检查它仍是当前 generation 且对应 lease 仍有效。若执行端无法原子地校验资源 token 与世界 mutation，则明确降级/禁止自动重试危险写操作。

这是独立高风险阶段，不与 JSON→DB 搬迁混为一次大改。验收要包含暂停旧 worker 超过 lease、授予新 token、恢复旧 worker，World 接收端拒绝旧写入；并检查取消、renew/release race 和重启恢复。

## 3. JSON 数据迁移步骤

每种数据独立命令/版本；禁止生产原地试验。

1. 只读盘点：读取来源目录、每类数量/字节数、最小/最大更新时间、坏 JSON 数、重复 ID、状态频数。产出迁移 manifest；敏感字段仅汇总，不输出密码或正文。
2. 冻结/备份：停止所有旧写进程；拷贝到受控 snapshot，记录文件相对路径、SHA-256、size 与 timestamp；SQLite backup API 另备 Scheduler DB（不迁移它）。
3. Dry run：目标临时 DB 执行全部验证与幂等导入。源 JSON 只读保留。重复运行相同 migration key 不增加行数，不改变 hash。
4. 校验：文件数/有效条目数、每条 stable ID、state/status 频数、时间范围、Job/Task/Chat 引用、内容 digest、revision/events 对应、Artifact refs 都匹配；坏记录进入明确 quarantine 报告，不能静默跳过。
5. 切换：维护模式确保旧写已停，原子替换配置/服务版本为唯一 DB writer；不做 JSON 与 SQLite 的无协调双写。记录 cutover timestamp 与 DB backup。
6. 观察：只读对账旧 snapshot 与新 DB/API；校验队列 claim、task CAS、chat append、fetch/revision read-back；失败立即按 rollback 操作执行。
7. 退役：至少经过约定观察窗口和恢复演练后，旧 JSON 移入只读归档目录/备份，不删除；制定隐私 retention 后再评估清理。

### 按数据类型迁移

| 数据 | 稳定导入键 | 迁移注意 |
| --- | --- | --- |
| Task | 原 `task_id` | 原 JSON 内容映射到 state JSON；旧 history 变为 event，source hash 字段保留；同 ID 不同 revision 要隔离并报告，不猜选胜者 |
| Job | 原 `id` + attempt | 保留原 state、request content hash、resumed 标记和 attempts；running/claimed 先导入为 `recovery_pending`/不确定状态，按 provider 可重试性分类后再 queue |
| Chat | 原 `id` + message 顺序 | 将数组拆成递增序号；保持 tool call id/role/args/result；无法确定重复消息时原样导入并附 migration source index |
| Artifact revisions | 先按原 revision ID 或 bytes digest | 旧 `before_blueprint` Base64 解码后校验原 SHA-256，再作为内容对象写入；迁移 metadata 不覆盖 revision 文件源 |
| Benchmark JSONL | 新 run_id；保留每行和源行号 | 对坏尾行报 quarantine；不要将历史记录视为可重算数据 |
| Cache | 不迁移 | 逐步自然过期/可清空；cache hit 不能成为任务恢复来源 |

## 4. 回滚方案

- 任何迁移仅在临时副本和临时 DB 做 destructive tests。迁移前保留一致性 snapshot 和 hashes。
- 切换前失败：删除临时 DB 即可，旧 JSON 原封不动继续作为唯一权威。
- 切换后但尚未接受任何新写：停服、恢复 JSON 配置/旧版服务和源快照；校验恢复 ID/count 后开放服务。
- 切换后已有新写：不能简单切回旧 JSON。先停写并执行有版本/事件依据的反向导出到新归档，完成冲突检查和完整性对账；只有所有增量可表达并核验后才切回。若反向导出不完整，保留 DB 继续修复，不丢弃新状态。
- Artifact DB/文件系统回滚需对齐同一恢复点；单独恢复 DB 或单独清理文件可能留下悬空引用/孤儿对象。
- KB 和 Repository Index 是可重建投影：发布采用 staging + manifest + old DB backup；任一校验失败，先恢复上一 manifest/数据库再对外提供服务。

## 5. 测试与验收矩阵

所有新增测试应使用临时目录、临时 SQLite 和独立进程；严格区分 PASS / FAIL / SKIP（SKIP 说明缺少何种真实依赖），不能把 skip 计作 pass。

| 维度 | 矩阵 / 指标 | 通过条件 |
| --- | --- | --- |
| State CAS | 1/2/8/16/32 writer；同 revision 起跑屏障；成功、冲突、重试 | 单 revision 仅一提交成功；无覆盖；冲突显式可观测；状态与事件原子一致 |
| Job claim / 两类 fencing | 多进程争同 job/同队列；资源 lease grant/release/expiry/regrant；暂停旧 worker 后恢复 | Job Claim Epoch 只由 Workflow DB 按 Job 单调递增；Resource Fencing Generation 只由 Scheduler DB 按 resource instance 单调递增；删除/释放 lease 行不重置 generation；旧 worker 的 Job commit 被拒绝；资源写在相应接收端验证阶段被拒绝 |
| Job outcome recovery | claim 前后、外部调用前/成功后、本地 commit 前后 crash injection | 未发起外呼可安全 `retry_wait`；结果不明先进 `recovery_pending`；不能对账则进入 `unknown_outcome` 且不自动重试；确认成功转 `done` |
| Idempotency | create、provider 回调/提交、chat append 的请求重放 | 同 key 返回相同逻辑结果，不额外创建副本；不声称 provider exactly-once 除非 provider contract 支持 |
| 崩溃恢复 | 注入 claim 后、外呼前后、Artifact rename 前后、DB commit 前后、checkpoint 时退出 | 每个 crash point 得到可解释状态、可恢复引用或明确不确定状态；没有静默丢失 |
| SQLite | writer/readers 混合，busy timeout，WAL growth/checkpoint，备份恢复、migration 重放 | 无锁死/腐坏；事务错误分类；backup restore digest/row counts 一致；事务时长有分位数 |
| Chat | 同 chat/跨 chat 多进程追加，重复请求，长工具输出 | 无丢/重复顺序；长会话不会锁住别的业务；artifact 引用完整 |
| Artifact | 同 digest 并发、多个 owner/逻辑 Artifact、删除单个引用、坏 hash、缺失文件、权限、GC/ref race | 物理 `artifact_objects` 去重，逻辑 `artifacts` 独立；一个逻辑删除不影响其他引用；GC 在删除前重查 refs/retention；越权拒绝，错误与 orphan 可检测修复 |
| Knowledge DB build | 两个历史 builder 的语料/manifest 对照；staging 发布与回滚 | 唯一构建入口； schema/model/corpus revision 记录；发布失败旧库可查 |
| Dense/FTS retrieval | Knowledge golden set；`Hit@1`、`Hit@6`；范围污染；索引重建时读并发 | dense 和 FTS 的范围一致，FTS 在 limit 前过滤；按 manifest 可复现 |
| MCP `mlog_kb` | `tools/kb_grep.py` 的外部工具请求，独立 Knowledge 测试集与输出协议 | 明确 lexical 数据范围/排序/引用；不把 kb.py 内部 CLI 分数当作 MCP 行为验收 |
| Repository symbols | Python AST/已支持 Mindcode/mlog 的独立定位样例；文件/符号/行号 | Precision/recall 按语料报告；无支持 parser 的文件显式标未知，不伪造 call edge |
| MCP 外部效果 | 复用 Phase 2.1 等价负载，特别轻请求 vs 单槽 simulation | 轻请求 P95、Scheduler wait、模拟完成时间分开报告；无工具 API 变化、无错误 world 并发 |

性能阈值使用 Phase 2.1 报告和同机新基准作参照。先重复 Phase 2.1 负载、估算方差，再定义允许回退上限；不以单轮数字编造严格阈值。要求锁等待、事务 P50/P95/P99、队列深度、CAS conflict、失败率和各用户公平性完整报告。`1/2/8/16/32` 路状态更新要区分纯数据库更新与 MCP 端到端。

## 6. 风险清单

| 风险 | 影响 | 缓解 / 验收 |
| --- | --- | --- |
| Workflow DB 与 Scheduler DB 配置到不同 host/path | 并发控制与业务身份状态分裂 | 启动健康报告 resolved path、host ID、schema revision；禁止 network WAL |
| 单写者锁等待放大 | 工作流写延迟和 scheduler P95 退化 | 短事务、busy 分类、读写拆分、背压；复用 Phase 2.1 mixed workload 做 non-regression |
| Provider 外部副作用无法 exactly-once | 重试重复生成/扣费/写世界 | 稳定幂等 key、回调对账、`unknown_outcome` 状态，不误称 exactly-once |
| JSON 双写竞争 / 切换后回滚丢增量 | 静默状态丢失 | 维护停写、单写权、事件日志、可核验反向导出；不支持就继续 DB 修复 |
| SQLite DB 与文件产物不原子 | 空引用或孤儿文件 | 内容先写后引用；manifest；定时 reconciliation 与 grace GC |
| Fencing 只在 MCP 验证 | 旧进程仍写真实世界 | World mutation receiver 验证 monotonic token；否则保留高风险限制 |
| KB builder 入口漂移 | 不同语料/过滤或 staging 被误发布 | 统一一个 importable core + 一个 build CLI/publish flow；manifest 和 golden retrieval |
| 索引内容泄露源码/秘密/临时文件 | 检索越权或错误答案 | allowlist Git-tracked paths，secret scan/excludes；独立 Knowledge/Code DB |
| 事件/消息无限增长 | 磁盘和备份膨胀 | 大正文 Artifact 化，明确 retention/archive/compaction；不删除审计必需状态 |
| 迁移老状态歧义 | 错误恢复或重复执行 | quarantine、provider outcome 分类、人工可审核报告；绝不按文件时间静默胜出 |

## 7. 最小可交付范围与顺序建议

Phase 2.2 最小生产交付先完成 **B0 + B1 + B2**：schema/migration/backup 基础、Task 跨进程 CAS、Job 原子 claim/retry/recovery，以及通过 Job Claim Epoch 对 Workflow 终态提交做 CAS。B2 同时持久化 Scheduler Resource Fencing Generation，但真实世界 receiver fencing 属于 B7；B7 端到端通过前，不允许真实世界写任务在 lease 过期后自动恢复/重试。Chat、Experiment、Artifact metadata 和代码索引随后分阶段交付。

推荐执行序：

1. B0：迁移基础与工作副本备份；验收迁移可重放、恢复可核对。
2. B1：Task CAS；验证跨进程 compare-and-swap。
3. B2：Job claim、幂等、可恢复状态及 Workflow fencing；验证多进程唯一领取和 stale worker commit 拒绝。
4. B3：Chat 拆为元数据 + 追加消息；验证恢复与并发追加。
5. B4：Artifact content addressing/ref/GC/reconciliation；接入蓝图 revision 与持久 fetch 结果。
6. B5：Experiment/TestRun 记录闭环；用现有 benchmark 历史导入副本验证可比较性。
7. B6：分四条线验收 Knowledge DB build、Dense/FTS hybrid、MCP lexical `mlog_kb`、Repository Index/Python AST。该阶段内部可以拆分并行，但每条线需单独报告。
8. B7：World adapter 端到端 fencing 可与不依赖它的 B3–B6 工作并行开发；**只有**最新 Resource Fencing Generation 在实际 World mutation 接收端校验通过后，才允许真实世界写操作在 lease 过期后自动恢复/重试。

这个顺序以 Task CAS 验证数据库原语，随后解决 Job 跨进程 claim 和不确定外部结果；Chat 和 artifacts 依赖 schema/ownership；Experiment 依赖稳定 artifacts；索引治理及 B7 开发可与不相关阶段并行，但必须独立评审。每项都需独立 commit 与报告，避免一次性迁移所有用户状态。

## 8. Phase 2.2-A Revision 1 评审结论

| 评审项 | Revision 1 状态 |
| --- | --- |
| 架构方向、数据所有权、Scheduler / Workflow 隔离 | 通过，维持原决策 |
| Job 状态机 | 已补 `retry_wait`、`recovery_pending`、`unknown_outcome` 语义与禁止盲目重试规则 |
| Fencing | 已拆为 Workflow 的 Job Claim Epoch 与 Scheduler 的 Resource Fencing Generation；后者跨 lease 删除保持单调 |
| Artifact 数据模型 | 已拆为去重物理对象、逻辑 Artifact、使用方 refs，并补充保护期和 GC 二次核查 |
| Schema 版本治理 | 已规定所有 SQLite DB 采用 migration ledger + `user_version` 镜像、checksum fail-closed 规则 |
| Knowledge / MCP / Code 检索 | 已拆成 DB 构建、Dense/FTS、MCP lexical、代码符号四条验收线 |
| B0 状态 | 已完成；见《Phase 2.2-B0 数据库基础设施交付报告.md》。仅建立 Workflow DB 基础设施，临时数据库验收通过，未迁移或触碰生产数据 |
