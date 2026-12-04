# Simulation VM Spike 设计与验证计划

日期：2026-11-29
范围：技术调查和后续实验计划；不改变默认模拟执行路径。

## 结论摘要

当前 `mlog_sim` 并不是把模拟语义重写成另一套 VM：它通过官方 Mindustry server JAR 与 Rhino 控制台执行游戏内 `LExecutor`，由 Python 驱动加载世界、放置逻辑处理器、逐步运行并提取结果。MCP 每次请求启动一个 Python worker，worker 再启动一个 Java 子进程。Java 子进程有独立工作目录和确定性关闭逻辑，但没有本地 CPU、内存或网络隔离；MCP 当前仍通过单槽模拟资源池限制并发。

建议按两步推进：先把**每任务独立子进程**补齐资源限制、网络关闭、文件系统最小挂载和结果所有权，再以 Linux 容器作为生产多租户的第一种隔离实例进行实测。子进程是近期可落地的执行单元，不应被误认为强安全边界。只有在威胁模型要求独立内核时，才继续评估 microVM。暂不建议直接上完整 VM。

本轮没有运行模拟基准或创建 VM/容器原型，因此所有性能成本均为待测假设，不是实测数据。

## 1. 当前执行链路

### 1.1 MCP 到结果

1. `tools/mlog_mcp.py` 设置 MCP 模拟 wall-clock 上限 45 秒、单次 JS 执行上限 30 秒、结果上限 8 MiB；输入上限为 Mlog 100 KiB、JSON 2 MiB、MSCH 16 MiB、MSAV 32 MiB。
2. `tools/mlogent/mcp/simulation.py` 校验参数和工作区文件路径，将内联逻辑、场景 JSON、世界探针等写入 `TemporaryDirectory`，然后启动 `tools/mlogsim.py`。
3. `bounded_worker()` 轮询超时及取消信号。超时或取消时 Windows 终止 worker 进程；POSIX 终止其进程组。worker 非零退出时返回 stderr 摘要；成功时读取有大小上限的 stdout。
4. `tools/mlogsim.py` 选择 Java 和官方 JAR，构造 `Server`，再调用真实 Mindustry 执行器。普通逻辑通过 Rhino 控制台命令驱动 `LExecutor.runOnce()`；tick 模式还可推进建筑、电网、单位、子弹等游戏更新。
5. MCP 将 JSON 结果校验为记录，按需将轨迹/文本保存为 Artifact，并在返回前读取 Marker PNG。

### 1.2 运行时与依赖

- Python 入口是仓库内的 `tools/mlogsim.py` 和 `tools/mlogent/simulation/` 模块；MCP 管理器用当前 Python 解释器启动 worker。
- Schematics 由仓库内 `tools/msch.py` 解析，源码只导入 Python 标准库（`base64`、`struct`、`zlib`、`dataclasses`）。其余场景、探针和 JS 脚本也是仓库模块。
- 默认模拟器为官方 v160.7 server JAR（首选 `out/_server160.jar`，然后 v159、v146 兼容版本）；`MLOGSIM_JAR` 可以覆盖。
- Java 要求为 21+；`MLOGSIM_JAVA` 可覆盖。仓库说明默认使用 `out/jre21/.../java.exe`，否则尝试 Steam 随附 Java。Java 与 JAR 均应在实验记录里固定绝对路径、版本与 SHA-256。
- 本机当前具备 `out/_server160.jar`（19,453,000 bytes）、`out/_server159.jar`、`out/_server146.jar` 及 `out/jre21`。这些位于被忽略的 `out/`，不是仓库交付依赖；干净环境必须显式准备或下载并校验固定制品。
- `mlogsim.py` 用 `MLOG_SIM_BASEDIR` 指定 Java run 目录的父路径；默认 `<workspace>/out/_sim`。每个 Java Server 实例在其下创建 `run-*`，包含独立 `config/`、日志和临时 `.mlog`。当前 `close()` 会关闭/回收进程及流，但未删除 run 目录，因此磁盘回收和保留策略尚未治理。

