# Phase 2.3-A 知识库现状审计报告

日期：2026-11-29
范围：Knowledge Runtime、Git 管理语料、检索 MCP、精确数据查询与构建发布边界。

## 审计结论

知识库存在两种不同任务：知识条目检索与仓库实现检索。原索引把大量 Python 实现混入知识语料，而 `mlog_kb` 入口此前只走 `kb_grep` 关键词检索。现已把知识语料收敛到 Git 管理的 `knowledge/index.json` 文章、明确列出的契约文档、结构化 `00-data` 摘要与证据记录；Python 实现查询由独立 AST 仓库索引提供。Mindcode 与 mlog 目前没有语言解析器，不能声称有符号级检索。

## 语料盘点

刷新后的目录索引列出 95 篇可见 Markdown 文章、8 个域、13 个数据目录表条目（合计 1,126 条目录统计）、54 个可见证据文件。隐藏目录（例如 `_report`、`_scripts`、`__pycache__`）从文章与证据清单中排除。构建 allowlist 当前读取 109 个 Markdown（1,564,979 bytes：知识文章、精选契约与技术文档）及 1 个 claims JSONL（50,817 bytes）；不直接把原始 JSON 逐行当普通文本，而将 `00-data` 下 20 个 JSON（852,621 bytes）转换成 data 摘要；claims 按有效记录逐条建立 evidence chunk。

按 `git ls-files '*.py'` 盘点当前 HEAD：353 个跟踪 Python 文件（4,093,073 bytes），其中 `tools/` 196 个 / 2,836,951 bytes、`tests/` 78 个 / 1,015,829 bytes、其他路径 79 个 / 240,293 bytes。它们全部排除在 Knowledge Corpus 外；Git-tracked Python 源可由独立 Repository Index 检索。Allowlist 文件之间没有发现 SHA-256 完全相同的重复源文件。20 个 JSON 均可解析；当前 95 篇可见文章的 frontmatter 均通过静态门禁。静态检查 329 条 warning、0 error；其中 87 个 `en_titles.json` 翻译记录无 `id/src/ver`，它是名称对照表而非版本化游戏数值表，不能把该 schema 警告解释成 87 条游戏事实损坏。

旧活动 SQLite 索引（本轮只读，87,420,928 bytes）：17,433 chunks、17,433 FTS 行，293 个 distinct path；其中 15,242 个 `code` chunk 来自 156 个 Python 路径（含 1 个测试路径），220 个 `data` chunk 来自 20 个路径，1,971 个 `doc` chunk 来自 117 个路径。向量 blob 为 2,048 bytes（512 维 float32）。对 chunk 正文精确分组没有重复正文。此 DB 没有新 schema 的 `index_meta`、元数据 JSON 或内容哈希列，因此不能作为可复现的权威发布产物。本轮没有覆盖或迁移它。

本机模型缓存（仅做容量盘点）：`bge-small-zh-v1.5` ONNX cache 约 95.2 MB；`bge-reranker-base` 约 1,129.6 MB；另有约 252.1 MB 的 multilingual MiniLM 缓存。当前默认 embedding 名称是 `BAAI/bge-small-zh-v1.5`，实际模型别名取决于本地 fastembed cache 映射；这不是模型质量或部署机器缓存完整性的证明。Python 3.11 与 3.12 的依赖目录分别约 164.5 MB / 161.5 MB。

代码与知识分离后，知识构建不扫描 `tools/*.py` 或 `tests/*.py`。`--kind code` 使用仓库独立的 Python AST 查询实现，支持函数/类/导入及静态可见调用定位；对 Mindcode/mlog 的语法树能力明确为未实现。

## 检索与 MCP 审计

- Dense 路径先按知识/版本/域/状态筛选，再做向量 Top-K。
- 旧 FTS 路径是在全库排名并截断后再过滤 scope，导致范围外文档占用候选名额。本轮改为 SQL 先 join scope ID 再排序和 LIMIT，并加入回归测试。
- `mlog_kb` 现在先尝试精确结构化查询；非精确问题调用同一 `tools/kb.py` 核心，能够使用本地 Dense+FTS 混合检索；缺模型或依赖时报告并回退到 sparse/关键词检索。初次真实 HTTP 测试发现服务进程默认只导入 `tools/`，放在 `knowledge/tools/` 的结构化模块不会被发现；已增加 `tools/structured_query.py` 薄入口转发到唯一核心，并用真实 HTTP JSON-RPC 测试验证。
- MCP 可选过滤项 `version`、`domain`、`status` 与 `rerank` 为向后兼容的新增参数。
- 旧活动索引仍是旧 schema，所以本轮 MCP 在当前环境使用它时只能兼容读取并根据实际可用能力检索；新 schema 只在临时目录验证，未发布。

## 版本化精确数值

新增结构化查询直接读取 `knowledge/00-data/*.json`，返回数据表字段、游戏版本、单位、来源文件和 source anchor。示例：原版 duo 的空间射程返回 160 world units，来源为 `knowledge/00-data/turrets.json#id=duo`，对应 `v160.7`；8 world units = 1 tile。若实体、字段或版本无法精确匹配，返回 `unknown` / `ambiguous`，不以向量相似度补猜。对完整方块表中的精确不存在 ID，返回 `not_found`。

## 一致性与发布状态

构建默认输出 `out/_kb/staging/kb.sqlite3`，记录 schema、分块器、模型、维度、语料摘要、源码 revision 和工作树 clean/dirty 状态；不允许直接写活动 `out/_kb/kb.sqlite3`。发布脚本校验 schema、FTS 数量、来源信息与无 code 污染，并拒绝 dirty source staging；发布前用 SQLite Backup API 留存回滚副本，再写入目标，异常时恢复。最终过滤后的语料评测构建为 2,159 chunks / 130 indexed paths / 20 data summary paths，语料 SHA-256 为 `ba04fdff967080f0236fc967dc86c752ded693cc384aac155d30479883c66e14`。发布与回滚副本将在本轮收口步骤中验证。

## 本轮验证

- Knowledge Runtime 隔离测试：18 项通过。
- 既有 `kb_grep` / MCP 兼容：15 项通过。
- 包测试：14 项通过。
- MCP HTTP 全套：61 项通过。
- `check_kb.py --root knowledge --all`：errors=0，warnings=329。警告为既有来源格式、数字出处标记、反例章节密度及数据表字段完整性提示，本轮未为追求零警告批量改写知识正文。
- 首次 `build_index.py --check` 发现旧索引漏列 M11，并过期记录 en_titles 与 evidence bench 字节/行数。已通过生成器更新索引；最终 `--check` 结果见质量报告。

## 遗留限制

1. 新 SQLite staging build 和黄金集最终矩阵尚需确认结果；质量报告将写入实测数值。
2. 根目录当前活动索引仍是旧 schema、混有实现代码，须另行评审后才能发布新索引。
3. “领域+版本”的查询质量取决于来源元数据完整度；未标版本的文档不应伪装成已验证版本。
4. Python AST 是静态索引，不执行代码，也无法可靠解析动态导入、运行时反射或生成代码。
5. 既有 Scheduler DB 中曾因一次早期测试留下 knowledge resource 的公平轮转时间戳。租约已释放；本轮没有删除或改写该状态，也没有修改 Scheduler 逻辑。
