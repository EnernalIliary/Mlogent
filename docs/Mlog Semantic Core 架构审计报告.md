# Mlog Semantic Core：架构审计报告

- **项目：** Mlogent
- **审计日期：** 2026-12-02
- **审计类型：** 只读架构审计；未修改运行时代码，未执行测试或模拟
**结论状态：** 架构评审输入，尚未批准实现切片

## 1. 结论摘要

Mlogent 已经有 Semantic Core 的若干重要组成：`tools/mlogir.py` 提供了供 Python 工具复用的行级 IR；`tools/instr_semantics.json` 集中保存部分指令签名和变量读写信息；`tools/mlogval.py` 提供了范围与常量抽象解释；`tools/mlogsim.py` 则通过 Mindustry Java 运行时执行真实 `LExecutor` 指令。

但按任务书中的目标，当前**还没有一套覆盖前端、语义、分析和执行证据的统一 Mlog Semantic Core**。主要差距是：

1. `mlogir` 是共享的分析表示，但不是完整的原版语法前端；`mlogcheck` 仍有独立的 tokenizer、指令槽分析和 CFG。
2. `instr_semantics.json` 是有价值的指令签名表，但没有完整表达控制流、外部副作用、运行阶段、世界对象、环境条件和异常语义。
3. 执行端复用了原版 Mindustry 执行器；逐指令轨迹已经能记录 PC、Tick、源码行和指定变量。但运行结果没有固化游戏构建、Jar 摘要及环境身份，不能仅凭结果文件稳定追溯“由哪个运行时产生”。
4. 静态分析有 CFG、Def-Use、活跃变量、常量/范围推导和循环成本估算，但部分控制流和指令语义实现重复，循环/成本结论属于启发式分析，不是完整证明。
5. 静态语义表来自 v159.3 源码快照，而 Mlogsim 当前默认优先使用 v160 Jar；代码和知识文档记录了不同版本的事实，但运行结果没有把实际版本身份带回调用方。

建议保持 Python 侧编排和分析、Java 原版执行器负责运行验证的现有职责边界。第一个实现切片应先形成**版本明确、可追溯的前端与语义契约**，再逐步迁移分析器；不需要重写 `LExecutor`，也不需要另建项目。

## 2. 审计范围与证据限制

- 审计仓库是 `D:\Develop\MlogAgent`。审计开始时 `main` 工作区干净、领先 `origin/main` 23 个提交，最新提交为 `ec09f98`。
- `Mindustry-Source` 是仓库内的独立嵌套 Git checkout，HEAD 为 `58118440b981e4f96f75491ba776ca19e6c7ff18`（v159.3）。其中 `DesktopInput.java` 与 `SettingsMenuDialog.java` 有既存未提交改动，本审计未触碰。
- 未发现独立的 Mlogsim Git checkout。当前所审计的 Mlogsim 是 Mlogent 仓库中的 `tools/mlogsim.py` 和 `tools/mlogent/simulation/`。
- 当前工作目录存在 `out/_server160.jar`、`out/_server159.jar` 和 `out/_server146.jar`。`mlogsim.py` 文档称 v160 默认对应 v160.7；本轮没有启动 Jar，因此没有独立读取或验证 Jar 内部构建号。
- `tools/instr_semantics.json` 明确标记其源码基线为 Mindustry v159.3；`knowledge/06-mlog/instructions.json` 的元数据标记为 `v160.7_rt / v159.3_src`。后续结论以这些文件声明及源码为准，不把它们合并成一个版本事实。
- 本报告只依据源码、数据文件、现有文档和测试定义。没有运行测试、模拟器或基准；测试章节只说明已有证据覆盖到什么，以及未来建议增加什么验收。

## 3. 现有架构图

```mermaid
flowchart TD
    A[Agent / MCP / CLI] --> B{调用路径}
    B --> C[静态检查: mlogcheck]
    B --> D[IR 与值分析: mlogir → mlogval]
    B --> E[Mindcode 编译: Python wrapper → Mindcode Java Jar]
    B --> F[模拟: Python Mlogsim → Mindustry Server Jar]
    G[instr_semantics.json] --> C
    G --> D
    H[knowledge/06-mlog/instructions.json] -. 独立知识记录 .-> A
    E --> I[Mlog 文本]
    I --> C
    I --> D
    I --> F
    F --> J[原版 LAssembler / LogicBuild / LExecutor]
    J --> K[运行结果 / 指定变量逐指令轨迹]
    K --> L[Python 结果解析 / MCP Artifact]
```

