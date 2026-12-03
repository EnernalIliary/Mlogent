# Phase 2.3-B / B1 人工审核登记与裁决状态

## 统计口径

本登记以活动知识语料规则筛选出的 59 条候选题为范围。早期的 74 条是扫描整个 `knowledge/` 目录得到的候选数，其中包含 `knowledge/_report/` 生成报告；它不是当前活动语料复核队列。工作区现有文档没有 74 条逐题审核账本，因此不能把 59 条登记结果表述成 74 条全部完成标注。

本轮将对话中可对应到题号的人工反馈写入 `tests/kbruntime/knowledge_quality_review_ledger.jsonl`。账本区分 `knowledge_answerability`（活动知识是否足以回答）与 `system_answerability`（整体工具链能否回答）；源码/模拟路线不能替代 Knowledge 证据。B1 采用单审核者证据裁决，结果按单人裁决报告，不计算双人一致率或 Cohen's Kappa。`reviewer-01` 是项目内稳定的匿名审核者标识，不代表可识别的个人身份。历史记录没有保存逐题审核时间，Manifest 将其列为冻结阻塞项；以后新增/重审记录须写入实际审核时间与数据版本。当前 59 条中有 30 条 Knowledge 主标注，System 标签仍全部未评。

## 当前审核处置分布

| 审核处置 | 数量 | 含义 |
| --- | ---: | --- |
| 候选答案已确认 | 20 | 用户确认候选答案；仍需把知识库证据锚点核实后才能标 `answerable` |
| 候选答案已确认但需改写 | 1 | BENCH.0020 答案为 8，但程序持续循环，题面“执行完毕”不准确 |
| 原版语境确认 | 1 | BENCH.0210 在原版语境下确认；地图 DP 实际值仍需环境上下文 |
| 重复或主题重叠 | 7 | 用户指出重复或题目高度重叠；需确认保留成同组对照题还是去重 |
| 需源码/运行/上下文核验 | 24 | 包括用户要求查源码、执行验证、限定版本/环境、修订题面或补充专项 bench |
| 尚无可对应的明确反馈 | 6 | 当前对话记录未提供这些题的明确处置意见 |
| **合计** | **59** |  |

因此，当前可报告的是 53 条已有明确人工处置意见；6 条原始审核反馈缺失，已另做新一轮证据审核并保留该来源说明，没有推测历史意见。59 条中目前有 30 条 Knowledge 主标注：`answerable` 17、`unsupported` 10、`ambiguous` 3；29 条仍未标注。所有 59 条的 System 标签均未评定。候选答案经用户认可，不代表知识库证据已经充分；重复题也不应算作负样本。

按候选 split 统计当前已有标签：Calibration 14 条（`answerable` 7、`unsupported` 4、`ambiguous` 3）；Validation 16 条（`answerable` 10、`unsupported` 6、`ambiguous` 0）。目前两边都未达 100 条，Validation 也没有 `ambiguous` 样本。`out_of_scope` 单独统计，当前为 0；不与 `unsupported` 合并。Manifest 每个 split 要求总量至少 100、以上三类各至少 20，且任何单一标签占比不超过 80%。

当前 Manifest 冻结阻塞项还包括：300 条候选尚未裁决；BENCH.0218 的源码引用指向工作树中不存在的 `Mindustry-Source/core/src/mindustry/world/consumers/` 路径；30 条已标注记录的 Knowledge 证据版本/环境尚未完成显式核验；59 条历史记录没有逐题审核时间，已如实标为缺失。Manifest 不会因审核规范已经调整就把这些数据状态报成已冻结。

## 三个队列的当前进度

| 工作队列 | 数量 | 当前进度 |
| --- | ---: | --- |
| 答案候选核验 | 22 | 12 条已定位活动知识库证据锚点但待确认适用范围；9 条目前只有源码锚点、活动知识库中尚未找到具体支持段落；1 条仅有部分上下文，需核实 `sync` 的适用范围 |
| 事实去重裁决 | 7 | 已登记 canonical / 重复关系或对照关系；均未赋最终标签 |
| 待查证与待处理 | 30 | 24 条查证项和 6 条无明确意见项；保持待裁决 |

答案核验的 12 条知识库锚点是“候选支持”，不等于已充分。源码版本、知识条目所依据的版本以及 DP 环境适用性仍需逐条确认。9 条 source-only 题也不能因为原始源码可查就当成活动知识库已覆盖。

## 重叠题关系

以下 5 组是同一事实的重复问法：

- BENCH.0176 → BENCH.0001：`LExecutor.maxInstructions`。
- BENCH.0178 → BENCH.0003：`maxInstructionScale`。
- BENCH.0179 → BENCH.0004：`maxInstructionsPerTick`。
- BENCH.0180 → BENCH.0103：`maxTextBuffer`。
- BENCH.0255 → BENCH.0210：conduit 的 `liquidCapacity`。

以下 2 组是主题重叠但应保留为对照题：

- BENCH.0025 / BENCH.0027：特殊可写内建变量与只读内建变量的互补问法，放在同一事实组。
- BENCH.0253 / BENCH.0257：Liquid 类默认 `heatCapacity=0.5` 与 water 覆写为 `0.4`，是默认值和实例值对照，不应误合并。

上述事实组均检查了候选 split；目前 canonical 关系没有跨 calibration/validation。最终冻结前仍需基于事实语义复查完整 300 题，不能只依赖 source-set 分组。

## 本轮 22 条证据复核

### 12 条活动知识库候选

逐条检查了锚点内容、文档版本和原版/DP 适用范围。12 条的既有证据锚点均能支持其限定条件内的候选事实；已记录是否属于基类默认值、原版实例值或静态指令语义。DP 可覆盖的方块/液体值均限制在 Vanilla 基线，不外推为地图实际值。本轮只完成环境范围裁决，没有给这 12 条候选分配 Knowledge 标签。

需要保留的限定条件：

- `BENCH.0003`、`BENCH.0076`、`BENCH.0210`、`BENCH.0269`、`BENCH.0275` 涉及方块/内容实例数据；答案只在原版对应版本基线成立。DP 内容包可能覆写实例数据，不能回答任意 DP 地图的实际值。
- `BENCH.0007` 的 `1/60 秒`是 Mlog 内部时间换算；现实每秒 tick 数会受服务器 tick rate 和卡顿影响，建议把题目限定为引擎换算或 `Time.delta=1`。
- `BENCH.0011`、`BENCH.0029` 的 `setrate` 语义有证据，但只有 privileged 处理器实际生效，数值上限取决于处理器与环境。
- `BENCH.0269` 的 v159.3 源码派生表与 v160.7 活动数据都给出 conveyor/router/sorter 的 `distribution`；已经比对这三个值一致。
- `BENCH.0275` 的最高值限定为当前 11 种原版液体；DP 新增或修改液体后不能外推为该地图的全局最高值。

其余静态语义题（程序长度、`@counter`、`@links`、`getlink` 索引）不依赖地图内容包；证据仍限定对应原版源码/知识版本。

### 9 条源码/运行证据

源码树 `Mindustry-Source` 的 `git describe` 为 `v159.3`；本轮没有改动源码树。逐条核对了完整源码锚点，并将“源码已证实”与“活动知识库有无覆盖”分开：

| 题目 | 源码/运行结论 | 知识库状态与题面处理 |
| --- | --- | --- |
| BENCH.0020 | Mlogsim v160.7 执行 20 条指令后 `x=8`、`@counter=4`；轨迹显示多次循环，`print x` 每轮看到 8，程序不会自行停止 | 运行证据记录在账本；建议问“每轮 print 的值及程序是否停止”，不要问最终输出 |
| BENCH.0079 | v159.3 `ReadStatement.target` 初始为 `cell1` | 这是编辑器字段初始值，不是运行时默认链接；需在题面明确“编辑器新建语句” |
| BENCH.0106 | v159.3 `PrintFlushStatement.target` 初始为 `message1` | 同为编辑器初始字段，不是省略参数后的运行时目标 |
| BENCH.0107 | v159.3 `DrawFlushStatement.target` 初始为 `display1` | 同上 |
| BENCH.0132 | v159.3 `SpawnUnitStatement.type` 初始为 `@dagger` | 编辑器初始字段；spawn 的 Mlog 参数本身需要显式给出 |
| BENCH.0133 | v159.3 `SpawnUnitStatement.team` 初始为 `@sharded` | 编辑器初始字段；spawn 的 Mlog 参数本身需要显式给出 |
| BENCH.0206 | 完整 `Category` 枚举含 10 项，不含 `weapon` | `block_attrs.json` 的部分属性表不能单独证明枚举全集；题目改为明确询问该枚举 |
| BENCH.0277 | v159.3 `BulletType` 基类 `damage=1f` | 具体子弹子类可能覆写；题面限定“基类字段初始值” |
| BENCH.0278 | v159.3 `BulletType` 基类 `speed=1f` | 具体子弹子类可能覆写；题面限定“基类字段初始值” |

除 BENCH.0020 的运行轨迹外，这 8 条目前是源码证据，当前活动知识库没有找到足以直接回答的专门段落。它们不能因为源码存在就标成知识库 `answerable`。

### `sync` 范围

`BENCH.0100` 已查到 v159.3 源码：`sync` 是 privileged 语句；`SyncI` 将所选变量按约 20 Hz 同步到网络客户端；原版 world processor 具有 privileged 权限。它不是让多个处理器同 tick 锁步执行的 barrier。知识库目前只提到 `sync/flag` 握手，不能独立支持更细的语义。账本保留 `original_query` 并另列 `revised_query`，不覆盖原问题；两者仍待独立证据裁决。

### 16 条源码题的 Knowledge Answerability 裁决与复核

已先核对 v159.3 源码以确定题目事实，再逐条检查活动 Knowledge 语料的直接证据，并对 `out/_kb/kb.sqlite3` 执行 Knowledge scope hybrid Top-3 查询。按本轮裁定，源码是这些题目的事实金标；账本为 16 条记录了 `source_truth_review`，固定源码版本为 v159.3、commit `58118440b981e4f96f75491ba776ca19e6c7ff18`，并分别记录正确值与原基准答案是否匹配。源码金标不替代 Knowledge 标签：Knowledge 标签仍为 10 条 `answerable`、6 条 `unsupported`。其中 16 条曾做同一审核者的第二轮检查；现行制度不要求另一位审核者复核，记录已标为 `not_applicable_single_reviewer_policy`。`system_answerability` 尚未评估。

