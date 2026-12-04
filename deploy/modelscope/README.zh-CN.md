# ModelScope MCP 分发草案

## 状态

本目录整理的是平台无关的候选资料，**不是已验证可直接提交的 ModelScope 原生配置包**。2026-12-04，本地 Agent 以只读方式核对了官方创建文档、当前登录态下的创建表单，以及一个现有 Hosted 服务详情页。

当前创建表单显示 GitHub 仓库、英文名称、中文名称、Owner、Visibility 和 Hosting type 字段。可见性只有 **Public**，没有观察到私有草稿选项。本轮没有提交表单，也没有创建草稿、服务或付费实例。现有 Hosted 服务详情页显示 Remote 和 Stdio 连接页签，其中 Remote 的传输类型标注为 Streamable HTTP。具体观察记录见 `verification.json`。

现在需要区分平台路径与 Mlogent 的实际集成状态：

- **Remote：** ModelScope 文档和 UI 均展示 Streamable HTTP 路径，但尚未测试 Mlogent Endpoint 是否被接受，也没有完成 OAuth/MCP 全链路验证。继续保留为未提交的候选方案。
- **Hosted：** 平台提供 Hosted 部署选项，但没有证据证明 Hosted adapter 能保留每位 Mlogent 用户的 OAuth subject、profile、ACL 和配额。继续 **BLOCKED**，不得使用维护者共享凭据。
- **Stdio：** 平台文档和 UI 均展示 STDIO 路径，但 Mlogent 尚未完成打包、提交或通过 ModelScope 运行。

官方仓库 `modelscope/modelscope-mcp-server` 链接到了 MCP Plaza 项目页，并记录该服务器自身的传输方式，但其 GitHub 描述已标记为 deprecated。它没有定义当前第三方发布表单或逐用户 OAuth 委托契约。官方 `modelscope/mcp-central` 仓库描述的是 MCP 服务集合，也不是发布表单或认证契约。来源与证据均记录在 `verification.json`。

## 已准备资料

`service-metadata.json` 保存中英文简介、现有项目图标与 GitHub 地址、公开 MCP Endpoint、OAuth discovery 地址以及 Reader 工具目录。该 JSON 使用仓库自有的草案格式，**不代表 ModelScope 已公开或接受这一字段格式**。

建议分类 `Developer Tools` / `开发者工具` 和 tags 仅是内容候选；已核对的创建表单没有显示分类或 tag 字段。仓库采用 MIT 许可（`LICENSE`）。图标使用选定的 Mindustry world-processor 图片，上游美术资源仍遵循其上游条款。

`remote-connection.json` 是 Mlogent 已有文档所用的通用远程 MCP 客户端配置，不含 Bearer Token 或 ModelScope 凭据。兼容的客户端应通过 Mlogent 的 OAuth 2.1 授权码流程、PKCE S256 和动态客户端注册取得用户自己的访问令牌。ModelScope 平台账号（若平台要求登录）与 Mlogent 上游用户授权是两套不同身份。

## 安装与连接

Remote 配置目前只是客户端级候选示例，不是已确认可由 ModelScope 导入的文件。不要通过只有 Public 可见性的创建表单提交它。只有在出现经明确授权的非公开测试路径后，才继续验证 Endpoint 连接和 Mlogent 逐用户 OAuth 流程。

从仓库克隆进行本地开发时，可运行 `python tools/mlog_mcp.py` 启动 stdio 服务，并按主 README 中的本地 MCP 客户端格式配置。Local stdio 不使用公开服务的 OAuth 或远程 ACL 边界，不能用来替代远程分发入口。

- MCP Endpoint：<https://mcp.iliary.life/mcp>
- OAuth issuer：<https://mcp.iliary.life>
- Protected Resource 元数据：<https://mcp.iliary.life/.well-known/oauth-protected-resource>
- Authorization Server 元数据：<https://mcp.iliary.life/.well-known/oauth-authorization-server>

Remote 对 Mlogent 仍然**未验证**。只有 Endpoint 被接受，并且 OAuth discovery、授权、Token/refresh、MCP initialize、tools/list 与只读 tools/call 全部通过端到端测试后，才能称为集成完成。若平台要求维护者 Token 或共享服务身份，不得使用该模式。

## Hosted 决策

**Hosted adapter：因逐用户 OAuth 委托契约尚未得到验证而 BLOCKED。** Mlogent HTTP 服务会将每个 OAuth access token 映射到对应用户及 ACL profile。全局 ModelScope 凭据或维护者 Token 会合并这些身份，并绕过 Mlogent 对不同用户实施的 ACL 与配额。本目录不包含 Hosted adapter 或共享凭据。

## Playground 源码阻塞

现有网站地址为 <https://mcp.iliary.life/>。Mlogent 项目源码仓库已明确为 <https://github.com/IliaryLS/Mlogent>。尚未确认的仅是线上 `/www/wwwroot/mlogent-site` 通用首页部署产物，究竟由该仓库中的哪个目录/构建目标生成，还是由其他位置单独维护。部署目录本身不是 Git checkout，不能直接反推出源码路径；目前检查的本地工作区以及 `IliaryLS/Mlogent`、`IliaryLS/Mlogent-Ops` 仓库中，尚未定位到权威的通用首页前端路径。

Mlogent 当前 checkout 有 OAuth/MCP 后端（`tools/mlog_oauth.py`、`tools/mlog_mcp_http_profiles.py`）和 MCP Apps 页面 `tools/mlogent/mcp/ui/`（`dashboard.html`、`signature.html`、`style.css`、`app.js`）。`apps.py` 将这些页面注册为 `ui://` 资源；`app.js` 通过 `parent.postMessage` 和 `ui/initialize` 与 MCP 客户端宿主通信。它们是 MCP Apps，不是通用网站页面源码，不能伪装成浏览器 Playground。OAuth 同意页由 `tools/mlog_oauth.py` 动态生成，也不是网站首页。找到权威首页源码路径前，无法安全地集成通用 Playground。本草案不会新建第二个网站，也不重复实现 MCP Apps。

## 后续步骤

1. 在出现非公开测试路径并获得明确授权前，Remote 候选配置保持未提交。
2. 先验证 ModelScope 是否接受 Mlogent Endpoint，并完成逐用户 OAuth/MCP 全链路测试，再将 Remote 标记为集成通过。
3. 除非有文档和测试证明逐用户身份委托能保留 Mlogent ACL 与配额，否则 Hosted 始终保持 BLOCKED。
4. 只有仍然需要 Stdio 分发时，才继续构建并运行 Mlogent STDIO 包；平台支持不等于服务验证通过。
5. 在已确认的 Mlogent 项目仓库中定位通用首页源码路径/构建目标（或确认它是否单独维护）后再实现 Playground，不得用 MCP Apps 或 OAuth 同意页替代。
6. 未经单独明确授权，不公开发布、不创建付费 Hosted 实例，也不修改生产服务。

## 连接与权限说明

- 优先使用支持 MCP OAuth discovery 并能打开 Mlogent 登录/授权页的 ModelScope Remote 客户端。不要要求用户把长期 Bearer Token 粘贴进 Playground 或发布表单。
- Metadata 中的 Reader 工具目录只是快照；运行时 `tools/list` 和 Mlogent access token 对应的 profile 才是权威结果。隐藏工具不是安全边界，服务端对每次调用仍会执行 ACL、限流和资源调度。
- ModelScope 自身服务使用的账号与 Token 不会授权访问 Mlogent。
