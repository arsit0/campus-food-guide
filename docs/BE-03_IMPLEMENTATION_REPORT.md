# BE-03 普通用户身份与会话实现报告

日期：2026-12-10。开发分支 backend/be-03-auth；PR 目标 backend-v1.0。

## 基线与范围

开始时工作区干净。已 fetch 远程，最新基础提交为 ce19c9103047a6e6450f038b56f8d4963ccc0991
（BE-02 PR #6 已合并），是开发分支的祖先；开发分支另有两次原有 BE-03 规格文档提交。
仅实现 POST /api/auth/wechat 和 GET /api/me；没有修改冻结契约、数据库结构或小程序前端。
没有实现管理员认证、评分、收藏、图片或其他模块。没有新增 Migration 或 ORM DDL。

## 实现

- 请求 Schema 严格接受非空字符串 code，额外身份字段一律拒绝。
- 使用可注入的同步 httpx 客户端调用固定微信 HTTPS 地址，五秒超时，不重试、不跟随重定向。
- 40029/40163 映射 AUTH_INVALID；HTTP/网络/JSON/响应结构等故障统一 INTERNAL_ERROR，不透出原文。
- 使用 BE-00 反射 ORM 和同步 Session 查询 app_user；新用户固定 user/active。
- 创建提交成功后才签发 JWT。仅对 MySQL 1062 唯一键竞争 rollback 后重新查询，并重新检查身份；其他数据库错误继续交给统一异常处理。
- PyJWT 仅允许 HS256；密钥至少 32 UTF-8 字节；没有内置默认签名密钥。
- sub 字符串、role=user、iat、exp、iss=zhongshen-food-api；有效期固定 604800 秒。
- get_current_user 为可复用依赖，校验 Bearer、算法、签名、issuer、必需 claims、类型、subject 和过期时间，然后读取数据库核验 role/status。
- 缺 token、无效、过期、管理员 token、禁用和角色错误分别使用冻结错误码；响应沿用 BE-00 和 request_id。
- 本地 mock 默认关闭；仅 development 可启用；只支持规格给定两个 code/OpenID 映射，不能任意构造身份。
- 返回字段由 Pydantic 白名单控制；不返回 OpenID、session_key、refresh_token；时间统一输出 UTC/Z。
- 数据库连接设置 session time_zone=+00:00，确保数据库生成的 created_at 为 UTC；隐藏 SQL 绑定参数，保护 OpenID。
- 扩展日志脱敏字段和微信请求 URL 脱敏，避免 httpx 请求日志泄露 query string；不记录微信原始响应或异常。

## 修改文件

| 文件 | 内容 |
|---|---|
| backend/app/api/auth.py | 两个 API 和统一响应 |
| backend/app/core/security.py | JWT、错误分类、数据库身份依赖 |
| backend/app/schemas/auth.py | 登录请求、用户及响应 Schema |
| backend/app/services/auth_service.py | 微信交换、mock、ORM 查找/创建及唯一键竞争恢复 |
| backend/app/core/config.py | SecretStr 配置和 mock 环境限制 |
| backend/app/core/logging_config.py | 新增认证字段及微信 URL 脱敏 |
| backend/app/db/models.py | 缓存既有反射用户模型 |
| backend/app/db/session.py | UTC 会话时区、隐藏绑定参数 |
| backend/app/main.py | 注册认证路由 |
| backend/requirements.txt | PyJWT>=2.10,<3.0 |
| backend/.env.example | 新增配置项，无真实凭据 |
| backend/README.md | 登录、mock、安全边界、测试和人工联调说明 |
| .github/workflows/backend-ci.yml | test 环境明确关闭 mock，设置合成 CI 签名密钥 |
| backend/tests/conftest.py | 自动化测试禁止真实 HTTP transport |
| backend/tests/test_auth_unit.py | 微信、JWT、配置与脱敏单元测试 |
| backend/tests/test_auth_api.py | MySQL API、隔离、状态、并发与失败测试 |
| docs/BE-03_IMPLEMENTATION_REPORT.md | 本实现报告 |
| docs/BE-03_TEST_REPORT.md | 测试结果与复现说明 |
| docs/BE-03_API_EXAMPLES.json | 实际合成测试 API 响应，token 已遮蔽 |

## 前端接入与未覆盖项

前端 wx.login() 取得临时 code 后 POST 登录，保存 token/过期时间；GET /api/me 或后续用户请求携带 Bearer。
AUTH_INVALID/AUTH_EXPIRED 时清除本地会话并重新登录；ACCOUNT_DISABLED 时停止自动重试。
真实微信双身份人工联调尚未执行，需要负责人在服务端环境配置真实凭据后进行；自动化测试不访问真实微信。
没有已知的冻结契约空缺或本模块未实现功能。生产部署、密钥配置和真实微信人工验收仍属于后续联调。
