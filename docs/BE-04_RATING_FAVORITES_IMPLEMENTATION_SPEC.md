# BE-04 评分与收藏 — 实施规格

> 版本：V1.0-Draft 1  
> 所属分支：`backend/be-04-rating-favorites`  
> 基础分支：`backend-v1.0`  
> 基线提交：`0380dcea9cd4b0fed68b183c16e89982c00d80ab`（PR #7 合并后）  
> 状态：实施范围已依据冻结 API 契约、后端实施计划和现有数据库核对；不修改产品规则、API 契约或数据库结构。  
> 依据：`docs/API_CONTRACT_V1.0.md` 第 2、3、5 节，`docs/BACKEND_V1.0_IMPLEMENTATION_PLAN.md` 的 BE-04，`database/schema_v1.0.sql`，`database/migrations/002_add_community_notes_and_favorites.sql`，BE-02/BE-03 现有代码。

---

## 1. 模块目标与边界

### 1.1 目标

完成菜品评分、餐厅收藏、菜品收藏的服务端持久化；并让 BE-02 的公开目录接口在匿名访问和携带普通用户 JWT 时返回正确的个人评分/收藏状态。

### 1.2 本模块实现的写接口

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/dishes/{dish_id}/rating` | 当前用户提交或更新自己的菜品评分 |
| POST | `/api/restaurants/{restaurant_id}/favorite` | 收藏餐厅 |
| DELETE | `/api/restaurants/{restaurant_id}/favorite` | 取消收藏餐厅 |
| POST | `/api/dishes/{dish_id}/favorite` | 收藏菜品 |
| DELETE | `/api/dishes/{dish_id}/favorite` | 取消收藏菜品 |

### 1.3 本模块实现的收藏列表接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/me/favorites?type=restaurant|dish|note&page=1&page_size=20` | 查询当前用户的收藏列表 |

- `type=restaurant`：本模块完整实现。
- `type=dish`：本模块完整实现。
- `type=note`：API 契约已列出该类型，但笔记收藏的写操作与笔记对象公开规则属于 BE-07。BE-04 阶段保留该参数值并返回空分页（total=0）；BE-07 实现笔记收藏后再接入真实笔记列表。不得在 BE-04 提前实现笔记点赞/收藏业务。

### 1.4 对 BE-02 公开目录接口的必要扩展

API 契约第 2.5 节规定：公开浏览接口允许匿名访问；携带有效普通用户 JWT 时，响应可附带当前用户评分/收藏状态。因此本模块还必须扩展以下已有 GET 接口：

- `GET /api/dishes`
- `GET /api/dishes/{dish_id}`
- `GET /api/restaurants`
- `GET /api/restaurants/{restaurant_id}`
- `GET /api/search`

要求：
- 不带 Authorization：保持匿名响应，Dish 的 `my_score=null`、`is_favorited=false`；Restaurant 的 `is_favorited=false`。
- 携带有效普通用户 Bearer JWT：返回当前用户真实的 `my_score`、`is_favorited`。
- 携带无效、过期或禁用用户的 token：沿用 BE-03 的认证错误，不静默降级成匿名。
- `GET /api/categories` 不涉及用户个性化状态，无需修改。

### 1.5 明确不属于 BE-04

- 不实现笔记点赞、笔记收藏写操作或笔记详情/列表。
- 不实现餐厅/菜品投稿、图片上传、管理员审核。
- 不实现评分删除接口；API 契约没有定义该能力。
- 不公开评分用户清单、收藏用户清单或收藏人数。
- 不新增评分权重配置；V1.0 固定初始评分权重为 5。
- 不修改数据库表、索引、约束或 Migration。
- 不修改 `docs/API_CONTRACT_V1.0.md`。
- 不修改 `main`、`dev`、`backend-v1.0`；只在当前功能分支开发。

---

## 2. 冻结 API 契约与请求/响应

### 2.1 POST /api/dishes/{dish_id}/rating

认证：普通用户 Bearer JWT，使用 BE-03 的 `get_current_user`。

请求：

~~~json
{
  "score": 4.5
}
~~~