当前的核心问题不是缺少一个新执行器，而是几个路径只在局部共享语义：`mlogir` 和 `mlogcheck` 共用部分 JSON 指令表，但解析结果、CFG 及读写分析没有统一；模拟器直接让游戏解析、汇编并执行 Mlog，不消费 Python IR；知识指令表则服务知识检索和文档，不是执行器或分析器的统一运行时注册表。

## 4. Parser、IR、Compiler、Analyzer、Executor 清单

| 能力 | 当前实现 | 实际职责与边界 |
|---|---|---|
| Python tokenizer / 行级 IR | `tools/mlogir.py:103`、`Tok`/`Stmt`/`Program`（`251`、`436`） | 产生每条语句的 token、物理行号、mnemonic、参数、defs/uses、标签和部分 CFG 信息。它不报告语法诊断，也不表达完整语法树或源代码列范围。 |
| 静态检查 tokenizer 与准备阶段 | `tools/mlogcheck.py:168`、`:265`、`:2424` | 独立移除注释、分词、处理标签和跳转；`analyse()` 在 `:1006`。它会读取 `instr_semantics.json` 的 arity/slots，但仍有大量内置分类与专项规则。 |
| Mindustry 原生 Mlog parser/compiler | 当前 Mindustry Jar 内的 `LParser`、`LAssembler`，通过游戏建筑配置和 `tools/native_mlog.py:3-50` 访问 | Mlogsim 把源代码交给实际游戏对象编译。`native_mlog` 可检查 InvalidStatement、指令省略和部分汇编异常；原生 parser 的完整错误位置没有被统一转成 IR 诊断。 |
| Mindcode 编译器 | `tools/mindcode.py`；MCP 包装在 `tools/mlogent/mcp/compilation.py:33-49` | 独立的 Mindcode→Mlog 编译路径，通过 Java Jar 调用上游编译器。它是 Mindcode 源语言前端，不是 Mlog IR 的实现。 |
| 指令签名表 | `tools/instr_semantics.json:1-5` | 53 个指令名及操作信息，包含 arity、params、defs/uses、tokens、subcommands、min_build、privileged、特殊写入等部分字段；数据基于 v159.3 源码快照。 |
| 知识指令记录 | `knowledge/06-mlog/instructions.json:1-15` | 73 条知识记录、53 个不同指令名，含面向检索的描述、注释、版本和来源。它是知识语料，不是完整的可执行语义规范。 |
| IR 数据流与控制流分析 | `tools/mlogir.py:448-599` | `successors()`、reachability、dead code、Def-Use、liveness 和 dead-store 分类；未知指令采用保守读全量策略。 |
| 静态检查及成本分析 | `tools/mlogcheck.py:1006`、`:2245-2457`、`:2459-2590` | 变量和链接检查、控制流规则、跳转/不可达检查、有限循环界估计、wait 和成本摘要。其 CFG 与 `mlogir.Program` 是两套实现。 |
| 抽象值分析 | `tools/mlogval.py:344-405`、`:442-539` | 对 `set`、`op`、`select`、可选跨处理器 `read` 等建模；未知写入归为 TOP，迭代有轮数上限和 widening。它不是所有指令的完整语义执行器。 |
| Mlogsim 进程适配 | `tools/mlogsim.py:172-187`、`tools/mlogent/simulation/process.py:185-219` | Python 选择 Jar/JRE、创建临时工作目录并启动真实 Mindustry Java Server 进程；MCP 侧负责输入限制、取消、超时与结果传递。 |
| Mindustry 执行与轨迹 | `tools/mlogent/simulation/scripts.py:204-286`、`:683-715`、`:846-932` | 通过 Rhino/Java API 配置实际 Processor，调用原版 `LExecutor.runOnce()` 或 `LogicBuild.updateTile()`；支持步骤/Tick、场景更新、逐指令轨迹和选定变量快照。 |

## 5. 任务书问题逐项结论

### A. 语言前端

