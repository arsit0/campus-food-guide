# 数据库设计说明（V1.0）

> 目标数据库：MySQL 8.0.16+；V1.0 13 张业务表已在独立 MySQL 8.0.46 环境完成验收。完整空库安装入口为 database/schema_v1.0.sql；已有八表升级使用 migrations/002，GCJ-02 字段语义修订使用 migrations/003；管理端认证支持表由 migrations/004 增量新增。历史 database/schema.sql 不作为 V1.0 安装入口。

## 1. 设计原则

- 围绕 V1.0 已确认业务设计，尽量做减法。
- 正式数据与用户投稿分开存储。
- 菜品是首页推荐与评分对象，餐厅是菜品归属主体。
- 用户笔记是独立社区内容，不关联餐厅或菜品。
- 使用外键、唯一约束和事务维护完整性。
- 正式餐厅和菜品通过状态字段逻辑下架。
- 图片文件存储于后端 uploads/，数据库只保存相对路径。
- 初始数据采集编号与数据库自增主键分离：import_code 用于采集和导入，restaurant_id/dish_id 用于业务关联。
- 餐厅经纬度及校区固定参考坐标统一采用 GCJ-02，不得混存 WGS-84、BD-09。

## 2. V1.0 业务数据表（13 张）

| 表 | 用途 |
|---|---|
| app_user | 用户及管理员身份 |
| category | 菜品分类 |
| restaurant | 正式餐厅 |
| dish | 正式菜品 |
| favorite | 用户收藏餐厅 |
| dish_rating | 用户对菜品的评分 |
| restaurant_submission | 新餐厅投稿及审核 |
| dish_submission | 新菜品投稿及审核 |
| community_note | 社区笔记正文、作者、审核状态及删除状态 |
| community_note_image | 笔记图片路径和展示顺序 |
| dish_favorite | 用户收藏菜品 |
| note_like | 用户点赞笔记 |
| note_favorite | 用户收藏笔记 |

前八张表属于此前已验收的数据库阶段成果；后五张表是 V1.0 社区及收藏扩展。新增表通过 `database/migrations/002_add_community_notes_and_favorites.sql` 增量创建，并使用 `database/validation/verify_002_community_tables.sql` 核验结构。迁移不修改原八张表。

## 3. 主要字段

### app_user
user_id 主键；openid 微信身份标识，唯一；nickname、avatar_url；role（user/admin）；status；created_at、updated_at。

### category
category_id 主键；category_name 唯一；description、status、sort_order。

### restaurant
- restaurant_id：数据库自增主键。
- import_code：初始数据采集编号，例如 R0001；可空唯一。初始导入数据必须填写，用户投稿转正式数据时允许为 NULL。
- name、address：餐厅名称和详细地址。
- latitude、longitude：GCJ-02 十进制度数，分别为纬度和经度。
- location_source：位置来源，例如团队定位小程序采集、管理员地图 POI 搜索。
- location_accuracy_m：仅记录采集工具明确提供的现场定位水平精度，单位米；可空。地图 POI 搜索或手动选点未提供精度时留空。
- location_note：入口、商场楼层、店铺号等位置备注。
- description：餐厅介绍。
- cover_image_path：单张封面图相对路径。
- status（active/offline）、created_by、updated_by 和时间戳。

### dish
- dish_id：数据库自增主键。
- import_code：初始数据采集编号，例如 D0001；可空唯一。
- restaurant_id：所属正式餐厅外键。
- category_id：唯一主要分类外键。
- dish_name、description、price、image_path、initial_score、status、created_by、updated_by 和时间戳。
- initial_score 范围为 1～5，可空。

### favorite
user_id、restaurant_id 组成联合主键，另有 created_at。防止同一用户重复收藏同一家餐厅。

### dish_rating
rating_id 主键；user_id、dish_id 外键；score、created_at、updated_at。UNIQUE(user_id,dish_id)，每位用户对每道菜保留一条有效评分；用户可以修改自己的评分。score 范围为 1～5。

