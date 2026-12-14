# Cammate 1.1 优化版：更新与验收

## 安装

将本文件夹的 `Cammate_优化版_1.1.apk` 以文件形式发送到安卓手机，点击覆盖安装。包名不变、版本号已升为 1.1（versionCode=2），签名与上一版一致；无需先卸载旧应用。

默认服务器仍是 `https://49.232.157.127`。账号、云端照片与原有任务数据保留。旧版本 APK 仍可用于应急；新界面与图片列表优化需要安装 1.1。

## 本版实际改动

- 图片：列表/首页/点赞/参考选择改用缩略图；帖子详情保留原图；统一加载与失败重试；缓存按会话区分。
- 服务端：预生成 320/640 两档 WebP；私有 ETag 条件缓存；每次读取先授权及检查可见性；图片读取不再产生浏览统计，详情页单独登记并去重。
- Agent：暖白金色真实业务界面，照片预览、对话恢复、方案卡、参考图、实际工具阶段、任务与结果；移动端不再重复显示网页页头；选择图片与保存结果走受限的原生动作。
- 创作：根导航统一为“拍摄 / 社区 / 创作 / 我的”；新增创作工作台、双人合创入口、服务器任务记录。任务列表不携带大段图片 Base64，点开结果再读取。
- 解耦：HTTP/会话/SSE/页面状态/媒体/渲染拆为独立前端模块；社区与创作动作从主 ViewModel 分离；个人资料经 Repository 串行写入，服务端确认后更新状态。
- 资料：昵称、简介与头像真正保存到服务端；新登录与另一设备读取同一份资料。本地旧昵称不会自动覆盖服务器资料，需在设置中重新保存需要的修改。
- 恢复：对话照片按对话保留期读取；账号切换、对话切换、任务切换时终止旧请求和计时器，避免迟到响应覆盖新页面。

## 已验证

- Python 全量回归 99 项通过。
- Android JVM 单元测试 18 项通过，APK 构建与签名校验通过。
- JavaScript 契约测试 6 项通过。
- 实际浏览器使用 FastAPI/SQLite 路由，检查手机和电脑视口、登录、恢复、选图提交、SSE、确认和结果。模型完成与确认边界用受控 fixture，不冒充真实云端调用。
- 公网 HTTPS、缩略图、缓存 304、失效登录 401、资料保存、任务归属已检查。图片测速是两张电脑端顺序请求样本，不是手机 P95 或压测。

真实模型检查结果：awaiting_confirmation；工具：analyze_photo, search_references, propose_creation_plan。 已生成等待用户确认的方案。

云端图片生成没有在这次自动检查中点击确认；真机上的相机/相册权限、键盘与返回键、保存相册、实际出图仍需要手机验收。不要把这些写成“全部端到端已通过”。

## 手机验收顺序

1. 覆盖安装后登录，打开社区，比较首次加载与滑回图片的速度。
2. 打开详情，确认清晰图可用；尝试点赞、评论与返回。
3. 在“我的”修改昵称/简介，退出重登检查；头像选图取消不应清空已有头像。
4. 在“创作”打开助手，选择一张清楚的人像，说明目标；检查对话、参考与方案。
5. 需要实际出图时确认一次方案，观察创作记录与结果；这一步会使用对应云端服务额度。
6. 切到别的页面再回来，核对任务仍能找到；试一次取消、重试与保存。
7. “直接融合”和“双人合创”保留原有后台任务处理方式，不要求用户必须经过聊天。

## 源码定位

- [主状态入口](../kotlin/app/src/main/java/com/liveaicapture/mvp/ui/MainViewModel.kt)
- [社区功能模块](../kotlin/app/src/main/java/com/liveaicapture/mvp/ui/features/CommunityFeature.kt)
- [创作任务模块](../kotlin/app/src/main/java/com/liveaicapture/mvp/ui/features/CreationFeature.kt)
- [个人资料仓储](../kotlin/app/src/main/java/com/liveaicapture/mvp/data/ProfileRepository.kt)
- [Agent 页面编排](../py/app/web/agent/app.js)
- [图片与缓存服务](../py/app/services/community/post_media.py)
- [任务列表查询](../py/app/services/community/creation_queries.py)
- [服务端资料](../py/app/services/profile_service.py)

相机的实时帧分析、修图和部分会话编排仍在主 ViewModel 中。本版是可运行的增量解耦，后续继续迁移需要保留相机频率控制和状态回归保护。

## 服务维护与回滚

服务器目录：`/home/ubuntu/apps/cammate`。统一使用：

```bash
cd /home/ubuntu/apps/cammate
bash cammate.sh ps
bash cammate.sh logs --tail 50 api worker gateway
```

当前加载四份 Compose 配置：cloudtrial / offline-model / mobile / product。图片派生缓存位于数据卷 `/data/image-variants`，原图不被覆盖；头像位于 `/data/avatars`。

切换前已建立 SQLite 备份 `/data/backups/before-product-*.sqlite`，旧辅助脚本为服务器根目录 `cammate.before-product.*.sh`。代码回滚可恢复该脚本再启动 API/Worker；本版数据库变更仅增加列与索引，旧版本可读取，不要直接用旧库覆盖升级后新增的用户数据。

模型缓存、Redis、SQLite 和用户上传数据继续保存在原有数据卷。不要使用 `down -v` 清理。当前 2GB 机器按一个生成任务逐步验收，并发容量没有经过压测。

本文件夹的服务端压缩包包含源码和升级配置，不包含密钥、数据库、用户文件、向量模型缓存或基础 Python/Torch 镜像；它用于已有服务器的升级与留档。
