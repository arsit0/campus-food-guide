# BE-02 餐厅 / 菜品目录与发现 — 实施规格

> 版本：V1.0-Draft 1  
> 所属分支：\`backend/be-02-catalog\`  
> 基础分支：\`backend-v1.0\`  
> 状态：接口与数据规则已核对；**首页分类筛选与推荐频道的冲突待负责人确认**。确认前不实现冲突行为。  
> 依据：\`docs/API_CONTRACT_V1.0.md\`、\`docs/V1.0_DEVELOPMENT_BASELINE.md\`、\`docs/DATABASE_DESIGN.md\`、\`database/schema_v1.0.sql\`、\`docs/BACKEND_V1.0_IMPLEMENTATION_PLAN.md\`

---

## 1. 模块范围

### 1.1 本模块实现

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | \`/api/dishes\` | 菜品四频道列表 |
| GET | \`/api/dishes/{dish_id}\` | 菜品详情 |
| GET | \`/api/restaurants\` | 餐厅列表 |
| GET | \`/api/restaurants/{restaurant_id}\` | 餐厅详情及其有效菜品 |
| GET | \`/api/categories\` | 有效分类列表 |
| GET | \`/api/search?q=...\` | 菜品、餐厅、分类综合搜索 |

### 1.2 本模块不实现

- 不实现评分写入、收藏写入、用户登录和个人身份识别。
- 不实现管理员管理、投稿、图片上传和初始数据导入。
- 不修改数据库表结构，不新增 SQL Migration。
- 不引入新的推荐算法；严格实现“随机候选集 + 综合评分排序”。
- 不接收、保存或跟踪用户当前位置。
- 不增加 API 契约中未定义的筛选字段、标签搜索或返回字段。
- 不把本模块接口接到 \`main\`；所有代码只提交到当前功能分支。

---

## 2. 数据表与访问边界

本模块只读取以下既有表：

| 表 | 用途 | 访问方式 |
|---|---|---|
| \`restaurant\` | 餐厅信息、坐标、上架状态 | SELECT |
| \`dish\` | 菜品信息、价格、初始评分、所属餐厅/分类、上架状态 | SELECT |
| \`category\` | 分类名称、状态和排序 | SELECT |
| \`dish_rating\` | 用户评分聚合，供评分字段和推荐排序使用 | SELECT |

虽然评分写入属于 BE-04，但 API 契约已要求 BE-02 返回 \`user_score_average\`、\`user_rating_count\`、\`rating_score\` 并按综合评分排序。因此 BE-02 需要读取并聚合现有 \`dish_rating\`；评分写入和 \`my_score\` 仍留待 BE-04。

严禁：
- 写入或更新以上任何业务表。
- 调用 \`create_all()\`、自动迁移或 ORM DDL。
- 在本模块添加表、列、索引或修改现有约束。
- 从投稿表读取数据作为公开目录数据源。

数据库字段依据：

- \`category\`: \`category_id\`、\`category_name\`、\`description\`、\`status\`、\`sort_order\`。
- \`restaurant\`: \`restaurant_id\`、\`name\`、\`address\`、\`latitude\`、\`longitude\`、\`location_note\`、\`description\`、\`cover_image_path\`、\`status\` 等。
- \`dish\`: \`dish_id\`、\`restaurant_id\`、\`category_id\`、\`dish_name\`、\`description\`、\`price\`、\`image_path\`、\`initial_score\`、\`status\`、\`created_at\` 等。
- \`dish_rating\`: \`user_id\`、\`dish_id\`、\`score\`；唯一约束为每个用户对每道菜一条评分。

---

## 3. 公共响应对象

字段名、字段类型和字段含义以 API_CONTRACT_V1.0 为准。以下是实现时的明确字段清单。

### 3.1 Restaurant

只返回：

| 字段 | JSON 类型 | 来源 |
|---|---|---|
| restaurant_id | integer | restaurant.restaurant_id |
| name | string | restaurant.name |
| address | string | restaurant.address |
| latitude | number | restaurant.latitude（GCJ-02） |
| longitude | number | restaurant.longitude（GCJ-02） |
| location_note | string 或 null | restaurant.location_note |
| description | string 或 null | restaurant.description |
| cover_image_path | string 或 null | restaurant.cover_image_path |
| distance_m | number | 服务端 Haversine 计算值 |
| is_favorited | boolean | BE-02 固定 false；BE-04 接入后按用户返回 |

不返回 \`import_code\`、\`location_source\`、\`location_accuracy_m\`、\`status\`、\`created_by\`、\`updated_by\` 等内部字段。

### 3.2 Dish

只返回：

| 字段 | JSON 类型 | 来源 |
|---|---|---|
| dish_id | integer | dish.dish_id |
| dish_name | string | dish.dish_name |
| description | string 或 null | dish.description |
| price | number 或 null | dish.price |
| image_path | string 或 null | dish.image_path |
| initial_score | number 或 null | dish.initial_score |
| user_score_average | number 或 null | dish_rating 聚合 AVG(score) |
| user_rating_count | integer | dish_rating 聚合 COUNT(*) |
| rating_score | number 或 null | 后端按固定公式计算 |
| my_score | number 或 null | BE-02 固定 null；BE-04 接入后按用户返回 |
| is_favorited | boolean | BE-02 固定 false；BE-04 接入后按用户返回 |
| category | object | 只含 category_id、category_name |
| restaurant | object | 餐厅摘要，见下方 |

Dish 的 \`restaurant\` 摘要必须包含：

- \`restaurant_id\`
- \`name\`
- \`address\`
- \`latitude\`
- \`longitude\`
- \`cover_image_path\`
- \`distance_m\`

不返回采集编号、状态和管理员内部字段。

### 3.3 Category

只返回 \`category_id\`、\`category_name\`、\`description\`、\`sort_order\`。不返回 status、created_at、updated_at。

### 3.4 图片字段

BE-02 只返回数据库保存的相对路径（\`image_path\` / \`cover_image_path\`），不自行增加 \`image_url\` 字段。图片 HTTP 访问和 URL 生成由 BE-05 图片模块负责；前端 adapter 不得把本机临时路径当作服务端图片路径。

### 3.5 Decimal 序列化

MySQL DECIMAL 字段在响应中必须序列化为 JSON number，而不是 JSON string。内部评分排序使用未舍入数值；不得先格式化或四舍五入再排序。展示格式由前端处理。

---

## 4. 评分聚合

虽然本模块不提供评分写入接口，仍需从 \`dish_rating\` 一次性聚合每道菜的评分统计，避免逐道菜发起查询（N+1）。

对每道菜计算：

- \`user_score_average = AVG(score)\`；无用户评分时为 null。
- \`user_rating_count = COUNT(rating_id)\`；无评分时为 0。
- 初始评分权重固定为 5。
- 初始评分和用户评分都存在：

  \`rating_score = (5 * initial_score + SUM(score)) / (5 + user_rating_count)\`

- 只有用户评分：\`rating_score = user_score_average\`。
- 只有初始评分：\`rating_score = initial_score\`。
- 两者都没有：\`rating_score = null\`。

BE-02 阶段：
- \`my_score = null\`。
- \`is_favorited = false\`。
- 评分聚合字段仍须真实读取 \`dish_rating\`，因为推荐频道排序依赖这些值。

BE-04 接入后，在不改变字段名和类型的前提下增加当前用户的 \`my_score\`、\`is_favorited\`；匿名请求仍分别返回 null、false。

---

## 5. 固定位置与距离

唯一固定参考点：

- GCJ-02 经度：113.959910
- GCJ-02 纬度：22.799534
- 地球平均半径：6,371,000 米

采用 Haversine 大圆距离计算。公式中的经纬度先转换为弧度：

\`\`\`text
dLat = radians(lat2 - lat1)
dLon = radians(lon2 - lon1)

a = sin(dLat / 2)^2
    + cos(radians(lat1)) * cos(radians(lat2))
      * sin(dLon / 2)^2

distance_m = 2 * 6371000 * asin(sqrt(min(1, a)))
\`\`\`

约束：

- SQL 排序和响应字段均以该固定点计算。
- 排序使用未舍入距离；响应返回 JSON number。
- 餐厅与菜品列表不做半径过滤。
- 不允许从请求参数读取用户当前经纬度。
- 当前定位排序完全由小程序在本地完成；前端必须先取齐分页数据再排序。
- 单元测试使用固定点自身距离为 0，以及已知短距离点验证公式；MySQL 集成测试验证服务端排序与计算结果一致。

---

## 6. 各接口查询规则

### 6.1 GET /api/dishes

参数：

- \`channel\`: recommend（默认）、nearby、latest、cheap。
- \`category_id\`: 正整数，可选；**当前冻结契约规定 recommend 不接受 category_id**。
- \`page\`: 非 recommend 频道默认 1，最小 1。
- \`page_size\`: 非 recommend 频道默认 20，范围 1～100。

共同过滤：
- \`dish.status = 'active'\`。
- \`restaurant.status = 'active'\`。
- 只查询正式 \`dish\` / \`restaurant\`，不查询投稿表。
- 分类筛选只对非 recommend 频道应用；category_id 不存在或已下线时返回空列表，不暴露下线分类。

频道逻辑：

| channel | 候选与排序 | 分页 |
|---|---|---|
| recommend | 先对共同过滤后的有效菜品执行 MySQL \`ORDER BY RAND() LIMIT 30\`；再按 rating_score 非空优先、rating_score DESC、user_rating_count DESC、dish_id ASC 排序 | 不分页；完整返回候选集 |
| nearby | 按所属餐厅固定点 Haversine distance_m ASC，再按 dish_id ASC | page/page_size |
| latest | created_at DESC，再按 dish_id DESC | page/page_size |
| cheap | 先按 price IS NULL ASC，再按 price ASC、dish_id ASC | page/page_size |

参数校验：
- 未知 channel 返回 400 VALIDATION_ERROR。
- recommend 明确传入 category_id、page 或 page_size 时返回 400 VALIDATION_ERROR（默认值不能误判为用户显式传入）。
- page < 1、page_size 不在 1～100 时返回 400 VALIDATION_ERROR。
- recommend 不返回 meta；分页频道返回通用 meta。

### 6.2 GET /api/dishes/{dish_id}

- 只返回 dish.status=active 且所属 restaurant.status=active 的菜品。
- 关联 category 和 restaurant 摘要。
- 包含评分聚合字段、固定点 distance_m。
- 不存在、下架或所属餐厅下架均返回 404 NOT_FOUND。
- 响应 \`data\` 直接为 Dish 对象。

### 6.3 GET /api/restaurants

- 只返回 restaurant.status=active 的餐厅。
- 不做距离半径过滤。
- 按 Haversine distance_m ASC，再按 restaurant_id ASC。
- 使用 page/page_size 分页；meta.total 为所有 active 餐厅数。
- 每项返回完整 Restaurant 公共对象。

### 6.4 GET /api/restaurants/{restaurant_id}

- 餐厅不存在或已下架时返回 404 NOT_FOUND。
- 返回该餐厅 Restaurant 公共对象，以及该餐厅全部 active 菜品。
- 菜品必须满足 dish.status=active。
- 关联每道菜的 category、评分聚合字段和餐厅摘要。
- 为保证结果稳定，详情中的 dishes 按 dish_id ASC。
- **响应包装建议：** \`data = { "restaurant": Restaurant, "dishes": [Dish, ...] }\`。API 契约只写明“餐厅详情和菜品数组”，没有给出这一层 JSON 示例；此包装作为 BE-02 的实现约定，不增加业务字段。

### 6.5 GET /api/categories

- 只返回 category.status=active。
- 按 sort_order ASC、category_id ASC。
- 不分页。
- 响应包装建议：\`{ "data": { "items": [Category, ...] } }\`，不返回 meta。

### 6.6 GET /api/search

- \`q\` 必填；去除首尾空格后长度 1～50。
- page 默认 1；page_size 默认 20，范围 1～100。
- 采用数据库当前 utf8mb4_0900_ai_ci 排序规则进行不区分大小写的子串匹配。
- 对 LIKE 通配符 \`%\`、\`_\` 做字面量转义；所有用户输入必须使用绑定参数。
- 菜品结果：有效菜品中，dish_name 命中关键词，或其主要分类名称命中关键词。
- 餐厅结果：active 餐厅中 name 命中关键词。
- 分类匹配只使用 active 分类。
- 两类结果分别分页，使用相同 page/page_size，各自计算 total 和 total_pages。
- 通过 OR / EXISTS 组合条件，不能因为菜品名称和分类名称同时命中而重复返回同一菜品。
- 不搜索 description、cuisine、tags；不通过餐厅名称命中来扩展返回该餐厅所有菜品。
- 为使未指定的搜索结果顺序稳定，建议菜品按 dish_name ASC、dish_id ASC；餐厅按 name ASC、restaurant_id ASC。

---

## 7. 错误处理

| 场景 | HTTP | code |
|---|---:|---|
| 不支持的 channel | 400 | VALIDATION_ERROR |
| recommend 与 category_id/page/page_size 冲突 | 400 | VALIDATION_ERROR |
| page/page_size 越界 | 400 | VALIDATION_ERROR |
| q 缺失、空白或超过 50 字符 | 400 | VALIDATION_ERROR |
| dish_id / restaurant_id 不存在 | 404 | NOT_FOUND |
| 对象存在但已下架，或餐厅下架导致菜品不可见 | 404 | NOT_FOUND |

错误体沿用 BE-00 统一格式，包含 request_id；不得返回 SQL、堆栈或内部数据库信息。

---

## 8. 实现结构建议

建议新增或调整：

\`\`\`text
backend/app/
├── api/
│   └── catalog.py
├── schemas/
│   └── catalog.py
├── services/
│   └── catalog_service.py
├── repositories/
│   └── catalog_repository.py
└── core/
    └── geo.py

backend/tests/
├── test_catalog_unit.py
└── test_catalog_api.py
\`\`\`

约束：
- 使用 BE-00 的同步 SQLAlchemy Session 依赖。
- 可使用 SQLAlchemy 2.x Core / 参数化 SQL；禁止字符串拼接用户输入。
- 评分聚合一次 join/subquery 完成，不做 N+1。
- 频道排序使用明确白名单，不允许把用户输入直接拼入 ORDER BY。
- 统一使用 BE-00 的 success_response / paginated_response / APIError。
- 在 \`main.py\` 注册 catalog router，所有路由前缀必须为 \`/api\`。
- 不改 BE-00 已通过的配置、错误响应或 CI 行为，除非有可复现的必要原因。

---

## 9. 测试验收清单

### 9.1 单元测试（无需 MySQL）

- Haversine 固定点距离为 0。
- Haversine 已知短距离样例误差在合理容差内。
- 评分公式覆盖：初始评分 + 用户评分、只有用户评分、只有初始评分、均无评分。
- 分页 total_pages、空结果和参数边界正确。
- LIKE 转义逻辑不会把用户输入中的 % / _ 变成任意通配符。

### 9.2 MySQL 8.0.46 集成测试

使用 CI 创建的隔离数据库，测试数据使用唯一前缀并在测试结束清理；不得依赖真实业务数据。

**分类**
- 仅返回 active 分类。
- 按 sort_order、category_id 升序。
- description 可空时仍正常返回。

**餐厅列表与详情**
- 仅返回 active 餐厅。
- 全部 active 餐厅均可见，不做半径过滤。
- 按 distance_m、restaurant_id 稳定排序。
- 分页 total/items/total_pages 正确。
- 餐厅详情返回 active 菜品，不返回 offline 菜品。
- 不存在和 offline 餐厅返回 404。

**菜品列表与详情**
- 排除 offline 菜品和所属餐厅 offline 的菜品。
- recommend 候选不超过 30；有效菜品少于 30 时全部纳入。
- 推荐排序先有评分后无评分，再按 rating_score DESC、user_rating_count DESC、dish_id ASC。
- nearby 按餐厅 distance_m ASC、dish_id ASC。
- latest 按 created_at DESC、dish_id DESC。
- cheap 的 NULL price 位于末尾，随后按 price ASC、dish_id ASC。
- category_id 对非 recommend 频道过滤正确。
- recommend 的禁止参数组合返回 400。
- 菜品详情字段齐全，餐厅/分类关联正确；不可见菜品返回 404。
- JSON 中 DECIMAL 字段为 number，不是 string。

**评分聚合**
- dish_rating 聚合平均分和人数准确。
- 推荐排序使用未舍入的 rating_score。
- BE-02 阶段 my_score=null、is_favorited=false。
- 无评分时 user_score_average=null、user_rating_count=0。

**搜索**
- 分别命中菜品名称、餐厅名称、分类名称。
- 不命中 description、cuisine、tags。
- 名称与分类同时命中时菜品不重复。
- 只返回 active 菜品、active 餐厅和 active 分类命中结果。
- 两个结果集分别分页、分别统计 total。
- q 缺失、空白、超过 50 字符均返回 400。
- SQL 特殊字符作为普通搜索字符处理。

**通用**
- 所有公开 GET 接口不要求登录。
- 所有成功响应符合统一 data/meta 结构。
- 所有错误响应包含 request_id。
- 接口不接受用户位置作为业务参数，也不向数据库写入用户位置。
- 测试前后数据库表清单不变，没有 DDL。

### 9.3 CI

- Python 3.12。
- MySQL 8.0.46。
- 执行 schema 与 migrations 002/003/004。
- 运行 \`pytest -q\`。
- PR checks 全部通过后方可合并到 \`backend-v1.0\`。

---

## 10. 徐同学前端同步事项

当前 \`dev\` 分支前端仍从本地 Mock 读取数据，主要差异如下：

| 当前前端 | BE-02 对接要求 |
|---|---|
| \`services/food-service.js\` | 改为调用 API；按字段 adapter 将 snake_case 转为页面 view model |
| \`services/request.js\` | 增加统一 API_BASE_URL、HTTP 状态和错误响应处理 |
| 首页推荐按 likeCount 排序 | 改为展示并尊重服务端 rating_score 排序 |
| 附近按东/西校区演示距离 | 改为默认使用服务端 distance_m；用户主动选择当前位置后先取齐分页数据再本地 Haversine 排序 |
| 最新按 publishedOrder 排序 | 改用服务端 created_at / API 排序 |
| 平价按 price 排序 | 改用服务端排序；NULL 价格在末尾 |
| 首页固定 config.categories | 改为 GET /api/categories；显示 active 分类 |
| 搜索包含 tags/cuisine/description | 改为只使用菜品名、餐厅名、分类名 |
| 餐厅详情使用多张环境图 | V1.0 仅使用 cover_image_path 单图 |
| 菜品详情使用 detail gallery | V1.0 仅使用 image_path 单图 |
| 本地 Mock 店铺、菜品 | 改用 GET /api/restaurants、GET /api/dishes 及详情接口 |

BE-02 不负责图片文件上传和图片 URL 服务；页面可先接入 image_path 字段，等 BE-05 提供图片访问能力后再联调图片展示。

### 前端分类筛选冲突（待确认）

当前 \`miniprogram/pages/home/home.wxml\` 在四个频道下方始终显示分类 chips，\`home.js\` 的分类选择会保留当前 channel。也就是说，用户可以在“推荐”频道中选择分类。

但冻结的 API_CONTRACT_V1.0 第 4.1 节明确规定：\`recommend\` 不接受 \`category_id\`。因此现有前端交互不能原样映射到冻结接口。

推荐方案（需要负责人确认）：

- **方案 A：维持 API 契约不变。** 推荐频道隐藏或禁用分类 chips；附近、最新、平价频道允许 category_id 筛选；分类仍可通过搜索使用。
- **方案 B：调整 API 契约。** recommend 允许 category_id，先从该分类的有效菜品中随机抽取最多 30 道，再按评分排序。这样保留现有首页分类 chips，但需要同步更新 API_CONTRACT_V1.0 和前端联调约定。

未获得负责人确认前，不得自行选择 A 或 B，也不得在代码里悄悄改变冻结契约。

---

## 11. 开发完成定义

BE-02 只有在以下条件全部满足时才可提交完成：

1. 六个 GET 接口全部实现，字段和响应结构符合冻结契约及本规格。
2. 搜索、推荐、距离、频道排序、详情关联和分页均有测试证据。
3. MySQL 8.0.46 集成测试通过。
4. 没有数据库结构迁移。
5. 前端 Service 对接说明和示例响应齐全。
6. CI PR checks 全部通过。
7. PR 目标分支是 \`backend-v1.0\`，绝不以 \`dev\` 或 \`main\` 为目标。