### restaurant_submission
保存投稿人、餐厅名称/地址、可空的 GCJ-02 经纬度、location_source、location_accuracy_m、location_note、介绍、cover_image_path、状态、审核人、审核意见、审核时间，以及通过后关联的正式餐厅 ID。用户投稿时不要求提供坐标；管理员审核时通过地图搜索店名并选择正确门店，补齐 GCJ-02 坐标。正式 restaurant.latitude/longitude 为 NOT NULL，坐标未补齐或无效时不得审核通过。地图 POI 搜索没有 GPS accuracy，location_accuracy_m 留空。

### dish_submission
保存投稿人、正式餐厅 ID、分类 ID、菜品名称/介绍/价格、image_path、状态、审核人、审核意见、审核时间，以及通过后关联的正式菜品 ID。

### community_note
- note_id：主键。
- user_id：发布用户外键。
- title：独立标题，VARCHAR(255)，必填且不得为空白。
- content：正文，TEXT，必填且不得为空白。
- status：pending / approved / rejected / offline。
- reviewer_id：审核管理员外键，可空。
- review_comment：审核意见或驳回原因，可空。
- reviewed_at：审核时间，可空。
- created_at：发布时间/创建时间。
- updated_at：审核或下架等管理操作的最后更新时间；不提供用户编辑能力。
- deleted_at：逻辑删除时间，可空。
- 不设置 restaurant_id、dish_id，不关联餐厅或菜品。
- 用户不能编辑已发布笔记；可以删除自己的笔记。

### community_note_image
- image_id：主键。
- note_id：所属笔记外键。
- image_path：后端 uploads/ 下的相对路径。
- sort_order：展示顺序，TINYINT UNSIGNED，取值 1～9。
- created_at：上传时间。
- UNIQUE(note_id, sort_order) 与 CHECK(sort_order BETWEEN 1 AND 9) 共同将每篇笔记限制为最多 9 张；后端仍须在事务中校验数量并保持顺序。

### dish_favorite
user_id、dish_id 组成联合主键，另有 created_at；分别外键关联 app_user 和 dish，删除用户或菜品采用 RESTRICT。防止同一用户重复收藏同一道菜。

### note_like
user_id、note_id 组成联合主键，另有 created_at；外键关联 app_user 和 community_note，物理删除笔记时级联清理。防止同一用户重复点赞同一篇笔记。

### note_favorite
user_id、note_id 组成联合主键，另有 created_at；外键关联 app_user 和 community_note，物理删除笔记时级联清理。防止同一用户重复收藏同一篇笔记。

## 4. 关系与完整性

- restaurant 1:N dish：每道菜属于一家餐厅。
- category 1:N dish：每道菜有一个主要分类。
- app_user M:N restaurant：通过 favorite 实现。
- app_user M:N dish：收藏通过 dish_favorite 实现。
- app_user 与 dish_rating 记录用户菜品评分。
- 用户分别与 restaurant_submission、dish_submission 形成 1:N 投稿关系。
- app_user 1:N community_note：用户可以发布多篇笔记。
- app_user M:N community_note：点赞通过 note_like 实现，收藏通过 note_favorite 实现；笔记物理删除时两类关系级联清理。
- community_note 1:N community_note_image：每篇笔记最多 9 张图片。
- community_note 不关联 restaurant 或 dish。
- 审核人通过 reviewer_id 关联 app_user；管理员角色由后端校验。
- 价格不得为负数；经纬度需在合法范围内。
- import_code 对正式餐厅和菜品分别唯一且允许 NULL；MySQL 唯一索引允许多条 NULL。
- 正式数据优先逻辑下架，避免破坏评分、收藏和投稿关联。
- 笔记逻辑删除后从公开列表隐藏，清理其图片、点赞和收藏关系；笔记主体及审核信息保留。

## 5. 综合评分

设初始评分为 S0，初始评分权重为 w0，用户评分为 r1...rn：

    S = (5 * S0 + sum(ri)) / (5 + n)

