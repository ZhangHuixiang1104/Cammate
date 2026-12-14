# Cammate 代码导航

这份文档说明代码放在哪里、各层负责什么，以及从哪条调用链开始阅读。运行方式见 [README](README.md)。

摄影创作 Agent 新增模块位于 `py/app/services/photo_agent/`，HTTP 入口为 `py/app/api/routes/photo_agent.py`，数据结构为 `py/app/models/photo_agent.py`。完整调用链、工具与确认边界见 [Agent 说明](docs/photography-agent.md)。

## 1. 总体目录

```text
Cammate/
├── py/
│   ├── app/
│   │   ├── main.py                  FastAPI 入口与应用生命周期
│   │   ├── api/                     HTTP 路由与登录依赖
│   │   ├── core/                    配置、SQLite 初始化与连接
│   │   ├── models/                  请求、响应的数据结构
│   │   ├── services/
│   │   │   ├── community_service.py 社区服务的兼容入口
│   │   │   ├── community/           按职责拆分的社区与创作业务
│   │   │   ├── creative_queue.py    Redis 队列操作
│   │   │   ├── creative_storage.py  创作结果文件存储
│   │   │   └── analyze_service.py   场景/模型结果的 NDJSON 响应编排
│   │   └── vision/                  本地场景、主体与姿态识别
│   ├── providers/
│   │   ├── external_provider.py     云端视觉请求、重试、限流冷却和客户端生命周期
│   │   ├── vision/                  提示词、云端结果解析与建议策略
│   │   └── image_edit_provider.py   图片编辑供应商适配
│   ├── scripts/                     API、worker、恢复、清理与导入命令
│   └── tests/                       离线业务与 HTTP 回归
├── kotlin/app/src/main/java/com/liveaicapture/mvp/
│   ├── camera/                      相机帧与照片读写/编解码
│   ├── data/                        页面状态、会话和设置持久化
│   ├── network/                     HTTP 客户端、响应解析与传输模型
│   ├── ui/
│   │   ├── MainViewModel.kt         页面状态和生命周期编排
│   │   ├── community/               社区传输模型到页面模型的转换
│   │   ├── preview/                 预览坐标、插值和移动提示计算
│   │   ├── support/                 用户错误文案与请求 ID 提取
│   │   ├── components/              共用 Compose 组件
│   │   └── *Screen.kt               页面展示和事件绑定
│   └── tts/                         语音播报
└── kotlin/app/src/test/              JVM 回归测试
```

## 2. 社区业务现在放在哪里

以下文件均位于 `py/app/services/community/`。

| 文件 | 职责 | 典型入口 |
| --- | --- | --- |
| `posts.py` | 发布、查询、点赞、评论、删帖与作品映射 | `publish_direct_post`、`list_feed`、`delete_post` |
| `recommendations.py` | 推荐候选、回退和评分 | `recommendations` |
| `moderation.py` | 举报与审核 | `report_post`、`moderate_report` |
| `remake.py` | 复拍指导、姿态分析 | `remake_guide`、`remake_analyze` |
| `media.py` | 输入图片校验、JPEG 转换、上传路径与参考图读取 | `_prepare_jpeg_bytes`、`_load_reference_image_meta` |
| `rendering.py` | 主体提取、布局、阴影和本地图片融合 | `_build_compose_input`、`_build_cocreate_input` |
| `composition.py` | 云端编辑调用与本地预览回退 | `_compose_core`、`_cocreate_core` |
| `jobs.py` | 用户任务创建、查询、重试、取消和运维查询 | `create_compose_job`、`get_creative_job` |
| `worker.py` | 入队、线程启动、后台执行、超时和故障恢复 | `_job_worker_loop`、`_process_creative_job` |
| `job_store.py` | 数据库领取、任务心跳、进度、取消终态和事件记录 | `_claim_next_creative_job`、`_touch_job_heartbeat` |
| `job_results.py` | 结果登记、读取、存储失败补偿和过期清理 | `_mark_job_success`、`cleanup_expired_creative_objects` |
| `job_policy.py` | 重试间隔、优先级、租约/心跳/超时常量 | `_compute_retry_delay_sec` |
| `resources.py` | 共享 Redis 队列与对象存储实例 | `_REDIS_QUEUE`、`_OBJECT_STORAGE` |
| `common.py` | 社区文本标准化、数值转换和通用校验 | `_normalize_caption`、`_ensure_post_exists` |

