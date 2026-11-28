# Mlogent Phase 2.1 资源边界与调度设计

状态：完成。Phase 2.0 基线先独立提交于 `4abeaaa`；其脚本已进入 `MANIFEST.repo.sha256`。本阶段以该提交及原始报告作为 before 基线。

## 目标与约束

- 只让已确认独立的工作并行；有共享状态的操作按资源实例协调。
- 静态工具使用有界池；模拟器先保留单槽，但采用有界等待队列。
- ACL 的权限、RPM、reader simulation limits 和公开参数白名单在资源申请之前继续生效。
- 同一工作区的真实世界操作在进程间共享一个资源域；本版本只有一个托管世界，不能假设不同 map 或不同 daemon 已隔离。
- 任务执行不持有任务状态写锁；只在单次状态读改写周围持有短资源租约。
- 所有资源通过上下文管理器释放；结束时记录等待、持有和队列深度。

## 一、资源与锁盘点

| 资源 / 操作 | 共享状态 | 当前锁或协调 | 持有时间 | 并发风险与结论 |
| --- | --- | --- | --- | --- |
| Core HTTP `tools/call` | MCP handlers、缓存及工具全局状态 | 旧实现 `_LOCK`；现由资源域租约协调 | 旧锁覆盖整个 handler | 静态池、模拟池、KB、Artifact 等按资源分流；未审查 handler 保留 legacy 独占域 |
| Core HTTP `mlog_sim` | 本机 CPU/JVM/端口与临时目录 | 旧实现进程内 `_SIM_SLOT(1)`；现为共享 SQLite 租约 `simulation_pool/host` 容量 1 | 整个模拟 | 跨进程共享单槽；有界队列、等待超时和取消 |
| Profile HTTP `tools/call` | MCP handlers、`world_mcp`、全局 `sys.stdout` | 旧实现 `_LOCK`；现按资源域调度 | 旧锁覆盖整个 handler | ACL / RPM 仍先校验；World handler 使用显式 reply sink，不重定向全局 stdout |
| ACL 权限与 RPM | 用户配置、滑动窗口 `_BUCKETS` | `mlog_acl._LOCK` | 校验单个桶及修剪过期时间戳的短临界区 | 保留此锁和每 principal/tool quota；不能放到长任务锁中 |
| ACL 密码升级 | 用户 JSON 文件 | `_PASSWORD_LOCK` | 读取、PBKDF2 校验旧值、fsync、原子替换 | 低频文件修改；与资源池分离，不降低 PBKDF2 成本或权限判定 |
| 静态检查、IR、值域分析 | 源文件只读；大结果可能写 artifact 内存表 | 目前由 HTTP 全局锁间接保护；artifact 自有短锁 | 分析全程 / artifact 插入短临界区 | `analysis.py` 使用局部结果，不写共享分析状态；可进入有界静态池，artifact 插入仍保持短临界区 |
| Mindcode 编译 / 校验 | 编译子进程、可选输出路径、任务状态 | HTTP 全局锁；工具内没有统一输出路径锁 | 编译/仿真全程 | 编译可独立；同一 `out` 路径必须互斥。`mlog_validate(ticks=...)` 会启动真实模拟，需先申请模拟域 |
| Artifact 内存表 | `_ARTIFACTS`、`_ARTIFACT_ORDER`，最多 32 项 | `_ARTIFACT_LOCK` + 按引用 ID 的锁 | 插入、淘汰或读取的短临界区 | 不同 artifact 的读取和写入不再共用整段处理锁；元数据更新仍受短锁保护 |
| Artifact 文件访问 | 编译输入/输出、抽取/校验/模拟读取路径、投影输出 | 旧实现无跨工具路径协调；现在按规范化路径分配 artifact 租约 | 文件生成/回读期间 | 同目标读共享、写独占；编译输出、模拟投影和生成器输出与读取者互斥；工具自身的冲突检查仍保留 |
| MCP 知识查询 | `mlog_kb` 实际读取 Markdown；`kb_grep` 的 `_MEMO` / `_INDEX` 进程内缓存 | HTTP 全局锁原先间接串行；缓存写入是短的字典更新，无索引 DB | 扫描或命中缓存的本地检索 | 按只读 CPU 与文件读取走 `static_pool`，有限并发；不错误地和独立 embedding DB 混为同一资源 |
| 独立 KB 服务检索 | `tools/kb.py` 的 SQLite FTS/embedding DB、lazy `_EMB` / `_RR` 模型 | 每次查询独立 SQLite 连接；模型单例使用 `_MODEL_LOCK` 初始化 | 查询连接只读；首次模型加载较长 | 查询走 `knowledge/<DB_PATH>` 共享读租约，模型只初始化一次 |
| KB 索引构建 | 固定 `kb.sqlite3` | 原流程先删旧 DB 再重建；现写 `kb.sqlite3.building` 并 `os.replace` | 读源码、embedding 全量语料至提交完成 | 构建对同一 DB 取写租约，与独立服务查询互斥；未采用 WAL 替换旧 DB，避免 unlink 时读者丢失索引 |
| World MCP 读缓存 | 0.75 秒 `ResponseCache` | 自带 `RLock` | 拷贝、更新 LRU、清空缓存短区 | cache 本身安全，但写后清缓存与进行中的 fresh read 要由 world 资源域协调 |
| World JVM 通道 | 单一游戏线程、命令/响应文件和输出队列 | `WorldProcess._lock` 序列化命令、`_write_lock` 串行写 stdin、Condition 收日志 | 单个 console/JS 命令，可达工具超时 | 一条命令响应不会串线；多命令世界操作若只靠 channel lock 仍可与另一 MCP 操作交错。World MCP 整个复合操作需按同一 daemon resource_id 协调 |
| World 写租约 / veto | 游戏线程里的 MCP leases、待确认破坏操作 | `world_work.awake` 游戏内过期 lease；`world_abort._execution_lock` | awake 覆盖修改流程；veto 只覆盖到期执行段 | awake 防止自动暂停，不是互斥锁；veto 锁也不保护所有世界变更。需主机级同世界互斥，同时保留游戏内 lease / purpose / 玩家否决 |
| Task State | `out/tasks/<id>.json` | `jobqueue.Store` 仅原子替换；`taskstate` 无锁 | 单文件读改写 | 同进程/跨进程并发写会丢更新。单次 taskstate 操作用 `task_state/<store>` 短租约；Phase 2.2 仍需评估 JSON→SQLite CAS 和迁移 |
| MAI Job Queue | `Queue.jobs`、每 job JSON | `Queue.RLock` | 状态字段复制/写文件；provider 调用在锁外 | 单进程跃迁一致，跨进程独立 `Queue` 可覆盖同一文件。Phase 2.2 CAS 项；不得让此锁覆盖 provider 网络调用 |
| JSON 结果缓存 | namespace/key 文件 | 无锁；`tmp + os.replace` | 文件写入 | 不同 key 并行安全；同一 key 共用 `pid.tmp` 有线程碰撞风险。临时名加入 thread id/随机数，保留原子替换 |