| 题目 | Knowledge 标签 | 语料依据或缺口 |
| --- | --- | --- |
| BENCH.0053 | `answerable` | M03 第 31–44 行直接列出 ConditionOp 八项 |
| BENCH.0086 | `unsupported` | M06 列出 control 可用操作，但没有说明编辑器字段初始值 |
| BENCH.0102 | `unsupported` | 有 displaySize/绘图资料，无 maxSides=25 的直接答案 |
| BENCH.0103 | `answerable` | M05 第 75 行、E03 第 102 行均明确给出 400 |
| BENCH.0104 | `unsupported` | M08 明确标记 maxGraphicsBuffer 精确值尚未核验 |
| BENCH.0105 | `unsupported` | 有显示缓冲的一般资料，无 maxDisplayBuffer=1024 的直接证据 |
| BENCH.0227 | `unsupported` | W05 的 explosionRadius=19 属于 NuclearReactor，不能代替 PowerGenerator |
| BENCH.0250 | `unsupported` | 当前 Runtime 查询未给出正确值；冻结题库另有错误记录，见下节 |
| BENCH.0252 | `answerable` | W04 第 210 行列出 Liquid 基类 temperature=0.5 |
| BENCH.0254 | `answerable` | W04 第 210 行列出 Liquid 基类 viscosity=0.5 |
| BENCH.0261 | `answerable` | W04 第 160 行原版液体表列出 neoplasm flammability=0 |
| BENCH.0276 | `answerable` | C03 第 83、110 行列出 BulletType 基类 lifetime=40 tick |
| BENCH.0280 | `answerable` | C01 第 60、92 行列出 minArmorDamage=0.1 |
| BENCH.0286 | `answerable` | C04 第 114 行列出 v160.7 基类 effectChance=0.15 |
| BENCH.0290 | `answerable` | U01 第 120 行列出 UnitType 基类 rotateSpeed=5f |
| BENCH.0293 | `answerable` | CAMP.SPAWN.001 第 83 行列出 waveVersion=7；本轮用当前索引和原问题重跑，排名第 2 命中该段 |

在这 16 条中，`Evidence Exists@Corpus=10/16`，对当前索引运行完全相同的 Knowledge hybrid Top-3 后，直接证据 `Evidence Retrieved@3=8/16`。其中 BENCH.0252、BENCH.0254 的文档中存在可回答的类默认值，但 Top-3 没取回直接说明类默认值的片段；检索到水的具体值或相邻液体资料不足以替代该证据。上一轮记录 BENCH.0293 未命中，但本轮按当前索引、原题重跑命中第 2 位，因此旧观察未复现。`Answer Correctness` 尚未测量：本轮没有对一组模型生成答案进行盲评。`unsupported` 表示定向检查后活动语料没有充分正确证据，不表示源码事实不存在。

16 条基准答案中，15 条与该源码版本相符，BENCH.0250 与源码冲突：正确字段值为 `explosionShake=0f`，`explosionShakeDuration=6f`。冻结的 `questions.jsonl` 与原始答案保持不变；该来源冲突只记在裁决账本，后续若修订基准应发布新版本。源码结论限定 v159.3 Vanilla 基线，不外推到 DP 地图。知识证据与源码版本不同时仍需单独核验，例如 BENCH.0286 的活动知识证据标为 v160.7，而源码金标是 v159.3。

### 其余 8 条待查证与 6 条历史意见缺失

8 条待查证已完成当前证据处置：BENCH.0004、.0060、.0078、.0202、.0262 为 Knowledge `answerable`；.0066 和原问题范围不清，标为 `ambiguous` 并保留修订题面；.0095、.0162 为 Knowledge `unsupported`。BENCH.0162 的 `BlockFlag` 枚举虽存在于 `knowledge/06-mlog/enums.json`，但该文件不在当前 Runtime 索引内，故只能由 Repository 路线回答。

6 条未找到历史审核意见的记录已按当前证据重新审核，且未冒充为找回的用户反馈：BENCH.0253、.0281 为 `answerable`；.0055、.0187 为 `ambiguous`；.0181、.0192 为 `unsupported`。BENCH.0055 的冻结题库答案“恒为 false”与 `ConditionOp.test` 的源码特殊分支冲突；BENCH.0181 与 BENCH.0104 属于 maxGraphicsBuffer 处理器缓冲容量事实组；BENCH.0192 属于单独的 LogicDisplay 待处理队列容量事实组，两组都在 validation split。

### BENCH.0250 知识冲突记录

冻结题库 `knowledge/08-evidence/bench/questions.jsonl:250` 原记录问 `explosionShake`，答案为 `6`，解释声称 `explosionShake = explosionShakeDuration = 6`。生成器 `_gen_d2c.py:55-56` 有相同错误。v159.3 源码 `PowerGenerator.java:40` 定义 `explosionShake=0f`、`explosionShakeDuration=6f`；`PowerGenerator.java:138-139` 将两个字段分别传给震屏效果。错误来源是生成器把 duration 字段误当成 shake 字段。

对 `out/_kb/kb.sqlite3` 的 Knowledge hybrid 查询只返回 W03-power 功率单位换算和 CHEAT 通用误解等结果，没有给出正确字段值，也没有返回题库 JSONL 的错误行。题库 README §11 明确规定主 `questions.jsonl` 冻结，因此本轮不就地改写它；原始记录、源码定义、错误来源和 Runtime 结果已完整保存在审核账本中。当前 Knowledge 标签是 `unsupported`，事件 `evidence_status` 为 `conflicting`。若修正主基准，应创建版本化数据集并重算基线。

BENCH.0290 的源码范围原先指向 `speed` 字段，已更正为 `UnitType.java:62` 的 `rotateSpeed=5f`。每条审计依据、Runtime Top hits 和理由见 JSONL 账本。

## 待处理 30 条细分

原 24 条待查证队列中的 16 条源码题已完成 Knowledge Answerability 主标注，另有 8 条完成当前证据处置；6 条历史意见缺失记录也已完成新一轮证据复核，但没有推测或伪称找回历史意见。依单审核者制度，独立第二审核不适用。已标注题的 System 维度仍未评定。详细题号和理由在 JSONL 账本的 `follow_up_category` 与 `review_note` 字段中。

## Answerability 维度边界

- `knowledge_answerability`：只问当前活动知识语料是否提供了足够、适用的证据。
- `system_answerability`：在题目给定版本与环境条件下，整个 Mlogent 是否可经 Knowledge、Repository 或 Simulation 路线得到有依据的结果。
- `system_evidence_routes`：记录可用或已验证的工具证据路线，不是系统答案标签。

例如源码已经证明、模拟也在特定环境验证，但活动知识库未收录时，Knowledge 仍可为证据不足；三者结论可以并存。当前 pilot 的 26 条 `answerable` 只属于 Knowledge 维度的既有 pilot 标注，`system_answerability` 仍为空，不足以作为正式 calibration/validation 集。

## 需要裁决的事项

- BENCH.0066 必须拆清 UI 符号 `not` 与 Mlog token `notEqual`；相关题按同一事实主题分组。
- `@ipt`、方块属性等运行时值要区分 `vanilla_source`、`dp_runtime` 与 `unknown_runtime`。原版源码不证明 DP 地图实际值。
- MemoryBlock 类默认容量不能代替具体内存方块容量；可写对象需要覆盖性测试，而非只凭单个实现推断。
- 液体属性需区分 Liquid 类默认值与具体液体覆盖值。
- 标记重复/主题重叠的题目需进行事实主题聚类，不能分到不同 Calibration/Validation split。
- 对来源冲突、版本差异和环境缺失的题目，完成证据检查前不得分配可回答性标签。

## 后续登记流程

1. 在审核账本登记人工处置及原话依据，不直接改写答案标签。
2. 核验活动知识语料中的具体证据范围、版本和环境适用性。
3. 由主标注者写入答案标签、证据或证据缺口及理由。
4. 自动验证标签、证据引用、版本/环境和冲突字段；人工裁决疑难证据，并在报告中注明单审核者限制。
5. 解决事实主题分组、重复题与 canonical 关系的跨 split 检查后，冻结最终数据集版本、样本摘要和 Manifest。

本阶段不调整 MCP 默认行为，不进行阈值校准。

## 2026-12-02 批次：Mlog 执行语义候选

本批只复核了活动知识库能否回答候选问题，并将源码事实单独保存；没有修改冻结题库、Knowledge 文档或 MCP 行为。审核人仍为 `reviewer-01`，审核时间为 `2026-12-02T08:20:18Z`。源码事实固定到 Mindustry-Source v159.3 commit `58118440b981e4f96f75491ba776ca19e6c7ff18`；Knowledge 证据固定到活动索引 revision `47969b3b71f84edbf1a882ce886f68e88536c19a`、Corpus SHA-256 `ba04fdff967080f0236fc967dc86c752ded693cc384aac155d30479883c66e14`。

| 题目 | 最终 Knowledge 标签 | 裁决 |
| --- | --- | --- |
| BENCH.0010 | `answerable` | E04 第 23–41 行明确说明 `wait` 参数使用秒；精确查询 Top-5 命中 E04。标注只覆盖单位，不保证服务器卡顿时的实际墙钟延时。 |
| BENCH.0043 | `answerable` | M01 第 51–69 行与 E05 第 110–118 行分别支持 `@ipt` 的每 tick 指令预算和 `@counter` 的指令数组索引。具体 `@ipt` 值可能因处理器及 `setrate` 改变。 |
| BENCH.0008 | `unsupported` | 重审后将原 `answerable` 改为 `unsupported`，旧裁决、旧证据和旧时间戳保存在 `adjudication_history`。题目问 `end` 执行后的精确中间值；活动知识只写了归一化后的回到 0，没有写 `EndI.run` 后的 `instructions.length`。源码显示后续 `runOnce` 才归一化；预算允许时可在同一 tick 继续。 |
| BENCH.0059 | `answerable` | M03 第 84–90 行和 E04 第 72–78 行足以回答高层区别：`end` 使程序循环，`stop` 停止等待外部恢复。该题 Hybrid Top-5 未取回这两段，记录为检索失败但语料证据存在。候选答案声称必定“下个 tick”重启；源码中的执行循环允许预算足够时同 tick 重启，因此已记录来源冲突，不能把候选答案当作无条件金标。 |

这两条 `end` 题目前同属 Calibration 的 `FACT-END-STOP-COUNTER-SEMANTICS` 事实组，未跨 Split。活动知识的 `end` 描述适合回答宏观控制流，但不足以回答精确的 `@counter` 中间值；这是后续 Corpus Completion 的知识修订候选，本 B1 批次不改语料。

本批将 BENCH.0010 与 BENCH.0043 从按来源文件形成的宽泛 `source-set` 组改为 `FACT-WAIT-ARGUMENT-UNIT` 与 `FACT-IPT-COUNTER-ROLE`。候选池其余历史 `source-set` 分组仍待最终按事实语义复查；Manifest 的现有同组跨 Split 门禁通过，不等于完整人工语义泄漏审查已经完成。

### 首批结束时数据计数（2026-12-02 08:20 UTC）

| 指标 | 当前值 |
| --- | ---: |
| 候选池 | 300 |
| 审核账本 | 85 |
| Knowledge 正式标签 | 55 |
| 尚无账本终态的候选 | 215：Calibration 114，Validation 101 |
| 事实组数 | 69 |

| Split | `answerable` | `unsupported` | `ambiguous` | 已标注 | 达到 100 条还需 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Calibration | 11 | 5 | 3 | 19 | 81 |
| Validation | 21 | 12 | 3 | 36 | 64 |

总样本量缺口为 145 条，类别最低数量缺口为 66 条；二者口径不同。Calibration 仍需 9 条 `answerable`、15 条 `unsupported`、17 条 `ambiguous`；Validation 仍需 8 条 `unsupported`、17 条 `ambiguous`。不得为了填数制造标签。

