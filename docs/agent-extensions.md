# Cammate：向量 RAG、MCP、Seedream 实现与验收

更新：2026-12-01。本页是当前扩展能力说明，补充最初的 agent-verification.md。

后续整体检查已补强任务领取attempt_token、并发手动重试、恢复扫描条件重检、Redis租约比较删除、Lua延迟迁移、公开Agent入口统一和同步鉴权路由。当前完整回归87项通过，并完成专用Redis脚本实测。检查范围、修复证据与剩余限制见[代码审查与修复记录](agent-review-20261201.md)。

## 1. 已经跑通什么

真实规划模型与静态照片模型 → Agent 工具循环 → MCP stdio 知识/参考检索 → 用户确认方案 → SQLite 保存任务 → Redis 入队 → 独立 Worker → Seedream 云端生成 → 保存结果与任务状态。

这次使用合成海边人物示意图与测试参考图，没有上传私人照片。生成结果是JPEG、640×480、37890字节，已完整解码，并与数据库SHA-256核对一致。图像适配器会按输入几何归一化输出，因此640×480是落地结果尺寸，不是Seedream原始响应分辨率的声明。

| 能力 | 真实验收结果 | 边界 |
|---|---|---|
| Function Calling | 真实模型选择并调用四种业务工具 | 有轮数、次数和总超时预算 |
| 本地向量RAG | BAAI/bge-small-zh-v1.5，512维，实际构建与查询 | 默认3份资料40块，增量更新；小语料精确搜索，不是外部向量数据库 |
| MCP | 官方Python SDK，stdio握手、发现与工具调用成功 | 本机子进程，两个只读工具；没有部署远程MCP |
| 知识来源 | 返回source_id、片段与相似度，真实规划引用检索内容 | 不保证模型每条建议都正确，不是联网搜索 |
| 参考作品 | MCP查询测试库中已发布作品，方案使用真实post_id | 不让模型直接读任意文件/用户私有信息 |
| 云端出图 | Seedream 5.5真实返回图片，provider=seedream、implementation_status=ready | 一次功能成功，不是效果评测或吞吐压测 |
| 确认幂等 | 同一run重复确认只生成同一个job | 不承诺外部供应商端exactly-once计费 |
| 数据持久化 | 确认方案与强制云端标记先入库，再由独立Worker消费 | SQLite与Redis是两个系统，需要已有补偿/扫描机制 |

当前没有使用LangGraph、ANN向量索引或多机Agent集群。不要用这些名词代替已经实现的内容。

## 2. 业务流程图

```mermaid
flowchart TD
    A[上传照片与创作目标] --> B[FastAPI 鉴权和输入校验]
    B --> C[持久化对话和运行记录]
    C --> D[AgentRuntime领取并恢复上下文]
    D --> E[规划模型返回tool_calls]
    E --> F[工具白名单与Pydantic参数校验]
    F --> G[照片分析工具 真实视觉模型]
    F --> H[MCP客户端 启动固定stdio工具服务]
    H --> I[摄影知识 查询向量索引]
    H --> J[参考作品 查询已发布目录]
    G --> K[工具观察结果回传模型]
    I --> K
    J --> K
    K --> E
    E --> L[形成方案与待确认状态]
    L --> M[用户明确确认]
    M --> N[保存方案提示与require_cloud=true]
    N --> O[同源唯一约束 创建或复用job]
    O --> P[Redis就绪ZSet]
    P --> Q[独立Worker条件领取 心跳和租约]
    Q --> R[原图 参考图 已确认方案发送Seedream]
    R --> S{生成是否成功}
    S -->|有效图片| T[落地图片 保存元数据 标记success]
    S -->|永久失败| U[标记failed 展示原因]
    S -->|可重试失败| V[有限退避重试]
    V --> P
```

SSE展示Agent规划过程；图片任务通过job接口轮询。它们是两个状态机。MCP是工具通信协议，Redis管理任务调度，RAG提供检索资料，三者职责不同。

## 3. 向量RAG怎么工作

构建阶段由 `build_rag_index.py` 显式执行：读取多文档清单 → 校验稳定来源 → 按章节分块 → 对新增和变化片段进行本地嵌入 → 复用其余向量 → 检查资料指纹及索引代次 → SQLite 原子发布。默认模型为 BAAI/bge-small-zh-v1.5，512 维，模型已缓存时可以离线运行。

分块最大450字符、重叠60字符。当前默认3份文档、40块；原指南来源编号通过清单映射保留。语料改变后旧索引会被拒绝使用，需要运行增量构建。2026-12-07 的代码组织、维护规则及验收详见 [知识库升级说明](knowledge-base-upgrade.md)；本文其他历史验收记录保留当时范围。

查询阶段：查询文本也经过同一嵌入模型 → 与各块计算精确余弦相似度 → 按分数排序并过滤低分 → 返回最多5个片段、分数和来源 → 模型结合资料回答。vector模式失败会明确报错，不悄悄退回关键词结果冒充向量检索。

实际语义检查包含面部阴影、夜间拖影、食物偏黄、人物构图四个查询，均返回相关指南；这只是样例验证，不是完整准确率评估。小语料采用精确搜索便于复现；语料显著增大后再评估专用向量库、ANN、reranker与检索评估集。

## 4. MCP怎么接进Agent

tools.py提供业务工具，模型看到的是工具名称、用途与参数。业务层需要知识或参考作品时，McpToolClient创建固定模块的本地进程，使用官方SDK执行initialize、list_tools、call_tool。

