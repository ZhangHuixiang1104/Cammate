# Cammate Agent：整体检查、修复与剩余限制

日期：2026-12-01。目标：确认代码能否支撑四天Agent学习、项目演示和实习面试，并修复本轮发现的具体问题。

## 1. 结论

修复后，项目可以作为学习和面试讲解的统一代码基线：具备真实模型调用、手写Agent Loop、多模态、工具注册、多轮历史、SSE、本地向量RAG、MCP、用户确认与Redis异步出图闭环。

它是功能完整的小型AI应用，适合解释关键工程设计。并不因为实现了多个名词，就具备大规模生产、高可用部署或完整检索评测能力。四天要求是能解释、定位、修改核心部分和复现失败，不承诺四天精通整个行业技术栈。

本轮覆盖Python Agent与其依赖链：HTTP/鉴权、数据库迁移、状态与租约、工具循环、RAG/MCP、Redis队列、图片Worker、静态网页入口、配置/CI/容器定义。没有把Android端、所有视觉算法或Java项目当作本轮完整代码审计对象。

## 2. 检查与验证依据

- 重新运行检查前的79项测试：全部通过。
- 在临时数据库中额外构造交错执行，复现旧执行者写回、并发重试覆盖和旧同步入口取消不传播的问题。
- 修复后完整87项测试通过，包括新增8项针对性测试。
- 测试隔离已补强：视觉依赖使用替身，并禁止回归过程中自动安装。一次导入检查意外触发的新增pi-heif已撤回，随后在无该包、禁自动安装的环境中87项测试再次通过。
- 独立Docker Redis、专用键前缀实测：Lua迁移到期任务、未来任务不被提升、旧token不能删除新租约、当前token可以删除自己的租约、就绪任务弹出。
- 之前真实验收已通过：实际规划与看图模型、MCP向量/参考工具、用户确认、Redis/独立Worker、Seedream真实出图，图片可解码并与摘要匹配。
- 本轮修复没有再次付费生成图片：沿用已有真实出图证据，用模型/图片服务替身验证修改后的控制逻辑。不能把替身回归说成新增的云端出图验收。

测试覆盖不同层次：功能成功、所有权/输入、状态转换、并发交错、真实中间件。测试数量本身不等于所有风险已经消失。

## 3. 已发现并修复的问题

### A. 旧图片执行者可能覆盖新执行者：高优先级

**修改文件：** [job_store.py](../py/app/services/community/job_store.py)、[job_results.py](../py/app/services/community/job_results.py)、[worker.py](../py/app/services/community/worker.py)、[database.py](../py/app/core/database.py)。

原来领取后的心跳、进度和完成更新主要检查job_id和running状态。A暂停导致租约过期，任务被恢复并由B领取后，状态又是running；A恢复执行仍可能写入自己的旧结果。Agent运行层原有claim_token保护，并不自动保护图片任务层。

本轮为创作任务增加attempt_token：每次领取生成新值，通过Worker和图片处理函数传递；心跳、进度、成功/失败/取消更新都校验本次token。续租与成功写入还检查租约没有失效；过期旧执行者不能把自己重新续活。失去所有权时停止本地执行流程，未能登记的结果文件进行补偿清理。

验证：A领取 → 模拟重新排队 → B领取 → A尝试续租、改进度、失败、取消、成功均不能覆盖B；B仍可正常完成并读取图片。另验证过期但尚未重新领取的任务不能续租或保存成功结果。

**边界：** 这保证受保护的数据库写入归属，不会撤销供应商已经收到的HTTP请求，也不能据此承诺外部生成只收费一次。

### B. 并发手动重试可能重置正在执行的任务：高优先级

**修改文件：** [jobs.py](../py/app/services/community/jobs.py)、[job_results.py](../py/app/services/community/job_results.py)。

原来先读取failed，再按id无条件更新。A读到failed后暂停，B重试并被Worker领取，A恢复后可能把B的running重置成queued。