### 首批结束时未裁决候选主题

以下数量按当前未出现在账本中的 215 条候选统计：

| 主题 | Calibration | Validation |
| --- | ---: | ---: |
| 电力与热 | 22 | 1 |
| 方块与锚点 | 13 | 3 |
| 世界交互 | 13 | 9 |
| 单位控制 | 7 | 17 |
| 变量与作用域 | 7 | 15 |
| 性能限制 | 9 | 7 |
| 战斗与单位 | 7 | 10 |
| 执行模型 | 9 | 5 |
| 控制流 | 9 | 11 |
| 绘制文本 | 5 | 11 |
| 读写感知 | 7 | 11 |
| 液体与物流 | 6 | 1 |

优先审查 Validation 中的单位控制、变量作用域、控制流、绘制文本和读写感知候选，寻找真实的条件缺失与证据缺口；Calibration 可继续从电力与热、方块与锚点、世界交互及执行模型中补足。主题仅用于安排审核顺序，最终类别必须依据活动 Knowledge 证据确定。

Manifest 仍为 `pilot_incomplete`，阈值校准仍被禁止。现有 freeze blockers 是类别及总量不足、215 条候选未裁决、58 条历史审核时间缺失，以及工作树尚未提交。单审核者制度不把旧历史时间补写成当前时间；本批两条新记录和两条重审记录均保存了实际复核时间。

### 2026-12-02 批次：ucontrol 参数与坐标

本批以活动 Knowledge 索引 `out/_kb/kb.sqlite3` 执行 Knowledge-scope Hybrid Top-5 查询，并逐条检查 M07 / U05 的直接证据。源码事实单独绑定 Mindustry-Source v159.3 commit `58118440b981e4f96f75491ba776ca19e6c7ff18`；Knowledge 快照仍为 revision `47969b3b71f84edbf1a882ce886f68e88536c19a`、Corpus SHA-256 `ba04fdff967080f0236fc967dc86c752ded693cc384aac155d30479883c66e14`。审核人 `reviewer-01`，时间 `2026-12-02T08:50:42Z`。

| 题目 | Split | Knowledge 标签 | 裁决 |
| --- | --- | --- | --- |
| BENCH.0151 | Validation | `answerable` | M07 直接列出 LUnitControl 共 21 项；Hybrid Top-5 第 1 位命中 M07，源码枚举计数一致。 |
| BENCH.0157 | Calibration | `answerable` | M07 的 move 参数为 x、y；Hybrid Top-5 第 2 位命中 M07，v159.3 声明为两个坐标参数。 |
| BENCH.0158 | Validation | `answerable` | M07 列出 build 参数 x、y、block、rotation、config；Hybrid Top-5 第 4 位命中 M07，源码声明一致。 |
| BENCH.0159 | Validation | `answerable` | M07 指出 within 的结果槽为输出并返回是否在半径内；Hybrid Top-5 第 3 位命中 M07，源码把 p4 写为 1/0。 |
| BENCH.0160 | Validation | `answerable` | M07 明确 getBlock 的形式为 x、y、type、building、floor，后三项是输出；Hybrid Top-5 第 1 位命中 M07。 |
| BENCH.0166 | Calibration | `ambiguous` | `ubind` 按类型索引轮转，不保证选最近单位；`ucontrol move` 接收绝对 tile 坐标。题目没有定义“向左”的位置参照，候选代码不能证明其满足“最近”或“向左”。 |
| BENCH.0173 | Validation | `answerable` | M07 明确 approach 使用 x、y、radius，pathfind 使用 x、y 并绕障寻路；Hybrid Top-5 第 3 位命中 M07。 |

#### Fact Group 与 Split 修正

BENCH.0157 与 BENCH.0166 都依赖 `ucontrol move` 的坐标参数语义，但原候选池分别把它们放在 Validation 与 Calibration。为避免同一命令事实跨 Split，二者统一到 `FACT-UCONTROL-MOVE-COORDINATES` 和 Calibration；候选池现为 Calibration 151、Validation 149。两题不是重复题：`.0157` 问参数数量，`.0166` 是含额外绑定条件、且位置条件不足的代码请求。其余本批题目保留各自现有 Split；未依据类别缺口强行改变标签。

BENCH.0166 的候选代码语法本身有效，但源码显示 `ubind` 依类型轮转，不是最近邻选择；`move 40 80` 以 tile 坐标指定目标位置，而不是相对“左移”。原题没有提供起点或参照目标，因此保留为 `ambiguous`。候选答案与请求行为的落差以 `evidence_status=conflicting` 和 `historical_conflict_record` 单独记录；原题和候选代码均未覆盖。

#### 本批结束后的真实数据状态

| 指标 | 当前值 |
| --- | ---: |
| 候选池 | 300 |
| 审核账本 | 92 |
| Knowledge 正式标签 | 62 |
| 尚无账本终态的候选 | 208：Calibration 113，Validation 95 |
| 候选 Fact Group | 70 |
| 候选 Split 数量 | Calibration 151，Validation 149 |

| Split | `answerable` | `unsupported` | `ambiguous` | 已标注 | 达到 100 条还需 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Calibration | 12 | 5 | 4 | 21 | 79 |
| Validation | 26 | 12 | 3 | 41 | 59 |

两个 Split 的总样本量仍缺 138 条；类别最低数量缺口为 64 条：Calibration 还需 8 条 `answerable`、15 条 `unsupported`、16 条 `ambiguous`；Validation 还需 8 条 `unsupported`、17 条 `ambiguous`。不得为满足这些数值而制造样本。

| 未裁决主题 | Calibration | Validation |
| --- | ---: | ---: |
| 世界交互 | 13 | 9 |
| 单位控制 | 6 | 11 |
| 变量与作用域 | 7 | 15 |
| 性能限制 | 9 | 7 |
| 战斗与单位 | 7 | 10 |
| 执行模型 | 9 | 5 |
| 控制流 | 9 | 11 |
| 方块与锚点 | 13 | 3 |
| 液体与物流 | 6 | 1 |
| 电力与热 | 22 | 1 |
| 绘制文本 | 5 | 11 |
| 读写感知 | 7 | 11 |

Manifest 仍应为 `pilot_incomplete`，阈值校准仍被禁止。58 条历史记录没有原始审核时间，保持缺失，不补造时间戳。Semantic Core 审计报告仍是工作区未跟踪文件，不能将当前工作树标为干净；Mindustry-Source 中两处既有无关改动也保持原样。

### 2026-12-02 批次：ulocate、Radar 与 target/targetp

本批审核 5 条 Validation 候选。Knowledge 证据均来自固定活动索引与 M07；源码事实单独核对 v159.3 commit `58118440b981e4f96f75491ba776ca19e6c7ff18`。审核人 `reviewer-01`，时间 `2026-12-02T08:58:37Z`。这些问题都问确定的枚举值或参数语义，证据充分，因此标为 `answerable`；没有按 Validation 的 `ambiguous` 缺口强行改标签。

| 题目 | Knowledge 标签 | Knowledge 证据与检索情况 |
| --- | --- | --- |
| BENCH.0152 | `answerable` | M07 列出 `ore / building / spawn / damaged`；Hybrid Top-5 第 1 位命中。 |
| BENCH.0153 | `answerable` | M07 的 RadarTarget 表列出 8 项；Hybrid Top-5 第 2 位命中。 |
| BENCH.0164 | `answerable` | M07 列出 `distance / health / shield / armor / maxHealth`；Hybrid Top-5 第 2 位命中。 |
| BENCH.0170 | `answerable` | M07 明确 `enemy` 会排除 `Team.derelict`；Hybrid Top-5 第 2 位命中。 |
| BENCH.0174 | `answerable` | M07 直接区分 `target x y shoot` 与 `targetp unit shoot`，源码确认两种操作；Corpus 有充分证据，但 Hybrid Top-5 未命中直接段落，Top-10 排第 7。记录为检索失败，不降级为 Knowledge `unsupported`。 |

BENCH.0174 再次体现三个判断必须分开：活动语料存在证据、当前 Top-5 未取回证据、问题本身仍可由语料回答。System Answerability 仍未分配标签；源码路线只作为单独证据记录。

### 本批结束后的真实数据状态

| 指标 | 当前值 |
| --- | ---: |
| 候选池 | 300 |
| 审核账本 | 97 |
| Knowledge 正式标签 | 67 |
| 尚无账本终态的候选 | 203：Calibration 113，Validation 90 |
| 候选 Fact Group | 70 |
| 候选 Split 数量 | Calibration 151，Validation 149 |

| Split | `answerable` | `unsupported` | `ambiguous` | 已标注 | 达到 100 条还需 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Calibration | 12 | 5 | 4 | 21 | 79 |
| Validation | 31 | 12 | 3 | 46 | 54 |

两个 Split 的总样本量仍缺 133 条；类别最低数量缺口仍为 64 条：Calibration 还需 8 条 `answerable`、15 条 `unsupported`、16 条 `ambiguous`；Validation 还需 8 条 `unsupported`、17 条 `ambiguous`。两个 Split 的最大单类比例均低于 80%，但总量和类别门槛仍未满足。

| 未裁决主题 | Calibration | Validation |
| --- | ---: | ---: |
| 世界交互 | 13 | 9 |
| 单位控制 | 6 | 6 |
| 变量与作用域 | 7 | 15 |
| 性能限制 | 9 | 7 |
| 战斗与单位 | 7 | 10 |
| 执行模型 | 9 | 5 |
| 控制流 | 9 | 11 |
| 方块与锚点 | 13 | 3 |
| 液体与物流 | 6 | 1 |
| 电力与热 | 22 | 1 |
| 绘制文本 | 5 | 11 |
| 读写感知 | 7 | 11 |

Manifest 仍为 `pilot_incomplete`，当前有 203 条候选尚无账本终态。冻结仍受类别与总量不足、58 条历史审核时间缺失、Semantic Core 审计报告仍在未跟踪工作区等条件阻断；阈值校准仍被禁止。

### 2026-12-02 批次：ubind、ulocate 与 radar 语义

本批审查 6 条 Calibration 候选。知识证据固定到活动索引 revision `47969b3b71f84edbf1a882ce886f68e88536c19a`、Corpus SHA-256 `ba04fdff967080f0236fc967dc86c752ded693cc384aac155d30479883c66e14`；使用本地 `tools/kb.py search` 的 Hybrid 模式，并限制在 Knowledge 语料。源码事实独立核对 Mindustry-Source v159.3 commit `58118440b981e4f96f75491ba776ca19e6c7ff18`。审核人 `reviewer-01`，时间 `2026-12-02T09:15:26Z`。