### 1.3 进程、I/O、网络和取消

- Java 启动命令为 `[java, JVM flags, -jar, jar]`，以该 run 目录为 cwd；stdin/stdout 管道通信，stderr 合并到 stdout。每个 Server 启一个输出泵线程。
- Windows 上 JVM 会绑定到带 `KILL_ON_JOB_CLOSE` 的 Job Object；正常关闭先发送 `exit`，等待 15 秒后 kill，最多再等待 10 秒。MCP 终止 Python worker 时依赖该 Job Object 清理 JVM。POSIX 的 MCP worker 通过进程组终止。
- 单次 Rhino 命令默认 180 秒，MCP 显式传入 30 秒；MCP 45 秒的外层 deadline 是最后保险。worker 超时不会留下可继续写结果的旧执行者，仍需用故障实验验证 Windows Job Object 行为和 Linux 进程组行为。
- 默认空白地图模式不启动 Mindustry host，也不绑定游戏端口；`--host` 才会打开游戏服务器。MCP 暴露的常规模拟路径没有启用 `--host`。Daemon 模式另外仅监听 `127.0.0.1`，服务端顺序处理请求并复用 world；不适合跨租户共享可变运行态。
- Java/Rhino 测试 harness 使用 `Packages.java.nio.file.Files.readString` 读临时逻辑文件。现有模块不能证明 Java 进程在 OS 层只访问临时目录，也不能证明没有出站网络能力。容器/VM 实验应将用户提交内容视为不可信输入，明确禁网、只读运行时和受控输出挂载。
- `--trace`、`--itrace`、Marker PNG、场景快照等可以产生文件；MCP 默认把这些放入每请求临时目录，再由上层 Artifact 接口保存允许返回的数据。CLI `--push` 可以写入调用方指定路径，必须在远程执行协议中禁用或改为隔离输出挂载，不能继承宿主路径。

### 1.4 当前资源约束

`tools/mlog_resource_scheduler.py` 将模拟类请求映射到 `(simulation_pool, host)`，独占容量为 1、排队上限为 8、资源等待超时为 90 秒。此限制覆盖 `mlog_sim`、`mlog_trace`、`mlog_explore`、`scenario_run` 等调用。MCP worker 本身有 45 秒执行上限。该池是主机共享并发闸门，不是 VM/容器配额，也不代表模拟器状态天然安全并发。

## 2. 隔离方案比较

| 方案 | 隔离和资源控制 | 创建/启动与复用 | 与现有模拟器的适配 | 主要成本/风险 | 判断 |
|---|---|---|---|---|---|
| 独立子进程 | 独立 JVM、cwd、管道和 kill 生命周期；OS 资源配额与网络/文件限制需另加 Job Object、cgroup、沙箱策略 | 已在用；每次 Java 冷启动；常驻 Server/Daemon 可省启动但 world reset、状态残留和租户隔离需谨慎 | 最高，保留 Python→Java 和当前 JSON 协议 | 同内核；Windows 当前 Job Object 主要负责进程树清理，并非完整 CPU/内存/文件/网络沙箱 | 第一实施切片，非强隔离终点 |
| Container | 进程命名空间、文件系统层和网络策略；Linux 上可设 CPU/内存限制，但默认容器并不自动受限 | 镜像可预拉取，容器冷启动应实测；池化容器要有任务间清理和租约 | 高，镜像放入固定 Python、Java 21、JAR 和代码 | 共享宿主内核；镜像供应链与补丁；Windows Docker Desktop 通常需 Linux VM，和 Linux 生产结果不同 | 若部署主机为 Linux，推荐作第一种 OS 隔离实例 |
| MicroVM | 独立 guest kernel，通常比通用 VM 精简；资源边界更强；快照可恢复整个 guest 状态 | 需要 guest 内核/根文件系统/运行器；快照恢复不是免费，快照包和版本维护另有责任 | 需在 guest 内启动现有 Python+Java，不改 Mindustry 语义 | Linux/KVM 和宿主能力要求、管理面更复杂；快照含内存状态，需处理敏感数据和版本一致性 | 仅当容器风险不足以满足威胁模型时开展 Spike |
| Full VM | 独立操作系统和内核，边界直观；资源可按 VM 分配 | 启动、补丁、镜像、磁盘与快照管理成本最高；预热池可降低延迟但占用常驻内存 | 能运行，但把轻量 headless worker 包装成完整 OS 负担较大 | 资源利用率和运维开销；跨平台、镜像漂移和实例回收复杂 | 当前不推荐 |

