# Cammate 多文档知识库升级与维护说明

更新日期：2026-12-07。本文描述本次本地代码和索引升级；不代表云服务器已经同步更新。

## 1. 这次解决什么问题

旧入口默认读取单份 `photography_guide.md`，章节来源编号按出现顺序生成。插入章节可能让旧编号指向不同内容；更新资料时还会重新编码全部片段。词法检索与向量检索分别处理来源，也容易产生不一致。

本次升级完成：

- 用显式清单接入多份 Markdown，而不是把所有内容塞进同一文件。
- 文档 ID、章节来源 ID 和片段 ID 分开管理。原指南的 `photo-guide-1` 至 `photo-guide-30` 通过显式映射保留。
- 词法和向量检索共用资料解析与来源编号；返回值附带文档标题和相对路径。
- 对变化的片段进行增量编码；新增、删除和移动文档均能同步索引。
- 编码在写事务之外完成，完整校验后原子发布；异常不提交半份索引。
- 检查源资料指纹和索引代次，防止并发构建覆盖新版本、一次查询混用不同代索引。
- 保持 Agent 的 `search_photography_knowledge` 工具名与调用参数不变，MCP 子进程支持同一份自定义清单。

默认资料现在是 3 份文档、40 个章节；按当前内容长度分为 40 个片段：摄影创作指南 30 节，设备与参数 5 节，Cammate 工作流与操作边界 5 节。内容包括摄影知识、设备能力限制、用户确认、取消、结果待核查和隐私处理。

## 2. 一条完整的业务路径

```mermaid
flowchart TD
    A[Agent Loop 接到模型工具请求] --> B[工具注册表及参数校验]
    B --> C{配置的工具传输方式}
    C -->|本地| D[knowledge.search]
    C -->|MCP stdio| E[MCP Client 调用子进程 Server]
    E --> D
    D --> F{配置的检索后端}
    F -->|lexical| G[读取同一份清单和章节 词法排序]
    F -->|vector| H[验证清单指纹和已发布索引]
    H --> I[编码问题 精确余弦排序 分数过滤]
    G --> J[片段及稳定来源信息]
    I --> J
    J --> K[工具结果返回 Agent Loop]
    K --> L[模型结合上下文继续回答]
```

知识库只提供检索证据，不替模型完成整轮问答，也不自动提交出图任务。修改知识文件不等于训练大模型；更新向量索引也不需要调用云端聊天或出图 API。

## 3. 代码组织与阅读顺序

以下路径均相对 Cammate 仓库根目录。

| 文件 | 责任 | 先看什么 |
| --- | --- | --- |
| `py/app/services/photo_agent/knowledge_manifest.json` | 文档清单、稳定 ID、旧来源映射 | `documents` 与 `sections` |
| `py/app/services/photo_agent/knowledge_corpus.py` | 读取清单、校验路径、解析章节、分块、计算指纹 | `load_corpus` → `chunk_snapshot` |
| `py/app/services/photo_agent/embeddings.py` | FastEmbed 生命周期、模型缓存、归一化 | `LocalEncoder`、`unit` |
| `py/app/services/photo_agent/rag_index.py` | 增量构建、状态检查、余弦检索 | `build` → `search` |
| `py/app/services/photo_agent/rag_store.py` | SQLite 一致快照、结构迁移、原子发布 | `read_index` → `publish` |
| `py/app/services/photo_agent/rag.py` | 保留旧导入入口、读取配置 | `configured_index` |
| `py/app/services/photo_agent/knowledge.py` | 选择词法或向量检索，共用来源 | `search` |
| `py/app/services/photo_agent/mcp_client.py` | 向 MCP 子进程传递允许的配置 | `child_environment` |
| `py/scripts/build_rag_index.py` | 显式触发构建 | CLI 参数 |
| `py/scripts/evaluate_agent_knowledge.py` | 真实嵌入模型的小型检索回归 | `QUERIES` |
| `py/tests/test_knowledge_upgrade.py` | 增量、迁移、失败、并发与 MCP 回归 | 测试名称与断言 |

分层的目的：资料解析不依赖 SQLite，存储层不负责模型推理，模型层不处理业务工具分发；原调用方仍可从 `rag.py` 导入 `VectorKnowledgeBase`。

## 4. 如何新增一份资料

先在 `py/app/services/photo_agent/knowledge_docs` 下新建 UTF-8 Markdown。例如 `outdoor_portrait.md`：