| 题目 | Knowledge 标签 | 裁决与证据 |
| --- | --- | --- |
| BENCH.0154 | `answerable` | M07 lines 31、40 说明 `ubind` 将指定类型的可用单位绑定到 `@unit`；Hybrid Top-5 第 1 位命中 M07。源码的 UnitBindI 写入对应单位对象。 |
| BENCH.0156 | `unsupported` | 活动知识只写 `ubind <unit type>` 与绑定行为，没有说明编辑器字段的初始值。源码 `UnitBindStatement.type` 初始化为 `@poly`，但这属于独立源码证据，不能替代 Knowledge 证据。 |
| BENCH.0161 | `ambiguous` | M04/M07 给出原始 Mlog 文本槽位；源码编辑器在 `ore` 模式隐藏未使用的 `flag`、`enemy` 与 `outBuild` 控件。题目没有说明问文本操作数还是界面字段，候选答案还重复了 `ore`。Hybrid Top-5 第 1 位命中 M07。 |
| BENCH.0163 | `ambiguous` | 原始 `uradar` 文本有 7 个操作数，第 5 个是死槽；编辑器有 6 个可编辑字段，`@unit` 基址固定。题目没有限定计数口径。Hybrid Top-5 第 1、2 位分别命中 M04、M07。 |
| BENCH.0165 | `answerable` | M04/M07 直接说明 `radar` 使用链接建筑，`uradar` 使用 `@unit`；Hybrid Top-5 第 1 位命中 M04、第 3 位命中 M07。候选声称 `radar` 以处理器为圆心，与知识和源码不符。 |
| BENCH.0171 | `ambiguous` | 原始 Mlog 顺序是 target1、target2、target3、sort、from、order、output；编辑器显示顺序以 `from` 开始，并把 order 放在 sort 前。题目未区分两种顺序，候选遗漏链接建筑参数。Hybrid Top-5 第 2、3 位命中 M07、M04。 |

本批没有修改冻结的 `questions.jsonl` 或候选池。`.0161`、`.0165`、`.0171` 的候选答案与源码事实存在冲突，原候选文本及冲突依据均保留在账本。源码结论只记录 v159.3 Vanilla 实现，不外推到 DP 地图运行值；这些核心逻辑语句定义不受 DP 方块属性覆盖影响。

#### 本批结束后的真实数据状态

| 指标 | 当前值 |
| --- | ---: |
| 候选池 | 300 |
| 审核账本 | 103 |
| Knowledge 正式标签 | 73 |
| 尚无账本终态的候选 | 197：Calibration 107，Validation 90 |
| 候选 Fact Group | 70 |
| 候选 Split 数量 | Calibration 151，Validation 149 |

| Split | `answerable` | `unsupported` | `ambiguous` | 已标注 | 达到 100 条还需 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Calibration | 14 | 6 | 7 | 27 | 73 |
| Validation | 31 | 12 | 3 | 46 | 54 |

Calibration 的类别最低数量缺口为 33 条（`answerable` 6、`unsupported` 14、`ambiguous` 13）；Validation 缺口为 25 条（`unsupported` 8、`ambiguous` 17）。两集合仍缺 127 条有效标注才达到各自总量 100。Knowledge Quality Manifest 仍须在数据批次提交后刷新；冻结与阈值校准继续禁止。

单位控制主题未裁决候选现为 Calibration 0、Validation 6。工作区中未跟踪的 `docs/Mlog Semantic Core 架构审计报告.md` 未纳入本批；Mindustry-Source 内两处无关改动保持原样。

### 2026-12-02 批次：Validation 单位控制

本批审查剩余 6 条 Validation 单位控制候选。Knowledge 证据仍绑定活动索引 revision `47969b3b71f84edbf1a882ce886f68e88536c19a` 与 Corpus SHA-256 `ba04fdff967080f0236fc967dc86c752ded693cc384aac155d30479883c66e14`；使用 Knowledge-scope Hybrid Top-5。源码固定为 Mindustry-Source v159.3 commit `58118440b981e4f96f75491ba776ca19e6c7ff18`。审核人 `reviewer-01`，时间 `2026-12-02T09:32:38Z`。

| 题目 | Knowledge 标签 | 裁决与证据 |
| --- | --- | --- |
| BENCH.0155 | `answerable` | M07 说明有效 `@unit` 是单位控制对象；同时列出非特权处理器的 `logicUnitControl` 门槛及 build/deconstruct 附加规则。候选指出 `ubind` 绑定是单位级必要条件，但不是完整的执行门禁。Hybrid Top-5 第 4 位命中 M07。 |
| BENCH.0167 | `answerable` | M07 line 64 直接列出 `itemTake` 参数 `from、item、amount`；Hybrid Top-5 第 2 位命中 M07。 |
| BENCH.0168 | `answerable` | M07 line 69 说明 `flag` 接收数字 `value` 并写入 `unit.flag`。语料有直接证据，但 Hybrid Top-5 未召回 M07，记录为检索未命中而非知识缺失。 |
| BENCH.0169 | `answerable` | M07 lines 39-42 说明没有可绑定单位时 `@unit` 为 `null`，不会保留旧绑定；Hybrid Top-5 第 1 位命中。 |
| BENCH.0172 | `answerable` | M07 line 66 说明 `takeUnits` 是布尔值：true 取单位，false 取建筑；Hybrid Top-5 第 1 位命中。 |
| BENCH.0175 | `answerable` | E05 将 `@unit` 列为特殊内建变量，M02 说明它不能由 `set` 写入、只由 `ubind` 改写。候选补充“unbind 改写”与源码不符；M07 line 74 也与结构化 `instructions.json` lines 1394-1397 冲突。v159.3 源码的 unbind 分支只调用 `unit.resetController()`，不会清空 `@unit`。 |

BENCH.0175 是本批的知识内部冲突：M07 说 `ucontrol unbind` 后 `@unit=null`，但结构化指令记录说 `@unit` 仍引用该单位；源码与结构化记录一致。账本保留两处知识证据及源码裁决，知识正文留待 Corpus Completion 阶段处理，本批不直接修改语料。BENCH.0168 则体现语料有答案而当前 Top-5 没找到的检索问题。

#### 本批结束后的真实数据状态

| 指标 | 当前值 |
| --- | ---: |
| 候选池 | 300 |
| 审核账本 | 109 |
| Knowledge 正式标签 | 79 |
| 尚无账本终态的候选 | 191：Calibration 107，Validation 84 |
| 候选 Fact Group | 70 |
| 候选 Split 数量 | Calibration 151，Validation 149 |

| Split | `answerable` | `unsupported` | `ambiguous` | 已标注 | 达到 100 条还需 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Calibration | 14 | 6 | 7 | 27 | 73 |
| Validation | 37 | 12 | 3 | 52 | 48 |

类别最低数量缺口没有因本批增加 answerable 而改变：Calibration 仍需 6 条 `answerable`、14 条 `unsupported`、13 条 `ambiguous`；Validation 仍需 8 条 `unsupported`、17 条 `ambiguous`。达到两个 Split 总量门槛还差 121 条有效标注。单位控制主题的候选现已全部裁决；Manifest 仍未冻结，阈值校准仍禁止。

### 2026-12-02 批次：内建变量与作用域

本批处理 4 条 Knowledge 题和 1 条重复题，全部属于 Validation，沿用单审核者裁决。活动 Knowledge 证据绑定 revision `47969b3b71f84edbf1a882ce886f68e88536c19a`、Corpus SHA-256 `ba04fdff967080f0236fc967dc86c752ded693cc384aac155d30479883c66e14`；实际查询为 Knowledge-scope Hybrid Top-5。源码核验固定到 Mindustry-Source v159.3 commit `58118440b981e4f96f75491ba776ca19e6c7ff18`。审核时间 `2026-12-02T09:53:25Z`。

| 题目 | Knowledge 处置 | 裁决 |
| --- | --- | --- |
| BENCH.0026 | `answerable` / `conflicting` | E05、M02 记载列表长度为 34；但 JSON 把可写的 `@counter` 放进 `builtin_readonly_vars`，因此 34 是列表项数，不是准确的只读变量语义数。保留数据分类冲突。 |
| BENCH.0036 | `answerable` | W11 直接说明 `@this` 是当前处理器的 `exec.build` 对象；源码独立确认。Hybrid Top-5 第 5 位召回 W11。 |
| BENCH.0047 | 重复，不计标签 | 规范化问题与已裁决 BENCH.0175 完全相同；保留 `.0175` 为 canonical，候选答案附加文字差异不形成新问题。 |
| BENCH.0049 | `unsupported` | Knowledge 仅说明 `@thisx/@thisy` 是 tile 值并给出注册锚点，没有明确它们表示当前处理器自身坐标；源码确认此语义，但不替代 Knowledge 证据。 |
| BENCH.0050 | `answerable` / `conflicting` | Knowledge 明确 `@counter` 可写且是指令位置变量；同时生成数据把它列入只读组。按问题所问的可写特殊变量分类可回答，保留列表冲突。 |

本批 4 条标签为 3 条 `answerable`、1 条 `unsupported`；重复题没有重复计入样本。`.0026` 的 34 项字面计数与实际只读语义已经拆开记录；`.0050` 的冲突与题目所问的可写分类分开记录。没有分配 `system_answerability`，也没有改动冻结问题或候选池。

#### 本批结束后的真实数据状态

| 指标 | 当前值 |
| --- | ---: |
| 候选池 | 300 |
| 审核账本 | 114 |
| Knowledge 正式标签 | 83 |
| 尚无账本终态的候选 | 186：Calibration 107，Validation 79 |
| 候选 Fact Group | 70 |
| 候选 Split 数量 | Calibration 151，Validation 149 |

| Split | `answerable` | `unsupported` | `ambiguous` | 已标注 | 达到 100 条还需 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Calibration | 14 | 6 | 7 | 27 | 73 |
| Validation | 40 | 13 | 3 | 56 | 44 |

类别最低数量缺口为 57 条：Calibration 还需 6 条 `answerable`、14 条 `unsupported`、13 条 `ambiguous`；Validation 还需 7 条 `unsupported`、17 条 `ambiguous`。达到两个 Split 总量 100 仍差 117 条有效标签。

#### 当前未裁决候选主题分布

| 主题 | Calibration | Validation | 合计 |
| --- | ---: | ---: | ---: |
| 电力与热 | 22 | 1 | 23 |
| 世界交互 | 13 | 9 | 22 |
| 控制流 | 9 | 11 | 20 |
| 变量与作用域 | 7 | 10 | 17 |
| 战斗与单位 | 7 | 10 | 17 |
| 读写感知 | 7 | 11 | 18 |
| 方块与锚点 | 13 | 3 | 16 |
| 性能限制 | 9 | 7 | 16 |
| 绘制文本 | 5 | 11 | 16 |
| 执行模型 | 9 | 5 | 14 |
| 液体与物流 | 6 | 1 | 7 |
| **合计** | **107** | **79** | **186** |

当前 Validation 的 `answerable` 已达到数量门槛，审核优先级应转向真实存在的 `unsupported` 与 `ambiguous` 候选；Calibration 仍需补充三个类别。优先按事实组处理 Validation 的控制流、读写感知、绘制文本及变量语义题，再按证据质量选择 Calibration 的电力与热、世界交互、方块与锚点组。主题计数只用于排队，不用于预设标签。

Manifest 仍应为 `pilot_incomplete`；冻结、B2 阈值校准与 MCP 默认拒答变更继续禁止。58 条历史审核时间缺失保持原样；未跟踪的 Semantic Core 审计文档和 Mindustry-Source 无关改动均未纳入或修改。

### 2026-12-02 批次：读写语义与记忆边界