1. **当前有多条 Mlog 解析路径。** Python 侧至少有 `mlogir.tokenize/parse` 和 `mlogcheck.tokenize/prepare`；执行侧由 Mindustry Jar 的 `LParser`/`LAssembler` 解析；Mindcode 另有自己的上游解析器。
2. **存在共享 IR，但没有全系统统一 IR。** `mlogir.Program/Stmt` 被 `mlogval`、MCP `ir/values`、Mlogsim 的链接推断和轨迹源码映射等调用；MCP `check` 仍直接调用 `mlogcheck.analyse()`，而 Mlogsim 的执行编译则使用游戏自己的 parser。
3. **编译器、静态分析器和模拟器不共享同一个解析结果。** 这是当前已确认的架构事实。
4. **源代码定位能力部分存在。** `Stmt.line` 保存 1-based 物理行，静态 Findings 记录行号；没有统一列范围和诊断对象。Mlog parser 本身不提供与 Mindcode 相同的行/列诊断管线。`native_mlog` 的部分诊断以 statement index 表示。Mindcode 的 line/column 测试（`tests/mindcode/run_mindcode_tests.py:117-129`）不能作为 Mlog parser 定位能力的证明。
5. **版本语法差异没有由前端统一管理。** 指令表有 `min_build` 等字段，知识记录也有版本声明；Mlogsim 运行 Jar 选择由 `MLOGSIM_JAR` 或本机文件优先级决定。没有看到一个解析器以显式 `game_build/dialect` 参数选择版本化语法规则。

#### 已确认的解析差异

- Mindustry v159.3 的 `LParser.statement()` 以换行或分号结束语句，并在 `#` 处消费行内注释（`Mindustry-Source/core/src/mindustry/logic/LParser.java:80-110`）。`mlogir.strip_comment()` 只跳过整行注释，随后按换行切分源码（`tools/mlogir.py:296-301`、`:668-686`）；因此行内注释和分号语句不能假设与原生 parser 等价。
- `mlogcheck.tokenize()` 用下一个 `"` 定位字符串结束（`tools/mlogcheck.py:265-286`）；`mlogir.tokenize()` 会处理转义引号（`tools/mlogir.py:103-140`）。两条 Python 路径对字符串边界的处理不同。
- 原生 parser 会拒绝重复标签（v159.3 `LParser.java:116-125`）；`mlogir.parse()` 对重复标签直接覆盖字典值，没有返回诊断（`tools/mlogir.py:677-697`）。

上述原生对照来自 v159.3 源码 checkout。对于当前默认 v160.7 Jar 是否完全相同，仍应在后续版本化 parser 契约中验证；本轮没有运行 Jar 探测。

### B. 语义模型

1. **存在一个集中式指令签名/部分语义表，但尚未成为全系统语义注册表。** `instr_semantics.json` 含 53 个指令名和 45 个 `op` 项，带来源、版本、参数、读写、token、子命令、权限等字段。
2. **变量读写、参数、枚举 token 和子命令有机器数据。** 这些信息被 `mlogir` 和 `mlogcheck` 部分消费；同时 `mlogcheck.py` 仍保留 `SIDE_EFFECT`、`OP_UNARY/OP_BINARY`、`KEYWORDS`、`defs_of()`、`uses_of()` 等本地规则。`mlogir.DEFAULT_TABLE` 也保留独立的保守 fallback。
3. **没有通用副作用模型。** 注册表没有可组合的 `state_reads/state_writes`、对象间数据流、屏幕/内存/世界副作用等统一字段。`mlogcheck.SIDE_EFFECT` 是静态规则用清单，不等价于类型化的指令效果系统。
4. **Tick / yield 语义有零散知识，但没有统一执行阶段契约。** `end`、`wait`、`stop` 等在表备注和检查器成本逻辑里有专门解释；Mlogsim 又有步骤模式、Tick 模式、手动计数和世界更新模式。当前没有一份完整模型统一描述“指令执行、yield、处理器 ipt、Tick 更新、世界更新、显示渲染”之间的关系。
5. **权限信息部分存在，世界对象及环境依赖建模不足。** 表中有 `privileged` 字段；环境方面，版本、Vanilla/DP、地图状态等不构成完整的语义键。
6. **没有证据证明两份指令数据的主要签名字段目前普遍互相矛盾；但有重复和版本边界。** 两份文件都覆盖 53 个指令名，知识文件将条目按文档/子命令拆成 73 行；现有 `docsig` 门禁检查文档签名与 `instr_semantics.json` 的一致性（`gate.py:223-227`），未发现同等门禁将知识指令文件与运行时语义逐字段校验。

#### 版本与权限清单的漂移