校验：
- score 必填，JSON 数值，范围 1～5，最多两位小数。
- 拒绝 null、字符串、布尔值、NaN、Infinity 和超过两位小数的数值。
- 请求体不允许额外身份字段（如 user_id、openid、role）；用户身份只能从 JWT 对应的数据库用户取得。
- dish 必须存在、处于 active，且所属 restaurant 处于 active；否则 404 NOT_FOUND。

成功响应：

~~~json
{
  "data": {
    "dish_id": 1001,
    "my_score": 4.5,
    "user_score_average": 4.25,
    "user_rating_count": 2,
    "rating_score": 4.357142857142857
  }
}
~~~

响应字段仅为：
- `dish_id`
- `my_score`
- `user_score_average`
- `user_rating_count`
- `rating_score`

所有评分计算使用数据库 DECIMAL/未舍入数值；响应序列化为 JSON number，不得序列化为 JSON string。展示端可以格式化，但后端计算和排序不得先舍入。

### 2.2 餐厅/菜品收藏写接口

认证：普通用户 Bearer JWT。

成功响应统一为：

~~~json
{
  "data": {
    "is_favorited": true
  }
}
~~~

行为：

| 操作 | 关系已存在 | 关系不存在 |
|---|---|---|
| POST favorite | 返回 true，不新增重复记录 | 插入关系，返回 true |
| DELETE favorite | 删除当前用户自己的关系，返回 false | 不报错，返回 false |

- POST 仅允许收藏 active 餐厅，或 active 菜品及其 active 所属餐厅；不存在或不可见返回 404 NOT_FOUND。
- DELETE 允许用户取消对仍存在但已 offline 对象的收藏，避免对象下架后用户无法清理自己的收藏；对象 ID 不存在时返回 404 NOT_FOUND。
- 收藏关系唯一性由现有主键约束保证；必须处理并发重复 POST，不得把唯一键冲突暴露为 500。
- 不得修改其他用户的关系。
- 不返回收藏数量，不返回其他用户信息。

### 2.3 GET /api/me/favorites

认证：普通用户 Bearer JWT。

参数：
- `type` 必填，允许 `restaurant`、`dish`、`note`。
- `page` 默认 1，最小 1。
- `page_size` 默认 20，范围 1～100。

响应使用 BE-00 的统一分页结构：

~~~json
{
  "data": {
    "items": []
  },
  "meta": {
    "page": 1,
    "page_size": 20,
    "total": 0,
    "total_pages": 0
  }
}
~~~

- restaurant 列表项使用 BE-02 的 Restaurant 公共对象，`is_favorited=true`。
- dish 列表项使用 BE-02 的 Dish 公共对象，`is_favorited=true`；`my_score` 为当前用户自己的评分或 null。
- 只返回当前 JWT 用户自己的收藏。
- 按收藏关系 `created_at DESC`、对象主键 DESC 稳定排序。
- 分页 total 只统计当前用户、指定 type 下的收藏对象。
- `type=note` 在 BE-04 阶段返回空 items、total=0；不查询/写入 note_favorite。BE-07 再实现真实笔记收藏列表，且不改变本接口路径与分页结构。

---

## 3. 评分规则与数据库事务

### 3.1 唯一评分

现有 `dish_rating` 表具有：
- `rating_id` 主键。
- `user_id`、`dish_id`。
- `score DECIMAL(3,2)`。
- `created_at`、`updated_at`。
- 唯一键 `uk_rating_user_dish(user_id, dish_id)`。
- CHECK `score >= 1 AND score <= 5`。

同一用户对同一道菜最多一条评分：
- 首次提交：INSERT。
- 重复提交：UPDATE 原记录 score，保留 rating_id、created_at，updated_at 自动更新。
- 不得 DELETE 后重新 INSERT，以免丢失 created_at 和破坏语义。
- 并发重复提交必须依赖唯一键和原子 upsert/冲突重试正确处理，不得产生重复记录。

### 3.2 综合评分公式

固定初始评分权重 `w0=5`：

- `user_score_average = AVG(dish_rating.score)`；无用户评分时为 null。
- `user_rating_count = COUNT(rating_id)`；无评分时为 0。
- 初始评分与用户评分均存在：

  `rating_score = (5 * initial_score + SUM(score)) / (5 + user_rating_count)`