本批审查 6 条候选，优先处理 Validation 的读目标语义缺口，并同步审核 Calibration 的记忆边界题。Knowledge 判断固定使用活动索引 revision `47969b3b71f84edbf1a882ce886f68e88536c19a`、Corpus SHA-256 `ba04fdff967080f0236fc967dc86c752ded693cc384aac155d30479883c66e14`，范围为 `KB_ONLY_KNOWLEDGE=1` 的 Hybrid Top-5。源码事实单独核对 Mindustry-Source v159.3 commit `58118440b981e4f96f75491ba776ca19e6c7ff18`。审核人 `reviewer-01`，记录时间 `2026-12-02T10:16:18Z`。

| 题目 | Split | Knowledge 标签 | 裁决与证据 |
| --- | --- | --- | --- |
| BENCH.0096 | Validation | `unsupported` | M04 只把 `read` 描述为读取 memory block；Hybrid Top-5 的其他命中讲变量空间和对象引用，没有说明 CharSequence 按字符索引并返回字符码。源码 `LExecutor.java:635-636` 单独证实答案。问题已限定目标类型，不属于歧义题。 |
| BENCH.0097 | Validation | `unsupported` | 活动语料未说明 Seq 目标的索引读取、越界返回 null 或 query 结果取元素。Hybrid Top-5 未命中对应语义；源码 `LExecutor.java:637-638` 单独证实答案。题面条件明确，因此不标 `ambiguous`。 |
| BENCH.0082 | Calibration | `answerable` | E03 line 113、M02 line 84 明确写出越界读回 null/Double.NaN 而不是 0；Hybrid Top-5 第 1 位命中 M02。源码 `MemoryBlock.java:64-69` 与之相符。 |
| BENCH.0083 | Calibration | `answerable` | E03 line 113、M02 line 84 明确写出越界写静默丢弃；Hybrid Top-5 第 2、3 位命中 E03、M02。源码 `MemoryBlock.java:76-81` 与之相符。 |
| BENCH.0084 | Calibration | `unsupported` | 检索结果涉及内存对象引用、world processor privilege 和 world memory，但没有跨队伍 memory 的 readable/writable 规则。源码 `MemoryBlock.java:60-73`、`LExecutor.java:626-632,658-665` 证明 Vanilla 下非 privileged 执行器跨队读写被拒绝，读回 null、写入无操作。标签只评价知识覆盖；DP/runtime 权限配置未评估。 |
| BENCH.0098 | Calibration | `unsupported` | E03 line 111 与 AP-11 lines 130-132 说明 memory 只保存 double、不能保留对象引用，足以支持数值与对象的区分；但活动索引没有说明 `write` 调用 `value.num()` 或内容对象的数值转换。源码 `MemoryBlock.java:80` 独立验证该实现细节，不能替代 Knowledge 证据。 |

本批新增 4 条 `unsupported`、2 条 `answerable`，没有新增 `ambiguous`。没有为满足 Validation 的歧义类别配额而把条件明确的读目标题改标为歧义。所有题目的 `system_answerability` 仍未评定；源码事实保存在独立的 `source_truth_review` 中。

#### 本批结束后的真实数据状态

| 指标 | 当前值 |
| --- | ---: |
| 审核账本 | 120 |
| Knowledge 正式标签 | 89 |
| 尚无账本终态的候选 | 180：Calibration 103，Validation 77 |
| 候选 Fact Group | 70 |
| 候选 Split 数量 | Calibration 151，Validation 149 |

| Split | `answerable` | `unsupported` | `ambiguous` | 已标注 | 达到 100 条还需 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Calibration | 16 | 8 | 7 | 31 | 69 |
| Validation | 40 | 15 | 3 | 58 | 42 |

Calibration 的类别最低数量缺口为 29 条（还需 4 条 `answerable`、12 条 `unsupported`、13 条 `ambiguous`）；Validation 缺口为 22 条（还需 5 条 `unsupported`、17 条 `ambiguous`）。两个 Split 达到总量 100 还差 111 条有效标注。当前候选数量充足与否不改变证据门槛，仍需按事实组审核，并继续优先寻找 Validation 中真实的 `unsupported` 和 `ambiguous` 样本。Manifest 保持 `pilot_incomplete`，B2 阈值校准与 MCP 默认行为变更继续禁止。


## 2026-12-02 批次：逻辑指令、输出与绘图题

本批以活动 Knowledge 索引为 Knowledge 标签的唯一依据，固定绑定 revision 47969b3b71f84edbf1a882ce886f68e88536c19a、Corpus SHA-256 ba04fdff967080f0236fc967dc86c752ded693cc384aac155d30479883c66e14。源码核验仍只记入独立来源证据，不替代 Knowledge 证据。没有冻结数据集、启动 B2 或修改 MCP 默认行为。

### 本批裁决

| 题目 | Split | Knowledge 标签 | 裁决摘要 |
| --- | --- | --- | --- |
| BENCH.0054 | Calibration | answerable | M03 直接说明 equal 的绝对误差阈值为严格小于 0.000001；Hybrid 检索 rank 2。 |
| BENCH.0056 | Validation | unsupported | select 的最低 build 仅见于标记 U/未验证的主张，不能作为充分 Knowledge 证据。 |
| BENCH.0070 | Validation | unsupported | 活动语料没有支持任意未知 jump 运算符回退行为的证据；源码判断保持独立。 |
| BENCH.0079 | Calibration | ambiguous | cell1 是编辑器初始占位目标，不是运行时自动选择的方块；题目没有区分编辑器字段和执行目标。 |
| BENCH.0100 | Calibration | unsupported | M06 提及 sync，但未说明变量向网络客户端复制及权限要求；源码语义不充当 Knowledge 证据。 |
| BENCH.0106 | Calibration | ambiguous | message1 是编辑器初始目标；题目没有区分编辑器默认值与运行时目标。 |
| BENCH.0107 | Calibration | ambiguous | display1 是编辑器初始目标；题目没有区分编辑器默认值与运行时目标。 |
| BENCH.0109 | Validation | unsupported | 活动语料没有给出接近整数的浮点数打印格式规则；源码行为不替代 Knowledge 证据。 |
| BENCH.0113 | Validation | answerable | 已索引 claims.jsonl 第 5 行有通过的 null 输出主张；该证据存在，但没有进入本次 Hybrid Top-5。 |
| BENCH.0124 | Validation | ambiguous | “draw 语句数量”没有说明是否把 draw color 也计入，还是只计算几何绘制指令。 |
| BENCH.0150 | Validation | 重复关系 | 与 BENCH.0097 同问 query 返回的 Seq 元素读取；保留记录但不重复计入 Knowledge 标签。 |
| BENCH.0185 | Validation | unsupported | E01 记载指令上限，但活动语料没有解释 Java static 修饰符及共享字段修改范围。 |
| BENCH.0201 | Calibration | answerable | W01 直接说明 tools/block_attrs.json 的 blocks 子树有 253 项；Hybrid rank 1。 |

instructions.json 虽存在于仓库，但没有进入 knowledge/index.json 或活动 SQLite 索引，本批没有把它当作 Knowledge 证据。对 BENCH.0113，明确区分“语料中存在支持证据”和“当前检索器没有在 Top-5 找到证据”。

### 批次后数据状态

| Split | answerable | unsupported | ambiguous | 已标注 |
| --- | ---: | ---: | ---: | ---: |
| Calibration | 18 | 9 | 10 | 37 |
| Validation | 41 | 19 | 4 | 64 |
| 合计 | 59 | 28 | 14 | 101 |

- 审核账本：129 条；其中 101 条具有 Knowledge 标签。
- Validation 剩余类别缺口：unsupported 1、ambiguous 16。
- Calibration 剩余类别缺口：answerable 2、unsupported 11、ambiguous 10。
- 两个 Split 达到各自 100 条样本总量仍差 99 条；按标签最低配额合计仍差 40 条。两种缺口口径不同。
- 候选池仍为 300 条，分区为 Calibration 151、Validation 149；未审核候选 171 条。
- 将 15 条候选按语义拆为 10 个 fact group 后，共 80 个候选 fact group；跨 Split fact group 为 0。
- 所有标签都绑定上述固定 Knowledge 快照；system_answerability 仍未标注。BENCH.0150 只记录重复关系，不另计标签。
- Manifest 保持 pilot_incomplete；阈值校准仍不允许启动。

本批质量门禁测试 test_knowledge_quality_gates.py：5/5 通过。Knowledge Runtime 完整回归和 Repo Manifest 检查在本批结束前另行记录。

### 回归补记

- Knowledge Quality 门禁：5/5 通过。
- Knowledge Runtime 完整回归：18/18 通过。
- Repo Manifest：389 项匹配；diff --check 通过。
- 完整回归中的既有 DeprecationWarning 来自 knowledge/tools/check_en.py:28，不影响测试结果。


## 2026-12-02 批次：时间、输出、绘图与世界指令

本批继续固定使用活动 Knowledge revision 47969b3b71f84edbf1a882ce886f68e88536c19a 和 Corpus SHA-256 ba04fdff967080f0236fc967dc86c752ded693cc384aac155d30479883c66e14。源码证据与 Knowledge 标签分离；BENCH.0062 保留原候选答案并记录其与活动知识冲突。

| 题目 | Split | Knowledge 标签 | 裁决摘要 |
| --- | --- | --- | --- |
| BENCH.0018 | Validation | ambiguous | 16.67 秒取决于按 60 tick/s 名义游戏时间计算；题目未区分游戏 tick 与真实墙钟时间，也未指定服务器 tick rate。 |
| BENCH.0062 | Validation | answerable | M03 说明越界 jump 会回到指令 0 并重启；冻结候选答案“到程序末尾结束”与语料相反，原候选答案保持不改。 |
| BENCH.0063 | Validation | 重复关系 | “跳到有效指令后的行号 10”是 BENCH.0062 的具体越界例，归入同一 fact group，仅 BENCH.0062 计标签。 |
| BENCH.0110 | Validation | answerable | M05 明确给出 format 占位符范围为 {0} 至 {9}。 |
| BENCH.0111 | Validation | answerable | M05 明确说明每次 format 调用替换一个占位符，并选择当前最小编号。 |
| BENCH.0112 | Validation | answerable | M05 说明内容对象经 PrintI.toString 输出其 name，而非图标；未使用未纳入活动索引的 instructions.json。 |
| BENCH.0115 | Validation | answerable | M05 说明 400 字符文本缓冲区满后，后续 print 内容会被丢弃。 |
| BENCH.0117 | Validation | ambiguous | 题目未说明问的是 draw color 的四个归一化分量、packcolor 的 double 位模式，还是显示器缓冲区的有符号 10-bit 槽位。 |
| BENCH.0123 | Validation | answerable | M05 说明 format 替换后的超长结果截断到 400 字符。 |
| BENCH.0125 | Validation | answerable | M05 说明 print/printflush 的文本缓冲流程；M06 说明 message 消费同一缓冲并列出 MessageType。 |
| BENCH.0126 | Validation | answerable | M06 列出 TileLayer 的 floor、ore、block、building 四值。 |
| BENCH.0128 | Validation | answerable | M06 的 settable 集合排除 building；M11 明确 building 可读但不能由 setblock 写入。 |
| BENCH.0144 | Validation | answerable | M06 列出 QueryType，且说明实际可查询 unit/building，bullet 不可查询。 |
| BENCH.0145 | Validation | answerable | M06 明确 query 支持 circle 与 rect，并说明尺寸语义。 |
| BENCH.0148 | Validation | answerable | M06 明确 getblock 的 building 层返回 building instance。 |

