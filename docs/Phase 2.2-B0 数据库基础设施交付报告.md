# Phase 2.2-B0 数据库基础设施交付报告

状态：完成。Phase 2.2-A Revision 1 设计冻结；本交付只建设 Workflow DB 基础设施。

## 范围

- Workflow DB 的唯一配置来源为 `MLOG_WORKFLOW_DB`，进程启动时解析一次；未配置时默认 `<repo>/out/workflow.sqlite3`。
- Migration runner 使用 `schema_migrations` 记录版本、名称、SHA-256 checksum 和应用时间，并在同一事务内维护 `PRAGMA user_version` 镜像。迁移版本缺失、乱序、未知版本、checksum 漂移或镜像不一致都会 fail closed。
- Connection factory 设置外键、5 秒 busy timeout，并启用和核验 WAL。只有可识别的本地文件系统才允许作为正常 Workflow DB 存储位置；网络、未知挂载和 SQLite 实际未启用 WAL 的连接会被拒绝。
- 提供 SQLite Backup API 在线备份、显式目标恢复、临时文件验证和替换保护；备份/恢复后核对数据库身份、schema 版本、迁移数、schema 摘要及逐表行数。
- 提供只读 `inspect` 和 `health`，检查实际/预期路径、文件系统、数据库身份、迁移版本、WAL、busy timeout、外键、`quick_check` 和外键完整性。
- `gate.py` 增加 `workflowdb` 门禁步骤。

## 范围外项目

没有迁移 Job、Task、Chat；没有改变 Scheduler 调度算法或 Scheduler DB；没有加入 Artifact Storage、Fencing Token、KB 统一或 MCP API 改动。B1 Task CAS 与 B2 Job Queue 仍是后续独立阶段。

## 验收

命令：

```powershell
python -X utf8 tests/workflowdb/run_workflow_db_tests.py
python -X utf8 gate.py --only workflowdb
python -X utf8 tools/check_manifest.py
```

隔离测试覆盖空库初始化、重复迁移、checksum 漂移拒绝、两个独立进程同时初始化、外键约束、Backup API 备份/恢复摘要、只读 inspect、配置路径错误、`user_version` 不一致、WAL 不可用、未知文件系统健康拒绝和网络路径拒绝。运行结果：12 项测试全部通过；Workflow DB 门禁通过；repo manifest 校验通过。

所有测试数据库和快照均位于临时目录。运行前后默认 `out/workflow.sqlite3` 均不存在；没有打开、迁移或改写任何生产数据。验收证据由 `tests/workflowdb/run_workflow_db_tests.py` 与 `MANIFEST.repo.sha256` 中的文件哈希提供。

## 使用

```powershell
$env:MLOG_WORKFLOW_DB = 'D:\MlogentData\workflow.sqlite3'
python -X utf8 tools/workflow_db.py init
python -X utf8 tools/workflow_db.py health
python -X utf8 tools/workflow_db.py inspect
python -X utf8 tools/workflow_db.py backup D:\MlogentData\workflow-backup.sqlite3
```

恢复目标必须离线；默认拒绝覆盖已有目标。CLI 恢复命令的目标是当前配置的 Workflow DB，并要求显式 `--replace-existing` 才会替换已有库。部署环境必须让所有 Worker/MCP 进程继承同一 `MLOG_WORKFLOW_DB`；健康检查可通过 `health_check(..., expected_path=...)` 检查配置路径是否符合部署预期。

## 风险与边界

- Windows 固定盘按本地文件系统处理，并由 SQLite WAL 实际启用结果兜底；Windows 可移动盘和无法分类设备不作为健康存储接受。
- POSIX 文件系统依据 mount 类型 allowlist 分类。新型或未知文件系统默认拒绝，需要先确认 WAL 语义再纳入 allowlist。
- SQLite 在线备份提供一致快照；恢复时应停止使用目标库的所有进程，避免在线替换造成旧连接继续写入已替换前的文件句柄。
- 默认路径不会自动创建数据库；须显式执行 `init`。该路径由本模块的 `MLOG_WORKFLOW_DB` 环境配置统一决定，部署编排仍需保证进程间配置一致。

下一阶段：独立评审并实施 Phase 2.2-B1 Task State 跨进程 CAS。
