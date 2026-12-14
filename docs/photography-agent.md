# Cammate：Python 后端与摄影 Agent

更新：2026-12-01。本文描述当前代码，而不是尚未实现的愿望清单。

## 1. 项目做什么

用户登录后上传照片、描述创作目标，摄影 Agent 按需分析照片、检索摄影指南与平台参考作品，提出可审核的融合方案。用户明确确认后，后端创建原有创作任务，通过 Redis 队列和 Worker 执行，支持查询结果、重试与取消。

保留原有 Android、图像分析、社区、修图和后台任务模块；新增独立网页演示入口与轻量 API 启动入口。网页用于直接展示完整业务，不要求先构建 Android。

**能力边界**：真实Agent确认后将原图、参考图与确认方案传给Seedream图片服务。方案文字作为生成提示，不保证模型逐条精确执行。真实模式缺少配置、模型未开通或生成失败均明确失败；只有显式离线演示和原有非强制云端调用可返回标记为placeholder的本地预览。最新验收与扩展阅读见[扩展说明](agent-extensions.md)。

## 2. 完整链路

```mermaid
flowchart TD
    U[登录用户 上传照片与目标] --> A[FastAPI 身份与图片校验]
    A --> S[SQLite 持久化 conversation 与 queued run]
    S --> R[有界 AgentRuntime 领取运行]
    R --> H[恢复完整历史轮次]
    H --> M[兼容 Chat Completions 模型调用]
    M --> C{最终回答还是工具请求}
    C -->|工具请求| V[工具白名单 Pydantic 参数与预算校验]
    V --> T[照片分析 真实参考 本地知识 方案]
    T --> O[tool_call_id 对应观察结果]
    O --> M
    C -->|回答| P[保存回答 轨迹 上下文和方案]
    R --> E[持久化事件]
    E --> SSE[SSE 展示与断线回放]
    P --> F[用户明确确认]
    F --> L[最新方案检查与确认占位]
    L --> J[创建或复用同源 creative job]
    J --> Q[原 Redis ZSet 延迟队列]
    Q --> W[原 Worker 心跳 租约 重试 取消]
    W --> I[结果文件与SQLite元数据]
```

注意这里有两个异步层：AgentRuntime 的 asyncio Task 运行模型和工具循环；创作 Worker 执行原来的图片任务。它们不是同一个状态机，也不是把所有操作都塞到 Redis。

## 3. 文件组织与阅读顺序

本机仓库根目录：

`C:\Users\zixia\Desktop\第21届SRTP立项+人工智能场景识别与人像分析系统研究+G类+张惠湘+曲美霞+15266125512\Cammate`

| 顺序 | 文件 | 职责 |
|---|---|---|
| 1 | `py/app/models/photo_agent.py` | 请求、响应、工具参数、确认边界 |
| 2 | `py/app/api/routes/photo_agent.py` | HTTP、认证、SSE、网页静态文件、任务查询 |
| 3 | `py/app/services/photo_agent/client.py` | 凭证隔离、HTTP 超时、响应体限长、模型协议解析 |
| 3a | `py/app/services/photo_agent/vision.py` | 静态照片多模态分析、JSON输出与PhotoAnalysis校验 |
| 4 | `py/app/services/photo_agent/engine.py` | 不依赖 FastAPI 路由的工具循环 |
| 5 | `py/app/services/photo_agent/tools.py` | Registry、参数模型、照片/参考/方案/知识工具 |
| 6 | `py/app/services/photo_agent/knowledge.py` | 检索入口；vector模式调用rag.py，lexical用于离线演示 |
| 6a | `py/app/services/photo_agent/rag.py` | FastEmbed嵌入、SQLite向量索引、来源与余弦检索 |
| 6b | `py/app/services/photo_agent/mcp_client.py`、`mcp_server.py` | 官方MCP SDK的stdio客户端与只读工具服务 |
| 7 | `py/app/services/photo_agent/conversations.py` | 所有权、幂等入队、领取、租约、历史、事件与恢复 |
| 8 | `py/app/services/photo_agent/store.py` | 旧单轮接口存储、运行投影、确认占位 |
| 9 | `py/app/services/photo_agent/service.py` | 执行编排、错误转换、用户确认接入 |
| 10 | `py/app/services/photo_agent/runtime.py` | 固定协程 Worker、监测取消、心跳与关停 |
| 11 | `py/app/services/photo_agent/schema.py` | 兼容旧库的增量表与索引 |
| 12 | `py/app/web/agent.html`、`agent.js`、`agent.css` | 演示页面，安全文本渲染与进度重连 |
| 13 | `py/app/services/community/jobs.py`、`worker.py` | 原有任务创建与后台执行 |