BENCH.0018 与仍待审核的 BENCH.0189 已按执行轮次吞吐关系归为同一 fact group；BENCH.0189 仍未裁决。所有相关题仍在 Validation，没有跨 Split 分组。

### 批次后数据状态

| Split | answerable | unsupported | ambiguous | 已标注 |
| --- | ---: | ---: | ---: | ---: |
| Calibration | 18 | 9 | 10 | 37 |
| Validation | 53 | 19 | 6 | 78 |
| 合计 | 71 | 28 | 16 | 115 |

- 审核账本：144 条；115 条具有 Knowledge 标签。
- Validation 类别缺口：unsupported 1、ambiguous 14；answerable 已达到最低数量。
- Calibration 类别缺口：answerable 2、unsupported 11、ambiguous 10。
- 两个 Split 达到 100 条有效标注总量仍差 85 条；按类别最低配额合计仍差 38 条。
- 候选池 300 条，Calibration 151、Validation 149；未审核候选 156 条。
- 语义 fact group 共 86 个，跨 Split fact group 为 0。
- 标签使用固定 Knowledge 快照；system_answerability 未标注。冻结条件未满足，阈值校准仍不允许启动。
- Knowledge Quality 门禁 5/5 通过；Knowledge Runtime 完整回归 18/18 通过。完整回归保留既有 DeprecationWarning：knowledge/tools/check_en.py:28，不影响结果。

本批尚未刷新 Knowledge Quality Manifest 与 Repo Manifest；应在本批数据提交后重新生成并检查。

### Manifest 回归补记

- Knowledge Quality Manifest 已在数据提交后重建：状态 pilot_incomplete，source revision d8c33daf4f77a7c8423876d141507971d4f81cdf；144 条账本记录、115 条 Knowledge 标签、86 个 fact group、156 条未审核候选。
- Calibration 与 Validation 分布保持在上表，threshold_calibration_permitted=false，manifest_frozen=false。
- 快照统计中的 115 条标签全部绑定 Knowledge revision 47969b3b71f84edbf1a882ce886f68e88536c19a。
- Repo Manifest 随后刷新为 389 项；刷新后校验结果将在提交 Manifest 前复核。


## 2026-12-02 第三批：执行、规则与方块边界候选

本批按固定 Knowledge 快照完成 17 条候选的证据裁决：更新既有 BENCH.0001，并新增 BENCH.0014、0127、0129、0139、0189、0191、0193、0194、0195、0198、0203、0204、0220、0239、0256、0279 共 16 条账本记录。源码候选只保留为后续 System 路线材料，没有替代 Knowledge 标签。

快照：Knowledge revision `47969b3b71f84edbf1a882ce886f68e88536c19a`；Corpus SHA-256 `ba04fdff967080f0236fc967dc86c752ded693cc384aac155d30479883c66e14`；索引 `out/_kb/kb.sqlite3`；版本范围 `v159.3_src + v160.7_rt`。所有新标签采用单审核者制度，System Answerability 未标注。

### 本批处置

| 处置 | 题目 | 证据与裁决 |
| --- | --- | --- |
| answerable | BENCH.0001、0127、0129、0139、0189、0191、0193、0194、0198、0203、0204、0239、0256、0279 | 活动 Knowledge 正文或数据文档直接支持；其中 .0001、.0191、.0256 的直接证据存在于语料，但本次 Hybrid Top-5 未命中。检索失败单独记录，没有据此改成 unsupported。 |
| unsupported | BENCH.0014 | M04 的参数/输出槽表未给出 `op` 的结果槽映射，E02 只有 `op` 示例；工具侧 `instr_semantics.json` 不属于活动 Knowledge 证据。Top-5 命中的是部分上下文，缺少直接 Knowledge 依据。 |
| ambiguous | BENCH.0220 | W12 区分 `buildVisibility`、`placeablePlayer`、编辑器规则和处理器权限。题目未说明“玩家无法建造”指菜单隐藏、手动放置资格还是普通处理器权限，不能把这些概念压成一个无条件是/否结论。 |
| 重复关系，不单独计标签 | BENCH.0195 → BENCH.0193 | 两题都测试 `wait` 是否立即让出当前 tick 余下预算；保留不同问法，由 .0193 承载一个 Knowledge 标签。 |

### 证据要点

- BENCH.0001 与 .0198 共享程序长度上限事实组：M01 说明程序上限 1000 条，并将其与每 tick 执行预算区分。
- BENCH.0189 询问游戏 tick，并给出 1000 条和 `ipt=40`；在一次完整、无 yield 的直线遍历假设下是 25 tick，不推导 wall-clock 秒数。
- BENCH.0191 的 M02 直接证据说明变量表属于单个 `LExecutor`，同名变量不会跨处理器共享；本次检索 Top-5 未命中该段。
- BENCH.0127、.0129、.0139 分别由 M06 的 LogicRule 数量、MessageType 枚举和 setrule 规则表支持。
- BENCH.0203、.0204 由 W01 支持：`tools/block_sizes.json` 有 446 项，`size` 表示 `size×size` 个 tile。
- BENCH.0220 依据 W12 保留“建造性”范围歧义；447 个方块的 `placeablePlayer` 值、菜单可见性、编辑器规则和 privileged 处理器放置限制是不同概念。
- BENCH.0239 由 CAMP-RULES 的 `solarMultiplier` 条目支持；BENCH.0256 由 W04 的 `gas=true` 语义支持，但该 W04 段未进入本次 Top-5；BENCH.0279 由 U06 的 70 条单位记录说明支持。

### 本批后数据状态

| Split | answerable | unsupported | ambiguous | 已标注 |
| --- | ---: | ---: | ---: | ---: |
| Calibration | 18 | 9 | 10 | 37 |
| Validation | 67 | 20 | 7 | 94 |
| 合计 | 85 | 29 | 17 | 131 |

- 审核账本 160 条；300 条候选中 140 条尚无最终处置。
- Calibration 当前类别最低数缺口：answerable 2、unsupported 11、ambiguous 10（类别缺口合计 23）；总样本距离 100 尚差 63。类别缺口包含在总量缺口内，不应相加。
- Validation 已满足 answerable / unsupported 的最低数；总量尚差 6，ambiguous 尚差 13。要同时满足总量和类别门槛，至少还需 13 条有效 ambiguous 标签（届时总量为 107），不是 6+13。没有为了填充 ambiguous 配额制造样本。
- 候选 fact group 共 96 个，Calibration / Validation 之间仍为 0 个跨 Split 事实组。
- Manifest 仍为 `pilot_incomplete`，`manifest_frozen=false`、`threshold_calibration_permitted=false`；本批没有启动 B2，也没有改 MCP 默认行为。
- 回归结果：Knowledge Quality 门禁 5/5、Knowledge Runtime 18/18 通过；`build_quality_manifest.py` dry-run 校验 160 条账本记录并保持 `pilot_incomplete`，已标注 131 条、待审核候选 140 条。数据提交后将单独重建质量 Manifest 与 Repo Manifest。

## 2026-12-02 第四批：Validation 版本、权限与写入范围

本批新增 13 条有效 Knowledge 标签：answerable 9 条、ambiguous 4 条。7 条已有账本记录补齐最终标签，另新增 6 条候选处置记录。裁决仅依据固定 Knowledge 快照：revision `47969b3b71f84edbf1a882ce886f68e88536c19a`，Corpus SHA-256 `ba04fdff967080f0236fc967dc86c752ded693cc384aac155d30479883c66e14`。源码材料未替代 Knowledge Evidence，所有新标签的 `system_answerability` 保持未标注。

### 本批处置

| 处置 | 题目 | 知识依据与裁决 |
| --- | --- | --- |
| answerable | BENCH.0015、0023、0025、0034、0076、0081、0275、0277、0278 | 活动语料直接支持。包括 `@counter` 的写入和跳转边界、`getlink` 从 0 开始、memory-cell 容量、neoplasm 的 Vanilla 黏度，以及 C03 中默认弹体 damage/speed。BENCH.0034 的候选说法与 M03 的循环语义相反；知识正文支持纠正其错误前提，不能按候选答案照录。 |
| ambiguous | BENCH.0057 | 未指定版本；E06/M07 记录 `select` 在 v159.3 与 v160.7 的行为差异。 |
| ambiguous | BENCH.0087 | 未指定版本；M04/E06 记录 `control` 可写属性集合存在版本差异。 |
| ambiguous | BENCH.0088 | 未指定处理器权限；M06 区分普通处理器与 privileged world processor 的控制范围。 |
| ambiguous | BENCH.0094 | 未说明统计静态 `write` 指令数还是循环运行时的写入次数；M03/M04/E03 分别提供循环、写入语法和 memory-cell 容量上下文。 |

Validation 当前共有 answerable 76、unsupported 20、ambiguous 11，共 107 条。候选池中本批复核到的 4 条真实 ambiguous 已标注，但 ambiguous 的最低数量仍差 9 条；没有把普通知识缺失改标为歧义，也没有为凑数生成样本。Validation 的三类均达到 20 条的目标本轮未能实现，后续必须继续从已有真实候选中寻找有证据的样本。

### 本批后数据状态

| Split | answerable | unsupported | ambiguous | 已标注 |
| --- | ---: | ---: | ---: | ---: |
| Calibration | 18 | 9 | 10 | 37 |
| Validation | 76 | 20 | 11 | 107 |
| 合计 | 94 | 29 | 21 | 144 |

- 审核账本 166 条；Knowledge 标签 144 条；300 条候选中还有 134 条未完成最终处置。
- Validation 距离冻结数量 100 已达标；类别缺口为 ambiguous 9。Calibration 距离总数 100 尚差 63，类别最低数缺口为 answerable 2、unsupported 11、ambiguous 10。
- 两个 Split 仍未冻结。`manifest_frozen=false`、`threshold_calibration_permitted=false`；没有启动 B2、生成阈值或修改 MCP 默认行为。
- Semantic Core 审计报告保留在独立 `docs/` 提交 `1251545`，不在 Knowledge Corpus 内；此前刷新 Manifest 的提交为 `3f91613`。后续本批文件尚待提交并刷新 Manifest。

## 2026-12-02 第五批：Validation 参数语义与题面歧义

本批新增 13 条有效 Knowledge 标签：12 条 `answerable`、1 条 `ambiguous`。裁决依据固定活动 Knowledge 快照：revision `47969b3b71f84edbf1a882ce886f68e88536c19a`，Corpus SHA-256 `ba04fdff967080f0236fc967dc86c752ded693cc384aac155d30479883c66e14`。所有题目均按 Vanilla Knowledge 语料范围判断；候选中的源码锚点只保留为独立 System Evidence，没有用于替代 Knowledge 证据。

### 本批裁决

