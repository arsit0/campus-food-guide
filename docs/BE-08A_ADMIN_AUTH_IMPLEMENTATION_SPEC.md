# BE-08a 管理员认证 — 实施规格

> 版本：V1.0-Draft 1  
> 开发分支：`backend/be-08a-admin-auth`  
> 目标分支：`backend-v1.0`  
> 基础提交：`e0f1c51ff713103b536a13552ae321d01648295c`（BE-04 PR #8 合并后）  
> 状态：按冻结 API 契约、管理员 Web 规范和 Migration 004 编制；不修改 API 契约或数据库结构。

## 1. 模块目标与范围

实现独立 Web 管理后台所需的管理员认证，不实现餐厅/菜品管理、投稿审核、笔记审核等 BE-08b 业务接口。

本模块只实现：
- `POST /api/admin/auth/login`
- `POST /api/admin/auth/logout`
- `GET /api/admin/me`
- 一次性交互式管理员初始化 CLI/运维命令。
- 可复用的 `get_current_admin` 认证依赖，供 BE-05 图片上传和后续 BE-08b 管理接口使用。

本模块不实现：
- 管理员自助注册、公开密码重置、refresh token。
- 任何餐厅、菜品、投稿或笔记管理 API。
- 新增数据库表或 Migration。
- 修改普通用户微信登录和 JWT 规则。
- 修改 `main`、`dev`、`backend-v1.0`；只在本功能分支开发。

## 2. 冻结接口契约

### 2.1 POST /api/admin/auth/login

请求：

~~~json
{
  "username": "admin",
  "password": "user-entered-password"
}
~~~

校验：
- username 必填，小写 ASCII，长度 3～32，只允许 `a-z`、`0-9`、点、下划线、连字符；不自动转小写，不 trim。
- password 必填，长度 12～128；按原样校验，不 trim。
- Pydantic 请求模型使用严格字符串类型并设置 `extra='forbid'`。
- 不接受 role、user_id、password_hash、openid 等额外字段。

成功响应：

~~~json
{
  "data": {
    "access_token": "adm_opaque-random-token",
    "token_type": "Bearer",
    "expires_in": 28800,
    "expires_at": "2026-12-06T18:30:00Z",
    "admin": {
      "user_id": 1,
      "username": "admin",
      "role": "admin"
    }
  }
}
~~~

### 2.2 POST /api/admin/auth/logout

认证：管理员 Bearer token。撤销当前会话。

成功响应：

~~~json
{
  "data": {
    "logged_out": true
  }
}
~~~

### 2.3 GET /api/admin/me

认证：管理员 Bearer token。

响应字段仅包括：
- user_id
- username
- role（固定 admin）
- status（固定 active）

不得返回 password_hash、token_hash、原始 token、failed_login_attempts、locked_until 或其他内部凭据字段。

## 3. 数据库映射（只使用 Migration 004 已有结构）

使用既有：
- `app_user`
- `admin_credential`
- `admin_session`

不修改 `schema_v1.0.sql`、Migration 002/003/004 或数据库结构。

管理员必须同时满足：
- `app_user.role='admin'`
- `app_user.status='active'`
- `admin_credential.status='active'`

管理员内部身份通过 `app_user.user_id` 与审核、修改人等外键关联。

### 3.1 管理员初始化 CLI

提供一次性交互式命令，例如：

```powershell
cd backend
python -m app.cli.create_admin
```

要求：
- 交互输入 username。
- 使用 `getpass` 输入密码和二次确认；终端不回显密码。
- 密码不得通过命令行参数、环境变量或日志传入/输出。
- 校验 username/password 规则与登录 API 完全一致。
- 在同一数据库事务中创建 `app_user(openid=NULL, role='admin', status='active')` 和 `admin_credential`。
- username 唯一冲突时安全退出，不创建孤立 app_user。
- 不提供默认管理员账号、默认密码或自动 seed。
- 成功只输出 username 和 user_id；不输出密码、PHC 哈希或 token。
- CLI 不开放网络端点，不允许普通用户通过 API 创建管理员。

### 3.2 账号禁用与会话撤销

- 每次管理员请求都必须实时核验 `app_user.status`、`app_user.role`、`admin_credential.status`。
- 发现账号禁用或管理员角色失效时，立即拒绝当前请求，并将该管理员所有未撤销会话写入 `revoked_at`，确保账号以后重新启用时旧 token 也不能复活。
- 提供可复用的 `revoke_all_admin_sessions(user_id)` 服务/Repository 方法，供后续管理员运维或账号禁用流程调用。
- 本模块不新增公开禁用/启用 API；不得为了实现此项擅自扩展 API 契约。