现在状态检查与更新位于同一个短BEGIN IMMEDIATE写事务，UPDATE再次限制status='failed'，并清空上一轮领取token。旧文件清理只针对旧记录中的对象键，不再扫可能被新一轮使用的旧目录。

验证：两个线程同时重试，只有一个成功排队，另一个返回409；仅发生一次入队。原有任务归属、图片过期检查继续生效。

### C. 过期扫描可能误回收刚刚续租的任务：高优先级

**修改文件：** [worker.py](../py/app/services/community/worker.py)。

先SELECT得到过期候选，不代表稍后UPDATE时仍然过期。现在更新时同时检查候选attempt_token和当前租约/心跳的过期条件，影响行数为0就放弃本次回收。

验证：扫描拿到旧候选后，模拟租约已刷新；该任务保持running，不重新入队。

### D. 单轮旧HTTP入口取消只改状态：中优先级

**修改文件：** [photo_agent.py](../py/app/api/routes/photo_agent.py)、[test_photo_agent.py](../py/tests/test_photo_agent.py)。

旧POST /agent/runs在请求内直接执行，未经过AgentRuntime的取消监控。数据库显示canceled时，模型等待仍可能继续。

现在公开创建入口统一进入同一持久化运行队列。POST /agent/runs是单轮便捷入口，会创建conversation并返回202；后续查询run或订阅SSE，取消由运行时监测并传播到协程。网页原本就使用对话消息入口，流程不受这个兼容入口调整影响。

验证：容量满返回429；取消后等待中的模型协程实际收到CancelledError，事件流有done。旧接口调用者需要适应202异步语义。

### E. async登录路由内直接执行同步工作：中优先级

**修改文件：** [auth.py](../py/app/api/routes/auth.py)。

原来async def直接调用同步SQLite与密码哈希函数，会占住该事件循环线程。现在注册、登录、注销使用普通def路由，由FastAPI调度到线程池；身份查询依赖原本就是同步依赖。