`agent_app.py` 是轻量后端入口；原 `main.py` 也注册了相同 Agent 路由和运行管理器。Agent的静态照片分析使用独立视觉模型路径，不套用原实时相机的稳定性判断。原实时摄影与本地视觉检测模块继续保留。

## 4. 本地启动：真实配置模式

从 Cammate 根目录操作，沿用已安装依赖的 Python 环境。首次环境安装用 `py/requirements.txt`；建议 Python 3.12，当前回归也在本机 Python 3.13 验证。

配置参考 `py/.env.agent.example`，将所需项加入私有 `py/.env.local`。不要覆盖已有私有配置。

- 规划模型：`PHOTO_AGENT_API_URL`、`PHOTO_AGENT_API_KEY`、`PHOTO_AGENT_MODEL`，要求 HTTPS、兼容 Chat Completions 的 function calling。
- 视觉分析：沿用 `ARK_CHAT_API_URL`、`ARK_API_KEY`、`ARK_MODEL`。
- 图片融合：独立的 `COMMUNITY_IMAGE_*` 配置，不能把视觉模型的密钥自动转发给其他厂商。
- Redis：`CREATIVE_REDIS_URL`；生产部署保持 `APP_ENV=production`、`CREATIVE_EMBEDDED_WORKER=false`，独立运行创作 Worker。
- DB：为原项目使用相同 `APP_DB_PATH`；希望独立演示可使用新的数据库路径。

```powershell
python py/scripts/check_agent_setup.py --check-redis
python py/scripts/run_agent_server.py
```

另开终端启动原创作 Worker（必须使用同一份环境配置与数据库）：

```powershell
python py/scripts/run_creative_worker.py
```

访问 `http://127.0.0.1:8010/agent/ui`，注册或登录、选择照片、发送目标、查看步骤、确认方案、等待任务结果。

诊断命令不输出密钥，也不发付费模型请求。模型配置有效不等于网络、模型权限和真实生成已验收。

## 5. 无密钥的离线演示

```powershell
python py/scripts/run_agent_server.py --demo
```

同样打开 `/agent/ui`，注册一个演示账号，上传照片并提交目标。

此模式使用独立的 `runs/agent-demo/` 数据库、文件目录与内存创作队列；模型工具请求由 `demo.py` 中的固定程序产生，图片分析只读取尺寸，页面有明确提示。确认后复用原 Worker，结果是带 placeholder 标记的本地预览。不调用真实模型，也不能用它证明模型智能效果。

离线模式用于复现工程链路；真实模式仍使用 `client.py` 调用模型。两种模式不混淆。

## 6. Docker 启动

`compose.agent.yml` 编排 API、独立创作 Worker、Redis；共享应用数据卷，Redis 使用 AOF。默认仅将 API 绑定到本机 8010，Redis 不发布主机端口。

```powershell
docker compose --env-file py/.env.local -f compose.agent.yml up --build
```

配置文件必须有需要的变量；Compose 只导入明确列出的模型与图片配置项。首次构建会安装视觉依赖，体积较大。API 完成建表和启动后，Worker 才启动，避免两个服务首次并发迁移。

本次真实联调已使用Docker运行独立Redis容器，API和Worker在主机Python进程中运行。Compose配置解析通过；尚未验证API/Worker镜像的完整构建。详细结果见agent-verification.md。

## 7. HTTP 契约

所有业务数据接口都使用原 `require_user` 认证，用户 ID 来自后端会话。