| 处置 | 题目 | Knowledge 依据 |
| --- | --- | --- |
| answerable | BENCH.0030、.0031、.0032、.0033、.0046、.0051、.0052、.0058、.0073、.0077、.0091、.0118 | 分别由 M02 的处理器变量作用域、`@` 内容常量和内存表；M04 的 sensor/getlink/read 语法；M03/P02 的算术、jump 与 label 语义；M05 的绘制和 flush 规则直接支持。 |
| ambiguous | BENCH.0040 | 题目写“第 2 个参数”，又括注为 `type` 槽。M04 给出的顺序是 `sensor <result> <object> <attribute>`：按自然序数第二项是 object，按括注所指的 attribute 则是第三项，题面内部指代冲突。 |

没有把 BENCH.0040 改写成 answerable，也没有用源码参数表替它消除题面歧义。Knowledge Runtime 的 Hybrid Top-5 结果另行保存到逐题复核信号；标签依据是上表所列的固定 Knowledge 正文。

### 本批后数据状态

| Split | answerable | unsupported | ambiguous | 已标注 |
| --- | ---: | ---: | ---: | ---: |
| Calibration | 18 | 9 | 10 | 37 |
| Validation | 88 | 20 | 12 | 120 |
| 合计 | 106 | 29 | 22 | 157 |

- 本批有效标签增量：13；审核账本增至 179 条，Knowledge 标签增至 157 条，候选池未完成最终处置数降至 121。
- Validation 的样本总数、answerable 与 unsupported 已超过最低门槛；ambiguous 为 12/20，仍差 8 条。复核剩余题目时没有找到另外 8 条能由 Knowledge 证据成立的真实歧义，不以知识缺失或源码问题冒充歧义。
- Calibration 仍为 37/100，类别缺口为 answerable 2、unsupported 11、ambiguous 10；本批完成后将继续其独立数据批次。
- 本批尚待独立提交，并在数据提交后单独刷新 Knowledge Quality Manifest 与 Repo Manifest。Manifest 仍不得冻结，B2、正式拒答阈值及 MCP 默认行为继续保持未启动/未修改。


### 2026-12-02 批次：Calibration 执行语义、世界指令与方块数据候选

本批完成 63 条 Calibration Knowledge 主标注：`answerable` 41、`unsupported` 18、`ambiguous` 4。每条均核对固定 Knowledge 快照 `47969b3b71f84edbf1a882ce886f68e88536c19a`（Corpus SHA-256 `ba04fdff967080f0236fc967dc86c752ded693cc384aac155d30479883c66e14`），审核人 `reviewer-01`，时间 `2026-12-02T15:47:44Z`。答案只使用活动 Knowledge 正文/结构化数据证据；候选源码锚点保留在独立 `source_refs`，没有作为 Knowledge 证据。未改动冻结题库、Knowledge 语料、MCP 默认行为或阈值策略。

| Knowledge 标签 | 本批数量 | 题号 |
| --- | ---: | --- |
| `answerable` | 41 | BENCH.0002, BENCH.0003, BENCH.0005, BENCH.0011, BENCH.0013, BENCH.0039, BENCH.0042, BENCH.0044, BENCH.0045, BENCH.0064, BENCH.0065, BENCH.0068, BENCH.0071, BENCH.0072, BENCH.0075, BENCH.0080, BENCH.0089, BENCH.0090, BENCH.0101, BENCH.0108, BENCH.0114, BENCH.0116, BENCH.0122, BENCH.0130, BENCH.0134, BENCH.0135, BENCH.0136, BENCH.0141, BENCH.0146, BENCH.0147, BENCH.0182, BENCH.0183, BENCH.0184, BENCH.0190, BENCH.0200, BENCH.0207, BENCH.0208, BENCH.0209, BENCH.0210, BENCH.0213, BENCH.0229 |
| `unsupported` | 18 | BENCH.0035, BENCH.0037, BENCH.0131, BENCH.0132, BENCH.0133, BENCH.0138, BENCH.0140, BENCH.0149, BENCH.0205, BENCH.0215, BENCH.0218, BENCH.0219, BENCH.0226, BENCH.0237, BENCH.0238, BENCH.0245, BENCH.0247, BENCH.0263 |
| `ambiguous` | 4 | BENCH.0021, BENCH.0024, BENCH.0177, BENCH.0186 |

4 条歧义均来自题面缺少必要限定：BENCH.0021 没说明 `print` 调用还是消息块可见输出（代码没有 `printflush`）；BENCH.0024 未说明从新处理器的初始加载 tick 起算还是从已加载程序开始计时；BENCH.0177 未指定处理器类型而各类型默认 ipt 不同；BENCH.0186 未指定处理器类型而各类型连接范围不同。没有把普通知识缺失改贴成 `ambiguous`。

本批发现并保留 3 条候选答案与 Knowledge 证据冲突：BENCH.0136 的 status `clear` 语义、BENCH.0147 的 spawnwave 首参（知识示例支持 x 坐标）、BENCH.0183 的 `maxInstructionScale` 含义。它们仍可标为 Knowledge `answerable`，因为固定语料支持纠正后的答案；冲突已分别写入 `historical_conflict_record`，不静默覆盖基准。新增 BENCH.0229 由 W03 明确支持 `ConsumePower.usage` 为每 tick 功率单位，使用 Knowledge-scope Hybrid Top-5 实际检索。

另外，BENCH.0297 在候选池中属于 Validation，本批没有把它误计入 Calibration，也没有改动其待审状态。BENCH.0147 的活动 Knowledge 正文是坐标语义与 `spawnwave x y 0` 示例，因此采用题库候选答案以外的知识纠正答案，并保留冲突记录。

#### 本批结束后的真实分布

| Split | `answerable` | `unsupported` | `ambiguous` | 已标注 | 主要剩余类别缺口 |
| --- | ---: | ---: | ---: | ---: | --- |
| Calibration | 59 | 27 | 14 | 100 | `ambiguous` 还差 6 |
| Validation | 88 | 20 | 12 | 120 | `ambiguous` 还差 8 |
| **合计** | **147** | **47** | **26** | **220** | 两个 split 的 ambiguous 均未达 20 |

本轮 Calibration 净增 63 条 Knowledge 标签；连同此前 Validation 批次，本轮总计新增 76 条标签。当前审核账本 237 条，候选池尚有 63 条无账本终态。Manifest 冻结仍受 Calibration/Validation 的 `ambiguous` 最低数量、63 条未裁决候选及历史审核时间缺失阻塞；不能启动 B2、阈值生成或 MCP 默认行为调整。

### 2026-12-03 PR #1 续审

本批补记 27 条候选处置，其中 16 条为 Knowledge `answerable`，8 条是同 split 的重复或事实重叠，3 条题面无效。另对 10 条旧账本记录重新核对了证据，记录本次复核时间，原审核时间仍在历史项中标为未知。裁决使用单审核者账本和 Vanilla 语料，DP、System Answerability 和活动索引检索信号均未评估。

| Split | answerable | unsupported | ambiguous | out_of_scope | 有效总数 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Calibration | 66 | 27 | 14 | 0 | 107 |
| Validation | 97 | 20 | 12 | 0 | 129 |

本批新增 4 条题库与 Knowledge 答案冲突的记录（BENCH.0228、.0232、.0284、.0296）。逐题保留候选原答和限定后的回答依据。账本累计 20 条重复或事实重叠处置。Manifest 通过了 canonical 与 fact-group 的结构检查。全量语义近重复核查尚未完成。

**证据快照**。固定仓库 revision 为 `47969b3b71f84edbf1a882ce886f68e88536c19a`。按照当前构建器的输入清单与原始字节哈希，从该提交独立计算的语料摘要为 `eb6a94e90ae444d2918fc672fb2be48b469b55618ff20abac02791c822c3cc25`。Issue 指定的活动索引摘要为 `ba04fdff967080f0236fc967dc86c752ded693cc384aac155d30479883c66e14`。云端没有该活动索引，本轮保留两种来源的标识，待核对原索引的构建输入清单。独立源码锚点检验使用 Mindustry v159.3 commit `58118440b981e4f96f75491ba776ca19e6c7ff18`。

**冻结状态**。Calibration 和 Validation 的 `ambiguous` 分别还差 6 和 8 条。另有 36 条候选待裁决、31 条历史记录待复核。冻结门禁按预期拒绝，活动索引检索和全量语义去重尚未验证。若穷尽候选后仍有缺口，可提交独立挑战样本方案供评审。建议预先定义题型与纳入规则，从固定语料中挑选存在至少两种可由不同锚点解释、且答案会随题面缺失限定而改变的问题。用事实组切分并核查与现有题库的语义重叠，再按单审核者规则裁决；这批样本须在查看任何阈值表现前确定。

**验证**。Knowledge Quality 5/5 PASS，KB Runtime 18/18 PASS，Repo Manifest PASS，`git diff --check` PASS。冻结未通过。活动索引检索与全量语义近重复检查未运行。

### 2026-12-03 Issue #2 完整候选审核与快照核验

#### P0 语料摘要

| 核验项 | 结果 |
| --- | --- |
| 活动索引历史记录 | revision `47969b3b71f84edbf1a882ce886f68e88536c19a`，摘要 `ba04fdff967080f0236fc967dc86c752ded693cc384aac155d30479883c66e14`，dirty=0。依据是初始信号报告保存的索引元数据。 |
| 云端重算 | 同一 revision 和相同的已提交 `tools/kb.py`。110 个文档或 claims 输入和 20 个生成 JSON 输入，全部与该 revision 的 Git blob 原始字节相同。结果为 `eb6a94e90ae444d2918fc672fb2be48b469b55618ff20abac02791c822c3cc25`。 |
| 路径和过滤 | 摘要路径为仓库相对 POSIX 路径。文档来自显式白名单和索引中的 Markdown 文章，并排除下划线目录及缓存；另外包含 claims。实际索引分块会去掉短段、重复段和特定 claims，但整文件仍进入摘要。生成数据入库扫描 `00-data/*.json`，摘要取 `index.json` 的 data 条目。云端两套生成数据清单完全相同。 |
| 算法和编码 | 每个输入按原始字节做 SHA-256，排序后用 UTF-8 拼接 `path sha256` 行，分隔符为 LF，末尾无换行，再做 SHA-256。文档内容和生成 JSON 入库使用 UTF-8-SIG 解码。原始字节哈希不做解码或换行转换；云端输入没有 UTF-8 BOM。 |
| 对照实验 | 全 LF 得到 `f751b98f75bd4a1c23d44be147614e7b0c3295786ff82df89bd7c6b84141af81`；全 CRLF 得到 `0f00a5bea503c91fae69a15407e509f19a7f3c50077fa7839873f4cb56aa5f74`；仅把文本输入转成 CRLF 得到 `158a3e2a250e52e124049565df438e97e0317c5d42d6f9ee0cfa051661ec75fd`；改用生成 JSON 的 glob 清单结果仍为 `eb6a94e9…`。 |

未找到原活动 SQLite。以上排除了云端工作树字节漂移、已提交构建器变更、所测试的统一换行转换和云端生成数据清单差异。**实际根因未确认**。还需原构建的逐路径输入清单，才能区分原侧输入字节或选集变化，与构建器、配置或序列化差异。Git 的 clean 状态不涵盖外部目录和被忽略的文件。构建器支持 `KB_ROOT` 和 `KB_KNOWLEDGE` 覆盖，旧环境是否使用过这些覆盖仍未知。