### 操作分类

- **纯读 / 独立计算**：静态分析、IR、值域、规则事实读取、fidelity 查询、编译（无同目标 `out`）、MCP `mlog_kb` Markdown 检索、独立 KB 服务查询（模型初始化完成后）、World 缓存允许的只读请求。
- **共享状态修改**：artifact 表增删淘汰、编译输出文件、KB 索引构建、taskstate 更新、Queue 状态迁移、作者名缓存、World 读缓存失效。
- **外部世界操作**：`mlog_sim` / `mlog_trace` / 带 tick 的 `mlog_validate` / 场景模拟、所有 `world_mcp` 请求以及 `via=world` 的实验。具体 handler 会启动独立 JVM、读取/写入地图、发 console 命令或更新投影。
- 不会将 `scenario_run`、`mlog_explore` 等仅凭名称判为静态；其 `via` 参数和实际调用路径决定申请 world 或 simulation 资源。

## 二、资源调度模型

调度器放在 `tools/mlog_resource_scheduler.py`。`ResourceRequest` 包含 `task_id`、`principal`、`resource_type`、`resource_id`、`operation`、`priority`、`timeout`、`cancellation_token`，并带每资源容量、等待队列上限及租约时长配置。

调度状态存于工作区本地 SQLite WAL 文件。SQLite 事务仅用于排队、授予、续租和释放；计算及外部调用在事务外执行。主机上不同 MCP 进程使用同一个数据库，因此模拟容量和同世界互斥不因进程副本而失效。活动租约定时续期，进程异常退出后按租约过期回收。过期时长是恢复上界，不表示旧工作已被强制终止；调用方超时仍由工具自己的 timeout 控制。

| 域 | resource_type / resource_id | 操作 / 容量 | 等待队列 | 超时 / 拒绝 |
| --- | --- | --- | ---: | --- |
| 静态池 | `static_pool / host` | shared read，容量 `min(4, CPU)` | 32 | 90 秒；满队列明确拒绝 |
| 模拟池 | `simulation_pool / host` | exclusive，容量 1 | 8 | 90 秒等待；满队列与等待超时使用可区分错误 |
| Artifact | `artifact / normalized target-or-ref` | read 可共享；同目标写 exclusive | 32 / resource | 30 秒；不自动覆盖工具既有冲突保护 |
| Knowledge | `knowledge / canonical DB path` | 查询 shared read，最多 4；构建 exclusive write | 8 | 查询 30 秒；重建排队 120 秒 |
| World Runtime | `world / canonical workspace root` | 同世界 read 可共享、write exclusive；本阶段只有一个已确认实例 | 16 | 90 秒；不同实例不在未验证前放行并发 |
| Task State | `task_state / canonical store directory` | 短写操作 exclusive | 64 | 10 秒；超时不开始文件修改 |
| 未识别 handler | `legacy / host` | exclusive，容量 1 | 32 | 90 秒；保持未知扩展的保守行为 |