服务端FastMCP只注册两个工具：

- search_photography_knowledge：查询向量RAG。
- search_reference_photos：只读查询已发布的参考作品。

参数、返回长度、工具名称、等待时间均受限制。模型不能选择可执行程序、模块名、任意SQL或用户身份。子进程环境不传递模型密钥；仍以同一系统用户运行，所以这不是操作系统级沙箱。

服务端运行前预热数值库与模型，工具中计算/SQLite操作交给anyio线程执行，减少阻塞stdio事件循环。客户端在运行结束的finally中关闭会话与子进程。MCP标准化工具调用，不会自动给项目补上权限与业务幂等。

## 5. Seedream怎么调用

确认方案保存require_cloud=true与creative_prompt，Worker恢复原图和已发布参考图后，把两张图及方案发送到火山方舟图片生成接口。规划/看图的密钥和出图密钥是不同配置。

配置支持COMMUNITY_IMAGE_*与ARK_IMAGE_*，前者非空时优先。请使用一组一致的配置，密钥只放私有py/.env.local。模型ID必须对应账号已开通模型，不能随意编写。

这次最初返回HTTP404、ModelNotOpen；账号开通后同源任务重试成功，实际落库模型为doubao-seedream-5-5-261028。GET模型列表可见不代表已经有生成权限。

HTTP成功还不够：适配器继续检查返回的图片数据、解码与几何。真实Agent请求若配置缺失或出图失败，任务失败，不能返回placeholder。显式demo保留本地预览，页面会标注其性质。

HTTP401/403、模型/请求错误等永久失败不会自动反复请求；429、网络/服务暂时异常受有限重试控制。超时不代表供应商一定没生成；没有供应商幂等支持时，不能承诺零重复调用或零重复计费。页面“重试创作任务”仅允许本人失败任务，且图片须仍在保留期。手动重试在短写事务中重新检查状态；每次Worker领取生成独立attempt_token，后续心跳、进度与完成写入必须携带它，避免租约恢复后旧执行者覆盖新执行者。

## 6. 本地运行与检查

以下命令在Cammate根目录执行；Windows可使用本次隔离环境.venv-agent，原系统Python依赖未被替换。

```powershell
# 首次构建会下载本地嵌入模型；之后工具服务使用缓存
.\.venv-agent\Scripts\python.exe py/scripts/build_rag_index.py

# 不打印密钥；检查配置存在与索引是否就绪
.\.venv-agent\Scripts\python.exe py/scripts/check_agent_setup.py

# 真正经MCP子进程调用向量检索与已发布参考查询，不调用付费模型
.\.venv-agent\Scripts\python.exe py/scripts/check_agent_extensions.py

# 先保证配置的Redis已启动，然后分两个终端执行
.\.venv-agent\Scripts\python.exe py/scripts/run_agent_server.py
.\.venv-agent\Scripts\python.exe py/scripts/run_creative_worker.py
```

网页入口http://127.0.0.1:8010/agent/ui。API和Worker必须使用同一业务数据库、文件目录和Redis配置。修改模型配置后应重启相关进程，避免沿用启动时读取的值。

compose.agent.yml包含Redis、API、Worker与共享数据卷配置，启动API前构建向量索引。本次验收是主机Python进程加真实Docker Redis；尚未完整构建API/Worker容器镜像，因此不宣称整套容器部署已经验收。

## 7. 文件阅读顺序

本机根目录：C:\Users\zixia\Desktop\第21届SRTP立项+人工智能场景识别与人像分析系统研究+G类+张惠湘+曲美霞+15266125512\Cammate。

1. `py/app/models/photo_agent.py`：输入、工具参数、方案类型。
2. `py/app/services/photo_agent/engine.py`：核心工具循环，先看模型结果如何变成工具调用。
3. `py/app/services/photo_agent/tools.py`：工具注册、校验、知识/参考桥接。
4. `py/app/services/photo_agent/mcp_client.py`、`mcp_server.py`：进程、协议、只读边界与关闭。
5. `py/app/services/photo_agent/knowledge.py`、`rag.py`：检索路由、嵌入与向量索引。
6. `py/app/services/photo_agent/service.py`：运行收尾与确认方案。
7. `py/app/services/community/jobs.py`、`worker.py`：落库、Redis排队、领取、心跳与重试。
8. `py/app/services/community/composition.py`、`py/providers/image_edit_provider.py`：双图和方案组装、真实图片请求。
9. `py/app/services/community/job_results.py`：结果文件和数据库元数据。
10. `py/app/web/agent.js`：SSE、历史轮次、任务查询和失败重试。

完整路径由上述根目录加文件路径组成。学习时一次只沿一条调用链，不需要同时啃完所有模块。

## 8. 面试描述与限制

能解释并复现代码后，可以描述：

> 基于FastAPI实现多模态摄影创作Agent，手写带白名单、参数验证与执行预算的工具循环；通过MCP stdio接入摄影知识和参考作品查询，使用FastEmbed、SQLite和余弦相似度实现带来源的本地向量RAG；方案确认后复用Redis异步任务链，调用Seedream生成图片，结合持久化、租约、有限重试及同源任务唯一约束处理任务恢复和重复提交。

不要写未经测量的性能提升，不把一次成功说成生产稳定性证明。语料规模小、缺少大规模检索评估、模型输出不完全可控、SQLite写并发与多机部署、外部出图超时的重复计费风险，都是目前可以客观讨论的限制。