验证：替身登录函数实际运行在线程池线程，而不是事件循环线程。注意普通def辅助函数不会因为被async函数调用就自动进入线程池，这是需要显式安排的边界。[FastAPI官方说明](https://fastapi.tiangolo.com/async/)

### F. Redis租约删除与延迟迁移存在交错窗口：中优先级

**修改文件：** [creative_queue.py](../py/app/services/creative_queue.py)、[job_store.py](../py/app/services/community/job_store.py)。

租约删除改为Lua比较token后删除，避免A迟到的清理删除B的租约。延迟迁移由原来的多个客户端阶段改成一次Lua执行，消除客户端在移除延迟成员与增加就绪成员之间退出的窗口。

真实Redis验证已通过。Lua执行期间不被其他命令穿插，不代表脚本错误有SQL式回滚；Redis租约仍是调度/观测辅助，SQLite中的领取状态与token是写入归属依据。

## 4. 仍然存在的不足：没有伪装成已完成

| 不足 | 当前事实与影响 | 后续处理与面试边界 |
|---|---|---|
| RAG语料与评估小 | 真实中文嵌入，但目前仅6块指南，样例查询不等于检索准确率 | 第3天建小型评估集，记录Top-k命中、漏召回与无关召回；不写效果提升百分比 |
| 来源引用未做完整自动核验 | 工具返回source_id，提示词要求引用，但最终文本不是逐条声明与证据的结构化校验 | 能解释“有出处不等于内容必然被证据支持”；后续可加引用存在性/版本校验 |
| MCP每个run独立进程 | 初始化简单、生命周期清楚；每轮加载模型有冷启动与内存开销 | 目前最多按运行时并发开进程；未来测量后再考虑常驻服务/池化，不声称已优化到最优 |
| SQLite写并发 | WAL与短事务适合当前单机规模，仍有单写者与锁等待 | 不宣称分布式高并发；规模扩大需评估PostgreSQL等，不能只改连接字符串就算迁移 |
| 队列不是专业Broker完整替代 | ZSet、Hash、Lua与数据库轮询组合，未实现完整消息平台管理能力 | 能讲DB兜底、Redis提示、重复领取与最终写入约束；不写成Kafka/RabbitMQ项目经验 |
| Agent中断策略 | 已入队任务可继续领取；执行中run失效会标记failed，让用户重试 | 不把它说成从任意工具步骤精确续跑；与图片job的自动重试区分 |
| Context预算近似 | 按完整轮次与字符数裁剪，未按具体模型token精算，也未做摘要记忆 | 字符数不等于token数；模型上下文、数据库历史、长期记忆不同 |
| SSE是业务事件 | 展示工具/方案/错误/完成事件与ID回放；规划HTTP请求stream=false | 不声称已有模型逐token推送；需要时再实现上游流式并协调工具调用 |
| 外部取消与重试 | 可取消本地等待和阻止旧结果写回；供应商可能已接受请求 | 无上游幂等能力时，超时重试仍有重复生成或计费风险 |
| 部署复现范围 | 主机环境与独立Redis已验收；API/Worker镜像与全新无全局依赖环境未完整验收 | 容器文件存在不等于部署成功；第4天演练启动并记录未通过项 |
| 工程观测 | 有run/job、状态、步骤耗时和错误类别，未建立完整分布式追踪/费用监控 | 后续补延迟分布、成功率、费用和队列等待观测；不伪造性能数字 |
| LangGraph | 当前主业务是手写循环，没有引入LangGraph | 第3天理解State/Node/Edge和Checkpoint用途，不写成生产使用经验 |

这些限制不妨碍学习主链路。四天内重点是解释设计取舍、建立评估习惯与能展示真实闭环，不是临时把每个扩展都塞进项目。

## 5. 与学习、面试要求的对应

| 要求 | 代码证据 | 四天目标 |
|---|---|---|
| 独立调用LLM | [client.py](../py/app/services/photo_agent/client.py) | 能构造请求、辨认返回结构与错误，不复制密钥 |
| 手写工具循环 | [engine.py](../py/app/services/photo_agent/engine.py) | 能补出关键循环，解释每个退出条件 |
| 工具声明与执行 | [tools.py](../py/app/services/photo_agent/tools.py) | 能增加只读工具，区分模型选择与程序执行 |
| 多轮/异步/SSE | [conversations.py](../py/app/services/photo_agent/conversations.py)、[runtime.py](../py/app/services/photo_agent/runtime.py) | 能从HTTP一路跟到状态变化、取消与回放 |
| 多模态 | [vision.py](../py/app/services/photo_agent/vision.py) | 解释原图、base64、压缩与模型分析结果的去向 |
| 向量RAG | [rag.py](../py/app/services/photo_agent/rag.py) | 能解释分块、向量、余弦、Top-k、来源与评估 |
| MCP | [mcp_client.py](../py/app/services/photo_agent/mcp_client.py)、[mcp_server.py](../py/app/services/photo_agent/mcp_server.py) | 能追踪握手、发现、工具调用与资源关闭 |
| 异步图片任务 | [worker.py](../py/app/services/community/worker.py) | 区分run/job和两种Worker，解释租约/心跳/attempt_token |
| 真实生成与错误分类 | [image_edit_provider.py](../py/providers/image_edit_provider.py) | 讲清配置、双图输入、状态码与业务结果、有限重试 |
| 可维护性与测试 | [test_agent_hardening.py](../py/tests/test_agent_hardening.py) | 能复现一处故障，说明修复防住什么及防不住什么 |

## 6. 更新与重启注意

本轮是增量字段迁移，不删除原业务数据；首次启动API/Worker时确保数据库迁移完成。应停止旧版本API与Worker后统一重启，不混跑没有attempt_token保护的旧Worker。私有密钥和图片业务库不纳入代码交付。

POST /agent/runs改为202异步创建；若自己写过旧同步客户端，需按run_id查询/订阅。现有网页使用对话入口。真实云端出图验收记录仍在agent-extensions.md，后续读取以本轮修复说明为准。