所有多资源请求按 `(resource_type, resource_id, operation)` 排序后获取，按逆序释放。租约统一由 `with scheduler.hold(...)` 管理，异常和取消均进入 `finally` 释放。队列先按优先级，再按 principal 当前活动租约数、该资源最近一次服务时间和入队时间选择；后两项让已有积压的主体轮转。模拟器收到 JSON-RPC `notifications/cancelled` 后会终止 worker；其他 Python 计算在 handler 收尾时释放资源。

## 三、指标

调度器按资源记录累计 `resource_wait_seconds`、`resource_hold_seconds`、当前 `resource_queue_depth`、峰值队列深度、最大等待/持有时间与活动租约数。两个 HTTP transport 的认证 `/health` 返回体增加资源快照；不增加 MCP tool 或改变现有 tool 参数。调度器 SQLite 使用 WAL 与 `synchronous=NORMAL`，只保存可过期、可恢复的租约状态；计算和外部调用不在事务内。

## 四、实施顺序

1. 建立资源表与调度器单测：同资源竞争、不同资源并行、跨进程容量、队列上限、超时、取消和异常释放。
2. 让 Core / Profile HTTP 共享 SQLite 调度器。ACL 和 RPM 校验仍先执行；删除大范围 handler 锁，未审查的工具先进入 legacy 域。
3. 把 World HTTP 回复改为显式 sink，去掉全局 stdout 重定向；同世界操作进程间互斥，World 内部 veto 与控制租约保持原样。
4. 对静态分析、编译、模拟、KB、Artifact 和 Task State 按实际副作用路由；KB 写入改为临时 DB 构建后原子替换。
5. 运行并发回归和 Phase 2.0 相同负载；报告各资源等待、持有、队列深度及成功/拒绝分类。

## 五、风险与尚待验证

- SQLite WAL 依赖本地文件系统可靠的锁语义；共享网络盘上的 `MLOG_RESOURCE_DB` 不受支持。进程租约不能阻止超过期限但仍活着的僵尸进程，heartbeat 是防误释放的必要条件。
- 资源公平按 MCP principal 字段生效；Core HTTP 默认是一个 `local` 主体。真实多租户公平性需要经 Profile/OAuth 身份验证后测量。
- 取消通知使用原始 JSON-RPC request ID 和已认证 principal。排队请求会被取消；运行中的模拟通过 heartbeat 传递 cancellation token 并终止 worker。其他不可中断的 Python 计算不会被强行杀线程，会在 handler 收尾时释放资源。队列及模拟子进程取消已加入回归测试。
- 资源租约 heartbeat 每 0.5 秒续期、45 秒过期。主机异常退出可回收租约；进程若被系统挂起超过期限后又恢复，旧进程没有 fencing token 阻止其继续执行，这是 SQLite 租约模式风险。真实世界 daemon 的挂起/恢复仍需 fencing 或 OS 级进程互斥进一步加固。
- 模拟仍限单槽；Phase 2.1 不提升容量。
- 同世界写入被保守串行化；该工作区当前只有一个托管世界。支持多世界并行前需让实例 ID、data dir、daemon PID 和 cache 分离。
- Job Queue JSON 的真正跨进程 CAS 留给 Phase 2.2；本阶段不可把 SQLite 调度租约误当成 job 状态事务。

## 验收状态

- 14 项 scheduler contract tests 通过：同资源互斥、不同资源并行、多资源读者无死锁、principal 轮转、共享读/独占写、队列容量与超时、等待取消、principal 限定取消、异常释放、双进程容量共享、崩溃租约回收、MCP 知识回退路由、Artifact 路径读写协调，以及 KB 构建等待查询读租约。
- HTTP MCP 回归 60 项通过，覆盖 ACL / RPM、并行静态调用、模拟排队、通知处理及模拟子进程取消。
- 完整 `python -X utf8 gate.py --full`：71/72 PASS，1 项 `differential` SKIP（child skipped），0 FAIL、0 WARN；总计 585.4 秒。性能数据与 SKIP 原因见《Phase 2.1 性能对比与风险报告》。
- 16 路静态请求 P95 从 1.454 秒降为 0.937 秒；6 个模拟请求均排队完成，模拟单槽容量未提高。4 路和 8 路混合负载吞吐接近基线；16 路总窗口因完成全部模拟而延长，不能与基线拒绝 3 个模拟的总吞吐直接等价比较。单路和双路样本显示更高的租约开销，已列入性能风险。
