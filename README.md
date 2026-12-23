<div align="center">

# Cammate

**从“这张照片怎么拍”到可确认、可执行、可追踪的摄影创作方案**

Android · Kotlin / Compose · Python / FastAPI · Agent Loop · RAG · MCP · Redis

[界面预览](#界面预览) · [Agent 流程](#agent-业务流程) · [工程亮点](#工程亮点) · [在线体验](#在线体验) · [实测结果](#实测工程亮点) · [本地运行](#快速体验) · [代码导航](#代码导航)

</div>

## 项目介绍

Cammate 是一个面向手机摄影的多模态应用，将拍摄指导、照片咨询、参考方案、创作出图与作品记录串成完整体验。Android 客户端提供相机和社区交互，Python 后端负责模型接入、摄影 Agent、知识检索及异步图片任务，并提供可独立使用的 Agent 网页工作台。

用户可以直接提出摄影问题，也可以上传照片，让助手分析画面、查询摄影知识或参考信息，再形成拍摄建议与创作方案。**咨询与图片生成分开：Agent 先给出方案，用户确认后才提交云端出图任务**，结果可以在创作记录中继续查看和管理。

| 产品入口 | 可以完成什么 |
| --- | --- |
| AI 辅助拍摄 | 实时取景、场景判断、拍摄建议及变焦、曝光、定时等相机交互 |
| 摄影助手 | 纯文字或照片咨询、多轮追问、工具查询、结构化方案与执行进度 |
| 拍摄参考 | 浏览参考、上传私有图片、获取机位与拍摄方案，并进入相机使用 |
| 创作与记录 | 虚拟打卡、双人共创、确认后后台出图、查看状态与作品、删除记录 |
| 摄影社区 | 图文作品浏览、详情与作品交流入口，衔接参考和创作场景 |

## 在线体验

**2026-12-23 已验收公网HTTPS、浏览器实际登录、未登录拦截与安卓包下载。**

| 入口 | 地址与账号 |
|---|---|
| 摄影助手网页版 | [打开摄影助手](https://49.232.157.127/agent/login) |
| 消费者演示账号 | `hr.demo@cammate.example` |
| 演示密码 | `Demo2026!123` |
| Android安装包 | [下载Cammate测试版](https://49.232.157.127/downloads/Cammate-latest.apk) |
| 拍摄参考网页 | [打开拍摄参考](https://49.232.157.127/references/ui) |

可以先不上传照片，直接询问人像拍法，再查看参考或准备创作方案。网页侧重摄影助手、参考与创作记录；实时相机和完整社区请使用安卓App。云端出图需要另行确认，普通咨询不会直接提交生成任务。

公开的仅为受限演示账号，不包含管理权限或模型凭据。API仍检查身份与资源归属，详见[登录与访问控制](docs/web-authentication.md)及[网页与安卓功能对照](docs/web-feature-availability.md)。在线服务、APK与源码分别发布，不保证每个模块属于同一发布版本。

## 实测工程亮点

| 问题 | 实现与验证结果 |
|---|---|
| 问法变化后知识来源不易命中 | 多文档来源编号、BGE向量检索与MCP知识工具；80问同集对照，**Top3来源命中82.5%→96.25%，提升13.75个百分点** |
| 历史会话读取扫描与排序开销 | 隔离副本检查执行计划并补联合索引；2万会话/20万运行记录，固定60请求/s、两轮对照，**HTTP P95 33.67→17.74ms，下降47.3%** |
| 资料更新重复编码 | 无变更重建**复用40/40向量，编码数为0**；索引发布失败保留旧版本 |
| 任务取消、中断与进度恢复 | 持久化运行与事件、执行令牌和游标续读；本轮**52项定向回归通过**，另做64轮真实模型运行 |

以上测试于2026-12-22在冻结源码的隔离副本完成。检索命中、接口性能和模型回答质量分别统计；候选索引验证不代表演示库已上线该优化。[测试方法、样本范围与完整结果](docs/engineering-evaluation-20261222.md)。

## 界面预览

<table>
  <tr>
    <th>AI 辅助拍摄</th>
    <th>摄影助手</th>
    <th>可执行的拍摄方案</th>
  </tr>
  <tr>
    <td><img src="docs/screenshots/camera.png" width="260" alt="相机取景、场景判断与拍摄指导"></td>
    <td><img src="docs/screenshots/assistant.png" width="260" alt="无需上传照片也可提问的摄影助手"></td>
    <td><img src="docs/screenshots/reference-plan.png" width="260" alt="机位、构图和姿态建议"></td>
  </tr>
</table>

以上来自 Android UI 验证环境的实际页面截图，使用隔离示例数据。相机图为较早的界面验证版本，后两图为后续助手与参考功能版本；示例文案与评分不作为模型效果指标。[素材说明](docs/screenshots/README.md)

## Agent 业务流程

### 一条从咨询到作品的完整路径

```mermaid
flowchart TD
    U[文字问题 / 可选照片] --> API[API鉴权与参数校验]
    API --> DB[(SQLite持久化会话与运行)]
    DB --> R[Agent Runtime领取运行]
    R --> S[准备上下文与工具]
    S --> E[自实现的有界Agent Loop]
    E --> L[请求云端模型]
    L --> D{模型返回}
    D -->|工具调用| T[工具注册表 参数与权限校验]
    T --> K[照片分析 / 摄影知识 / 参考与地点等工具]
    K --> H[记录步骤与工具结果 更新上下文]
    H --> E
    D -->|直接回答| A[保存回答与运行结果]
    D -->|创作方案| P[等待用户确认]
    P --> C[检查最新方案与重复确认]
    C --> J[(持久化创作任务)]
    J --> Q[Redis排队]
    Q --> W[创作Worker 条件领取]
    W --> G[云端生成 图片与结果持久化]
    G --> V[创作记录与作品预览]
    DB -.持久化事件.-> SSE[SSE进度与断线恢复]
    A -.-> SSE
    P -.-> SSE
```

Agent 咨询与创作任务有各自的状态和执行器：前者管理模型与工具循环，后者管理可能耗时更长的云端出图。两条链路通过用户确认及任务关联衔接，避免一次普通咨询直接触发付费生成。

### 知识检索与 MCP 如何参与

```mermaid
flowchart LR
    A[模型请求摄影知识工具] --> B[工具注册表]
    B --> C{传输配置}
    C -->|local| D[知识检索函数]
    C -->|MCP stdio| E[MCP Client]
    E --> F[本地子进程 MCP Server]
    F --> D
    D --> G{检索配置}
    G -->|lexical| H[章节词法检索]
    G -->|vector| I[问题编码与余弦排序]
    H --> J[片段 文档标题 稳定来源编号]
    I --> J
    J --> K[工具结果追加到模型上下文]
```

知识库由显式清单管理多份 Markdown；向量模式使用本地嵌入模型与 SQLite 索引，当前采用精确余弦检索。MCP 将受控只读工具以标准协议提供给 Agent，当前实现为本地 stdio 子进程。详情见 [知识库维护](docs/knowledge-base-upgrade.md) 和 [工具扩展说明](docs/agent-extensions.md)。

## 工程亮点

### 1. Agent 执行可控，而非只封装一次聊天接口

自己实现模型请求、工具调用、工具结果回填与最终回答的完整循环。注册表统一维护工具声明和执行入口，Pydantic 校验参数；循环次数、工具调用次数、整体耗时与单工具耗时分别设限。模型输出格式问题仅在明确条件下有限修正，工具资源在退出时统一清理。

阅读：[engine.py](py/app/services/photo_agent/engine.py) · [tools.py](py/app/services/photo_agent/tools.py) · [service.py](py/app/services/photo_agent/service.py)

### 2. 多轮会话、后台执行与 SSE 进度分离

API 提交后持久化会话和运行，由 Runtime 的异步 Worker 领取处理。运行事件写入数据库；前端通过独立 SSE 连接读取进度，刷新或重连后可按事件游标继续读取。取消、超时与完成都通过状态及领取令牌约束写入，避免过期执行者覆盖较新的状态。

阅读：[API 路由](py/app/api/routes/photo_agent.py) · [runtime.py](py/app/services/photo_agent/runtime.py) · [conversations.py](py/app/services/photo_agent/conversations.py)

### 3. 多文档 RAG 的增量更新与来源追溯

将文档、章节来源与片段标识分开管理，检索结果携带稳定来源信息。内容变化只重新编码受影响片段；编码在发布事务之外完成，完成校验后原子发布索引。资料指纹与索引代次检查用于避免读取过期资料或并发构建覆盖新索引，词法与向量检索使用同一套资料解析规则。

阅读：[资料清单](py/app/services/photo_agent/knowledge_manifest.json) · [语料解析](py/app/services/photo_agent/knowledge_corpus.py) · [索引构建与查询](py/app/services/photo_agent/rag_index.py) · [MCP Client](py/app/services/photo_agent/mcp_client.py)

### 4. Redis 调度与数据库状态共同保证任务可恢复

创作任务正文、状态、下次尝试时间和执行令牌保存在 SQLite；Redis 的就绪 ZSet、延迟 ZSet 与分数 Hash 负责调度。Worker 先取任务标识，再用数据库条件更新领取；延迟队列迁移使用 Lua，长任务维护心跳与租约，数据库扫描为队列遗漏和中断恢复提供补充路径。

Agent 咨询中断和创作任务重试采用不同策略；不能把所有超时任务直接重放。对云端生成结果不确定的情况保留检查点与待核查状态，避免盲目重复提交付费请求。

阅读：[creative_queue.py](py/app/services/creative_queue.py) · [创作 Worker](py/app/services/community/worker.py) · [生成恢复](py/app/services/community/generation_recovery.py)

### 5. 用户确认、数据归属与外部调用边界

方案确认检查用户归属、最新运行与已有任务；重复确认复用关联任务。定位能力由用户主动触发，地图凭据仅保存在服务端。模型规划、图片分析与云端出图使用分别配置的服务；真实模式要求真实云端出图成功，离线演示有明确标记，不把本地预览混为云端结果。

阅读：[确认与业务服务](py/app/services/photo_agent/service.py) · [方案存储](py/app/services/photo_agent/store.py) · [配置模板](py/.env.agent.example)

## 技术架构

```mermaid
flowchart TB
    A[Android Kotlin / Compose / CameraX] --> API[FastAPI API与鉴权]
    B[Agent网页工作台] --> API
    API --> D[(SQLite 会话 事件 创作任务)]
    API --> R[asyncio Agent Runtime]
    R --> E[Agent Loop + 工具注册表]
    E --> L[云端规划 / 多模态模型]
    E --> M[MCP / 本地工具]
    M --> K[多文档RAG / 参考 / 地点能力]
    API --> Q[(Redis 就绪与延迟队列)]
    Q --> W[独立创作Worker]
    W --> G[云端图片生成服务]
    W --> D
    W --> F[文件与结果存储]
```

| 层次 | 采用的技术与职责 |
| --- | --- |
| Android | Kotlin、Jetpack Compose、CameraX；相机、社区、参考、创作记录与助手入口 |
| API 与校验 | Python 3.12、FastAPI、Pydantic；鉴权、请求模型、文件与业务接口 |
| Agent | 自实现 Agent Loop、Function Calling、工具注册表、多轮上下文、取消与超时 |
| 知识与工具 | MCP Python SDK、stdio、FastEmbed、本地嵌入模型、NumPy、SQLite 向量索引 |
| 异步任务 | asyncio、创作 Worker、Redis ZSet / Hash / TTL / Lua、执行令牌与心跳 |
| 实时进度 | SSE 事件流、持久化事件与游标续读；相机指导另有独立接口链路 |
| 模型与生成 | 可配置的云端模型 API、独立视觉服务、Seedream 图片生成适配 |
| 交付与验证 | Docker Compose、API / Redis / Worker 分进程、Python 回归测试、Android UI 验证 |

## 快速体验

### 本地离线演示

环境：Python 3.12。以下以 Windows PowerShell 为例，在仓库根目录执行：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r py/requirements.txt
.\.venv\Scripts\python.exe py/scripts/run_agent_server.py --demo
```

打开 http://127.0.0.1:8010/agent/ui 。演示模式使用独立数据目录、确定性模型替身和带标记的本地预览，不调用付费云模型；首次依赖安装仍需要下载软件包。

### 真实 Agent 与出图

将 [配置模板](py/.env.agent.example) 中需要的配置合并到私有的 `py/.env.local`，分别设置规划、视觉和图片生成服务。不要直接覆盖已有配置。

```powershell
# 向量检索首次需要下载或准备本地嵌入模型
.\.venv\Scripts\python.exe py/scripts/build_rag_index.py
.\.venv\Scripts\python.exe py/scripts/check_agent_setup.py --check-redis
.\.venv\Scripts\python.exe py/scripts/run_agent_server.py
```

生产式容器编排见 [compose.agent.yml](compose.agent.yml)，包含 Redis、API 与创作 Worker，共享持久化数据卷。独立 Worker、反向代理、离线模型缓存和 Android 服务地址设置见 [开发运行指南](docs/development-guide.md) 及 [Agent 接入说明](docs/photography-agent.md)。

Android Studio 打开 `kotlin/`；环境为 JDK 21、Android SDK Platform 36，按指南配置服务地址后构建客户端。真实云端调用需要相应服务开通与额度，仓库不分发密钥、登录会话或用户上传文件。

## 验证与评测

此前公开发布的历史验证记录为 **237项Python离线回归**，见[发布验证](docs/agent-verification.md)；本轮52项定向回归另行记录，不与历史数字重复累加。

| 验证层 | 关注的行为 | 入口 |
| --- | --- | --- |
| Agent 执行 | 工具调用、参数校验、确认、超时、取消与状态写入 | [Agent 测试](py/tests/test_photo_agent.py) · [工作流回归](py/tests/test_agent_workflow.py) |
| MCP 与 RAG | 协议调用、语料来源、增量更新、索引发布与查询一致性 | [MCP 测试](py/tests/test_agent_mcp.py) · [知识库升级测试](py/tests/test_knowledge_upgrade.py) |
| 创作任务 | 云端必需模式、异常恢复、结果持久化与重复处理边界 | [云端生成测试](py/tests/test_cloud_generation.py) · [真实模式约束](py/tests/test_cloud_required_job.py) |
| 知识检索 | 固定问题集的 Top-3 章节命中检查 | [检索回归脚本](py/scripts/evaluate_agent_knowledge.py) |

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s py/tests -p "test_*.py"
.\.venv\Scripts\python.exe py/scripts/evaluate_agent_knowledge.py
```

回归测试、固定检索题与真实模型评测分别记录；隔离测试通过不等同于生产并发容量或开放问题的回答准确率。验证方法见 [Agent 验证说明](docs/agent-verification.md)。

## 代码导航

```text
kotlin/                          Android应用
py/app/
  api/routes/photo_agent.py      咨询、确认、取消与事件接口
  services/photo_agent/
    runtime.py                  后台领取与执行生命周期
    service.py                  上下文准备、确认及结果落库
    engine.py                   模型与工具循环
    tools.py                    工具声明、校验与调度
    conversations.py            会话、运行及事件持久化
    knowledge_corpus.py          多文档解析与稳定来源
    rag_index.py                增量编码、索引发布与检索
    mcp_client.py / mcp_server.py 受控工具的协议调用
  services/creative_queue.py     Redis任务调度
  services/community/           创作任务、Worker与结果管理
  web/                          Agent网页工作台
py/scripts/                     启动、索引构建、诊断与评测
py/tests/                       自动化回归
docs/                           业务设计、运行与版本说明
```

推荐阅读顺序：**API 创建运行 → Runtime 领取 → Service 准备 → Engine 调用模型与工具 → 会话事件落库 → SSE 展示 → 确认方案 → Redis / Worker 出图**。

## 深入阅读

- [代码地图](CODE_MAP.md)：模块职责与主要调用链。
- [摄影 Agent 接入与学习说明](docs/photography-agent.md)：接口、状态机、执行边界与运行方式。
- [RAG、MCP 与出图扩展](docs/agent-extensions.md)：工具传输及外部服务配置。
- [多文档知识库维护](docs/knowledge-base-upgrade.md)：来源编号、增量更新与索引发布。
- [开发运行指南](docs/development-guide.md)：原有环境、客户端、配置与排查说明。

本项目将产品交互与可追踪的执行链结合：回答有上下文，工具有边界，方案需确认，任务有状态，结果能回看。