容器资源限制需要显式设置，不能假设容器默认已有 CPU/内存上限。Windows 容器有 process 与 Hyper-V 隔离模式，后者通过优化 VM 提供独立内核，但与预计 Linux 部署环境仍应分别测试。Firecracker 快照可在其他 Firecracker 进程恢复 guest 状态，但快照/封装管理由调用方负责；它不是自动的实例池或结果管理器。

参考： [Docker 资源限制](https://docs.docker.com/engine/containers/resource_constraints/)、[Windows 容器隔离模式](https://learn.microsoft.com/en-us/virtualization/windowscontainers/manage-containers/hyperv-container)、[Firecracker 设计](https://github.com/firecracker-microvm/firecracker/blob/main/docs/design.md)、[Firecracker 快照支持](https://github.com/firecracker-microvm/firecracker/blob/main/docs/snapshotting/snapshot-support.md)。

## 3. 推荐技术路线

### 3.1 近期：每任务子进程成为明确执行单元

保留原有 Java server JAR 与 `LExecutor` 语义，先定义 `Runtime Adapter`：接收固定版本的运行请求，启动一个 worker，提供输入目录、只读运行时目录和单独输出目录，等待 JSON 结果，并在超时/取消/崩溃时可靠回收整个进程树。不要把现有 daemon 作为多租户实例池，因为其复用 world 的重置边界还未经过隔离证明。

Windows 开发阶段可先继续用子进程和 Job Object；Linux 部署阶段补齐 cgroup v2 CPU/内存、PID 数限制、只读根文件系统、仅写输出 tmpfs、禁用网络和不向 worker 暴露宿主凭据。OS 限制应通过管理器建立，worker 不可自行扩大限制。测试环境中先使用真正的 Linux 主机/CI runner；Docker Desktop 路径仅用于开发便利和兼容性检查。

### 3.2 多租户目标：Linux 容器实例

首个多租户隔离实例采用短生命周期容器：固定镜像 digest，打包 Python 依赖、Java 21 runtime、固定 Mindustry JAR 与 Mlogent simulation adapter；挂载只读输入和独立可写输出；关闭网络；设定 CPU、内存、PID、文件大小、打开文件数、wall-clock 和输出大小上限。默认容器一任务一实例。确认重置完整、文件系统层可丢弃且无跨请求缓存后，再考虑复用容器进程。

容器实例是否能并发，应由实测 CPU/内存容量和结果隔离证明决定。它不意味着调高当前模拟池容量；调度器仍按明确的 instance capacity 发放租约。实际由资源管理器启动的实例必须先取得资源租约，失去租约的 Worker 不得提交结果。

### 3.3 升级条件

若容器共享内核的剩余风险不能被接受，或出现容器逃逸/侧信道威胁模型要求，再单独评估 Linux microVM。Full VM 只在部署标准、合规要求或需要完整 OS 兼容时考虑。先验证任务威胁模型和进程边界，避免把“VM”当作无需测量的安全属性。

## 4. 实验环境与依赖冻结

实验脚本和报告应记录以下元数据：

- 源码提交 SHA、操作系统/内核、CPU 型号与核心数、可用内存、存储类型。
- Python 版本；Java 版本与发行版；JAR 游戏版本、路径和 SHA-256；容器镜像 digest 或 microVM 内核/rootfs SHA-256。
- mlog 输入 SHA-256、场景/MSAV SHA-256、参数（steps/ticks、update、processor、trace 等）。
- `MLOGSIM_JAR`、`MLOGSIM_JAVA` 与 `MLOG_SIM_BASEDIR` 的实际解析值；避免使用可变默认路径。
- 固定模拟输入必须先由原生执行通过，并把语义结果摘要作为基准。不同实验组使用相同文件副本和配置。
- 每个任务唯一 ID、隔离实例 ID、Job Claim Epoch、Resource Fencing Generation、输出目录和最终结果摘要。

当前仓库本机的 `out/_server160.jar` 和 `out/jre21` 可用于 Windows 可行性检查，但不能作为可重建实验环境的唯一依赖。生产候选应在与部署一致的 Linux runner 上复测。

## 5. 代表性实验场景

所有比较组固定使用同一个 JAR、Java build 和输入内容；为每个场景保存输入哈希及预期结果。至少准备：

| 场景 | 工作负载 | 验证点 |
|---|---|---|
| S1 单短逻辑 | 小 Mlog，少量 instruction steps | 原生、隔离冷启动和预热分别计时；结果变量/计数器一致 |
| S2 两个独立短逻辑 | 两个独立临时任务目录 | 文件和结果不交叉；顺序执行与并发执行语义一致 |
| S3 小型并发批 | 2/4/8 个有限小任务，固定输入分布 | 总吞吐、队列等待、失败率、CPU/内存变化 |
| S4 长任务混合轻任务 | 一个较长 tick/场景任务 + 多个短任务 | 短任务 P95/P99 与公平性；检查是否出现头阻塞 |
| S5 强制终止 | 模拟运行中取消/kill worker | JVM/容器/VM 全部退出，输出不被发布，租约释放 |
| S6 异常退出 | 注入已知失败（损坏输入、worker 非零退出） | 错误分类明确；不产生半成品 Artifact，不污染下一任务 |
| S7 预热重复执行 | 同实例顺序运行相同任务；后续可评估快照恢复 | reset 后与冷实例结果等价；检查 world、Java 静态状态、文件与 RNG 是否泄漏 |

每一组分别跑原生执行、独立子进程、容器冷启动、容器预热；若 microVM 技术被选入后续实验，再加 microVM 冷启动和快照恢复组。快照恢复仅在镜像/JAR/配置哈希一致且恢复后再次验证任务隔离时纳入。

### 冷启动定义

- **实例创建时间**：Runtime Adapter 发出创建请求到操作系统实例可用。
- **运行时启动时间**：实例可用到 Python worker 与 Java server ready marker。
- **模拟耗时**：ready marker 后至结果 JSON 完成。
- **总耗时**：资源排队开始至结果完成/失败。
- **预热执行**：worker/server 已启动后执行一个任务；另行记录每个任务 reset 时间。
- **快照恢复**：提交恢复请求至 guest ready；快照生成成本、大小和恢复后校验另列。

不把镜像拉取时间混入容器冷启动主指标；分别报告首次拉取和已缓存镜像。所有计时按同一个稳定输入计算，不以不同复杂度的逻辑对比。

## 6. 指标与可行性门槛

- 分项耗时：排队、实例创建、runtime 启动、模拟、回收、总 wall-clock；报告 P50/P95/P99 和样本数。
- CPU：worker 与实例 CPU 时间、核心占用、并发吞吐量；区分模拟和 JVM 启动。
- 内存：worker/JVM 与实例峰值 RSS、容器/guest 峰值；记录 OOM/kill 原因。
- 存储：临时层峰值、输入/输出大小、快照大小、实例回收后残留量。
- 正确性：JSON schema、结果字段、Mlog 执行轨迹/变量摘要、场景断言、同一输入跨运行时语义一致率。
- 故障隔离：取消回收延迟、遗留子进程数、输出完整性、Artifact 发布拒绝率、实例重用后串扰率。
- 调度：资源等待、队列深度、公平性、容量拒绝和超时数；并发吞吐不是唯一通过条件。

正式实施的最低门槛：同一输入在原生与隔离实例语义一致；S5/S6 后无残留 worker/JVM 且租约最终释放；任何失去所有权的运行不得写入 TestRun 或 Artifact；实例输出无跨任务可见路径；CPU、内存、wall-clock、输出和并发容量可被强制限制。性能是否可接受，应由业务延迟目标在基线后决定，本计划不预设秒数。

## 7. 安全边界

1. 将上传的 Mlog、MSCH、场景 JSON、MSAV 和 trace 参数视为不可信输入。现有 API 校验大小与路径，但不构成系统调用沙箱。
2. 运行时根文件只读；输入只读挂载；输出按任务 ID 独占写入；禁止挂载整个工作区、用户目录、Docker socket、SSH 凭据或云凭据。
3. 禁止出站网络与 host 网络；不需要监听端口。对于未来确有网络需求的模拟测试，另设专用策略，不在默认模拟实例开网。
4. 设 CPU、内存、PID、I/O、wall-clock、文件大小、输出字节数与日志字节数上限；超限统一触发取消、杀进程树和结果丢弃。
5. 不同租户禁止共享可变 JVM/World。Daemon 仅作为本地开发优化，未经完整清理实验不得进入跨任务实例池。
6. 清理任务目录需有明确保留策略和所有权验证；保留诊断日志时按 Artifact 规则限额并校验哈希。
7. 结果接收时核对 task_id、Job Claim Epoch、Resource Fencing Generation、实例 ID 和输入哈希。过期 Worker 输出只能作为隔离诊断数据，不能覆盖权威 TestRun/Artifact。
8. 任何真实世界写操作都不属于 Simulation VM 自动重试范围；取消后只读核实状态，禁止在所有权未知时重放写命令。

## 8. Scheduler 集成

Scheduler DB 管理具体运行资源：

- 实例池容量、Runtime 类型/版本、实例 ID、资源租约和 `Resource Fencing Generation`。
- 每个实例最多一个活跃任务（除非经隔离证明后显式配置并发槽位）；队列大小、配额、超时和取消继续由现有资源调度政策约束。
- 租约获得后才启动或分配实例；续租失败、取消或 Worker 失联时停止实例，并递增/废弃旧 generation。
- 回收时确认 guest/container/process 结束，释放容量，再允许同一实例槽接收下一任务。
- 不在本 Spike 修改 Scheduler 算法，也不提高现有 simulation pool 容量。

命名边界：`Job Claim Epoch` 标识 Workflow 中某个 Job 的领取代次；`Resource Fencing Generation` 标识某个具体 Scheduler 资源租约代次。两者不可互换。后续结果接受需同时校验任务仍有效和资源租约仍有效。

## 9. Workflow 与 Artifact 集成

- Workflow DB 记录 Task/TestRun 生命周期、输入摘要、runtime/JAR/镜像摘要、开始/结束时间、取消/失败分类、Job Claim Epoch 和结果引用；采用短事务，不在模拟期间持有 DB 写锁。
- Artifact Storage 存放完整日志、逐指令/逐 tick 轨迹、场景结果与 Marker PNG。结果先写入 task-scoped staging，再校验 Artifact 完整性、输入哈希和运行所有权，最后原子发布为权威引用。
- worker 只返回有界结果 envelope 和自己任务输出目录内的文件清单；Result Collector 拒绝路径逃逸、未知任务目录、重复写入和过期 fencing token。
- 测试失败可保留受限诊断产物，但必须标记为非权威 attempt artifact，不能替代成功的 TestRun 结果。
- Artifact 的去重与内容寻址可以复用 SHA-256；不可仅凭相同文件名覆盖既有结果。

## 10. 组件职责草案

```text
MCP / Workflow API
        |
Simulation Manager ---- Scheduler DB lease/capacity
        |
Runtime Adapter
  | process | container | microVM (future adapters)
        |
existing mlogsim.py -> official Mindustry JAR -> LExecutor
        |
Result Collector -> ownership/hash/schema checks -> Workflow DB + Artifact Storage
```

- **Simulation Manager**：请求规范化、排队/配额、超时取消、实例分配、总体状态。
- **Runtime Adapter**：建立输入/输出、启动现有执行器、限制资源、采集退出码和运行指标。
- **Instance Pool**：只管理已验证的实例版本、容量、预热、清理和租约；初期默认不跨任务复用可变运行时。
- **Result Collector**：任务所有权、fencing generation、结果 schema、摘要及产物原子发布。

## 11. 后续阶段与风险

### 建议阶段

1. **Spike 0（本计划）**：冻结本地模拟输入集、检查 Linux 目标环境与安全需求。
2. **Spike 1**：只在独立临时目录建立子进程资源限制实验，测量清理、CPU/内存上限和取消行为；不改变 MCP 默认路径。
3. **Spike 2**：在 Linux runner 建一任务一容器适配器，跑 S1–S6；不接真实生产请求。
4. **实施评审**：根据延迟、内存、并发和安全门槛决定容器是否可成为默认 Runtime Adapter；单独评审任何容量调整。
5. **实例池实验**：仅在一任务一容器正确性通过后测试预热；snapshot/microVM 为独立分支研究。
6. **集成阶段**：明确 Scheduler DB 租约、Workflow TestRun 与 Artifact 原子提交协议，再以 feature flag 接入；保留原生 fallback 只用于明确失败类型，不自动重放外部写操作。

### 风险清单

- Rhino/Java 与 Mindustry JAR 的主机能力超出纯 Mlog 指令模型；仅靠 worker 进程分离不够。
- 冷启动主要受 JVM/游戏世界初始化影响，容器增加层级后可能带来可见延迟；需把启动分段测量。
- 预热世界重置可能遗漏静态 Java 状态、随机源、缓存或文件，导致 Agent 任务互相影响。
- 容器共享宿主内核；微型 VM 虽提高内核隔离，也会扩大 guest 镜像、安全更新和快照管理面。
- Windows 本地测试（特别是 Docker Desktop 的 Linux VM）不能替代 Linux 部署主机上的资源和冷启动数据。
- 当前 `close()` 不删除 `run-*` 工作目录，长期运行会累积文件；在正式接入前需为回收和诊断保留期限定策略。
- 当前资源池容量为 1；提高容量会改变排队、CPU/内存争用和公平性，必须由基准报告支持。
- 测试输入/JAR/镜像版本未固定时，版本差异会被误判成隔离或性能差异。

## 证据来源

- `tools/mlogsim.py`：运行器说明、JAR/Java 解析、空白世界/host、Server 建立、MCP worker 入口及输出模式。
- `tools/mlogent/simulation/process.py`：工作目录、Java Popen、管道、timeout 默认值、关闭和 Windows Job 生命周期。
- `tools/mlogent/mcp/simulation.py`：输入限制、请求临时目录、worker 超时/取消、结果大小限制及 artifact stash。
- `tools/mlog_mcp.py`：MCP worker 45 秒/JS 30 秒预算与调用上下文。
- `tools/mlog_resource_scheduler.py`：Simulation Pool 单槽、8 项队列和 90 秒资源等待映射。
- `tools/mlog_eval.py`：评估路径直接创建 `mlogsim.Server` 的调用方式，说明统一 Runtime Adapter 尚未覆盖所有 Python 内部调用者。
- `tools/msch.py`：蓝图读取依赖仅为 Python 标准库。
- `README.md`：Java 21 与 JAR 环境变量说明。

> 注意：`tools/mlog_eval.py::_simulate()` 目前在进程内直接创建 Server，而 MCP 的 `mlog_sim` 使用 bounded worker；若要做到所有入口都经 Simulation Manager，需先盘点调用图并单独迁移，不能假设当前已有统一 VM 接口。
