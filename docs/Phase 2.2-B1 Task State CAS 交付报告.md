# Phase 2.2-B1 Task State CAS 交付报告

状态：实现完成，等待独立 Git 提交与评审。本阶段只迁移 Task State facade；Job、Chat、Scheduler DB 和 Scheduler 调度算法均未迁移或改写。

## 实现

- Workflow DB 增加 migration v2：`tasks`、`task_events`、`task_imports`。Task 行含 `revision`、兼容字段 `source_version`、完整 `source_sha256`、归档时间和兼容 JSON payload；事件带 Task revision 和完整状态快照。事件表由 SQLite triggers 禁止 UPDATE/DELETE。
- `WorkflowTaskStore.save()` 在 `BEGIN IMMEDIATE` 内比较预期 revision，并以 `WHERE task_id=? AND revision=?` 更新；状态更新和事件插入处于同一事务。行数不是 1 时抛 `TaskConflict` 并回滚，不写假事件。
- `begin`、`record`、`note`、`resume(source=...)` 继续走 `taskstate` facade。`task_id` 和 `resume()` 的返回键与语义保持不变；SQLite 返回记录额外含 revision。完整源码哈希持久化在 `source_sha256`，旧 12 位 `source_version` 保持兼容。
- SQLite `clear()` 归档 Task 并追加 `archive` 事件；默认 `load` / `ids` 隐藏已归档项，但 `load(..., include_archived=True)` 和 `ids(include_archived=True)` 可读历史。预留 64 条活动 Task 的策略通过归档实现，不物理删除历史。
- 默认 JSON 行为保持兼容，直到显式 `python tools/taskstate.py migrate-json`。导入前校验旧 Task JSON 和文件名身份，复制至旁路快照，生成 SHA-256 manifest，再在一个事务中写 Task、`legacy_import` event 和来源导入记录。原 JSON 不改写。导入成功后默认 facade 自动选择 Workflow DB；已导入源目录通过 facade 只读，强制回退 JSON 会 fail closed。迁移中发现未导入 JSON 时，强制启用 SQLite 会拒绝启动。
- Task State 的 Scheduler resource lease 仍只覆盖单次短操作；SQLite revision CAS 才是防止过期状态覆盖的权威机制。

## 多调用方兼容检查

检查了 `tools/taskstate.py` 的 `begin` / `record` / `note` / `resume` / `clear` / `load` / `ids`，以及上层调用点：`tools/mlog_eval.py`、`tools/mlogent/mcp/tasks.py`、`tools/mlogent/mcp/compilation.py`。没有修改 MCP API 或这些调用方；相关回归通过。

## 验收结果

- Task State DB 新测试：7 项通过。包括两个独立子进程先共同读取 revision 1、同步竞争提交，结果恰好一个成功、一个冲突；两个进程报告的 Workflow DB 路径相同；最终 revision 为 2，事件只有 `begin` 和赢家的 `record`。
- 事件写入触发器故意失败时，Task revision 和 payload 均回滚，事件数不增加。
- 精确验证 `resume()` 返回键、Task 软归档及归档历史读取、旧 JSON snapshot 保持不变、未导入 JSON 拒绝切换、迁移事务失败回滚、损坏的已导入 Workflow DB 不回退到 JSON，以及 append-only 事件约束。
- 既有 Task State JSON 合约测试通过。
- Workflow DB 基础测试 12 项通过。
- `gate.py --only taskstate`、`--only eval`、`--only http`、`--only workflowdb` 均通过；`http` 同时运行 `mcphttp` 子门禁并通过。
- 新 B1 测试使用临时 Workflow DB、临时 legacy JSON 和临时 Scheduler DB；没有导入或改写真实 Task JSON / Workflow DB。

## 操作记录与风险

第一次直接运行既有 `tests/taskstate/run_taskstate_tests.py` 时，该旧测试没有隔离 `MLOG_RESOURCE_DB`。测试各自使用临时 `MLOG_TASK_DIR`，因此它在默认 Scheduler DB 中创建并正常释放了以临时目录为 resource ID 的 lease；Scheduler 可能保留这些临时 resource 的公平轮转时间戳，但没有活动 lease 遗留，也没有触及默认 Task resource。发现后已修改测试入口，将之后的 Task State 测试统一隔离到临时 Scheduler DB；随后的门禁均通过隔离配置。由于没有运行前的 Scheduler DB 快照，不能精确恢复那几条无效期的公平轮转记录。没有改 Scheduler 代码或调度算法。

迁移前部署操作仍需停止所有 Task State 写入进程，并确认所有进程共用同一个 `MLOG_WORKFLOW_DB` 与 Scheduler resource DB；仅靠单进程配置无法阻止人为绕开 facade 的直接 JSON 写入。迁移命令不会删除旧 JSON，运行后应核验 snapshot manifest 与 DB health，再切换服务流量。

## 范围结论

B1 完成 Task State 的跨进程 CAS、事务事件、显式 JSON 快照导入与软归档。Job Queue 原子 claim、Chat、Artifact、Fencing 和 Scheduler 调度算法均留待后续阶段。