- 只有用户评分：`rating_score = user_score_average`。
- 只有初始评分：`rating_score = initial_score`。
- 两者都没有：`rating_score = null`。

必须与 BE-02 的 `CatalogRepository` 计算逻辑一致：
- 使用未舍入数值。
- 不在 Python 中先 round 再排序。
- 用户评分写入成功后，重新读取该菜品聚合值，返回最新统计。
- 推荐频道仍遵循 BE-02 的既有规则：随机候选最多 30 道，再按综合评分非空优先、rating_score DESC、user_rating_count DESC、dish_id ASC 排序。

### 3.3 事务与异常

- 评分 INSERT/UPDATE 必须在事务中完成；commit 成功后再读取并返回最新聚合。
- 如果提交失败，不得返回成功响应；沿用 BE-00 的统一异常处理。
- 对 MySQL 唯一键冲突只处理已知的 `uk_rating_user_dish` / 主键竞争；不得吞掉外键、CHECK、连接等其他数据库异常。
- SQL 参数必须绑定，不得拼接用户输入。
- 不新增表或索引，不调用 `create_all()`。

---

## 4. 收藏规则与数据表映射

只使用既有表：

| 业务对象 | 表 | 唯一性 |
|---|---|---|
| 餐厅收藏 | `favorite` | PRIMARY KEY(user_id, restaurant_id) |
| 菜品收藏 | `dish_favorite` | PRIMARY KEY(user_id, dish_id) |
| 菜品评分 | `dish_rating` | UNIQUE(user_id, dish_id) |
| 笔记收藏 | `note_favorite` | BE-07 接入，本模块不读写 |

收藏操作要求：
- 所有 user_id 从 `get_current_user` 返回的数据库用户读取，不接受请求体 user_id。
- POST 使用 MySQL 原子幂等写入（例如 INSERT IGNORE 或等价的冲突处理）；只忽略目标关系的重复键，不吞掉其他 SQL 错误。
- DELETE 使用 `WHERE user_id=:current_user_id AND target_id=:target_id`，不得只按 target_id 删除。
- 重复 POST 返回 true；重复 DELETE 返回 false。
- 对 offline 对象仍允许 DELETE 清理已有关系；POST 不允许收藏 offline 对象。

---

## 5. BE-02 公开目录接口的用户态扩展

### 5.1 可选普通用户认证

在 BE-03 的 `get_current_user` 基础上增加可复用的 `get_optional_current_user`：
- Authorization 缺失：返回 None，公开接口匿名继续。
- Authorization 存在且合法：返回已从数据库重新核验的 active 普通用户。
- Authorization 存在但格式错误、JWT 无效/过期、用户禁用或角色错误：沿用 BE-03 的认证错误。
- 不接受管理员不透明 token 作为普通用户身份。

### 5.2 目录查询

扩展 BE-02 的 CatalogRepository 查询，按当前用户 ID 关联：
- `dish_rating` 当前用户行，用于 Dish.my_score。
- `dish_favorite` 当前用户行，用于 Dish.is_favorited。
- `favorite` 当前用户行，用于 Restaurant.is_favorited。

要求：
- 匿名请求不得产生额外查询，字段保持 null/false。
- 登录请求通过 JOIN/EXISTS/子查询批量取得用户状态，不得逐个菜品或餐厅执行 N+1 查询。
- 同一条查询中关联关系应由现有主键/唯一键保证至多一行，避免重复目录项。
- 餐厅列表、餐厅详情、菜品列表、菜品详情、搜索结果均须正确个性化。
- 菜品对象中的 `is_favorited` 表示菜品收藏；餐厅对象中的 `is_favorited` 表示餐厅收藏。Dish.restaurant 摘要不增加契约外字段。
- `GET /api/categories` 保持不变。

### 5.3 Service 序列化

修改 BE-02 的 restaurant()/dish() serializer：
- 不再对所有请求硬编码 `is_favorited=false`、`my_score=null`。
- 从查询行读取用户状态；匿名时设置默认值。
- Decimal 数值序列化为 JSON number。
- 不增加 API 契约之外的公开字段。

---

## 6. 建议代码结构