- 初始评分权重固定为 `w0 = 5`，由后端统一计算，前端不得自行传入或计算。
- 初始评分和用户评分范围均为 1～5。
- 如果没有初始评分但有用户评分，可按用户评分平均值计算。
- 如果两者都没有，综合评分为空。
- 推荐频道按综合评分降序；笔记点赞数不参与菜品评分或首页菜品排序。

## 6. 首页查询规则

- 查询正式 dish，不展示投稿表中的待审数据。
- 只显示 dish.status=active 且所属 restaurant.status=active 的菜品。
- 推荐频道每次进入或刷新时，从上述有效菜品中随机抽取最多 30 道作为候选，不足 30 道时全部纳入；第一版可用 MySQL `ORDER BY RAND() LIMIT 30` 实现。
- 候选集按未舍入综合评分降序；无评分菜品排在有评分菜品之后；同分时用户评分人数较多者优先，仍相同时按 `dish_id` 升序。
- 附近频道默认按菜品所属餐厅到深圳校区东南门固定参考点（GCJ-02 经度 113.959910、纬度 22.799534）的直线距离升序。
- 用户主动切换当前位置排序时，由前端使用本地获取的用户位置对完整有效餐厅坐标集合重排；用户坐标不传后端。
- 最新频道按菜品创建时间倒序；平价频道按价格升序。

## 7. 地理位置与距离计算

### 7.1 坐标存储与采集
- restaurant.latitude / restaurant.longitude 保存 GCJ-02 十进制度数，正式餐厅坐标必填。
- restaurant_submission.latitude / longitude 按 GCJ-02 解释，但允许在用户投稿待审核阶段为 NULL；管理员补齐并校验后才能审核通过。
- 团队初始采集使用已选定的定位小程序，通过搜索或手动拖取该工具已有点位获取坐标；采集数据统一录入 GCJ-02。
- 管理员在独立 Web 管理后台使用地图 POI 搜索/选点能力搜索店名并选择正确门店；确认最终输出为 GCJ-02 后保存。具体地图服务商和 Web 组件待技术选型。
- location_source 记录来源；location_accuracy_m 仅记录工具明确提供的现场定位精度。地图 POI 搜索不是 GPS 测量，没有明确 accuracy 时留空。
- location_note 记录入口、商场楼层、店铺号、POI 与实际入口偏差等补充信息。

### 7.2 距离排序
- 默认距离中心为中山大学深圳校区东南门固定参考点，GCJ-02 经度 113.959910、纬度 22.799534。
- 默认模式由后端根据固定点与餐厅 GCJ-02 坐标计算距离并按升序返回。
- 用户主动切换「按当前位置排序」时，前端调用 wx.getLocation({ type: 'gcj02' }) 一次性获取 GCJ-02 位置，使用 Haversine 公式在本地计算到全部有效餐厅的直线距离并排序。
- 用户当前位置不得上传后端、写入数据库或持续跟踪；拒绝授权或定位失败时保留东南门固定点排序。
- 如果餐厅列表接口分页，当前位置排序必须先取得全部有效餐厅坐标再本地排序，不能只排序当前页。
- 不设置初始采集半径或运行时距离半径过滤；展示全部有效餐厅。

### 7.3 地图导航
- 导航使用微信小程序原生 wx.openLocation() 打开地图位置。
- 导航传入数据库中的 GCJ-02 坐标和餐厅名称、地址等信息。
- 不在小程序内部开发实时导航，不接入第三方地图 SDK 作为内置导航引擎，不指定默认外部地图 APP。
- 坐标定位和导航结果必须在目标华为和 iPhone 真机上验证。

## 8. 初始数据导入编号

- Excel 初始数据包含 restaurants、dishes、categories 三个工作表。
- 初始 Excel 模板预置 100 个餐厅编号 R0001～R0100、100 个菜品编号 D0001～D0100；后续扩充按顺序追加，不得重复使用已分配编号。
- restaurant.import_code 与 dish.import_code 分别唯一。
- 图片放在独立目录，餐厅图片按 R 编号命名，菜品图片按 D 编号命名；Excel 不填写图片路径。
- 导入 Agent 按 import_code 匹配图片、复制到 uploads，并将最终相对路径写入 cover_image_path/image_path。
- 用户投稿生成的正式记录不要求有 import_code，图片使用后端生成的唯一文件名。