```markdown
# 户外人像

## 树荫中的人像
检查面部是否有斑驳光；优先选择光线均匀的位置。

## 强风下拍摄
先保证站位与器材安全，再调整动作与快门。
```

在默认 `knowledge_manifest.json` 的 `documents` 数组中追加一个对象，不要替换原有条目：

```json
{
  "id": "outdoor-portrait",
  "path": "knowledge_docs/outdoor_portrait.md",
  "title": "户外人像",
  "sections": {
    "树荫中的人像": "outdoor-shade",
    "强风下拍摄": "outdoor-wind"
  }
}
```

规则：文档 ID 和实际章节来源 ID 必须全局唯一；ID 使用 1～80 个受支持的 ASCII 标识符字符。路径相对于清单所在目录，不能越过该目录，也不能指向非 Markdown 文件。单文档上限 2 MiB，清单最多 128 份资料，分块最多 2000 个；这是当前实现的保护边界，不是吞吐性能结论。

有二级标题时，正文按二级标题分节；代码围栏中的 `##` 不算标题。同一文件不允许重复的章节标题。没有二级标题时使用整份正文和文档标题。二级标题之前的导语不作为单独章节，因此需要被检索的知识应放在实际章节内。

## 5. 三种 ID 的区别

| 名称 | 示例 | 含义及变化规则 |
| --- | --- | --- |
| `document_id` | `photography-guide` | 清单声明的文档身份，移动文件时保留 |
| `source_id` | `photo-guide-1` | 章节身份；同一来源修改正文后仍可保留 |
| `chunk_id` | 来源 ID 加内容摘要 | 具体文本片段身份，正文变化可能生成新片段 ID |

省略 `sections` 映射时，代码由“文档 ID＋章节标题”计算来源 ID。重排或在前面插入章节不会改掉其他章节编号，但改标题会改变自动生成的来源 ID。需要长期稳定引用的章节，建议显式声明映射；重命名标题时更新映射的键，保留原来的 ID 值。

直接传单份 `.md` 的兼容模式仍可使用，但文档身份与文件名有关；需要跨文件重命名的稳定身份时应采用清单。

注意：稳定来源 ID 标识的是章节身份，不等于完整的历史文本版本存档。本次为检索结果提供索引 `generation`，没有新增历史版本管理平台。

## 6. 增量构建到底省掉什么

```mermaid
flowchart TD
    A[读取并校验全部清单和资料] --> B[按 H2 分节 450 字符分块 60 字符重叠]
    B --> C[为片段计算模型及文本编码键]
    C --> D{上一版是否有可复用向量}
    D -->|有| E[复用向量]
    D -->|无或损坏| F[本地嵌入模型编码]
    E --> G[检查源资料是否在构建中改变]
    F --> G
    G --> H[短写事务 检查上一代次仍有效]
    H --> I[删除失效片段 更新变更项 提交新代次]
```

编码键包含模型、编码格式、章节标题和片段正文。只是调整文档顺序、移动路径、修改文档展示名，不要求重新编码未变的片段。改某一节只编码受影响的片段；长章节编辑可能影响相邻切块，不能保证永远只编码一个片段。

本次真实本地模型检查：

| 操作 | 新编码片段 | 复用片段 | 其他变化 |
| --- | ---: | ---: | --- |
| 新格式首次构建 | 40 | 0 | 旧格式 30 个片段迁移 |
| 不修改资料再次构建 | 0 | 40 | `changed=false`，代次不变 |
| 修改一个短章节 | 1 | 39 | 旧片段替换为新片段 |
| 从清单删除 5 节工作流文档 | 0 | 35 | 删除 5 个片段 |

“单节修改”和“删除文档”在临时资料副本与索引副本上验证，未删除产品资料。初次迁移需要全量编码，因为旧索引没有可核验的新编码键。

增量的收益主要是减少嵌入推理和无效写入；构建时仍读取清单与资料、校验已有向量。当前不是面向超大语料的分布式增量系统。

## 7. SQLite 保存什么

| 表 | 主要列 | 用途 |
| --- | --- | --- |
| `rag_documents` | `document_id` 主键、`title`、`source_path`、`content_hash` | 文档来源与内容指纹 |
| `rag_chunks` | `chunk_id` 主键、`source_id`、`title`、`body`、`vector`、`document_id`、`source_path`、`position`、`embedding_key` | 片段、向量及增量复用信息 |
| `rag_metadata` | `name` 主键、`value` | 格式版本、模型、维度、指纹、代次和构建统计 |