在现有结构上最小化扩展：

~~~text
backend/app/
├── api/
│   ├── catalog.py             # 现有公开接口增加 optional user
│   └── engagement.py          # 评分、收藏、我的收藏
├── core/
│   └── security.py            # 增加 optional user dependency
├── repositories/
│   ├── catalog_repository.py  # 增加当前用户状态 JOIN
│   └── engagement_repository.py
├── schemas/
│   └── engagement.py          # 评分请求/响应
├── services/
│   ├── catalog_service.py     # 个性化字段序列化
│   └── engagement_service.py
└── main.py                    # 注册 engagement router
~~~

实现原则：
- 复用 BE-03 的 `get_current_user`，不要另造一套 JWT 解析。
- 复用 BE-00 的 Session、APIError、success_response、paginated_response。
- 不需要引入新的第三方服务。
- SQLAlchemy 2.x Core / 参数化 SQL 均可，保持项目现有风格。
- 不把评分写入逻辑放在 catalog GET repository 中；读写职责分离。
- main.py 只注册新 router，避免重构 BE-00/02/03。

---

## 7. 错误处理

沿用 BE-00 统一错误体、request_id 和错误码：

| 场景 | HTTP | 错误码 |
|---|---:|---|
| 缺少/无效普通用户 Token | 401 | AUTH_REQUIRED / AUTH_INVALID |
| Token 过期 | 401 | AUTH_EXPIRED |
| 用户禁用 | 403 | ACCOUNT_DISABLED |
| 管理员 token 或非 user role | 403 | FORBIDDEN |
| score 缺失、非数值、越界、超过两位小数 | 400 | VALIDATION_ERROR |
| dish 不存在、offline 或所属餐厅 offline | 404 | NOT_FOUND |
| restaurant 不存在 | 404 | NOT_FOUND |
| 收藏列表 type 不支持 | 400 | VALIDATION_ERROR |
| 已存在的收藏关系重复 POST | 200 | 幂等成功，不是错误 |
| 不存在的收藏关系重复 DELETE | 200 | 幂等成功，不是错误 |

错误响应不得泄露 SQL、堆栈、其他用户 ID、OpenID 或 Token。

---

## 8. 测试与验收

测试环境：Python 3.12、MySQL 8.0.46；复用 CI 隔离数据库与现有 schema/migrations。测试数据使用唯一前缀，测试后清理；不得依赖真实用户或真实业务数据。

### 8.1 评分测试

- 合法分值：1、1.25、4.5、5。
- 非法分值：0.99、5.01、1.234、null、字符串、布尔、NaN、Infinity、缺失 score、额外 user_id/role。
- 首次评分创建一条记录。
- 同一用户重复评分更新原记录，不增加记录数，rating_id/created_at 保持，updated_at 更新。
- 不同用户评分相互独立。
- 验证 user_score_average、user_rating_count、rating_score 四种情况：初始+用户、仅用户、仅初始、两者均无。
- 验证权重固定 5，且用未舍入数值。
- 两个用户对同一道菜并发首次评分，最终只有一条用户-菜品记录。
- dish 不存在、offline、所属餐厅 offline 返回 404。

### 8.2 收藏写操作测试

餐厅和菜品分别覆盖：
- 首次 POST 建立关系并返回 true。
- 重复 POST 返回 true，关系行仍只有一条。
- DELETE 已收藏关系返回 false，关系被删除。
- 重复 DELETE 返回 false，不报错。
- 用户 A 收藏后，用户 B 的收藏列表不可见。
- 用户 B 不能删除用户 A 的关系。
- POST 收藏 offline 对象返回 404。
- DELETE 仍存在但 offline 的对象时允许清除关系。
- 未登录、过期 token、禁用账号和管理员 token 均按规定拒绝。

### 8.3 收藏列表测试

- type=restaurant 返回当前用户餐厅收藏。
- type=dish 返回当前用户菜品收藏及正确的评分字段。
- type=note 在 BE-04 阶段返回空分页，不读取/写入 note_favorite。
- 用户 A 看不到用户 B 的收藏。
- page/page_size 边界、空列表、total、total_pages 正确。
- 收藏时间相同情况下使用对象 ID 次级排序，结果稳定。
- offline 对象仍保留在本人收藏列表中，便于用户识别并取消收藏；列表对象仍按契约字段返回。若现有公共对象 serializer 仅服务 active 目录，须为收藏列表提供独立的只读序列化，不可把 offline 数据混入公开目录。