## 9. 管理员 Web 登录的数据模型

已验收的 `schema_v1.0.sql` 保持 13 张业务表不变。管理员用户名/密码登录通过迁移 004 新增两张认证支持表，不修改原业务表：

### 9.1 admin_credential

| 字段 | 类型 | 约束/说明 |
|---|---|---|
| user_id | BIGINT UNSIGNED | 主键，同时外键关联 app_user.user_id；每名管理员一条凭据 |
| username | VARCHAR(32) ASCII | 唯一，小写，3～32 字符，格式 `[a-z0-9][a-z0-9._-]{2,31}` |
| password_hash | VARCHAR(255) ASCII | Argon2id PHC 哈希，不保存明文密码 |
| status | ENUM(active, disabled) | 凭据状态，默认 active |
| failed_login_attempts | TINYINT UNSIGNED | 连续失败次数，0～5 |
| locked_until | DATETIME NULL | 锁定截止时间 |
| password_changed_at | DATETIME | 最近密码修改时间 |
| last_login_at | DATETIME NULL | 最近成功登录时间 |
| created_at / updated_at | DATETIME | 创建与更新时间 |

管理员凭据必须映射到 `app_user.role=admin` 且 `app_user.status=active` 的内部用户。管理员凭据状态也必须为 active。任何一处禁用都必须拒绝登录和后续管理端请求。

### 9.2 admin_session

| 字段 | 类型 | 约束/说明 |
|---|---|---|
| token_hash | BINARY(32) | 主键，保存 SHA-256(UTF-8(token)) 摘要，不保存原始 token |
| admin_user_id | BIGINT UNSIGNED | 外键关联 admin_credential.user_id |
| created_at | DATETIME | 创建时间，UTC |
| expires_at | DATETIME | 固定创建后 8 小时过期 |
| last_used_at | DATETIME NULL | 最近使用时间 |
| revoked_at | DATETIME NULL | 撤销时间；非 NULL 表示不可继续使用 |

每次管理员登录创建一条独立会话；同一管理员可同时拥有多个会话。退出登录撤销当前会话，禁用账号时撤销该账号所有活动会话。V1.0 不提供管理端 refresh token。

### 9.3 安全和初始化规则

- 密码使用 Argon2id，基准参数 memory=65536 KiB、iterations=3、parallelism=1；PHC 编码字符串存入 password_hash。
- 管理员用户名为小写 ASCII；密码长度 12～128 字符，按原样校验，不自动 trim。
- 连续 5 次密码验证失败后锁定 15 分钟；锁定期结束后，下一次密码校验前将失败计数重置为 0，再允许新一轮尝试；成功登录后也清零。
- 管理端 token 使用至少 32 字节密码学安全随机数生成，采用 Base64URL 编码并加 `adm_` 前缀；数据库只保存其 SHA-256 摘要。
- 管理端会话固定有效 8 小时，不提供 refresh token；会话验证成功时更新 last_used_at。普通用户继续使用 7 天有效的服务端签名 JWT，两类令牌不得互换。
- 管理员账号通过后端一次性 CLI/运维命令交互创建：新增 app_user(role=admin, openid=NULL, status=active) 后写入 admin_credential；不得在 SQL 中植入默认账号或密码。
- 迁移 004 只新增 admin_credential、admin_session 两张支持表，不修改原 13 张业务表。管理员身份与 reviewer_id、updated_by 等内部用户外键继续通过 app_user.user_id 关联。

## 10. 审核事务

审核通过时，“创建正式记录”和“更新投稿状态、审核信息、正式记录 ID”必须处于同一个数据库事务中。使用行锁或条件更新避免同一投稿被重复审核通过。任一步失败均回滚。