## 4. 密码安全与登录锁定

### 4.1 Argon2id

使用 Argon2id，参数严格按冻结规范：
- memory_cost = 65536 KiB
- time_cost / iterations = 3
- parallelism = 1

要求：
- 数据库只保存 Argon2id PHC 编码哈希。
- 原始密码不得写入日志、数据库或响应。
- 不使用明文、SHA-256、bcrypt 或普通 PBKDF2 替代密码哈希。
- 依赖使用成熟实现（例如 `argon2-cffi`）；不要自行实现密码学算法。

### 4.2 失败锁定规则

- 连续 5 次密码验证失败后，锁定 15 分钟。
- 锁定期间所有登录尝试统一失败。
- 锁定到期后，在下一次密码校验之前将 failed_login_attempts 重置为 0，再允许新一轮尝试。
- 登录成功后 failed_login_attempts 清零、locked_until 置 NULL，并更新 last_login_at。
- 对同一管理员的并发登录失败，使用数据库行锁/原子更新保证计数不会丢失或超过 CHECK 约束。
- 所有登录失败（用户名不存在、密码错误、账号禁用、锁定中、角色不正确）统一返回 HTTP 401、错误码 `AUTH_INVALID` 和统一消息，不得泄露用户名是否存在或账号状态。
- 对不存在的 username，仍执行等成本的 Argon2id dummy verify（使用固定的无账户 dummy PHC hash），尽量减少用户名枚举的时间差；dummy hash 不对应任何可登录账号。

## 5. 管理端不透明 Token 与会话

### 5.1 Token 生成

- 使用密码学安全随机数生成器生成至少 32 字节随机值。
- 使用 Base64URL 编码并去掉 padding，前缀为 `adm_`。
- 有效期固定 8 小时（28800 秒），不提供 refresh token。
- 数据库只存 `SHA-256(UTF-8(token))` 的 32 字节摘要。
- 原始 token 只在登录成功响应中返回一次，不写入日志或数据库。
- `expires_at` 使用 UTC ISO-8601 格式返回。

### 5.2 会话验证

新增可复用 `get_current_admin` 依赖：
1. 读取 Authorization Bearer。
2. 缺少凭据返回 401 AUTH_REQUIRED。
3. 普通用户 JWT 或非管理员凭据访问管理接口，返回 403 FORBIDDEN。
4. `adm_` token 不合法或摘要不存在，返回 401 AUTH_INVALID。
5. 已撤销会话返回 401 AUTH_INVALID。
6. 已过期会话返回 401 AUTH_EXPIRED。
7. 每次请求关联查询 admin_session、admin_credential、app_user，核验会话、凭据状态、用户状态和 role。
8. 用户/凭据禁用时撤销该管理员全部活动会话，并返回 403 ACCOUNT_DISABLED；role 不再是 admin 时返回 403 FORBIDDEN。
9. 验证成功时更新对应 admin_session.last_used_at。

要求：
- 使用数据库当前 UTC 时间或统一的 UTC 时间来源，避免 naive/aware 比较错误。
- 会话验证和 last_used_at 更新应在事务内完成。
- 并发 logout、账号禁用和业务请求不能让已撤销 token 继续成功。
- 不将管理员 token 当作普通用户 JWT 解析；不得把普通用户 token 当作管理员 token。
- BE-03 的 `get_current_user` 必须继续拒绝 `adm_` token；普通用户 JWT 访问任何管理端接口必须返回 403。

### 5.3 退出登录

- 仅撤销当前 Bearer token 对应的 admin_session。
- 其他设备/浏览器会话不受影响。
- 已撤销 token 后续请求必须失败。
- 不删除历史会话记录；只更新 revoked_at。

## 6. 错误码

沿用 BE-00 统一错误响应、request_id 和错误处理：

| 场景 | HTTP | 错误码 |
|---|---:|---|
| 登录请求字段不合法 | 400 | VALIDATION_ERROR |
| 登录用户名不存在/密码错误/账号禁用/锁定 | 401 | AUTH_INVALID |
| 管理接口缺少 Bearer | 401 | AUTH_REQUIRED |
| 管理 token 无效或已撤销 | 401 | AUTH_INVALID |
| 管理 token 过期 | 401 | AUTH_EXPIRED |
| 普通用户 JWT 访问管理接口 | 403 | FORBIDDEN |
| 管理员账号已禁用 | 403 | ACCOUNT_DISABLED |
| 管理员 role 不匹配 | 403 | FORBIDDEN |
| username 已存在（CLI） | CLI 非零退出 | 不通过 HTTP 暴露 |