向量使用归一化后的 float32 字节保存。默认模型是 `BAAI/bge-small-zh-v1.5`，本地实测维度为 512。查询也通过同一模型编码，再与片段做精确余弦计算，默认最低分 0.4，默认最多 3 条、调用上限 5 条；分数是相似度，不是“回答正确概率”。

数据库中的向量不是原始用户图片，也不是 Agent 运行队列。知识库索引库与用户业务库职责不同。

## 8. 失败与并发如何处理

- 编码失败：尚未发布，不会先删旧数据再报错。
- SQL 写入失败：片段、文档、元数据在同一事务回滚，不提交半成品。
- 两个构建器重叠：发布时比较读取时的索引代次；落后的构建器报错退出，需要重跑，避免覆盖新代次。
- 构建期间源资料变化：提交前重新比对资料指纹，不发布与初始快照不一致的结果。
- 查询期间发布新索引：查询读取一个一致的 SQLite 快照，不混读两代文本与向量。
- 查询发现语料更新而索引未更新：明确拒绝旧索引；不会默默把词法结果伪装成向量结果。
- 损坏的向量：查询拒绝使用，下一次构建可对失效片段重新编码。维度元数据无效时重新编码；缺失代次时重新发布。

保留旧索引不等于源资料已改后仍对外服务旧知识。恢复服务可重新成功构建，或把源文件和清单恢复到旧版本。检查指纹不是文件系统全局锁，不能宣称抵御任意恶意并发写入；实际部署仍应在受控发布流程中更新资料。

## 9. 构建与验证命令

在 Cammate 根目录打开 PowerShell。已缓存模型时可以启用离线模式，下面的离线仅约束 Hugging Face 模型加载，不会阻止其他业务调用云端大模型：

```powershell
$env:HF_HUB_OFFLINE = "1"
.\.venv-agent\Scripts\python.exe py/scripts/build_rag_index.py
.\.venv-agent\Scripts\python.exe py/scripts/evaluate_agent_knowledge.py
```

默认增量构建。只有切换编码行为、排查不兼容向量等确有需要时才加 `--force`：

```powershell
.\.venv-agent\Scripts\python.exe py/scripts/build_rag_index.py --force
```

临时验证其他资料，不改默认库：

```powershell
.\.venv-agent\Scripts\python.exe py/scripts/build_rag_index.py --corpus C:\knowledge\manifest.json --index C:\knowledge\index.sqlite
```

注意 `--corpus`、`--index` 只作用于这一次构建。服务也要使用自定义资料时，配置 `PHOTO_AGENT_KNOWLEDGE_PATH` 与 `PHOTO_AGENT_RAG_INDEX_PATH`，并重启进程。MCP 子进程会接收这些允许的配置；容器中必须使用容器可访问的路径并包含对应文件，Windows 本地路径不能直接传给 Linux 容器。传目录时要求里面有 `manifest.json`，不自动扫描任意文件。

回归测试：

```powershell
$env:PYTHONPATH = "$PWD\py;$PWD\py\tests"
$env:PHOTO_AGENT_RAG_BACKEND = "lexical"
.\.venv-agent\Scripts\python.exe -m unittest -q test_vector_rag test_knowledge_upgrade test_agent_mcp test_photo_agent test_agent_workflow test_assistant_14
```

上述测试使用临时索引与替身模型，并包括真实本地 MCP 子进程通信；不调用付费聊天或出图 API。`evaluate_agent_knowledge.py` 使用真实本地嵌入模型，10 条固定样例验证预期章节是否进入前三条结果，不测云端回答质量。

## 10. 本轮验收与边界

本轮关联回归共 75 条；覆盖多文档、来源稳定、增量增删、模型切换、旧结构迁移、并发发布、构建失败回滚、元数据和向量损坏恢复、自定义 MCP 资料路径，以及原 Agent、会话和展示路径。真实缓存模型的 10 条检索样例均找到预期章节；另经 MCP stdio 真实调用新工作流资料成功。未产生付费模型请求。

索引迁移前已用 SQLite backup 保存旧库快照。代码旧文件备份和本轮验证原始报告位于本次 Codex 工作目录的 `work/knowledge-upgrade`，不是服务运行依赖；不要把备份代码、旧索引和验证缓存一起当作新增知识源导入。

本次没有实现：自动抓取网页、PDF/OCR 导入、混合召回、重排模型、ANN 向量数据库、租户级知识权限、管理后台和云端自动发布。现阶段采用小语料精确检索，适合解释和验证 RAG 工程链路。后续是否加入新组件，应由真实错误样例和资料规模决定。
