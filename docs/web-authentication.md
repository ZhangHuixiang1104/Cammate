# 网页登录与访问控制

## 使用方式

打开[摄影助手登录页](https://49.232.157.127/agent/login)。服务器首页也会引导到网页入口。普通浏览器使用邮箱和密码登录；没有账号时，先切换“创建账号”，填写完整后提交。演示账号由项目作者单独提供，密码不写入源码或公开文档。

登录成功进入 `/agent/ui`。当前标签页刷新时先向 `/auth/me` 验证会话，再恢复属于当前用户的对话；退出、会话失效或服务端撤销登录后，返回 `/agent/login`，中止旧请求并清理页面中的私人内容。Android WebView 继续使用宿主注入的会话，不改成网页重复登录。

## 两层控制

```mermaid
flowchart TD
    A[打开网页] --> B{存在登录令牌?}
    B -->|否| C[登录页 隐藏业务导航]
    B -->|是| D[请求 auth/me 校验]
    D -->|有效| E[进入工作台 恢复本人对话]
    D -->|无效| C
    E --> F[读取对话 任务 图片或进度流]
    F --> G[后端 require_user 校验会话]
    G --> H[业务层核对资源归属]
    G -->|401| I[普通接口和SSE统一清理登录状态]
    I --> C
```

前端为原生 JavaScript 模块界面，没有依赖 Vue Router。`session-guard.js` 管理待校验、访客和已登录状态，控制页面导航；页面入口和静态资源本身允许公开加载。后端 `require_user` 查询持久化会话和有效期，各业务接口再按用户核对资源归属。前端守卫改善操作体验，后端负责拒绝未授权的数据访问。

`api.js` 统一发送同源 Bearer Token、处理登录失效并防止旧请求清除新会话。登录和注册请求不附带旧令牌，错误密码不触发“会话过期”。`stream.js` 同样复用这一层，因此 SSE 收到 401 时也会结束原来的登录状态。退出后同时清理对话、作品记录、预览地址和待提交内容。

## 关键文件

| 文件 | 职责 |
| --- | --- |
| `py/app/web/agent/session-guard.js` | 前端会话状态与网页入口切换 |
| `py/app/web/agent/app.js` | 表单交互、恢复会话、清理页面和原生端衔接 |
| `py/app/web/agent/api.js` | 同源请求、身份凭据、401及错误提示 |
| `py/app/web/agent/stream.js` | 带鉴权的进度流连接与读取 |
| `py/app/api/deps.py` | FastAPI 登录依赖 |
| `py/app/services/auth_service.py` | 数据库会话校验、注销与过期处理 |
| `py/app/api/routes/web_entry.py` | 浏览器首页入口 |

## 回归验证

- `py/tests/test_web_auth.py`：根路径、登录入口、未登录与伪造令牌、退出与过期、跨用户读取和错误密码；使用临时 SQLite，不连接演示数据。
- `py/tests/web_session.test.mjs`：前端状态门禁、旧校验结果、登录请求与SSE过期处理。
- `py/tests/frontend_contract.test.mjs`：SSE解析、取消、响应顺序与同源请求等已有行为。

```bash
PYTHONPATH=py python -m unittest discover -s py/tests -p 'test_web_auth.py' -v
node --test py/tests/frontend_contract.test.mjs py/tests/web_session.test.mjs
```

2026-12-14 另在隔离浏览器验证登录、刷新、注销、服务端失效、手机布局及 Android 宿主会话衔接；线上演示账号实际登录通过。这次验收没有提交付费模型或云端出图任务，也没有重新打包 APK。

## 拍摄参考网页

`/references/ui` 复用同源会话，通过 `/auth/me` 验证后再显示私人图库。未登录时跳转至固定的 `/agent/login?next=references`，登录后返回参考页；返回目标只接受内部枚举，不接受外部地址。参考可通过经过校验的编号带入助手，后端仍会核对归属。退出和过期处理在两个网页之间一致。安卓 `#app` 宿主注入与原生协议跳转保留。