不得泄露 SQL、堆栈、密码、PHC 哈希、token、token_hash 或管理员账号存在性。

## 7. 建议代码结构

在现有代码上最小化扩展：

```text
backend/app/
├── api/
│   └── admin_auth.py
├── cli/
│   ├── __init__.py
│   └── create_admin.py
├── core/
│   └── admin_security.py
├── repositories/
│   └── admin_auth_repository.py
├── schemas/
│   └── admin_auth.py
└── services/
    └── admin_auth_service.py
```

可根据项目现有风格调整目录，但必须保持 API / schema / service / repository 职责清晰。

- 复用 BE-00 的同步 Session、APIError、success_response。
- 复用 BE-03 现有数据库反射模型机制；不得调用 `create_all()\)。
- 管理员 token 与普通用户 JWT 分开实现、分开验证。
- main.py 只注册 admin_auth router，不重构已有 router。
- 增加 `argon2-cffi` 到 requirements.txt，并同步 CI 依赖安装。
- 不引入 Redis、缓存或外部认证服务。

## 8. 测试与验收

环境：Python 3.12、MySQL 8.0.46。自动化测试仅使用合成管理员和隔离测试数据库，不访问真实外部服务。

### 8.1 初始化 CLI

- 创建 app_user(role=admin, openid=NULL) 和 admin_credential 成功。
- 密码通过 getpass 读取且不回显。
- 密码确认不一致时不写库。
- username 格式、密码长度边界。
- username 重复时事务回滚，不产生孤立 app_user。
- CLI 输出和日志不含密码、PHC hash、token。

### 8.2 登录与密码

- 正确用户名/密码登录成功。
- 错误密码返回统一 AUTH_INVALID。
- 不存在用户名返回相同状态、错误码和消息。
- 禁用 app_user、禁用 admin_credential、role 非 admin 均拒绝。
- 5 次连续失败后锁定 15 分钟。
- 锁定期间即使密码正确也失败。
- 锁定过期后下一次验证前计数清零。
- 登录成功后计数和锁定字段清零。
- 并发失败不会丢失计数；第五次失败触发锁定。
- Argon2id PHC 参数符合冻结参数。

### 8.3 Token 与会话

- Token 使用至少 32 字节安全随机值，带 adm_ 前缀。
- 数据库只存 SHA-256 摘要，不能找到原始 token。
- 正常 token 可访问 GET /api/admin/me。
- token 过期、伪造、截断、未知、已撤销均拒绝。
- 每次有效请求更新 last_used_at。
- logout 只撤销当前会话；另一个会话仍有效。
- logout 后旧 token 不能访问。
- 禁用管理员后所有活动会话被撤销；重新启用账号也不能恢复旧 token。
- 普通用户 JWT 访问 admin API 返回 403。
- 管理员 token 访问普通用户写 API 返回 403。

### 8.4 回归与结构

- BE-00、BE-02、BE-03、BE-04 全量回归通过。
- 数据库仍为既有 15 张表；不修改任何 SQL Migration。
- 不修改 API_CONTRACT_V1.0.md。
- Push CI、PR CI 均通过。

## 9. 前端同步

徐同学可并行准备独立 Web 管理后台的：
- 登录页：username/password，登录成功后保存 admin access_token。
- API client：管理请求统一添加 Bearer token。
- 启动时调用 GET /api/admin/me 验证当前会话。
- 退出登录调用 POST /api/admin/auth/logout 并清理本地 token。
- 401 AUTH_EXPIRED/AUTH_INVALID 时清理 token 并返回登录页。
- 不复用小程序普通用户 JWT 或微信登录逻辑。

## 10. 完成定义与 Git 交付

1. 三个认证接口与冻结契约一致。
2. 管理员初始化 CLI 可交互运行。
3. Argon2id 参数、5 次/15 分钟锁定、8 小时不透明 token、撤销机制均通过测试。
4. 普通用户与管理员令牌互相隔离。
5. Python 3.12 + MySQL 8.0.46 全量 pytest 通过，BE-00/02/03/04 无回归。
6. 不修改数据库结构、Migration、冻结 API 契约。
7. 提供实现报告、测试报告、API 示例、CLI 使用说明、Git/CI 记录。
8. 提交到 `backend/be-08a-admin-auth`。
9. 创建 PR，目标分支 `backend-v1.0`。
10. 不自行合并 PR；不修改 `main`、`dev`、`backend-v1.0`。
11. 本轮只完成 BE-08a，不启动 BE-08b 或 BE-05 上传 API。
12. 遇到冻结规格与代码/数据库冲突时暂停并报告，不得擅自修改契约或 Migration。
