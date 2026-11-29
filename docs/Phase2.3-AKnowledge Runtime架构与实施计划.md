# Phase 2.3-A Knowledge Runtime 架构与实施计划

日期：2026-11-29

## 设计原则

1. **知识与代码分域**：知识检索服务只读已审阅的知识文章、版本化数据与证据；仓库实现检索独立运行，不把源代码候选混入知识 Top-K。
2. **一个核心**：`tools/kb.py` 是 SQLite 构建、Dense/FTS 检索和 MCP 服务核心；`knowledge/tools/kb.py` 只保留兼容入口，不再维护第二份实现。
3. **精确事实优先**：ID 和数值字段查询走 Git 管理 JSON，必须带版本、单位和来源；不精确就明确返回未知或歧义。
4. **范围先过滤**：kind、scope、version、domain、status 必须在 Dense 或 FTS 候选 Top-K 之前执行。
5. **先 staging 再发布**：每次构建独立于活动数据库；校验、备份与发布为明确步骤。Phase 2.3-A 不发布活动索引。
6. **可追溯**：每个 chunk 保留来源内容摘要和可审计元数据，索引记录 schema、模型、分块器、语料摘要及源码 revision。

## 组件边界

```text
MCP mlog_kb
  ├─ Structured Query ── knowledge/00-data/*.json (Git source of truth)
  ├─ Knowledge Runtime ─ tools/kb.py + staged SQLite (hybrid / sparse fallback)
  └─ Repository Index ── tools/repo_index.py (Python AST, isolated scope)
```

`tools/structured_query.py` 是指向 Git 管理的 `knowledge/tools/structured_query.py` 唯一实现的薄入口；`knowledge/tools/kb.py` 同样只是唯一 KB 核心的兼容包装。`kb_grep.py` 保留为无模型/旧索引时的轻量回退，不再是 MCP 唯一检索实现。

## 索引构建与发布

1. 更新文章后运行 `python knowledge/tools/build_index.py` 并检查 `--check`。
2. 运行 `python knowledge/tools/check_kb.py --root knowledge --all`；错误阻断，警告按报告登记。
3. 在临时路径构建 SQLite，核验 `integrity_check`、FTS/chunk 数量、`index_meta`、来源哈希与语料范围。
4. 在固定版本黄金题集上比较 dense、sparse、hybrid、可选 rerank 与 MCP 实际路径。
5. 由独立发布操作执行 staging→活动索引，保留 SQLite Backup API 快照；发布失败恢复快照。
6. 发布后按既有 `REBUILD.md` 做 dbstat、知识静态检查、索引一致性与 smoke/benchmark。回滚是恢复备份，不重新构建覆盖。

构建默认 staging 路径为 `out/_kb/staging/kb.sqlite3`；也可传 `--output <临时数据库>`。直接覆盖活动 DB 会被拒绝。索引保存 Git HEAD 与工作树 clean/dirty 标记；发布器拒绝 dirty staging，便于要求先提交可重建源码。测试始终设置隔离的 Scheduler DB 与临时 SQLite，不访问生产 Workflow DB。

## MCP 查询流程

`mlog_kb(query, k, version?, domain?, status?, rerank?)` 保持原必填 query 和 k 语义。查询先检查用户是否明确要求一个版本化实体字段；精确事实命中或明确未知后不做语义补猜。其他问题送入统一 KB 核心，优先 hybrid；本地 embedding 依赖不可用时明确报告实际 sparse 或 keyword 模式。元数据过滤在候选裁剪前完成。

结构化回复字段包括 `status`, `entity`, `field`, `value`, `unit`, `game_version`, `confidence`, `source`, `source_anchor`。知识命中包括 `path`, `document_id`, `domain`, `status`, `confidence`, `game_version`, `source`, `content_hash`。

## 仓库 Python 索引边界

最小实现仅对 Git 管理 Python 文件构造 AST 记录：模块路径、import、函数、类、方法、行号及静态可见调用。按查询检索符号并返回路径与行号。忽略测试/生成目录及 `out`。此索引是运行时内存构建，暂不写 SQLite，也不将源码向量加入知识库。Mindcode 与 mlog 没有 parser/AST，查询明确返回 unsupported 或普通文本结果，不声明代码语义索引已覆盖。

兼容入口盘点：CLI `tools/kb.py search --kind code` 与独立 `kb_search(kind="code")` 继续将请求路由到 `repo_index`；主 Mlogent `mlog_kb` 只接受 knowledge/all 作用域，不混用代码检索。`kb.search(..., kind="code")` 保留旧调用形式。

后续可持久化的 Repository Index schema 草案（本阶段未建库）：

```sql
files(path PRIMARY KEY, git_revision, content_sha256, language, parser, indexed_at)
modules(id PRIMARY KEY, file_path REFERENCES files(path), name, start_line, end_line)
symbols(id PRIMARY KEY, file_path REFERENCES files(path), module_id, kind,
        qualname, signature, docstring, start_line, end_line)
imports(id PRIMARY KEY, file_path REFERENCES files(path), module_id,
        imported_name, alias, start_line)
call_edges(caller_symbol_id, callee_name, file_path, line,
           resolution, PRIMARY KEY(caller_symbol_id,callee_name,file_path,line))
```

索引按 `git_revision + content_sha256 + parser` 增量失效。AST 能解析但目标无法静态解析的调用记录为 `resolution='unresolved'`；不补造 call edge。测试文件可单独 profile 开启，默认不混入产品源码结果。

## 金标与度量

`tests/kbruntime/golden_knowledge.jsonl` 是人工整理题集；题目标签是评测标注，不代表知识本身已被独立外部验证。另以结构化数据事实作为可验证集，不混算为语义文档检索命中。记录 Hit@1、Hit@6、P@6、R@6、MRR、无答案拒答率、错版本命中与知识域外命中。现有 26 题仅作为第一版回归集，不宣称代表真实线上分布。

## 迭代阶段

### A 已实施

- 语料 allowlist、索引元数据、chunk 内容摘要与 staging 输出。
- FTS scope pre-limit 修复。
- MCP hybrid 实际接线及旧模式回退。
- 版本化结构化数据查询与明确拒答。
- Python AST 仓库查询边界。
- 双入口 KB 实现合并为核心+兼容包装。
- SQLite Backup API 发布/恢复路径和临时测试。
- 26 题金标与度量脚本。

### 后续独立阶段

- 评审并发布新索引；检查线上 MCP embedding 库/模型路径与启动生命周期。
- 根据更大、由人工双审的查询集调优检索；对不匹配问题分析，而非只调全局分数。
- 增加数据表 schema/字段单位完整性门禁及引用表级验证。
- 如要支持 Mindcode/mlog 仓库检索，先选定语法 parser 与版本语义，再单独做语言索引，不把它混入本阶段 Python AST 交付。

## 风险与未证实项

- Dense 模型质量与可用性依赖本机缓存；缓存状态不等同于生产部署保证。
- SQLite WAL/Backup API 的目标文件系统行为需要部署环境实测；本阶段验证本机临时数据库，不覆盖所有网络盘。
- reranker 是可选项，黄金集结果可能显示其收益并不稳定；不可仅凭均值推断普遍提升。
- 元数据 `confidence`、来源版本和 evidence verdict 来自仓库现有 frontmatter/JSON；缺失字段保持 `U` 或空值。
- 本阶段没有发布新的 active DB，也没有迁移 Scheduler/Workflow 数据或改变调度策略。