`instr_semantics.json` 声明 v159.3；Mlogsim 文档说明默认运行 v160.7，并可切换 v159/v146（`tools/mlogsim.py:116-136`、`:172-187`）。两份权限清单也不相同：v159.3 表中有 `bullet`、`explosion`、`makemarker`、`playmusic`、`playsound`、`query`、`setmarker`、`setprop` 等，而 Mlogsim 的 `PRIVILEGED_RE` 另有 `getflag`、`setflag`、`status`、`localeprint`。这可能反映版本变化或清单用途差异，当前证据不足以断言哪一侧错误；但它证明权限定义需要按目标 Jar 版本核验，不能把任一列表直接当成所有版本的唯一答案。

### C. 静态分析

1. **CFG 已存在两套。** `Program.successors()/reachable()` 在 `mlogir.py`；`_counter_target()/_cfg()/reachable_set()` 在 `mlogcheck.py`。两者都处理 `end`、`stop`、标签跳转和部分 `@counter` 计算，但独立演进会造成行为漂移。
2. **Def-Use 与活跃变量已实现。** IR 有 `def_use_map()`、`liveness()`、`dead_stores()`，也保留特殊地址读写与跨处理器变量槽线索；这不是完整的跨进程/世界内存并发分析。
3. **常量传播和范围分析已实现。** `mlogval` 使用区间/常量/Null 抽象值、固定点迭代与 widening，并能报告可解析分支和确定 null；未知 writer 多数会变成 TOP。
4. **不可达代码已实现。** `mlogir` 和 `mlogcheck` 都能从入口计算可达性；对程序主动写 `@counter` 的情形会保守处理。
5. **循环与预算是有限、模式驱动的估计。** `find_loop_bounds()` 根据已识别比较/跳转模式寻找常数界，`wait_ticks()` 对静态 wait 和嵌套循环估算 Tick；动态界、跨 Tick 状态和世界变化不能据此证明有界。它适合作为风险提示，不应输出成严格执行上界证明。
6. **分析结果能追到行，但缺少统一 provenance。** Findings 和 `Stmt` 有行号，值分析可以按语句行输出；没有统一 SourceSpan/列范围、语义事实证据链或跨版本推导 provenance。

### D. 执行与验证

1. **Mlogsim 使用原版 Mindustry 执行器。** Python 启动真实 Java Server（`simulation/process.py:185-219`）；脚本读取代码并配置 Processor（`scripts.py:204-286`）；核心执行路径调用 Java `LExecutor.runOnce()`。v159.3 原版源码中 `runOnce()` 每次执行一条 `LInstruction`（`Mindustry-Source/core/src/mindustry/logic/LExecutor.java:110-121`）。
2. **可以控制步骤和 Tick。** `--steps` 直接驱动指令；普通 Tick 路径调用 `updateTile()`，也可选择是否推进世界 building（`scripts.py:846-900`）。`--update all` 使用脚本安排世界更新，仍是受控实验环境，不等同于完整客户端游戏循环。
3. **逐指令轨迹已具备。** `ITRACE` 在执行前记录 Tick、PC、用户指定变量和对应源码行（`scripts.py:683-715`）；`mlogsim.py:516-520` 通过 `mlogir` 建源码行列表。CLI 有实际逐指令轨迹断言样例（`tests/benchmark/run_benchmark_tests.py:430-455`）。
4. **变量快照是选定变量，不是全状态。** `--itrace-var` 可选择要输出的变量；对象型变量统一记为 `<obj>`，轨迹没有完整对象快照，也没有任意字段变化历史。轨迹在指令执行前取样，因此它记录的是“即将执行的 PC 和当时变量值”。
5. **跨版本行为比较可手动执行，但没有审计到完整版本矩阵运行器。** Mlogsim 可传 Jar；`tools/differential.py` 的目标是模拟器与真实世界观察对照，不是按多个 Mindustry Jar 自动生成版本差异矩阵。模拟结果 schema 保存 vars/counter/ipt/processor 等（`results.py:46-75`），未见结果记录固定 `game_build`、Jar SHA-256 或源码 Commit。
6. **无法观察的状态仍存在。** 默认记录不包含 `LExecutor.graphicsBuffer`、显示器命令队列等内部对象；变量追踪只覆盖请求列表；Tick 场景的更新方式可配置。需要把运行观察范围和实际游戏渲染/世界生命周期区分开，不能把“指令执行成功”泛化为“最终画面或世界行为已验证”。