笔记审核只更新 community_note 的状态、审核人、审核意见和审核时间；审核通过后笔记才对普通用户公开。管理员下架已发布笔记时将状态改为 offline。

## 11. 建议索引

- restaurant(name)、restaurant(status)、restaurant(latitude,longitude)、restaurant(import_code) 唯一索引。
- dish(dish_name)、dish(restaurant_id,status)、dish(category_id,status)、dish(import_code) 唯一索引。
- dish_rating(dish_id) 和唯一键 (user_id,dish_id)。
- favorite(restaurant_id)；联合主键支持按用户查收藏。
- dish_favorite(dish_id)；联合主键支持按用户查菜品收藏，目标菜品物理删除受 RESTRICT 保护。
- note_like(note_id)、note_favorite(note_id)；联合主键支持按用户查点赞/收藏关系。
- community_note(status,created_at)、community_note(user_id,created_at)。
- community_note_image(note_id,sort_order)，并以 CHECK(sort_order BETWEEN 1 AND 9) 与唯一键保证每篇笔记最多 9 张图。
- 两类投稿使用 (status,created_at)、(user_id,created_at)。
- admin_credential(username) 唯一索引；admin_session(admin_user_id,revoked_at,expires_at) 支持会话校验与清理。
- 普通模糊搜索第一版可先用 LIKE；数据量增大后再评估全文索引。

## 12. 迁移与验收

- Phase 1 原八表已在独立 MySQL Community Server 8.0.46 初始化和核验：18 个外键、13 个 CHECK，原阶段 59/59 项约束测试通过。
- V1.0 13 张业务表共 27 个外键、16 个 ENFORCED CHECK；完整安装和八表升级两条路径均已实际验收。
- 完整空库安装：`database/schema_v1.0.sql`。
- 八表升级新增五表：`database/migrations/002_add_community_notes_and_favorites.sql`；结构核验和 SQL 行为测试分别见 `database/validation/verify_002_community_tables.sql`、`database/validation/test_community_migration_002.sql`。
- GCJ-02 语义修订：`database/migrations/003_standardize_coordinates_to_gcj02.sql`，只统一四个坐标字段 COMMENT，不执行坐标数值转换，不更新业务数据。
- GCJ-02 修订后，完整安装与迁移 003 两条路径均通过原 59 项回归、新五表 SQL 行为测试、26 项补充断言及结构审计；详细证据见 `database/outputs/VALIDATION_REPORT_V1.0_GCJ02_REVISION.md`。
- 管理端认证迁移 004：`database/migrations/004_add_admin_credentials_and_sessions.sql`，新增 2 张支持表、2 个外键和 3 个 CHECK；结构核验与事务回滚测试分别见 `database/validation/verify_004_admin_auth.sql`、`database/validation/test_admin_auth_migration_004.sql`。该迁移目前已写入仓库，尚未在 MySQL 8.0.46 实际执行，不能计入已验收结果。
- 执行迁移 004 后，预期数据库共 15 张表（13 张业务表 + 2 张管理端认证支持表）、29 个外键、19 个 ENFORCED CHECK；此为静态结构预期，待实际执行验证。
- 迁移 003 不代表已有开发库坐标来源已核实。实际餐厅数据和投稿坐标来源目前仍为 BLOCKED；部署到已有业务库前，必须结合原始采集凭证运行只读来源审查，不得根据数值范围猜测坐标系或自动转换。

## 13. 待确认

1. MySQL 正式部署版本与方式。
2. 迁移 004 在独立 MySQL 8.0.46 环境中的执行、结构核验和事务回滚测试。
3. 后端管理员初始化 CLI、密码重置运维流程和账号禁用后的会话撤销测试。
4. Web 管理后台前端技术栈、地图 POI 服务商及部署方式。
5. 分类管理权限。
6. 驳回后重新投稿规则。
7. wx.getLocation({ type: 'gcj02' }) 的权限配置和真机定位效果。
8. wx.openLocation() 在目标手机上的导航兼容性。
9. 图片上传大小、压缩、格式兼容策略。
10. 部署域名、备份频率与保留周期。