| 方法与路径 | 用途 |
|---|---|
| POST `/agent/conversations` | 新建对话，title |
| GET `/agent/conversations` | 最近30个本人对话 |
| GET `/agent/conversations/{id}` | 最近50轮摘要与最新运行 |
| POST `/agent/conversations/{id}/messages` | 接收 goal、可选 image_base64、place_tag、request_id；202 返回运行 |
| GET `/agent/runs/{id}` | 状态、方案、工具轨迹、关联 job |
| GET `/agent/runs/{id}/events` | SSE；支持 after 或 Last-Event-ID |
| POST `/agent/runs/{id}/cancel` | 取消排队、运行或未确认方案 |
| POST `/agent/runs/{id}/confirm` | 只接受 confirmed:true，不接受客户端替换参考图 |
| GET `/agent/jobs/{id}` | 查询原创作任务 |
| POST `/agent/jobs/{id}/cancel` | 取消原创作任务 |
| POST `/agent/runs` | 单轮便捷入口；返回202，自动创建对话并进入同一个持久化后台运行队列 |

请求示例：

```json
{"goal":"分析人像并给出海边方案","image_base64":"真实图片Base64","place_tag":"海边","request_id":"client-request-0001"}
```

继续对话可省略图片；照片输入15分钟过期后需重新上传。同一 request_id 的相同正文复用运行，不同正文返回409。发送新消息会使旧方案失去可确认资格。

## 8. 数据设计

### photo_agent_conversations

`id` 对话ID；`user_id` 所有者；`title` 标题；`image_base64` 短期照片；`image_expires_at` 照片到期时间；`latest_run_id` 最新轮次；`created_at/updated_at` 时间。

### photo_agent_runs

沿用 `id/user_id/status/goal/image_base64/trace_json/plan_json/message/error_code/confirmed_job_id/expires_at/created_at/updated_at`。

新增 `conversation_id`、`request_id`、`input_hash`、`history_json`、`claim_token`、`lease_expires_at`、`place_tag`。

- `(conversation_id,request_id)` 唯一索引防重复提交。
- 同一对话只允许一个 queued/running/confirming 的运行，由部分唯一索引兜底。
- `history_json` 保存这一轮完整协议消息，不是整段历史重复存储；公开接口不返回原始历史或推理字段。
- `claim_token` 是执行者凭据，和运行状态一起作为更新条件，拒绝取消/回收后迟到的结果。

### photo_agent_events

自增 `id`、`run_id`、`event_type`、`data_json`、`created_at`。事件ID用于断线回放，索引 `(run_id,id)`。

### 原有 community_creative_jobs

`agent_run_id` 唯一索引保证一次确认最多对应一个同源创作任务。运行记录与任务链接写入之间发生中断时，可以按该字段找回任务。

迁移为增加表/列/索引，反复执行 `ensure_db()` 保留原数据。照片到期后在恢复扫描和访问时清除，不宣称到期瞬间完成物理删除。历史与事件目前保留在本地数据库，需要运维侧定期归档或清理；大规模部署应增加保留期限。

## 9. 关键设计与失败处理

### 工具调用协议

模型返回名称、JSON参数和调用ID；Registry 根据白名单查执行函数，Pydantic 再校验。程序执行后，以 role=tool、对应 tool_call_id 把观察结果交回模型。工具本身不由模型直接运行。未知工具不会通过字符串反射执行。

当前工具：analyze_photo、search_references、search_photography_knowledge、propose_creation_plan。没有创建任务工具，确认属于独立的用户接口。

### 上下文

恢复最近6个成功轮次，总计最多48000字符；按整轮裁剪，避免拆散 assistant/tool 消息对应关系。失败/取消轮次不进入后续模型历史。本轮图片必须重新分析、参考必须重新查询，历史中的旧资料不自动成为当前可执行授权。大图不反复放入规划 messages，视觉工具承担照片输入。

### 有界执行与恢复

默认2个 Agent 协程 Worker，数据库全局最多32个待执行/运行任务，每用户最多2个；5轮模型调用、8次工具调用、总70秒、单工具30秒。模型HTTP分项超时20秒，再加25秒单次调用墙钟预算，响应体上限256KB。

领取时更新状态和token，租约120秒，每5秒续租；每个Worker周期扫描过期运行。中断的Agent运行标为failed，明确让用户重试，不自动重放可能收费的模型调用。排队任务持久化后可在重启继续领取。创作 job 的重试/租约继续由原任务系统管理。