`community_service.py` 只显式导出公开服务。HTTP 路由、启动入口和运维脚本仍可通过它调用，不需要了解内部拆分。
包内以下划线开头的函数属于内部实现。新的业务代码应优先使用公开入口，不应依赖其它模块的内部细节。

## 3. 创作任务调用链

```mermaid
flowchart TD
    A[Android CommunityApiClient] --> B[api/routes/community.py]
    B --> C[community_service 公开入口]
    C --> D[jobs 创建 SQLite 任务]
    D --> E[worker 入队]
    E --> F[creative_queue Redis 就绪/延迟队列]
    F --> G[worker 工作线程领取任务]
    G --> H[job_store 条件更新领取]
    H --> I[worker 执行并维护心跳/取消/超时]
    I --> J[composition 编排]
    J --> K[rendering 本地合成]
    J --> L[image_edit_provider 云端编辑]
    J --> M[job_results 保存结果并更新状态]
    M --> N[creative_storage 文件存储]
    C --> O[jobs 查询状态和结果]
    O --> A
```

职责边界：

- Redis 负责排队、延迟和 worker/租约相关信息；SQLite 保存任务状态、请求输入、结果位置和任务事件。
- 排到任务不等于获得数据库处理权；数据库条件更新仍负责避免多个 worker 同时领取成功。
- 线程决定由谁执行，心跳/租约帮助发现失联处理者，取消/超时决定何时停止；这些机制相互配合。
- 结果保存失败时由结果模块执行补偿，不能把失败登记成成功。
- 查询结果需要检查任务归属，前端提交的任务编号不能作为授权依据。
- 同步 `/community/compose` 和 `/community/cocreate/compose` 仍返回 410；异步任务接口保持原有行为。

## 4. 看图建议调用链

```text
api/routes/analyze.py
  → 图片输入校验
  → analyze_service.event_stream / _event_stream
  → 本地场景识别
  → external_provider.ExternalProvider.analyze
      → providers/vision/prompts.py：构建初次与重试提示词
      → HTTP 请求、超时、重试、限流冷却
      → providers/vision/response_parser.py：提取正文与转换事件
      → providers/vision/tip_policy.py：历史建议、相似度与无效移动检查
  → NDJSON scene / strategy / ui / param / error / done 事件
  → Android AnalyzeApiClient
  → ViewModel 更新页面状态
```

提示词和响应解析不负责发送网络请求；供应商适配器负责 HTTP 和运行状态。场景识别仍在 `app/vision` 中，和云端文本解析分开。

## 5. Android 端分工

| 文件 | 职责 |
| --- | --- |
| `network/CommunityApiClient.kt` | 请求参数、URL、认证头和 HTTP 调用 |
| `network/CommunityModels.kt` | 社区 HTTP 传输模型 |
| `network/CommunityResponseParser.kt` | JSON 到传输模型的解析与默认值 |
| `ui/community/CommunityMappings.kt` | 传输模型到页面模型、图片地址拼接、删帖后清理页面引用 |
| `camera/PhotoMedia.kt` | 读取相册、EXIF 方向、JPEG 编码、图片宽高比、写入相册 |
| `ui/preview/PreviewGeometry.kt` | 预览坐标与移动提示的纯计算 |
| `ui/support/UiErrorMessages.kt` | 用户可读的错误文案与请求 ID |
| `ui/MainViewModel.kt` | 协调会话、页面状态和异步任务生命周期 |

照片工具不持有页面状态；宽高比读取失败时，由调用方提供原有回退值。
ViewModel 仍负责跨页面编排，本次没有更换状态管理方案或重写页面行为。