### 8.4 公开目录个性化测试

匿名请求：
- Restaurant.is_favorited=false。
- Dish.my_score=null、Dish.is_favorited=false。

携带用户 A token：
- A 的菜品评分显示在 my_score。
- A 的菜品收藏显示 is_favorited=true。
- A 的餐厅收藏显示 is_favorited=true。

携带用户 B token：
- 只显示 B 自己的状态，不泄露 A 的评分或收藏。

覆盖：
- GET /api/dishes 四频道。
- GET /api/dishes/{dish_id}。
- GET /api/restaurants。
- GET /api/restaurants/{restaurant_id}。
- GET /api/search。
- 无 token、有效 token、无效/过期 token、禁用用户 token。

### 8.5 通用回归

- BE-00、BE-02、BE-03 全量测试通过。
- MySQL 表清单仍为现有 15 张表，无 DDL。
- 不新增 Migration，不修改 schema_v1.0.sql。
- 无 N+1 查询；测试或 SQL 计数证明目录列表查询次数不随 item 数量线性增长。
- 收藏唯一键冲突和评分唯一键竞争均有测试。
- CI 全部通过。

---

## 9. 徐同学前端同步任务

BE-04 后端开发期间，前端可以并行准备以下适配：

### 9.1 菜品评分

- 菜品详情页增加 1～5 分评分交互，支持最多两位小数的输入/选择规则按 UI 确定。
- 调用 POST /api/dishes/{dish_id}/rating。
- 展示服务端返回的 user_score_average、user_rating_count、rating_score。
- 展示当前用户自己的 my_score。
- 不在前端自行计算综合评分或更新其他用户评分。

### 9.2 收藏

- 餐厅详情增加收藏/取消收藏入口。
- 菜品卡片/详情保留收藏入口，改为服务端操作。
- 收藏页调用 GET /api/me/favorites?type=restaurant 和 type=dish。
- 笔记收藏入口与 type=note 的真实数据接入等待 BE-07；BE-04 阶段可展示空状态，不做本地假数据。
- 重复点击后以服务端返回的 is_favorited 为准，不自行维护权威收藏状态。

### 9.3 登录态与公开浏览

- 公开浏览仍可匿名使用。
- request Service 在本地有 access_token 时自动附加 Bearer Token；无 token 时正常请求公开 GET。
- 评分、收藏操作必须先确保登录。
- 用户切换/重新登录后，刷新首页、搜索、餐厅详情、菜品详情和收藏列表，不能沿用上一个用户的 my_score/is_favorited。
- AUTH_EXPIRED/AUTH_INVALID 沿用 BE-03 的重新登录流程。
- 不把用户评分/收藏状态持久化为跨账号共享的本地缓存。

---

## 10. 完成定义与 Git 交付

BE-04 只有满足以下条件才可申请合并：

1. 五个写接口和一个收藏列表接口符合冻结 API 契约。
2. BE-02 五个公开目录接口支持匿名/登录两种状态。
3. 评分唯一性、更新、聚合公式和未舍入排序正确。
4. 餐厅/菜品收藏幂等且用户隔离。
5. 收藏列表分页正确，note 类型按本规格暂时返回空分页。
6. Python 3.12 + MySQL 8.0.46 全量 pytest 通过，BE-00/02/03 无回归。
7. 数据库无 DDL、无 Migration、表数量仍为 15。
8. 提供实现报告、测试报告、六类请求响应示例、Git/CI 记录。
9. 提交到 `backend/be-04-rating-favorites`。
10. 创建 PR，目标分支为 `backend-v1.0`。
11. 不自行合并 PR；不修改 `main`、`dev`、`backend-v1.0`。
12. 不提前启动 BE-05、BE-06、BE-07 或 BE-08a。

遇到冻结契约和现有数据库结构不一致，先暂停并报告，不得擅自修改契约或数据库。