### E. 架构整合

1. Mlogent 与 Mlogsim 在同一仓库内集成。MCP 的 simulation adapter 调用本地 `mlogsim.py` 子进程并在临时目录管理输入/输出（`tools/mlogent/mcp/simulation.py:47-88`、`:215-273`）。
2. Python/Java 职责边界整体合理：Python 做 MCP、资源管理、静态工具与实验编排；Java Mindustry Jar 执行游戏逻辑；Mindcode Java Jar 编译上层语言。当前需要统一的是版本化 IR/契约和证据，不是把整个仓库改写成 Java。
3. `mlogir` 可作为 Python 分析前端的迁移起点，但需要补齐对原生语法的兼容和诊断，并先在 golden corpus 上对比。不能直接把它称为游戏 parser 的替代品。
4. 语义注册表应逐步升级为“按游戏构建版本索引、带证据引用的语义数据”，而不是把 `mlogcheck.py` 的所有规则塞进一个 JSON 文件。
5. 可直接复用的部分包括：`Program/Stmt` 的行级结构、现有静态规则、抽象值域、Mindustry 原生编译/执行适配器、Mlogsim 轨迹、MCP 的 Artifact/超时/取消边界，以及现有 golden/regression fixtures。

## 6. 重复实现、冲突和待核实项

| 项目 | 审计发现 | 影响 / 判断 |
|---|---|---|
| Mlog tokenizer/parser | `mlogir`、`mlogcheck`、原生 `LParser` 各有处理路径；行内注释、分号、转义引号和重复标签存在可见差异。 | **已确认架构重复，且至少部分输入行为不一致。** 需要以目标游戏 Jar 为裁决对象建立 parser parity fixtures。 |
| CFG | `mlogir.Program.successors()` 与 `mlogcheck._cfg()` 独立计算控制流。 | **重复实现。** 同一跳转边界/特殊 `@counter` 案例的结论可能漂移。 |
| defs/uses 与关键字槽 | JSON 表为共享基础；IR 有 fallback 和通用构建逻辑，checker 有手写分支、运算符集合和侧效应列表。 | **部分共享，部分重复。** 未证明全部产生现存错误，但缺少单一语义合同及全面一致性门禁。 |
| 权限清单 | v159.3 表与 Mlogsim `PRIVILEGED_RE` 条目不同。 | **已确认版本清单不一致；原因待核实。** 需逐个目标 Jar 验证，再决定按版本生成还是显式分层。 |
| 指令知识记录 | 知识文件与运行语义表覆盖相同指令名，但面向目标、版本声明和记录粒度不同。 | **属于合理分层，但同步边界不清。** 保留知识文档职责，增加来源/版本校验，不要把它直接当执行规范。 |
| Mlogsim Tick trace | 开启逐指令轨迹后，Tick 模式使用 `itr_exec()` 手动驱动 `LExecutor.runOnce()`，而无轨迹普通路径调用 `updateTile()`。 | **观测路径与普通执行路径存在差异。** 需用 ipt、yield、@tick、跨处理器同步等用例证明轨迹路径等价于被观测的目标场景。 |
| 运行结果身份 | 当前结果保存程序状态、执行模式和 ipt，但没有固定 Jar/build/hash 字段。 | **追溯缺口。** Benchmark/TestRun 不能只依赖机器当前默认 Jar。

### 以 `drawflush` 为例：语义应描述运行时对象和状态流

v159.3 原版源码明确区分处理器侧 `LExecutor.graphicsBuffer` 与显示器侧 `LogicDisplayBuild.commands`：执行器声明 256 容量上限（`LExecutor.java:41-46`），显示队列的实际追加受 `maxDisplayBuffer` 限制；`DrawFlushI.run()` 调用目标显示器的 `flushCommands()` 后清空处理器缓冲区（`LExecutor.java:1026-1042`），显示器随后在 `processCommands()` 消费队列（`LogicDisplay.java:125-133`、`:150-168`）。

这不应被压成一个 `drawflush` 文案或单一“显示缓冲”属性。语义记录需要能表示：执行主体、来源/目标运行时对象、转移和清空副作用、渲染消费阶段、版本和证据锚点。队列容量本身也不能推出溢出策略或最终画面正确性。

## 7. 最小 Semantic Core 结构建议

建议作为 Mlogent 内部模块演进，不新建项目：