从原运行环境提供以下最小材料即可开始归因：

1. 原构建时的完整排序输入清单，逐行 `POSIX 相对路径 SHA-256(原始文件字节)`，保留重复项，附聚合摘要。若无构建时清单，可从原始构建工作树按原构建器导出，并标记为事后导出。
2. 从原活动 `kb.sqlite3` 只读导出 `index_meta` 全部键值，以及 `SELECT DISTINCT path, kind, content_hash FROM chunks ORDER BY path, kind, content_hash`。这可以核对实际产出的索引记录；因分块过滤和去重，该查询可能遗漏摘要覆盖的原始输入。若不便导出，可提供原活动 SQLite。无需模型权重。
3. 原构建器提交及 `KB_ROOT`、`KB_KNOWLEDGE` 是否使用默认路径；若使用外部目录，提供等价相对目录布局和其 `knowledge/index.json`。逐文件比对后，只需补交哈希不同或仅一侧存在的相关文件。

冻结门禁现要求所有计分记录具备完整干净的 Knowledge 快照，并使用同一组 revision 和语料 SHA-256。它识别当前逐题重审的快照，忽略已被取代的历史快照。两份来源保持各自摘要，在核验完成前混合账本无法冻结。

#### P1 审核与泄漏检查

原始 300 条 Benchmark 均有终态。补完此前 36 条候选及 31 条历史记录的逐题复核。旧审核时间仍登记为未知，本次证据与审核时间单独记录。账本维持单审核者 `reviewer-01`。本批采用 Git 语料，原索引检索未运行。独立源码锚点固定到 Mindustry v159.3 `58118440b981e4f96f75491ba776ca19e6c7ff18`；未增加 System 或 DP 裁决。保留历史冲突和本次发现的题面错误，例如 BENCH.0060 的 jump 参数顺序，以及 BENCH.0267 对液体过滤器的过度概括。

对完整候选池运行 canonical、精确题面和 Fact Group 跨 split 检查。语义筛查覆盖全部计分题的跨 split 配对，先按 NFKC、大小写和标点归一化比较题面，再人工检查高相似配对以及指令预算、指令指针、类默认值、方块成本等可能共享答案的事实组。BENCH.0018、.0043、.0189、.0198 以跨 split 重叠终态排除，保留原题和原 split。最终 16,758 个计分跨 split 配对中，92 个达到文本相似度 0.44 并接受复核，复核中未发现其他需要排除的重叠。文本筛查和人工复核是本轮审计方法，不能证明所有低文本相似度的语义重叠为零。

| Split | answerable | unsupported | ambiguous | out_of_scope | 有效总数 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Calibration | 81 | 31 | 14 | 0 | 126 |
| Validation | 100 | 22 | 11 | 0 | 133 |

终态另有同 split 重复或事实重叠 28 条、跨 split 排除 4 条、无效 9 条。原始题库、candidate pool 和其 split 分布保持原样。冻结仍缺 Calibration 6 条和 Validation 9 条歧义样本，并因计分证据来自不同语料摘要而受阻。

#### P2 独立歧义挑战集提案

- **版本与边界**。提议 `ambiguity-challenge-v1.0.0`，单独保存候选、账本与 Manifest，使用独立 ID。先确认唯一正式快照及其来源，再冻结题型、纳入标准和分配规则。保留独立 Benchmark、独立挑战集及合并验收统计。本轮仅提交方案。
- **构造与证据**。从正式语料中挑选题面省略关键变量后会产生不同答案的真实情形，例如明确区分输入状态、适用版本、运行模式和单位。每题至少提供两种合理解读、各自不同的可核验答案、同一正式快照内的精确证据锚点以及一条能消除歧义的澄清问题。缺证据、域外、漏选项和无效代码各自按其真实状态处理。源码和模拟证据可以附在独立字段。
- **事实组隔离**。题干、同义改写、对照题及其依赖的原子事实用同一个事实组标识。构造时即与原 300 题和挑战集两侧比对。将重叠项排除出新增计分集，固定剩余事实组的 split 后再由单审核者裁决。
- **验收**。挑战集须贡献至少 Calibration 6 条和 Validation 9 条核验合格的歧义题，同一事实组不因改写重复计数。与 Benchmark 合并后，每个 split 仍须至少 100 条有效记录、每类至少 20 条、单类最多 80%，域外另计。全部候选需要终态和可追溯证据。确认两个 split 无已知 canonical、事实组或语义泄漏，并在干净来源上通过冻结门禁。

#### 核验结果

Knowledge Quality 6/6 PASS，KB Runtime 18/18 PASS，Repo Manifest PASS，`git diff --check` PASS。冻结被混合快照门禁和歧义配额拒绝。原活动索引比对和检索为 SKIP，等待原环境材料。B2 未启动。

### 2026-12-03 B1 冻结验收

#### 正式快照与迁移

[原活动索引取证](https://github.com/EnernalIliary/Mlogent/issues/2#issuecomment-7366211274) 的 130 条路径、原始文件摘要及每路径 Chunk 数均在云端复现。固定版本为 `47969b3b71f84edbf1a882ce886f68e88536c19a`，构建器为该提交的 `tools/kb.py`（`kb-chunker-v2`）。通过 `git archive` 取原始 Git 文件。在第二份隔离输入中只将 `dsh-preset-mlog/README.md` 的最后一个 LF 改成 CRLF，即重现原文件 SHA-256 `ba268043…` 和原语料摘要 `ba04fdff…`；Git 文件 SHA-256 为 `7a389062…`，正式语料摘要为 `eb6a94e90ae444d2918fc672fb2be48b469b55618ff20abac02791c822c3cc25`。两套原始字节清单、完整摘要、取证引用和实际验证时间保存在 `knowledge_quality_snapshot_migration.json`。原索引、备份和回滚路径保留。

两套验证库均走实际构建器、Chunker 和结构化 JSON 摘要，使用隔离目录中的单维占位向量来验证正文、元数据和 FTS。两库均含 2,159 条 Chunk（1,857 文档、82 证据、220 结构化数据）。逐条比较 ID、路径、起止行、标题、正文和逻辑元数据，全部相等；逻辑 Chunk 指纹为 `b1c1f6447a2dcef2ea0fe1dbbbb73cd658de5854239dfd3b4a19d3e032c42cd0`。排除的是预期不同的来源原始字节哈希和向量。318 个 Sparse 查询（300 原题、15 挑战题和 3 个 DSH 控制查询）返回的逻辑结果没有差异，其中 307 个至少有一条命中。复核后当前账本的 364 个证据锚点均来自已索引路径，其所在文件在两份来源中的逻辑行一致。

迁移清单绑定 197 个原快照标签 ID 和审核账本摘要，保留全部历史摘要。其中 179 条通过迁移映射绑定正式快照，18 条已经有目标快照重审记录（含本轮发现的 8 条未入索引的引用，已逐条重审）。其余 62 条原已直接绑定正式快照。迁移只接受清单覆盖的记录和被验证的一对摘要，任何其他来源仍受混合快照门禁约束。

原活动 SQLite 未拷入云端，无法直接比较它的 Chunk 正文或 Dense/Hybrid。真实模型的云端 staging 尝试使用 Python 3.12.14、SQLite 3.53.1、FastEmbed 0.9.1、NumPy 2.3.5、ONNX Runtime 1.32.0 和配置模型 `BAAI/bge-small-zh-v1.5`，模型下载返回 HTTP 403，未生成可发布索引。等价性结论覆盖可验证的构建输入、证据、Chunk 和 Sparse 重放。

#### 本地只读原索引对照

在具备可用模型缓存的原环境中，从仓库目录运行。临时 staging 读固定 Git 文件，取证脚本以 SQLite 只读模式打开两份库。

```bash
revision=47969b3b71f84edbf1a882ce886f68e88536c19a
audit_dir=$(mktemp -d)
git clone --shared --no-checkout . "$audit_dir/input"
git -C "$audit_dir/input" -c core.autocrlf=false checkout --detach "$revision"
git archive "$revision" | tar -x -C "$audit_dir/input"
KB_DIR="$audit_dir/output" KB_MODELS="$PWD/out/_kbmodels" \
  python "$audit_dir/input/tools/kb.py" build
python tests/kbruntime/compare_quality_chunks.py \
  out/_kb/kb.sqlite3 "$audit_dir/output/staging/kb.sqlite3"
```

再用同一检索版本、模型和固定 query 分别查询两个目录。例如对下列命令中的 `KB_DIR` 分别使用 `$PWD/out/_kb` 和 `$audit_dir/output/staging`，并分别选择 `sparse`、`dense`、`hybrid`，比较 Top-5 的路径、行号、排名及得分。原始文件哈希变化属预期。建议同时比对 `初始化 DSH`、`处理器执行模型 accumulator` 和 `机械钻的耗水增益倍率是多少？`。

```bash
KB_DIR="$audit_dir/output/staging" KB_MODELS="$PWD/out/_kbmodels" KB_MODE=hybrid \
  python tools/kb.py search '处理器执行模型 accumulator' -k 5
```

#### 挑战集与计分

`ambiguity-challenge-v1.0.0` 独立保存审核记录。按机制族先固定 split，Calibration 使用地形、载荷、热量，Validation 使用战役、采矿、修理与力场。每题记录两种可落到不同答案的解读、精确行范围、适用版本和一个澄清问题。按原子事实核对与原 300 题及挑战集间的重叠，并对 4,605 个相关题面对作规范化筛查，人工复核相似题面及共享机制。未发现计分重叠。挑战集为定向覆盖，用于补足质量门禁的类别覆盖。

| Split | 原 Benchmark 可回答 / 证据不足 / 歧义 | 新增歧义 | 合计可回答 / 证据不足 / 歧义 | 有效总数 |
| --- | --- | ---: | --- | ---: |
| Calibration | 81 / 31 / 14 | 6 | 81 / 31 / 20 | 132 |
| Validation | 100 / 22 / 11 | 9 | 100 / 22 / 20 | 142 |

域外均为 0，最大单类分别约 61.4% 和 70.4%。两侧各达到有效样本和类别最低数量。保留自然 Benchmark 分布与挑战集分布。Validation 不用于调参或定向知识修补后的独立验收。

| 验证 | 实际结果 |
| --- | --- |
| Knowledge Quality | PASS，6/6 |
| KB Runtime | PASS，19/19，含新增换行回归 |
| 隔离 staging，实际 Chunker/结构化摘要/FTS | PASS，两个可核验的语料快照 |
| 隔离 staging，配置的真实模型 | FAIL，模型下载 HTTP 403 |
| 云端直接对照原活动 SQLite，Dense/Hybrid 重放 | SKIP，原库和模型不可用 |
| Repo Manifest、git diff --check、数据集实际冻结 | PASS |

本次冻结的是 B1 标签、挑战样本、迁移和证据清单。旧索引保持可回滚，实际向量索引的运行差异需在原环境按上述命令核验。B2 未启动。
