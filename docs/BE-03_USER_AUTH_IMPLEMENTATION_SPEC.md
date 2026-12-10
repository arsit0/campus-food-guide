# BE-03 普通用户身份与会话 — 实施规格

> 版本：V1.0-Draft 1  
> 所属分支：\`backend/be-03-auth\`  
> 基础分支：\`backend-v1.0\`  
> 基线提交：\`ce19c9103047a6e6450f038b56f8d4963ccc0991\`（PR #6 合并后）  
> 状态：实施范围已依据冻结基线核对；不修改产品规则、API 契约或数据库结构。  
> 依据：\`docs/API_CONTRACT_V1.0.md\` 第 2 节、\`docs/V1.0_DEVELOPMENT_BASELINE.md\` 第 2 节、\`docs/BACKEND_V1.0_IMPLEMENTATION_PLAN.md\` 的 BE-03、\`database/schema_v1.0.sql\`、BE-00 现有工程代码。

---

## 1. 模块目标与边界

### 1.1 目标

实现微信小程序普通用户的静默身份登录、服务端 JWT 会话签发，以及当前登录用户查询，为 BE-04 评分与收藏、BE-06 投稿、BE-07 社区笔记提供统一的普通用户身份依赖。

### 1.2 本模块只实现两个接口

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | \`/api/auth/wechat\` | 使用 \`wx.login()\` 临时 code 登录，查找/创建普通用户并签发 JWT |
| GET | \`/api/me\` | 验证普通用户 Bearer JWT，返回当前用户资料 |

### 1.3 明确不属于 BE-03

- 不实现管理员登录、管理员 JWT 或管理员会话；管理员认证属于 BE-08a。
- 不实现普通用户退出、refresh token、密码登录、手机号登录或注册接口。
- 不实现昵称/头像更新、微信资料授权、个人资料编辑。
- 不实现评分、收藏、投稿、笔记等业务写接口。
- 不修改 \`app_user\` 或其他数据库表，不新增 Migration，不增加认证支持表。
- 不把 OpenID、微信 session_key 或 AppSecret 返回给前端。
- 不接受客户端直接提交 OpenID、user_id、role 或其他身份声明。
- 不修改 \`docs/API_CONTRACT_V1.0.md\` 和产品基线。
- 不修改小程序前端；前端同步事项单独交给徐同学。
- 不修改 \`main\`、\`dev\` 或 \`backend-v1.0\`；所有实现只提交到当前功能分支。

---

## 2. 冻结 API 契约

### 2.1 POST /api/auth/wechat

请求：

\`\`\`json
{
  "code": "wx.login() 返回的一次性临时 code"
}
\`\`\`

规则：

1. \`code\` 必填且必须是非空字符串。
2. 后端通过微信服务端 \`jscode2session\` 接口换取 OpenID。
3. 不接受客户端提交的 \`openid\`、\`user_id\`、\`role\` 或其他身份字段；请求 Schema 对额外字段采用 forbid。
4. 根据 OpenID 查询 \`app_user\`：
   - 不存在：创建 \`role='user'\`、\`status='active'\` 的用户。
   - 已存在且 \`role='user'\`、\`status='active'\`：登录该用户。
   - 已存在但 \`status='disabled'\`：返回 403 \`ACCOUNT_DISABLED\`。
   - 已存在但 \`role!='user'\`：返回 403 \`FORBIDDEN\`，不得修改或降级其角色。
5. 不从登录请求更新 nickname/avatar_url；这两个字段保持数据库当前值，个人资料能力不在本模块范围内。

成功响应必须严格符合 API_CONTRACT_V1.0：

\`\`\`json
{
  "data": {
    "access_token": "signed-user-token",
    "token_type": "Bearer",
    "expires_in": 604800,
    "expires_at": "2026-12-13T10:30:00Z",
    "user": {
      "user_id": 1001,
      "nickname": null,
      "avatar_url": null,
      "role": "user"
    }
  }
}
\`\`\`

- \`expires_in\` 固定为 604800 秒（7 天）。
- \`expires_at\` 使用 UTC ISO 8601，输出 \`Z\` 时区标记。
- 不额外增加 \`openid\`、\`session_key\`、\`refresh_token\` 或其他字段。

### 2.2 GET /api/me

- 必须使用普通用户 Bearer JWT。
- 读取数据库当前用户记录，不能只从 JWT claims 拼接响应。
- 只返回 API 契约规定的字段：\`user_id\`、\`nickname\`、\`avatar_url\`、\`role\`、\`created_at\`。
- \`created_at\` 以 UTC ISO 8601 格式返回。
- 数据库中用户不存在时返回 401 \`AUTH_INVALID\`。
- 用户已禁用时返回 403 \`ACCOUNT_DISABLED\`。
- 令牌角色不是 \`user\` 或数据库用户角色不是 \`user\` 时返回 403 \`FORBIDDEN\`。

---

## 3. 微信服务端 code 换取 OpenID

### 3.1 服务端调用

调用微信官方接口：

\`\`\`text
GET https://api.weixin.qq.com/sns/jscode2session
    ?appid={APP_WECHAT_APP_ID}
    &secret={APP_WECHAT_APP_SECRET}
    &js_code={wx_login_code}
    &grant_type=authorization_code
\`\`\`

配置项：

| 环境变量 | 用途 | 是否允许提交 Git |
|---|---|---|
| \`APP_WECHAT_APP_ID\` | 小程序 AppID | 可在本地环境配置；不写入代码 |
| \`APP_WECHAT_APP_SECRET\` | 小程序 AppSecret | **禁止** |
| \`APP_USER_JWT_SECRET\` | 普通用户 JWT HS256 签名密钥 | **禁止** |
| \`APP_WECHAT_MOCK_LOGIN_ENABLED\` | 本地开发模拟登录开关，默认 false | 仅配置开关，不含秘密 |

要求：

- 使用项目已有 \`httpx\`，不引入新的 HTTP 客户端。
- 同步 SQLAlchemy Session 与同步路由保持一致；微信请求使用同步 HTTP 客户端。
- 请求超时设为 5 秒；不得对一次性 code 自动重试。
- 检查 HTTP 状态、JSON 结构、微信 \`errcode\` 和非空 \`openid\`。
- \`session_key\` 仅是微信响应中的敏感字段：不保存、不返回、不记录日志。
- \`unionid\` 不在 V1.0 用户身份模型中使用。
- AppSecret、临时 code、OpenID、session_key、JWT 不得写入应用日志。
- 不把完整 URL、query string、微信原始响应或异常原文写入日志。
- HTTP 客户端必须可注入/替换，以便单元测试使用 \`httpx.MockTransport\` 或等效 mock；测试不得访问真实微信服务。

### 3.2 微信错误处理

- 微信明确返回临时 code 无效、已使用或过期（例如官方错误码 40029、40163）：返回 401 \`AUTH_INVALID\`，不向客户端透出微信原始错误文本。
- 微信返回结构异常、缺少 OpenID、网络超时、非预期 HTTP 响应或其他上游故障：返回统一 500 \`INTERNAL_ERROR\`。
- 上游错误只允许记录脱敏后的请求 ID、错误类型和必要的数值错误码；不得记录请求参数、OpenID、AppSecret、session_key 或原始响应。
- 不新增 API 契约之外的错误码。

### 3.3 本地开发模拟登录

后端实施计划要求提供本地开发专用模拟登录开关：

- \`APP_WECHAT_MOCK_LOGIN_ENABLED\` 默认 \`false\`。
- 只有 \`APP_ENVIRONMENT=development\` 时允许启用；当环境为 \`test\` 或 \`production\` 时，若开关为 true，配置校验必须失败或应用拒绝启动。
- 仅支持固定测试 code：\`dev-user-1\`、\`dev-user-2\`，分别映射到固定合成 OpenID：\`dev-openid-user-1\`、\`dev-openid-user-2\`。
- 不接受形如 \`openid=...\` 的任意客户端身份输入，不允许通过 code 任意构造 OpenID。
- 模拟登录只用于本地开发联调；CI 测试通过 mock 微信 HTTP 响应或服务依赖完成，不启用模拟登录开关。
- \`.env.example\` 明确标注模拟登录只可在本地 development 使用；CI 与生产保持关闭。

如果模拟登录开关关闭，必须走真实微信 code 换取流程。

---

## 4. 普通用户 JWT

### 4.1 签发规则

- 使用 PyJWT（HS256）；只允许 \`HS256\`，解码时必须显式指定允许算法列表。
- 密钥从 \`APP_USER_JWT_SECRET\` 环境变量读取；不提供仓库内默认生产密钥，不得硬编码。
- 密钥至少 32 字节；缺失或长度不足时拒绝签发/验证并 fail closed。
- Claims 至少包含：
  - \`sub\`：用户 ID（按 JWT 标准以字符串编码）。
  - \`role\`：固定 \`user\`。
  - \`iat\`：签发时间。
  - \`exp\`：过期时间，iat + 604800 秒。
  - \`iss\`：固定 \`zhongshen-food-api\`。
- 不从请求体接收或复制 role、sub、exp 等 claims。
- 不签发 refresh token，不实现续期接口。
- JWT 不包含 OpenID、昵称、头像或其他不必要的个人信息。

### 4.2 Bearer 验证

建议提供可复用的普通用户依赖，例如 \`get_current_user\`，供 BE-04、BE-06、BE-07 直接使用：

1. 缺少 Authorization：401 \`AUTH_REQUIRED\`。
2. Bearer 格式错误、签名错误、issuer 不匹配、claims 缺失/非法或 token 无法解码：401 \`AUTH_INVALID\`。
3. JWT 已过期：401 \`AUTH_EXPIRED\`。
4. 明确传入管理员不透明 token（\`adm_...\`）访问普通用户接口：403 \`FORBIDDEN\`。
5. JWT 的 role 不是 \`user\`：403 \`FORBIDDEN\`。
6. 解析 \`sub\` 后从数据库读取 \`app_user\)，每次受保护请求均重新核验：
   - 用户记录存在；
   - \`app_user.role='user'\`；
   - \`app_user.status='active'\`。
7. 用户已禁用：403 \`ACCOUNT_DISABLED\`；用户记录不存在：401 \`AUTH_INVALID\`。

不得只信任 JWT 中的 role/status；每次受保护请求必须读取数据库用户状态。不要把普通用户认证依赖与未来 BE-08a 管理员认证依赖混为一体。

### 4.3 不提供的能力

- 普通用户没有服务端 logout endpoint；小程序清除本地 token 即可停止本机使用。
- 不提供 refresh token。
- 不增加用户 session 表或 token 黑名单表。
- 账号禁用通过每次请求查询 \`app_user.status\` 立即生效。

---

## 5. 数据库与并发边界

本模块只使用既有 \`app_user\` 表：

| 字段 | 处理 |
|---|---|
| user_id | 数据库生成，响应和 JWT subject 使用 |
| openid | 微信服务端换取；唯一身份依据 |
| nickname | 不由本接口修改 |
| avatar_url | 不由本接口修改 |
| role | 新用户固定 user；已有记录只读校验 |
| status | 新用户默认 active；每次认证重新校验 |
| created_at | 数据库生成；GET /api/me 返回 |
| updated_at | 由数据库维护 |

约束：

- 不修改 \`schema_v1.0.sql\`，不新增 Migration，不新增表或字段。
- 不调用 \`Base.metadata.create_all()\`。
- 通过 BE-00 的反射 ORM 模型和同步 Session 访问数据。
- OpenID 唯一约束必须保留。
- 对并发首次登录导致的 OpenID 唯一键竞争进行安全处理：发生 IntegrityError 时 rollback，再按 OpenID 查询已创建记录；只有该记录确实是 active 普通用户时才继续签发 token，否则按对应权限错误返回。不得吞掉所有数据库异常。
- 用户创建、事务提交和 JWT 签发顺序清晰；不能在数据库事务未成功提交时向客户端返回有效 token。

---

## 6. 错误响应

沿用 BE-00 的 \`APIError\`、统一异常处理和 request_id，不自行拼装另一套错误 JSON。

| 场景 | HTTP | 错误码 |
|---|---:|---|
| 缺少 code、空 code、请求额外提交 openid/role | 400 | VALIDATION_ERROR |
| 微信 code 无效、已使用或过期 | 401 | AUTH_INVALID |
| 缺少 Bearer Token | 401 | AUTH_REQUIRED |
| JWT 格式、签名、issuer 或 claims 无效 | 401 | AUTH_INVALID |
| JWT 已过期 | 401 | AUTH_EXPIRED |
| 用户记录不存在或 JWT subject 无效 | 401 | AUTH_INVALID |
| 用户账号已禁用 | 403 | ACCOUNT_DISABLED |
| 普通登录命中 admin 角色、或认证角色不匹配 | 403 | FORBIDDEN |
| 微信服务异常、超时或响应不符合预期 | 500 | INTERNAL_ERROR |

错误响应不得包含 JWT、OpenID、微信 code、session_key、AppSecret、数据库 SQL 或堆栈。

---

## 7. 建议代码结构

在 BE-00 现有结构上最小化扩展：

\`\`\`text
backend/app/
├── api/
│   ├── catalog.py
│   └── auth.py
├── core/
│   ├── config.py          # 增加认证与微信配置
│   └── security.py        # JWT 签发、验证与用户认证依赖
├── schemas/
│   └── auth.py            # 微信登录请求/响应、当前用户响应
├── services/
│   └── auth_service.py    # code 换取、用户查找/创建、登录流程
└── main.py                # 注册 auth router
\`\`\`

实现原则：

- 不为两个接口引入不必要的复杂 Repository/DDD 层；沿用当前 BE-02 的代码风格。
- JWT 的签发与验证集中封装，不在业务路由重复写解码逻辑。
- 微信 code 交换与用户创建分开，HTTP 客户端可替换。
- 所有路由使用 \`/api\` 前缀，响应通过 \`success_response\`。
- \`/api/me\` 和未来用户写接口共享同一个 \`get_current_user\` 依赖。
- main.py 只注册新 router，不重构或破坏 BE-00、BE-02。

---

## 8. 配置与依赖交付

必须更新：

1. \`backend/requirements.txt\`：增加 PyJWT（HS256 不需要额外引入大型加密框架）。
2. \`backend/app/core/config.py\`：增加微信 AppID、AppSecret、用户 JWT secret、mock 开关配置；Secret 字段使用 SecretStr。
3. \`backend/.env.example\`：列出所有新增环境变量及说明，不包含真实凭据。
4. \`backend/README.md\`：补充真实微信登录配置、本地模拟登录使用方式和安全边界。
5. \`.github/workflows/backend-ci.yml\`：CI 环境明确为 \`APP_ENVIRONMENT=test\)、\`APP_WECHAT_MOCK_LOGIN_ENABLED=false\)，设置仅用于自动化测试的 JWT secret；不得加入真实微信 AppSecret。
6. 现有 BE-00 / BE-02 配置、数据库连接、日志脱敏和 CI 行为不得回归。

---

## 9. 测试与验收清单

### 9.1 微信 code 交换单元测试

- 正常响应能正确提取 OpenID。
- 请求参数包含正确 AppID、AppSecret、js_code 和 grant_type。
- 缺失 AppID/AppSecret 时 fail closed，不向客户端泄露配置。
- 微信无效 code（40029/40163）返回 AUTH_INVALID。
- 网络超时、非 2xx、非法 JSON、缺失 OpenID 返回统一 INTERNAL_ERROR。
- 测试通过 MockTransport/依赖替换，不访问真实微信服务。
- 捕获日志并断言不包含 AppSecret、code、OpenID、session_key、JWT。

### 9.2 JWT 单元测试

- Claims 包含 sub、role、iat、exp、iss。
- 只允许 HS256；拒绝 none、HS384、HS512 或算法混淆 token。
- issuer 必须等于 \`zhongshen-food-api\`。
- exp 与 iat 差值严格为 604800 秒。
- 正确密钥可验证；错误密钥、签名损坏、claims 缺失/非法返回 AUTH_INVALID。
- 过期 token 返回 AUTH_EXPIRED。
- 缺少或短于 32 字节的密钥不能签发/验证。
- sub 不是有效正整数时拒绝。
- role 不是 user 时拒绝普通用户权限。

### 9.3 API 与 MySQL 8.0.46 集成测试

使用 CI 已创建的隔离数据库和现有 15 表结构；测试用户使用唯一合成 OpenID，测试后清理，不依赖真实微信账号或业务数据。

**POST /api/auth/wechat**
- 新 OpenID 首次登录创建一条 app_user，role=user、status=active。
- 同一 OpenID 再次登录复用原 user_id，不创建重复用户。
- 两个不同 OpenID 登录得到不同 user_id 和互不通用的 token。
- 传入 openid、user_id、role 等额外字段返回 400，不产生用户或权限变化。
- 已禁用用户返回 ACCOUNT_DISABLED。
- OpenID 对应 admin 记录返回 FORBIDDEN，不改变其 role。
- 并发/唯一键竞争不会产生重复用户或泄露 SQL 错误。
- 响应字段与冻结契约完全一致，不包含 openid/session_key/refresh_token。

**GET /api/me**
- 无 Authorization 返回 AUTH_REQUIRED。
- 合法普通用户 token 返回当前数据库用户字段。
- 不同用户 token 只能返回各自资料。
- 过期、错误签名、错误 issuer、损坏 token 分别返回规定错误。
- 数据库用户禁用后，已有 token 立即返回 ACCOUNT_DISABLED。
- 用户记录不存在返回 AUTH_INVALID。
- 管理员不透明 token 或非 user role token 不得作为普通用户身份使用。
- 返回 created_at 为 UTC ISO 8601。

**本地 mock**
- development + 开关 true 时，两个固定 dev code 分别映射到两个固定测试身份。
- 任意未知 dev code 不可构造新身份。
- test/production 环境开启 mock 开关时配置校验失败。
- CI 始终关闭 mock 开关。

**回归**
- BE-00 基础测试通过。
- BE-02 全部测试通过。
- MySQL 8.0.46 全套 pytest 通过。
- 数据库表清单前后完全一致，仍为现有 15 张表；无 DDL。
- CI 不需要微信真实凭据，不访问外网微信 API。

### 9.4 人工验收（需要真实小程序凭据时再做）

真实微信凭据由项目负责人通过本地/测试环境配置提供，不得发在聊天、提交 Git 或写入任务日志。

人工验收步骤：

1. 配置真实 \`APP_WECHAT_APP_ID\`、\`APP_WECHAT_APP_SECRET\` 和随机 \`APP_USER_JWT_SECRET\`。
2. 在微信开发者工具或两台测试设备分别调用 wx.login()。
3. 两个不同微信身份首次登录应创建两个不同 app_user。
4. 同一微信身份再次登录应复用原 user_id。
5. 检查应用日志和数据库：不出现临时 code、AppSecret、session_key 或 JWT 明文；数据库只保存 OpenID，不保存 session_key。
6. 检查 GET /api/me 与 token 过期/禁用行为。

真实微信人工验收不是 CI 的前置条件，但发布联调前必须完成。

---

## 10. 徐同学前端同步任务

BE-03 完成后，前端按冻结基线实现静默登录：

1. 小程序启动时检查本地是否已有应用 token。
2. 若有 token，调用 GET /api/me 验证会话；成功则继续。
3. 若 token 缺失或返回 AUTH_INVALID/AUTH_EXPIRED，调用 \`wx.login()\` 获取一次性 code。
4. 将 code 发送到 POST /api/auth/wechat，保存响应中的 access_token 和 expires_at。
5. 统一 request Service 自动附加 \`Authorization: Bearer <access_token>\`。
6. 收到 AUTH_INVALID/AUTH_EXPIRED 时清除旧 token，并重新执行一次 wx.login 流程；防止无限循环。
7. 收到 ACCOUNT_DISABLED 时停止自动重试，向用户显示账号不可用提示。
8. 公开浏览接口仍允许匿名访问；用户写操作触发登录/重试，后端仍独立鉴权。
9. 不把 wx.login() 误做成必须弹出头像/昵称授权窗口；微信身份登录与个人资料授权是两件事。
10. 不在小程序中放置 AppSecret 或 JWT 签名密钥；它们只能保存在服务端环境。

---

## 11. 完成定义与 Git 交付

BE-03 只有满足以下条件才可申请合并：

- 两个接口路径、请求、响应字段与冻结 API 契约一致。
- 微信 code 由服务端换 OpenID；前端无法伪造 OpenID 或 role。
- JWT 签名、issuer、有效期、错误分类和每次请求数据库状态核验正确。
- 本地 mock 只在 development 开启；CI/test/production 均关闭。
- 测试不访问真实微信服务；真实 AppSecret 不进入 Git。
- BE-00 与 BE-02 无回归；MySQL 8.0.46 全套 pytest 通过。
- 无数据库结构变更，无新增 migration。
- README、.env.example、requirements、CI 与测试交付齐全。
- 提供实现报告、文件清单、测试日志摘要、六类认证失败样例（缺 token、无效 token、过期 token、禁用用户、伪造身份字段、不同用户隔离）和未覆盖项。
- 提交到 \`backend/be-03-auth\`，创建 PR，目标分支为 \`backend-v1.0\`。
- 不自行合并 PR；不推送或修改 \`main\`、\`dev\`、\`backend-v1.0\`。
- 不启动 BE-04、BE-05 或 BE-08a；本模块只完成普通用户身份与会话。