```text
tools/mlogent/logic/
  frontend/       tokenizer、Mlog line parser、Program/Instruction/Operand/SourceSpan
  semantics/      按 game_build + opcode/subcommand 查询的版本化语义表
  analysis/       CFG、Def-Use、数据流及静态规则的公共底层
  runtime/        对 Mlogsim/Mindustry Jar 的适配和版本身份采集
  evidence/       源码锚点、运行证据、知识来源和限制说明
```

这是目标边界，不是要求按目录立即拆文件。最小数据合同建议包括：

1. **IR：** 原始文本、opcode、typed operands、标签解析结果、源行/列 span、parser 诊断、语法目标版本。
2. **Semantic Entry：** `game_build`、opcode/subcommand、操作数 schema、变量读写、控制流、yield/tick 分类、权限、副作用对象及状态转移、运行前提、异常/无效行为、来源 Commit 与精确锚点、验证级别和限制。
3. **RunSpec/RunResult：** 记录 Jar/build/hash、Java 运行时、处理器类型、scenario/world 输入摘要、links、ipt/tick/update 配置、变量快照选择、trace 取样阶段、退出/异常原因及结果引用。
4. **Authority boundary：** 原版 Mindustry 运行时裁定执行行为；Semantic Entry 负责可查询解释；静态分析负责明确标注的抽象推导；Knowledge Runtime 仍单独表示知识语料覆盖情况。三者不互相冒充。

## 8. 分阶段实施路线与验收指标

以下是架构评审建议，不代表批准现在实施。

### Phase SC-0：版本和语义基线

- 为现有语义表、知识指令表、模拟 Jar 建立明确的 build/source identity 对照。
- 运行结果可绑定实际运行时身份；默认 Jar 选择不能成为不可见条件。
- **验收：** 每个语义事实有适用 build/源码 Commit；每份模拟结果能记录实际 build 或 Jar SHA-256；切换 Jar 后测试输出能证明用了哪个版本。

### Phase SC-1：Mlog 前端合同与兼容夹具

- 以 `mlogir` 作为 Python 分析侧候选 IR，先补齐 SourceSpan、诊断和原生 parser 兼容行为；用旧接口 adapter 渐进接入，不改变 `mlogcheck` 对外结果。
- 建立原生 `LParser/LAssembler` 与 Python parser 的差分 fixtures：行内注释、分号、空行、字符串转义、重复/未定义标签、非法指令、权限指令和版本差异。
- **验收：** 支持语法集合内的 statement 数、operand、label PC 和诊断定位逐项一致；对无法解析的输入返回明确 unknown/error，不静默给出可信 IR；旧分析 golden 变化必须逐项审查。

### Phase SC-2：单一分析底层

- 让 `mlogcheck` 与 `mlogval` 消费统一 IR/CFG/Operand 信息，逐类迁移，不重写规则体系。
- 首批统一静态 CFG 与变量槽判定，再继续扩展范围分析。
- **验收：** `tests/run_tests.py`、`tests/check/run_slot_tests.py`、`tests/eval/run_eval_tests.py` 及 shape/rule coverage 的已有结论不出现未审查变化；共享 CFG 在 labels、`end`、`stop`、`jump -1`、动态 `@counter` 上有单元级预期。

### Phase SC-3：版本化语义纵向切片

- 选择一个能证明数据流和执行阶段的指令族。建议以 `draw`/`drawflush` 作为语义样例，另选简单 `set/op/jump` 校验静态数据流接口。
- 只建模源码/运行证据确实支持的字段，未知或环境依赖项明确保持 unknown。
- **验收：** 每个字段能追到源码版本和行/符号；静态分析报告不把推导伪装成运行事实；同版本模拟可观察到的关键状态与语义预期一致；未观察到的渲染结果不得被宣称已验证。

### Phase SC-4：运行验证与跨版本回归

- 在固定 RunSpec 下运行 Mindustry 原版 Jar，记录指令轨迹、所选变量、初始场景和终止原因；按游戏版本分开保存结果。
- 对版本变化只运行受影响的指令族和重要回归，不把本机默认 Jar 当版本声明。
- **验收：** 同一输入在同一 Jar/场景上的关键观察可重复；跨版本结果显式并列，差异有版本身份；`itrace` 手动 tick 驱动路径与普通 `updateTile()` 路径对照 ipt/yield 行为。

### Phase SC-5：优化和更高阶推导（后续）

