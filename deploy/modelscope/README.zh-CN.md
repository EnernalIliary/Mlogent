# ModelScope MCP 分发草案

## 状态

本目录整理了后续创建 ModelScope MCP Plaza 草稿所需的通用资料，**不是已验证
可直接导入的平台原生配置包**。2026-12-04，当前 Cloud 环境访问 ModelScope
官方创建页面时被网络代理以 HTTP 403 拒绝，因此尚未核实平台现在支持的第三方
连接类型、创建表单字段和上游 OAuth 行为。请勿根据猜测创建或发布服务。

官方仓库 `modelscope/modelscope-mcp-server` 链接到了 MCP Plaza 项目页，并记录
该服务器自身可通过本地 `stdio` 和 HTTP 运行；但该仓库的 GitHub 描述目前标记为
deprecated。它没有说明当前第三方发布表单，也没有说明 Hosted adapter 能否为每位
上游用户保留独立 OAuth 身份。官方 `modelscope/mcp-central` 仓库描述的是 MCP 服务
集合，不是发布表单或认证契约。来源及核验结果见 `verification.json`。

## 已准备资料

`service-metadata.json` 保存中英文简介、现有项目图标与 GitHub 地址、公开 MCP
Endpoint、OAuth discovery 地址以及 Reader 工具目录。该 JSON 使用仓库自有的草案
格式，**不代表 ModelScope 已公开或接受这一字段格式**。

`remote-connection.json` 是 Mlogent 已有文档所用的通用远程 MCP 客户端配置，不含
Bearer Token 或 ModelScope 凭据。兼容的客户端应通过 Mlogent 的 OAuth 2.1 授权码
流程、PKCE S256 和动态客户端注册取得用户自己的访问令牌。ModelScope 平台账号
（若平台要求登录）与 Mlogent 上游用户授权是两套不同身份。

## 安装与连接

远程 Remote 候选不需要用户本地安装软件。在 MCP 客户端配置中加入
`remote-connection.json` 的内容，连接服务，并在提示时完成 Mlogent OAuth 登录和
授权。ModelScope 的导入入口与表单字段尚未核实，因此此配置仅是客户端级示例，不能
声称是 ModelScope 已确认可导入的文件。

从仓库克隆进行本地开发时，可运行 `python tools/mlog_mcp.py` 启动 stdio 服务，并按
主 README 中的本地 MCP 客户端格式配置。Local stdio 不使用公开服务的 OAuth 或远程
ACL 边界，不能用来替代远程分发入口。

- MCP Endpoint：<https://mcp.iliary.life/mcp>
- OAuth issuer：<https://mcp.iliary.life>
- Protected Resource 元数据：<https://mcp.iliary.life/.well-known/oauth-protected-resource>
- Authorization Server 元数据：<https://mcp.iliary.life/.well-known/oauth-authorization-server>

Remote 是**待平台核实的候选方案**：必须确认当前创建页接受第三方 Streamable HTTP
地址，并由客户端针对每位用户启动 Endpoint 的 OAuth 流程。若平台要求维护者
Token 或共享服务身份，不得使用该模式。

## Hosted 决策

**Hosted adapter：因每用户 OAuth 委托契约尚未核实而 BLOCKED。** Mlogent HTTP
服务会将每个 OAuth access token 映射到对应用户及 ACL profile。全局 ModelScope
凭据或维护者 Token 会合并这些身份，并绕过 Mlogent 对不同用户实施的 ACL 与限流。
本目录不包含 Hosted adapter 或共享凭据。

## Playground 源码阻塞

现有网站地址为 <https://mcp.iliary.life/>。Mlogent 当前 checkout 有 OAuth/MCP 后端
（`tools/mlog_oauth.py`、`tools/mlog_mcp_http_profiles.py`）和 MCP Apps 页面
`tools/mlogent/mcp/ui/`（`dashboard.html`、`signature.html`、`style.css`、`app.js`）。
`apps.py` 将这些页面注册为 `ui://` 资源；`app.js` 通过 `parent.postMessage` 和
`ui/initialize` 与 MCP 客户端宿主通信。它们是 MCP Apps，不是通用网站页面源码，不能
伪装成浏览器 Playground。OAuth 同意页由 `tools/mlog_oauth.py` 动态生成，也不是网站
首页。当前 checkout 没有首页路由或通用网页入口（如 `index.html`、前端构建配置等）。
相关公开仓库 `IliaryLS/Mlogent-Ops` 只有部署和运维文件，没有网站前端源码。当前
Cloud 环境访问线上网站被代理以 HTTP 403 拒绝。拿到实际首页源码路径前，无法安全地
把通用 Playground 集成进去。本草案不会新建第二个网站，也不重复实现 MCP Apps。

## 获得核验依据后创建平台草稿

1. 查看当前 MCP Plaza 创建页，将支持的服务方式、Endpoint 字段、OAuth/PKCE 行为、
   Token 处理方式及平台账号与上游用户的身份关系记录到 `verification.json`。
2. 将 `service-metadata.json` 映射到页面真实字段。只有平台能逐用户启动现有 Mlogent
   OAuth 授权时，才采用 Remote。
3. 若页面只有共享服务凭据的 Hosted 执行模式，Hosted 继续标记为 BLOCKED，不填写
   任何密钥。
4. 使用现有图标：
   <https://raw.githubusercontent.com/IliaryLS/Mlogent/main/docs/assets/mlogent-icon.png>；
   GitHub：<https://github.com/IliaryLS/Mlogent>。
5. 只保存草稿。本仓库任务不包含登录维护者账号、公开发布、创建线上服务、付费部署
   或修改生产环境。

## 连接与权限说明

- 优先使用支持 MCP OAuth discovery 并能打开 Mlogent 登录/授权页的 ModelScope
  Remote 客户端。不要要求用户把长期 Bearer Token 粘贴进 Playground 或发布表单。
- Metadata 中的 Reader 工具目录只是快照；运行时 `tools/list` 和 Mlogent access
  token 对应的 profile 才是权威结果。隐藏工具不是安全边界，服务端对每次调用仍会
  执行 ACL、限流和资源调度。
- ModelScope 自身服务使用的账号与 Token 不会授权访问 Mlogent。