## 6. 修改时的边界

- 改接口字段：检查 Python `models/schemas.py`、Android `CommunityModels.kt` 和响应解析器。
- 改排队顺序/重试：检查 `creative_queue.py`、`job_policy.py`、`worker.py`；注意数据库与 Redis 不是一个事务。
- 改图片生成：从 `composition.py` 开始，按需要进入本地 `rendering.py` 或云端图片编辑适配器。
- 改任务状态/补偿：检查 `job_store.py`、`job_results.py` 及相应回归测试。
- 改看图提示词：进入 `providers/vision/prompts.py`，不要改 worker 或 HTTP 路由。
- 配置、模型、运行数据库、上传文件和历史证据不属于可随意删除的代码。

本次仅移除仓库内无调用的两个同步合成服务包装函数，以及 Android 照片编码函数中 `return` 后不可达的旧实现；其余清理主要是重复/无用导入。

## 7. 检查方式

在仓库根目录，使用已经安装依赖的 Python：

```powershell
$env:PYTHONPATH = "$PWD/py"
python -m unittest discover -s py/tests -p 'test_*.py' -v
python -m compileall -q py/app py/providers py/scripts py/tests
```

Android 在 `kotlin/` 目录：

```powershell
.\gradlew.bat :app:testDebugUnitTest :app:assembleDebug --console=plain
```

Windows 的 Android 构建工具会检查项目路径，含中文的目录可能被拒绝。可把 Android 项目复制到英文路径验证，并通过 `ANDROID_HOME` 指定本机 SDK。
离线回归使用测试数据库、模型替身和模拟上游响应；不能代替真机或真实云端验收。


## 摄影 Agent 与网页入口

- `py/app/agent_app.py`：轻量API；`py/scripts/run_agent_server.py`：启动与显式离线演示。
- `py/app/services/photo_agent/engine.py`：工具循环；`client.py`：模型通信；`tools.py`：工具注册与执行。
- `conversations.py`：持久化、上下文、事件、租约；`runtime.py`：有界协程Worker；`store.py`：确认及运行视图。
- `knowledge.py`、`rag.py`：词法/向量检索路由和兼容入口。
- `knowledge_manifest.json`、`photography_guide.md`、`knowledge_docs/`：多文档清单、稳定来源映射与资料。
- `knowledge_corpus.py`、`embeddings.py`：统一来源解析、分块和本地嵌入模型。
- `rag_index.py`、`rag_store.py`：片段增量编码、精确余弦检索、SQLite 快照与原子发布。详见 [知识库升级说明](docs/knowledge-base-upgrade.md)。
- `mcp_client.py`、`mcp_server.py`、`reference_catalog.py`：真实MCP stdio协议和已发布作品只读查询。
- `py/scripts/build_rag_index.py`、`check_agent_extensions.py`：索引构建与无付费模型调用的MCP/向量诊断。
- `py/app/web/`：演示页面；`py/tests/test_agent_workflow.py`：新增链路回归。
- 完整设计与学习顺序见 `docs/photography-agent.md`。


## 产品优化版 1.1

图片变体、Agent 工作台、服务端创作记录、资料持久化和 Android 功能拆分见 [1.1 更新与代码导航](docs/product-release-1.1.md)。
# 1.5 新增导航

- 实时推理调度：`py/app/vision/runtime.py`；取消与阻塞任务收尾：`py/app/core/async_tasks.py`。
- 图片轮次与归属：`py/app/services/photo_agent/attachments.py`。
- 地点与路线：`py/app/services/photo_agent/places.py`；网页 `location.js`、`view-places.js`。
- 轻量作品查询：`py/app/services/community/creation_details.py`；安卓 `ui/features/creation/`。
- 拍摄节奏：安卓 `camera/LiveGuidancePolicy.kt`、`FrameStability.kt`；定位 `ui/features/location/LocationAccess.kt`。
- 升级细节与边界：`docs/release-1.5.md`。真实检索验证脚本：`py/scripts/verify_studio_live.py`。