- 只有语义覆盖、版本身份和差分执行基线稳定后，才讨论 IR 优化、等价性、跨处理器同步和更严格预算估算。
- **验收：** 优化前后在支持的固定环境矩阵上差分；出现环境依赖或动态 world state 时返回不确定，不能输出无证据的等价结论。

## 9. 迁移风险与兼容性

| 风险 | 可能影响 | 控制方式 |
|---|---|---|
| 改变 token/label 规则 | 现有工具诊断、跳转索引、标签化和源码哈希可能变化。 | 保留旧 API adapter；先做原生 parser parity；运行现有 golden corpus，逐条审查差异。 |
| 合并 CFG | `@counter` dispatch、jump -1、循环 back-edge 的旧行为可能改变。 | 先让两套 CFG 对固定 fixture 输出边集合，迁移时建立差分报告。 |
| 把语义表扩大成“真理表” | 没有证据的副作用或 Tick 语义被误填，造成静态分析过度自信。 | 每个字段标注证据、build 和 unknown 状态；允许局部未知，禁止按 mnemonic 名称推断。 |
| 语义源码与 Jar 版本错配 | 旧版本源码定义被用来解释新版本行为，或反向套用。 | 语义键必须含 build；实际运行结果含 Jar 身份；不支持版本显式拒绝或降级为未验证。 |
| `itrace` 改变 Tick 调度路径 | 轨迹结果与普通执行路径存在可观测差异。 | 用原版 updateTile 路径和手动 trace 路径做专门对照，注明采样前/后时点。 |
| Knowledge、源码和运行证据混合 | 知识覆盖、实现事实、运行事实的指标互相污染。 | 保留 `knowledge_answerability`、源码事实和 runtime evidence 的独立来源；Semantic Core 可关联，不可混标。 |
| 全量切换影响 MCP 协议 | 调用方输出结构或错误分类发生非预期改变。 | 本方案不要求变更 MCP 协议；内部先 adapter 化，只有证明必要后再单独评审接口变化。 |

## 10. 测试证据现状与缺口

已有测试覆盖了一些重要层面：

- `tests/run_tests.py:102-125` 为 IR dead code/dead store 与 value analysis 生成 golden digest；它证明静态分析结论有回归基线，但不是对照原版 parser 的完整语法测试。
- `tests/check/run_slot_tests.py:18-35` 覆盖若干 `ucontrol/select/packcolor` 参数槽用例。
- `tests/eval/run_eval_tests.py:88-118` 覆盖静态 pipeline 状态和截断输入时不崩溃。
- `tests/mindcode/run_mindcode_tests.py:117-129` 覆盖 Mindcode 源码编译诊断的行列位置。
- `tests/benchmark/run_benchmark_tests.py:430-455` 覆盖 Mlogsim 逐指令 PC、tick、指定变量与源码映射，并确认远程模式对不支持轨迹返回明确拒绝。
- `gate.py:223-245` 覆盖文档签名与 instruction 表一致性、游戏内 quickcheck 生成及 Rhino parity 门禁。

本审计没有执行这些测试，也没有确认本轮工作区能否通过门禁。最明显的测试缺口是：缺少覆盖原版 Mlog parser 与 Python parser 差异的成体系差分夹具；缺少跨版本 semantic registry parity；缺少固定 Jar 身份的模拟结果回归；缺少普通 `updateTile()` 与开启 `itrace` 的 Tick 调度等价测试。

## 11. 建议的第一个评审决策

建议架构评审先确认三条边界：

1. **Python IR 是分析侧统一结构，原版 Mindustry parser/executor 仍是运行时权威。** 目标是让 Python 分析不再各自重新解释输入，而不是让 Python parser 取代原版。
2. **语义按游戏构建版本化。** v159.3 源码语义、v160.7 运行结果和 DP 地图运行值必须保持不同证据身份。
3. **第一阶段只建立兼容与 provenance，不扩展 MCP 工具协议，不重写执行器，不做优化器。**

评审通过后，推荐从“Parser parity + IR 诊断/SourceSpan + 版本化运行结果身份”选定一个可独立验收的最小切片。`draw/drawflush` 作为第一个完整语义纵向样例，适合随后用来证明运行时对象、副作用和阶段模型。

**本报告没有实施任何 Semantic Core 代码变更。下一步应先进行架构评审，再根据评审结论确定实现切片。**