多进程时每个进程各有2个协程Worker，总执行并发随进程数增加；SQLite与唯一索引保证同一运行领取和同一对话写入边界，不代表整个系统具有全局2并发上限。

### SSE

事件包括 queued/run_started/model_started/tool_started/tool_finished/answer/plan_ready/error/done。标准 text/event-stream 格式，每个事件有空行分隔；每15秒无业务事件时可发送注释心跳。断开事件连接不会取消后台运行，用户主动取消使用独立接口。

这是业务进度流，不是逐Token输出。页面用fetch携带Authorization，缓冲不完整UTF-8和事件帧，断线后从最后事件ID继续读取；失败后仍可重新打开对话恢复状态。

### 确认与幂等

确认前检查所有者、最新方案、有效期。确认占位将状态改为confirming，防止新轮次与确认穿插。创建任务成功后关联job；重复确认按唯一agent_run_id找回任务。旧方案、伪造参考ID、跨用户访问不能绕过后端检查。

### 知识检索

真实配置采用本地Markdown分块、FastEmbed中文嵌入、SQLite向量存储和精确余弦检索，返回source_id、文本片段与分数供模型引用。通过官方MCP SDK的stdio协议提供知识和已发布参考作品两个只读工具。离线演示保留词法检索/local工具调用。没有使用外部向量数据库、ANN索引或LangGraph，也没有联网抓取参考图。首次运行须先构建索引，详见[扩展说明](agent-extensions.md)。

### 异常与取消

限流、模型配置缺失、循环预算、超时分别记录错误码；公开消息不直接泄露服务端异常和凭证。运行取消由DB状态使迟到事件/结果更新失效，监测协程取消正在等待的执行任务。已发送到外部服务的请求不保证可撤销费用；同步检测线程不能被asyncio强行杀掉，但其迟到结果不能覆盖已终止运行。

## 10. 验收与面试材料

执行：

```powershell
$env:PYTHONPATH = (Resolve-Path py).Path
python -m unittest discover -s py/tests -p 'test_*.py' -v
```

新增用例覆盖多轮、整轮裁剪、跨用户隔离、提交幂等、容量、并发领取、过期租约、迟到结果、取消、SSE回放、确认边界与本地检索；原有任务恢复、图像输入、元数据与资源清理回归保留。

GitHub Actions配置提供同一套离线回归入口。真实规划模型、静态视觉模型、MCP向量检索、Redis、独立Worker与Seedream云端出图已串联通过功能联调。账号最初返回ModelNotOpen，开通后同源任务重试成功，图片可解码且与数据库摘要一致。API/Worker容器镜像尚未完整构建。实际验收范围见agent-verification.md及agent-extensions.md。

面试可讲：

> 将摄影分析、参考检索和方案生成组织为有预算的工具调用循环，使用Pydantic和工具白名单控制执行；以SQLite持久化多轮上下文与运行事件，通过SSE展示进度并支持重连；将方案确认与异步创作分离，复用Redis队列和Worker，以请求幂等、同源任务唯一约束和租约恢复处理重复请求与中断。

只有真实完成并理解后再据此填写个人负责范围；不添加未测量的吞吐量、延迟提升或模型准确率数字。

设计取舍：SQLite易复现但不适合跨主机共享写入；本地知识检索简单可解释但语义召回有限；平台参考有真实归属但不是互联网检索；确定性离线演示便于检查工程链路但不能证明模型效果。后续扩容优先根据实际负载迁移数据库与执行队列，而不是先堆框架。


## 11. 真实联调后的模型协议约束

`vision.py`将静态照片缩放并编码为JPEG，发送图文输入；模型以JSON对象返回主体、构图、光线、建议与不确定性，再经Pydantic校验。`client.py`对DeepSeek显式设置thinking disabled，视觉调用附带response_format=json_object。JSON模式不代替字段校验，也不保证事实正确。其他兼容供应商不会收到DeepSeek专属thinking扩展。

页面每轮都有历史详情入口，可以在后续问答完成后找回之前的方案和创作job。历史详情不提供绕过确认边界的入口。
