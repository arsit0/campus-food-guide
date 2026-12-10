# 中深觅食 V1.0 后端模块实施计划

> 文档版本：V1.0  
> 更新日期：2026-12-10  
> 状态：BE-00 已完成并合入 backend-v1.0；业务模块开发正式启动  
> 适用对象：后端负责人、徐同学（小程序/Web 前端）、数据采集成员、测试成员、Codex / DeepSeek Harness

## 0. 文档效力与执行依据

本文件将后端工作拆分为可独立开发、测试和联调的功能模块，作为 V1.0 实施排期与 Agent 任务拆分依据。

开发时必须同时遵守：

1. \`docs/V1.0_DEVELOPMENT_BASELINE.md\`：产品行为和业务规则的总基线。
2. \`docs/API_CONTRACT_V1.0.md\`：唯一字段级 API 契约。路径、方法、字段、类型、认证、分页、错误码和状态转换不得由 Agent 或前端自行修改。
3. \`database/schema_v1.0.sql\`、\`database/migrations/\`、\`docs/DATABASE_DESIGN.md\`：数据库结构、迁移和关系依据。
4. \`docs/IMAGE_STORAGE.md\`：图片路径与存储规则。
5. 本文件：模块边界、依赖关系、前后端同步任务和模块验收要求。

如果文档或代码之间存在冲突，先报告冲突和影响范围，不得自行选择一个版本继续开发。

**当前仓库状态（2026-12-10）：** PR #2 已合并到完整基线分支；PR #3 已将完整产品、数据库、API 契约、小程序源码及本模块计划合并到 \`dev\`；PR #1 的前端交付已随 PR #3 一并进入 \`dev\` 并显示为已合并。当前 \`dev\` 是 V1.0 开发基线，\`main\` 仍保留初始提交，暂不更新。长期后端集成分支 \`backend-v1.0\` 已从整合后的 \`dev\` 创建。

---

## 1. 已确认约束与待确认技术选型

### 1.1 已确认的项目约束

| 项目 | 当前依据 |
|---|---|
| 数据库 | MySQL 8.0.46，现有数据库结构已完成阶段验收 |
| 业务表 | 13 张业务表；迁移 004 另增 2 张管理员认证支持表 |
| 图片存储 | 已确认使用后端本地 `uploads/` 保存文件，业务表保存相对路径；MySQL 与 uploads/ 分开并配套备份 |
| API | `/api` 基础路径、snake_case 字段、统一响应/错误/分页，以 `API_CONTRACT_V1.0.md` 为准 |
| 后端技术栈 | Python 3.12 + FastAPI + SQLAlchemy 2.x + Pydantic 2.x + PyMySQL；已由项目负责人确认 |
| 数据库变更 | 仓库已有编号 SQL Migration（002/003/004）；后续结构变更必须受控并同步更新设计文档 |

### 1.2 已确认的后端技术栈

以下技术栈已由项目负责人于 2026-12-10 确认，BE-00 及后续模块统一采用：

| 项目 | V1.0 决策 |
|---|---|
| Python | 3.12 |
| Web 框架 | FastAPI |
| ORM / 数据访问 | SQLAlchemy 2.x，同步 Session |
| 请求/响应校验 | Pydantic 2.x + pydantic-settings |
| MySQL 驱动 | PyMySQL |
| 测试框架 | pytest |
| 数据库结构迁移 | 沿用经审查的编号 SQL Migration；ORM 不负责建表或改表 |
| 本地开发 | 先本地开发和测试 |
| 联调部署 | 后续建立 HTTPS 测试环境，部署参数在部署阶段确定 |
| 图片存储 | V1.0 使用本地 uploads/；数据库只保存相对路径 |

执行约束：

- 依赖版本范围统一维护在 backend/requirements.txt；CI 使用 Python 3.12 安装并运行测试。
- SQLAlchemy 仅映射和访问现有 15 张表；禁止调用 Base.metadata.create_all()，禁止通过 ORM 自动修改正式数据库结构。
- 不使用 Alembic 自动生成结构变更；数据库结构变更继续通过经审查的编号 SQL Migration。
- 当前 API 契约没有定义分类管理 CRUD；V1.0 不得擅自增加这组接口。
- 不引入 Redis、消息队列、微服务或对象存储作为 V1.0 前置依赖。

### 1.3 已冻结的接口与业务边界

- 小程序和独立 Web 管理后台共用同一后端和 MySQL；Web 管理后台不得直接连接数据库。
- 普通用户微信登录、7 天 HS256 JWT；管理员独立用户名/密码登录、8 小时可撤销不透明会话。
- 餐厅/菜品/笔记图片按 API 契约通过 `POST /api/uploads/images` 上传。
- 产品规则、权限、分页、字段和错误码以 API_CONTRACT_V1.0 为唯一接口依据。
- 投稿驳回后重新提交创建新投稿记录，保留历史记录。

## 2. 模块化原则

采用 **功能纵向切片（Vertical Slice）**：

一个模块不只是写完某一层代码，而是完成一项可用业务所需的后端接口、Schema、Service、数据库访问、权限校验、自动化测试和前端对接说明。

每个模块必须回答五个问题：

1. 用户能完成什么业务？
2. 后端提供哪些 API？
3. 涉及哪些既有数据表？
4. 徐同学需要同步调整哪些页面或 Service？
5. 用什么可复现测试证明模块完成？

模块交付以“业务闭环可验收”为标准，不以文件数量或代码行数作为标准。

## 3. 模块总览

共设置一个基础设施模块、八个功能模块，以及一个贯穿式集成验收阶段。

| 编号 | 模块 | 核心交付 | 前端同步对象 | 主要依赖 |
|---|---|---|---|---|
| BE-00 | 后端基础设施 | FastAPI 工程、数据库连接、统一响应/异常、日志、CI | API 请求封装和环境配置约定 | 无 |
| BE-01 | 初始数据导入 | Excel/图片校验、dry-run、正式导入工具 | 数据采集成员交付 Final_Master | BE-00 |
| BE-02 | 餐厅/菜品目录与发现 | 首页四频道、详情、分类、搜索 | 首页、搜索、菜品/餐厅详情 | BE-00；联调依赖 BE-01 数据 |
| BE-03 | 用户身份与会话 | 微信登录、普通用户 JWT、当前用户 | 小程序启动登录、请求鉴权 | BE-00 |
| BE-04 | 评分与收藏 | 菜品评分、餐厅/菜品收藏 | 评分交互、收藏页面 | BE-02、BE-03 |
| BE-05 | 图片上传与存储 | 上传 API、文件校验、本地存储、清理 | 选图后上传、图片 URL/path 管理 | BE-00；鉴权接入依赖 BE-03 和 BE-08a |
| BE-06 | 餐厅/菜品投稿 | 两类投稿、我的投稿、状态查询 | 发布入口、投稿表单、我的发布 | BE-02、BE-03、BE-05 |
| BE-07 | 社区笔记 | 发布、发现、详情、点赞、收藏、删除 | 发现、笔记发布/详情、我的笔记 | BE-03、BE-05 |
| BE-08 | 管理员认证与管理工作台 | 管理员登录、正式数据管理、投稿/笔记审核 | 独立 Web 管理后台 | BE-00；审核闭环依赖 BE-06、BE-07 |
| BE-09 | 联调、部署与最终验收 | 小程序/Web 联调、HTTPS 测试环境、回归测试 | 两套前端整体联调 | BE-01～BE-08 |

说明：

- BE-08 内部分成 **BE-08a 管理员认证** 和 **BE-08b 管理业务与审核**。BE-08a 可较早并行开发；BE-08b 的投稿和笔记审核分别依赖 BE-06、BE-07。
- BE-05 的 LocalStorageService 和文件校验可以先开发；需要身份认证的上传路由在普通用户/管理员认证依赖就绪后接通。
- BE-04 先实现餐厅、菜品收藏；笔记收藏与点赞放在 BE-07，因为它们依赖笔记可见性和状态规则。
- BE-01 可以先用小型测试 Excel 和测试图片开发，不必等待三名采集同学完成全部数据；真实数据正式导入必须等待 Final_Master。

## 4. 各模块任务定义

### BE-00：后端基础设施

**目标：** 建立后续模块共用的稳定工程底座，不承载具体产品业务。

后端任务：

- 建立 \`backend/\` FastAPI 工程和应用启动入口。
- 配置 Python 3.12、依赖锁定/版本约束和本地运行说明。
- 使用 SQLAlchemy 2.x + PyMySQL 建立同步数据库连接和 Session 管理。
- 按既有 15 张表映射 ORM Model；不自行改表。
- 建立 Pydantic 请求/响应 Schema 的组织方式。
- 统一成功响应、错误响应、分页、request_id 和异常处理。
- 配置 pydantic-settings、环境变量、日志脱敏和 CORS。
- 提供健康检查；健康检查不得泄露数据库凭据或内部配置。
- 建立 pytest 基础结构和 GitHub Actions 后端 CI。
- 在 MySQL 8.0.46 测试服务中执行数据库安装/迁移和后端测试。

建议目录：

~~~text
backend/
├── app/
│   ├── main.py
│   ├── core/          # config、security、exceptions、logging
│   ├── db/            # session、models
│   ├── schemas/
│   ├── api/v1/
│   ├── services/
│   └── repositories/
├── scripts/
├── tests/
├── uploads/
├── .env.example
└── requirements.txt
~~~

技术实现建议：

- 采用同步 SQLAlchemy + PyMySQL；数据库访问使用同步 Session，避免在 async 路由中直接执行阻塞式数据库操作。
- 不调用 \`Base.metadata.create_all()\`。
- 不以 Alembic 自动生成结构变更；数据库结构变更只通过经审查的编号 SQL Migration。
- 初期不为简单 CRUD 引入复杂 DDD、微服务或多层抽象。

徐同学同步任务：

- 统一小程序 API_BASE_URL 配置位置。
- 确认页面只调用前端 Service，不直接拼接 API。
- 前端适配层负责把后端 snake_case 转换为页面所需 view model；不要要求后端改成 camelCase。

验收：

- 本地可以启动 FastAPI。
- 可以连接独立 MySQL 8.0.46 开发库。
- 15 张表的结构与数据库基线一致。
- ORM 启动不会创建、删除或修改表。
- 统一响应、异常和分页样例通过测试。
- 日志不输出 AppSecret、OpenID、密码、JWT 或管理员原始 Token。
- CI 能在干净环境安装依赖、连接 MySQL 并执行测试。

交付物：工程骨架、依赖文件、.env.example、启动说明、数据库连接测试、CI 工作流。

### BE-01：初始数据导入与数据质量

**目标：** 将采集同学整理的 Excel 和图片目录可靠地导入正式数据库。

后端任务：

- 实现 \`scripts/import_initial_data.py\`。
- 读取最终 Excel 的 restaurants、dishes、categories 三个工作表。
- 校验 R 编号、D 编号和 import_code 唯一性。
- 校验菜品 restaurant_import_code 是否能关联到餐厅。
- 校验 category 字典、价格、初始评分和必填字段。
- 校验 GCJ-02 坐标字段、来源信息及经纬度范围；来源不明的坐标不得自动视为 GCJ-02。
- 根据 import_code 匹配 images/restaurants/ 和 images/dishes/ 图片。
- 校验真实图片格式、可解码性和文件缺失。
- 默认执行 dry-run，只输出校验报告，不写正式数据。
- 正式导入前再次确认目标数据库；使用事务写入数据。
- 图片复制到 uploads/；导入失败时提供清理/回滚方案。
- 使用 import_code 防止重复导入，重复执行不得静默产生重复餐厅或菜品。
- 导入报告列出成功数、失败数、缺图项、重复项、坐标疑点和跳过原因。

数据表：app_user（不由初始数据脚本写入）、category、restaurant、dish。正式数据不得通过 SQL 脚本硬编码在代码中。

徐同学同步任务：

- 无页面功能开发任务。
- 与数据采集成员确认最终餐厅、菜品、分类字段及图片编号约定。
- 使用正式导入数据作为后续页面联调数据，不再把 Mock 样例当正式数据。

验收：

- dry-run 不修改数据库。
- 错误 Excel、重复编号、无效餐厅引用、未知分类、非法评分/价格和缺失图片均能明确报告。
- 合法测试包可以完整导入。
- 同一数据包重复导入不会产生重复记录。
- 导入后餐厅、菜品、分类数量及图片路径可核对。
- 原始数据包和图片不提交 Git。

交付物：导入脚本、样例模板、dry-run 报告、正式导入报告和数据核对记录。

### BE-02：餐厅/菜品目录与发现

**目标：** 让小程序首页、搜索和详情从真实数据库读取餐厅、菜品和分类。

API：

- GET /api/dishes
- GET /api/dishes/{dish_id}
- GET /api/restaurants
- GET /api/restaurants/{restaurant_id}
- GET /api/categories
- GET /api/search?q=...

后端任务：

- 按 API 契约实现 Restaurant、Dish、Category 对象。
- 只公开 active 菜品及其 active 餐厅；餐厅列表展示全部 active 餐厅，不做运行时半径过滤。
- 实现推荐、附近、最新、平价四个频道。
- 推荐：随机抽取最多 30 道有效菜品，再按未舍入综合评分、用户评分人数、dish_id 排序；无评分菜品排在有评分菜品之后。
- 附近：按餐厅到东南门固定 GCJ-02 参考点的 Haversine 直线距离排序。
- 最新：按菜品 created_at 倒序。
- 平价：按 price 升序，null 价格排在有价格菜品之后。
- 菜品详情返回所属餐厅；餐厅详情返回该店正常上架菜品。
- 搜索只匹配菜品名称、餐厅名称和分类名称；不搜索描述、cuisine、tags。
- 正确处理分页、空值、无效 ID 和下架状态。
- 匿名读取可用；携带有效普通用户令牌时按契约附带 my_score、is_favorited 等状态。

数据表：restaurant、dish、category；评分与收藏状态在 BE-04 接入。

徐同学同步任务：

- 将首页四频道从 Mock 切换到真实菜品 API。
- 将搜索改为菜品/餐厅/分类三类搜索，移除 cuisine、tags、描述等未批准搜索条件。
- 接入菜品详情、餐厅详情和同店菜品列表。
- 将当前“东校区/西校区”模拟距离选择改为“默认位置/当前位置”语义。
- 默认附近排序使用服务端 distance_m；用户主动选择当前位置后，前端获取 GCJ-02 位置并在本地重排，不把坐标发给后端。
- 通过独立 adapter 将 snake_case API 数据映射为页面展示模型。

当前前端需重点整改：

- \`services/food-service.js\` 目前读取本地 Mock，并按 likeCount 排推荐；需切换为 API 和 rating_score。
- \`services/request.js\` 目前只有基础 wx.request 包装，尚无真实业务 Service 调用。
- 移除模拟校区距离、tags/cuisine 筛选和点赞数排序。
- 菜品与餐厅展示遵守单图路径方案，不再依赖未批准的详情图集。

验收：

- 四频道排序与产品基线一致。
- 搜索范围严格符合契约。
- 餐厅与菜品双向关联正确。
- 下架餐厅的菜品不进入公开列表。
- 固定点距离正确；后端不接收或保存用户当前位置。
- 分页无重复、无遗漏，详情错误按契约返回。

### BE-03：用户身份与会话

**目标：** 完成微信小程序普通用户身份识别和服务端会话。

API：

- POST /api/auth/wechat
- GET /api/me

后端任务：

- 使用 wx.login() 的一次性 code，由后端调用微信服务端接口换取 OpenID。
- 按 OpenID 查找或创建 app_user；新用户 role=user、status=active。
- 前端不得直接提交 OpenID 作为登录凭据。
- 使用 HS256 签发 7 天有效 JWT；密钥仅从环境变量读取。
- 每次受保护请求核验用户 status=active。
- 不提供 refresh token；过期后由小程序重新 wx.login()。
- OpenID、微信 code、JWT 不写入日志。
- 支持本地开发专用模拟登录开关；测试和生产环境必须关闭。

数据表：app_user。微信 AppID/AppSecret 由项目负责人通过环境配置提供，不提交 Git。

徐同学同步任务：

- 在 app.js 启动流程检查本地会话。
- 会话缺失或失效时调用 wx.login()，将 code 交给后端。
- 在统一 request Service 中自动附加普通用户 Bearer Token。
- 处理 401、403、ACCOUNT_DISABLED 和会话过期。
- 公开浏览不强制登录；评分、收藏、投稿、笔记发布、点赞、删除等写操作触发登录。
- 不把 wx.login() 误做成必须弹出头像/昵称资料授权窗口；个人资料是独立的可选能力。

验收：

- 两个微信测试身份相互隔离。
- 前端伪造 OpenID 或 role 不能提升权限。
- 过期或禁用用户不能继续写入。
- JWT 签名、有效期和错误响应正确。
- 日志不包含敏感凭据。

### BE-04：评分与收藏

**目标：** 完成菜品评分、餐厅收藏和菜品收藏的服务端持久化。

API：

- POST /api/dishes/{dish_id}/rating
- POST /api/restaurants/{restaurant_id}/favorite
- DELETE /api/restaurants/{restaurant_id}/favorite
- POST /api/dishes/{dish_id}/favorite
- DELETE /api/dishes/{dish_id}/favorite
- GET /api/me/favorites?type=restaurant|dish

后端任务：

- 同一用户对同一菜品只有一条评分；重复提交更新自己的评分。
- 评分范围 1～5，最多两位小数。
- 综合评分由后端统一计算，初始评分权重 w0=5。
- 评分和排序使用未舍入值。
- 收藏、取消收藏均幂等；重复操作不得产生重复记录或错误计数。
- 用户只能操作自己的评分和收藏。
- 匿名读取时 is_favorited=false、my_score=null；登录读取按当前用户返回状态。
- 公开数据不泄露收藏用户清单。

数据表：dish_rating、favorite、dish_favorite。note_favorite 在 BE-07 随笔记模块接入。

徐同学同步任务：

- 增加菜品评分交互并展示综合评分、用户评分人数和本人评分。
- 推荐频道以服务端 rating_score 展示和排序，不再以点赞数代替评分。
- 将菜品收藏改为服务端操作。
- 补充餐厅收藏入口；当前前端审查未发现餐厅收藏能力。
- 收藏页接入餐厅和菜品两类服务端列表；笔记收藏在 BE-07 完成后接入。
- 账号切换后按服务端身份刷新收藏，不将本地缓存作为权威数据。

验收：

- 同一用户重复评分是更新而非新增。
- 多用户评分后的加权结果正确。
- 收藏/取消收藏重复调用幂等。
- 用户 A 不能修改用户 B 的评分或收藏。
- 账号切换后收藏数据隔离。

### BE-05：图片上传与存储

**目标：** 提供统一的图片上传能力，为餐厅、菜品投稿和社区笔记复用。

API：

- POST /api/uploads/images

请求使用 multipart/form-data，字段为 file、purpose；purpose 仅允许 restaurant_cover、dish_image、note_image。

后端任务：

- 定义 StorageService 接口和 LocalStorageService 实现。
- 图片保存到 backend/uploads/，按对象类型和年月组织目录。
- 数据库保存相对路径，API 返回 image_path、HTTPS url、mime_type、size_bytes。
- 使用 UUID 文件名，不信任客户端原始文件名、扩展名或 MIME。
- 服务端验证真实文件类型、签名、大小和可解码性。
- 上传大小限制、分辨率和压缩策略配置化。
- JPG/JPEG、PNG、WebP 按契约支持；HEIC/HEIF 通过真实设备样本测试后决定是否转码。
- 路径拼接必须防止路径穿越。
- 普通用户只能将自己上传的图片用于允许的投稿/笔记；管理员上传遵循管理员权限。
- 图片被业务记录引用前应处于受控临时状态；正式创建业务记录后完成路径归档。
- 数据库事务失败、用户放弃发布或文件删除失败时，提供可重试清理机制。
- 不新增通用图片业务表，不把图片二进制存入 MySQL。

数据表：不新增表。路径写入 restaurant、dish、restaurant_submission、dish_submission；笔记图片写入 community_note_image。

徐同学同步任务：

- 选图后通过 wx.uploadFile 上传，不再只保存本机文件路径。
- 一次请求上传一张图片，按 API 返回的 image_path 组装后续业务请求。
- 笔记最多上传 9 张，并保持 image_paths 顺序。
- 展示使用服务端返回的 HTTPS url；image_path 仅作为业务提交字段。
- 上传失败时保留表单状态并允许单张重试。

验收：

- 伪造扩展名、MIME、损坏文件、超限文件均被拒绝。
- 不同用户不能互相引用临时上传文件。
- 图片 URL 可访问且路径不泄露服务器绝对路径。
- 数据库事务失败不会遗留无法识别的正式文件。
- 清理任务可安全重试，不删除仍被正式记录引用的图片。

### BE-06：餐厅/菜品投稿

**目标：** 完成普通用户提交新餐厅和新菜品，以及查看自己的投稿状态。

API：

- POST /api/submissions/restaurants
- POST /api/submissions/dishes
- GET /api/me/submissions?type=restaurant|dish

后端任务：

- 新餐厅投稿必填 name、address；description、cover_image_path 可空；用户不提交坐标。
- 新菜品投稿必填 restaurant_id、category_id、dish_name；餐厅必须存在且 active；price 不得小于 0。
- 投稿者由普通用户 Token 决定，不能由请求体指定 user_id。
- 创建后状态为 pending；投稿内容不进入普通用户正式目录。
- 我的投稿支持餐厅、菜品分别查询和合并查询。
- 返回 status、review_note、created_at、reviewed_at 和对应投稿内容。
- 驳回后用户重新投稿必须创建新记录，不覆盖旧记录。
- 投稿图片必须属于当前用户并符合 purpose。

数据表：restaurant_submission、dish_submission。

徐同学同步任务：

- 将中央发布入口调整为三个选项：推荐餐厅、推荐菜品、分享笔记。
- 新增餐厅投稿表单：名称、地址、介绍、封面图；不要求用户选地图坐标。
- 新增菜品投稿表单：选择已上架餐厅、分类、菜品名称、介绍、价格、图片。
- “我的发布”改为餐厅投稿/菜品投稿的合并入口，二级页面区分两类和审核状态。
- 不允许通过编辑原驳回记录来重新提交；重新投稿创建新记录。
- 不将审核中的投稿混入首页正式目录。

验收：

- 未登录用户不能投稿。
- 用户不能伪造投稿者 ID。
- 菜品不能关联不存在或下架的餐厅。
- 投稿默认 pending，公开目录不可见。
- 我的投稿只能看到本人记录。
- 驳回后重新提交创建新记录，历史记录保留。

### BE-07：社区笔记

**目标：** 完成独立社区笔记的发布、发现、互动和删除闭环。

API：

- POST /api/notes
- GET /api/notes
- GET /api/notes/{note_id}
- GET /api/me/notes
- DELETE /api/notes/{note_id}
- POST /api/notes/{note_id}/like
- DELETE /api/notes/{note_id}/like
- POST /api/notes/{note_id}/favorite
- DELETE /api/notes/{note_id}/favorite
- GET /api/me/favorites?type=note

后端任务：

- 标题和正文必填；图片可选，最多 9 张。
- 不接受 restaurant_id、dish_id、topics 等字段。
- 发布后 pending；只有 approved 且未逻辑删除的笔记进入公开列表和详情。
- 列表按 created_at 降序，再按 note_id 降序。
- 我的笔记显示本人笔记及审核状态、驳回原因、审核时间。
- 用户只能删除自己的笔记；不提供编辑接口。
- 删除采用逻辑删除，清理图片行、点赞和收藏关系；磁盘文件删除失败进入可重试清理流程。
- 点赞和取消点赞幂等；点赞数公开。
- 收藏和取消收藏幂等；收藏数不公开。
- 只允许对 approved 且未删除的笔记点赞/收藏。
- 管理员审核能力由 BE-08 实现。

数据表：community_note、community_note_image、note_like、note_favorite。

徐同学同步任务：

- 将发现页从本机笔记切换为服务端审核通过笔记。
- 笔记发布仅保留标题、正文、0～9 张图片。
- 删除话题选择、餐厅/菜品关联和编辑功能。
- 笔记详情接入点赞、收藏、删除本人笔记。
- “我的笔记”显示审核状态、驳回原因和下架状态。
- 笔记收藏接入收藏页；不增加“我点赞的笔记”列表。
- 删除本地草稿/本机笔记作为正式数据源的依赖；如保留草稿，仅作为本地未提交草稿，不可显示为已发布。

验收：

- pending/rejected/offline/deleted 笔记不出现在公开接口。
- 用户不能编辑或删除他人笔记。
- 点赞/收藏重复操作幂等。
- 点赞数公开、收藏数不公开。
- 删除后公开内容消失，互动关系清理，审核记录保留。
- 图片顺序和最多 9 张约束正确。

### BE-08：管理员认证与管理工作台

**目标：** 为独立 Web 管理后台提供管理员认证、正式数据管理和审核能力。

分为两个子模块：

**BE-08a 管理员认证**（可提前并行）：

- POST /api/admin/auth/login
- POST /api/admin/auth/logout
- GET /api/admin/me
- 使用迁移 004 的 admin_credential、admin_session。
- Argon2id 密码哈希；连续 5 次失败锁定 15 分钟。
- 管理端不透明 Token 有效 8 小时；数据库只存 SHA-256 摘要。
- 支持退出撤销、过期检查、账号禁用后撤销全部活动会话。
- 提供一次性交互式管理员初始化 CLI；不插入默认账号，不开放注册或公开密码重置 API。
- 普通用户 JWT 不得访问管理接口；管理员 Token 不得用于普通用户写操作。

**BE-08b 管理业务与审核**：

正式餐厅管理：
- GET /api/admin/restaurants
- GET /api/admin/restaurants/{restaurant_id}
- PATCH /api/admin/restaurants/{restaurant_id}

正式菜品管理：
- GET /api/admin/dishes
- GET /api/admin/dishes/{dish_id}
- PATCH /api/admin/dishes/{dish_id}

投稿审核：
- GET /api/admin/submissions
- GET /api/admin/submissions/restaurants/{submission_id}
- GET /api/admin/submissions/dishes/{submission_id}
- 餐厅/菜品投稿分别提供 approve、reject 操作。

笔记审核：
- GET /api/admin/notes
- GET /api/admin/notes/{note_id}
- POST approve、reject、offline 操作。

后端任务：

- 所有管理接口必须验证管理员不透明 Token、会话有效性、账号状态和 role。
- 管理员可修改正式餐厅/菜品、逻辑下架和重新上架。
- 餐厅投稿审核通过前必须补齐并核对 GCJ-02 坐标。
- 投稿通过时正式记录创建和投稿状态更新必须处于同一数据库事务。
- 仅 pending 投稿允许 approve/reject；重复审核返回契约规定的状态错误。
- 笔记仅允许 pending -> approved/rejected、approved -> offline。
- reviewer_id、updated_by 等字段由服务端从当前管理员会话写入，不接受客户端指定。
- 分类 V1.0 只读，不开发分类管理 CRUD。
- 地图 POI 服务商和 Web 地图组件属于后续前端/部署选型，不得因此改变坐标契约。

数据表：admin_credential、admin_session；业务操作涉及 restaurant、dish、restaurant_submission、dish_submission、community_note。迁移 004 已存在，不得重复新增或修改其表结构。

徐同学同步任务：

- 独立建设 Web 管理后台，不把管理员页面塞入微信小程序。
- Web 技术栈由徐同学结合团队情况选定，须通过 API 调用后端，不得直连 MySQL。
- 页面至少包含管理员登录、餐厅管理、菜品管理、餐厅/菜品投稿审核、社区笔记审核。
- 餐厅投稿审核需要地图 POI 搜索/选点 UI，提交 GCJ-02 坐标和 location_note。
- 管理列表支持契约规定的筛选和分页；V1.0 不扩展批量操作或独立审计系统。

验收：

- 未登录和普通用户不能访问管理接口。
- 管理员会话过期、退出或账号禁用后不能继续操作。
- 密码失败锁定机制正确。
- 审核操作有权限校验、状态校验和事务回滚测试。
- 管理员修改/下架数据后，小程序公开目录结果正确。
- Web 管理后台只通过 API 访问业务数据。

### BE-09：前后端联调、部署与最终验收

**目标：** 将已通过模块验收的后端与小程序、Web 管理后台集成为可演示 V1.0。

任务：

- 使用独立测试数据库，不连接或覆盖已有真实数据。
- 部署 HTTPS 测试环境。
- 配置小程序合法 request/upload/download 域名和 Web CORS。
- 通过环境变量配置 AppID/AppSecret、JWT Secret、数据库凭据和图片访问域名。
- 关闭所有模拟登录和 Mock 数据正式入口。
- 完成小程序业务闭环、Web 管理后台审核闭环。
- 完成华为/iPhone 真机定位排序和 wx.openLocation() 导航验收。
- 配置 MySQL 与 uploads/ 同批次备份和恢复检查。
- 生成最终接口测试、权限测试、图片测试和部署验收报告。

验收：所有 V1.0 业务闭环可复现；API 契约一致；测试结果有命令、环境、结果和证据；不存在依赖本机 Mock 才能运行的核心业务。

## 5. 模块依赖与并行安排

| 批次 | 可推进模块 | 说明 |
|---|---|---|
| A | BE-00 | 必须先完成，提供工程、数据库和测试底座 |
| B | BE-01、BE-02、BE-03、BE-08a、BE-05 存储核心 | 可并行；BE-02 可用测试 fixture 开发，不必等真实数据 |
| C | BE-04、BE-05 上传路由 | BE-04 等待目录与用户认证；上传路由等待用户/管理员认证 |
| D | BE-06、BE-07 | 可并行；两者依赖用户认证和图片上传 |
| E | BE-08b | 正式数据 CRUD 可提前做；投稿审核等待 BE-06，笔记审核等待 BE-07 |
| F | BE-09 | 各模块接口冻结、自动化测试通过后进行整体联调和部署 |

依赖关系概览：

~~~text
BE-00 基础设施
  ├── BE-01 初始数据导入
  ├── BE-02 目录与发现 ───────┐
  ├── BE-03 用户认证 ────────┼── BE-04 评分与收藏
  ├── BE-05 图片存储核心 ────┤
  └── BE-08a 管理员认证 ─────┘
                               
BE-03 + BE-05 + BE-02
  ├── BE-06 餐厅/菜品投稿 ─────┐
  └── BE-07 社区笔记 ─────────┼── BE-08b 管理业务与审核
BE-08a 管理员认证 ─────────────┘
                                      │
                                  BE-09 联调与验收
~~~

BE-05 的存储核心可以在 BE-00 后开发；上传 API 的认证接入等待 BE-03 和 BE-08a。BE-08a 可与 BE-02/03 并行，BE-08b 分为不依赖投稿的正式数据管理，以及依赖投稿/笔记模块的审核部分。

## 6. 徐同学前端同步任务总表

| 后端模块 | 小程序前端同步任务 | Web 管理后台同步任务 | 可开始时间 |
|---|---|---|---|
| BE-00 | API_BASE_URL、统一 request/adapter 约定 | 确定 API client 和环境配置约定 | 现在 |
| BE-01 | 无 UI；使用最终数据联调 | 无 | 数据采集包可用后验收 |
| BE-02 | 首页、四频道、搜索、餐厅/菜品详情、分类、距离展示 | 无 | 现在可先改适配层；接口可用后联调 |
| BE-03 | app.js 静默登录、Token 保存、请求附加 Bearer、401 处理 | 无 | 现在可先实现认证 Service |
| BE-04 | 菜品评分、餐厅/菜品收藏、收藏列表 | 无 | API 契约已冻结，可先做 UI |
| BE-05 | wx.uploadFile、上传进度/失败重试、图片 URL 展示 | 管理员图片上传调用同一 API | 现在可先改上传 Service |
| BE-06 | 发布类型选择、餐厅/菜品投稿表单、我的投稿 | 无 | 现在可先做表单 UI |
| BE-07 | 发现、笔记发布/详情、点赞/收藏/删除、我的笔记 | 无 | 现在可先移除未批准的编辑/话题/关联功能 |
| BE-08 | 无管理员功能放入小程序 | 独立 Web 管理后台、登录、餐厅/菜品管理、投稿/笔记审核 | 现在可搭 UI，接口就绪后联调 |
| BE-09 | 真机联调、移除正式流程中的 Mock、体验验收 | Web 集成验收 | 后端模块完成后 |

### 当前前端代码与正式方案的关键差异

| 现有代码/能力 | 当前状态 | 对接时调整 |
|---|---|---|
| services/request.js | 只有基础 wx.request 包装，未接业务 | 增加 base URL、Bearer Token、统一错误处理和超时策略 |
| services/food-service.js | 本地 Mock、按 likeCount 排推荐 | 改为 API Service + adapter；使用 rating_score |
| 首页附近/校区选择 | 东/西校区模拟距离 | 改为默认东南门/用户主动当前位置排序 |
| 搜索 | 搜索 tags、cuisine、description | 只保留菜品名、餐厅名、分类名 |
| 收藏 | 本机存储，缺少餐厅收藏 | 接入服务端餐厅、菜品、笔记三类收藏 |
| services/post-service.js | 本地笔记、草稿和收藏 | 正式笔记改为服务端数据；本地草稿仅可作为未提交草稿 |
| services/post-images.js | 仅本地选图/保存 | 接入 wx.uploadFile 和后端图片路径 |
| pages/compose/compose.js | 笔记编辑、topics、餐厅/菜品关联 | 发布入口拆成餐厅投稿、菜品投稿、分享笔记；笔记移除编辑/topics/关联 |
| pages/profile/profile.js | 固定访客和本地记录 | 接入真实用户、我的投稿、我的笔记 |
| Web 管理后台 | 当前整合分支未包含 Web 管理后台源码 | 徐同学独立创建 Web 前端项目，按 BE-08 API 开发 |

前端页面可以先完成静态 UI、Service 接口和数据 adapter，不必等待后端全部实现。每个模块接口可用后再逐项联调。

## 7. 数据表与模块归属

| 既有数据表 | 主要模块 | 说明 |
|---|---|---|
| app_user | BE-03、BE-08 | 普通用户微信身份；管理员身份仍映射 app_user(role=admin) |
| category | BE-01、BE-02 | 初始导入、只读查询 |
| restaurant | BE-01、BE-02、BE-08 | 初始导入、公开查询、管理员修改/下架 |
| dish | BE-01、BE-02、BE-08 | 初始导入、公开查询、管理员修改/下架 |
| favorite | BE-04 | 餐厅收藏 |
| dish_favorite | BE-04 | 菜品收藏 |
| dish_rating | BE-04 | 菜品评分 |
| restaurant_submission | BE-06、BE-08 | 餐厅投稿及管理员审核 |
| dish_submission | BE-06、BE-08 | 菜品投稿及管理员审核 |
| community_note | BE-07、BE-08 | 笔记主体及审核状态 |
| community_note_image | BE-05、BE-07 | 笔记图片路径和顺序 |
| note_like | BE-07 | 笔记点赞 |
| note_favorite | BE-07 | 笔记收藏 |
| admin_credential | BE-08a | 管理员凭据，迁移 004 已建立 |
| admin_session | BE-08a | 管理员不透明会话，迁移 004 已建立 |

V1.0 不因模块拆分而增加新业务表。若实现时确实发现现有结构无法满足冻结契约，必须先提交问题说明、影响分析和迁移草案，等待项目负责人批准。

## 8. 每个模块的统一交付标准

模块只有同时满足以下条件才标记完成：

1. **范围清楚：** 本模块 API、数据表、文件改动和明确不做事项列出。
2. **契约一致：** 请求、响应、错误、权限、分页与 API_CONTRACT_V1.0 一致。
3. **实现完整：** API、Schema、Service、数据库访问和必要文件处理均完成。
4. **测试通过：** 单元测试、MySQL 集成测试、权限/状态测试覆盖本模块关键规则。
5. **前端可接入：** 提供请求示例、响应示例、错误处理说明和前端对接注意事项。
6. **变更可审查：** 提交文件清单、迁移（如有）、测试命令及实际结果。
7. **无虚报：** 未运行的测试标记为未执行；模拟通过不能写成真实联调通过。

每个模块 PR 描述至少包含：

~~~text
模块编号：
业务目标：
对应 API：
涉及数据表：
修改文件：
数据库迁移：
前端需要同步的内容：
测试命令：
实际测试结果：
未完成事项/风险：
~~~

## 9. Git 分支与 Agent 协作

当前仓库已完成 V1.0 基线整合，采用以下分支策略：

- \`main\`：稳定、可交付版本。
- \`dev\`：前后端集成分支。
- \`backend-v1.0\`：后端 V1.0 集成分支。
- \`backend/be-01-data-import\`、\`backend/be-02-catalog\` 等：单模块短期开发分支，完成后 PR 合入 backend-v1.0。
- 徐同学的小程序和 Web 前端分支按模块推进，完成后 PR 合入 dev。
- 后端阶段性集成通过后，由 backend-v1.0 PR 合入 dev；最终验收后再合入 main。

约束：

- 不直接向 main 推送开发代码。
- 不允许两个 Agent 同时修改同一模块的同一组文件；任务开始前明确文件所有权。
- 一个 PR 尽量只交付一个模块，避免跨模块大范围混改。
- 不提交 .env、AppSecret、数据库密码、JWT Secret、真实用户数据和批量原始图片。
- Agent 开始任务前必须阅读总基线、API 契约、数据库设计和本模块说明。
- Agent 不得自行修改产品规则、API 字段、数据库表结构或认证边界。
- 每次交付必须提供文件清单、测试命令、测试结果和未完成项。

## 10. V1.0 不纳入范围

不实现 AI 推荐、复杂个性化算法、评论、关注、私信、话题、笔记编辑、笔记与餐厅/菜品关联、用户位置上传/持续跟踪、小程序内导航引擎、第三方导航 SDK、动态分类管理 CRUD、对象存储、Redis、消息队列和微服务拆分。

## 11. 当前状态与下一步

BE-00 已完成并通过 GitHub Actions 验收，PR #5 已合并到 `backend-v1.0`。CI 在隔离 MySQL 8.0.46 环境中执行完整 schema 与 migrations 002/003/004，并完成后端测试（14 passed）。ORM 反射前后数据库表清单保持原有 15 张，无建表或删表操作。

当前分支状态：

- `main`：保持原始稳定版本；本阶段所有开发均不得直接推送或合并到 main。
- `dev`：完整 V1.0 产品、数据库、API 契约和前端基线；后续用于前后端集成。
- `backend-v1.0`：已包含 BE-00 基础设施；后端功能模块 PR 的唯一集成目标。
- `backend/be-00-foundation`：已完成并合并，可保留作历史记录。

下一阶段可启动 BE-01、BE-02、BE-03、BE-08a 和 BE-05 存储核心。考虑到前端同步价值，建议优先启动 BE-02（餐厅/菜品目录与发现），使用隔离测试数据/fixture 开发，不必等待最终数据采集包；BE-01 同步使用小型测试 Excel 和测试图片开发导入工具，真实数据正式导入必须等待 Final_Master。

每个模块从 `backend-v1.0` 创建独立功能分支，完成后通过 PR 合入 `backend-v1.0`。后端阶段性集成完成后，才通过 PR 将 `backend-v1.0` 合入 `dev`；最终验收后再由负责人决定是否合入 `main`。

**推进方式：一次只认领一个后端模块作为主交付；模块验收后再合入后端集成分支；徐同学按相同模块编号同步前端适配。所有开发 PR 均不得以 main 为目标分支。**
