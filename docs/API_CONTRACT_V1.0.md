# API 契约 V1.0（字段级冻结版）

> 状态：**V1.0 接口契约已冻结，尚未实现。**
> 
> 本文是微信小程序、独立 Web 管理后台与 FastAPI 之间的唯一接口依据。路径、HTTP 方法、字段名、类型、认证方式、分页结构和错误码已冻结；实现时如发现数据库或产品规则冲突，先报告，不得自行改契约。
>
> 本契约不代表任何 API 已经上线，也不表示前后端已完成联调。

## 1. 通用约定

### 1.1 基础规则

- API 基础路径：`/api`。
- JSON 字段统一使用 `snake_case`。
- JSON 请求使用 `Content-Type: application/json`；图片上传使用 `multipart/form-data`。
- ID 使用 JSON 整数；价格、评分和经纬度使用 JSON 数值。
- 时间统一使用 UTC，格式为 ISO 8601，例如 `2026-12-06T10:30:00Z`。
- 可选字段在响应中保留字段并以 `null` 表示空值；请求中省略表示不提交该字段。
- PATCH 请求中：省略字段表示不修改；允许置空的字段显式传 `null` 表示清空。
- 所有权限、对象归属、状态转换和数据完整性均由后端校验，不能依赖前端隐藏按钮。

### 1.2 成功响应

单对象或操作响应：

```json
{
  "data": {
    "id": 123
  }
}
```

列表响应：

```json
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
```

### 1.3 错误响应

```json
{
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "请求参数不合法",
    "details": {
      "field": "score"
    }
  },
  "request_id": "server-generated-id"
}
```

| HTTP 状态码 | 错误码 | 含义 |
|---|---|---|
| 400 | VALIDATION_ERROR | 字段缺失、类型错误、取值越界 |
| 401 | AUTH_REQUIRED | 缺少登录凭据 |
| 401 | AUTH_INVALID | 令牌或登录凭据无效 |
| 401 | AUTH_EXPIRED | 会话已过期 |
| 403 | FORBIDDEN | 身份无权执行该操作 |
| 403 | ACCOUNT_DISABLED | 账号已禁用 |
| 404 | NOT_FOUND | 对象不存在，或当前身份不可见 |
| 409 | CONFLICT | 唯一约束冲突或资源状态冲突 |
| 409 | INVALID_STATE | 当前状态不允许该状态转换 |
| 413 | FILE_TOO_LARGE | 上传文件超过服务端配置上限 |
| 415 | UNSUPPORTED_MEDIA_TYPE | 文件格式不支持 |
| 429 | RATE_LIMITED | 请求频率超过限制 |
| 500 | INTERNAL_ERROR | 未预期的服务端错误 |

服务端不得在登录错误中区分“用户名不存在”和“密码错误”。错误响应不得包含 SQL、堆栈、密码哈希或令牌。

### 1.4 分页

适用于普通列表和管理列表：

| 参数 | 类型 | 默认值 | 约束 |
|---|---|---:|---|
| page | integer | 1 | 最小 1 |
| page_size | integer | 20 | 1～100 |

`meta.total` 是满足筛选条件的总数，`total_pages` 为总页数；无结果时为 0。推荐频道是一次性随机候选集，不使用分页。

## 2. 身份认证

### 2.1 普通用户微信登录

**POST** `/api/auth/wechat`

请求：

```json
{
  "code": "wx.login() 返回的一次性临时 code"
}
```

- `code`：必填字符串；后端使用微信服务端接口换取 OpenID，不接受前端直接提交 OpenID。
- 后端按 OpenID 查找或创建 `app_user`；新用户默认 `role=user`、`status=active`。
- 仅允许普通用户通过此接口登录；不能通过请求字段指定或提升角色。

响应：

```json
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
```

普通用户令牌约定：

- 使用服务端签名 JWT，算法 HS256；密钥只从服务端环境配置读取，不提交仓库。
- Claims 至少包含 `sub=user_id`、`role=user`、`iat`、`exp`、`iss=zhongshen-food-api`。
- 有效期固定 7 天；V1.0 不设置 refresh token。过期后小程序重新调用 `wx.login()`。
- 每次受保护请求仍须核验 `app_user.status=active`，不能只信任令牌中的角色。
- OpenID、微信临时 code 和完整令牌不得写入应用日志。

### 2.2 当前普通用户

**GET** `/api/me`

认证：普通用户 Bearer 令牌。

响应字段：`user_id`、`nickname`、`avatar_url`、`role`、`created_at`。

### 2.3 管理员用户名/密码登录

**POST** `/api/admin/auth/login`

请求：

```json
{
  "username": "admin",
  "password": "user-entered-password"
}
```

字段规则：

- `username`：必填，小写 ASCII，3～32 字符，只允许 `a-z`、`0-9`、点、下划线和连字符。
- `password`：必填，12～128 字符；按原样校验，不自动 trim。
- 管理员账号由负责人预先创建，不开放注册、找回用户名或公开重置密码接口。

响应：

```json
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
```

管理端会话约定：

- 登录成功后生成至少 32 字节密码学安全随机数，编码为 Base64URL token，并添加 `adm_` 前缀。
- 原始 token 只在登录响应中返回一次；数据库只保存 `SHA-256(UTF-8(token))` 的 32 字节摘要。
- 管理端 token 为服务端可撤销的不透明会话，不使用普通用户 JWT。
- 有效期固定 8 小时，不提供 refresh token；过期后重新登录。
- 每个管理端请求都须验证 token 摘要对应的 `admin_session` 未撤销且未过期，同时核验 `admin_credential.status=active`、`app_user.role=admin` 和 `app_user.status=active`；验证成功时更新 `last_used_at`。
- 连续 5 次密码验证失败后锁定账号 15 分钟；锁定期间不接受登录。锁定期结束后，在下一次密码校验前将失败计数重置为 0，再允许新一轮尝试；成功登录后也清零。登录失败统一返回 `AUTH_INVALID`。
- 密码使用 Argon2id 哈希，基准参数为 memory=65536 KiB、iterations=3、parallelism=1；数据库只保存 PHC 编码哈希。
- 账号禁用时立即撤销该管理员的所有活动会话。
- 管理员退出时撤销当前会话；过期或已撤销会话不得继续访问管理接口。
- 管理员初始化由后端提供一次性 CLI/运维命令：交互式输入密码，创建 `app_user(role=admin)` 和 `admin_credential` 记录。SQL 迁移不插入默认账号或默认密码。

### 2.4 管理员退出和当前管理员

**POST** `/api/admin/auth/logout`

认证：管理员 Bearer 令牌。撤销当前会话。

响应：

```json
{
  "data": {
    "logged_out": true
  }
}
```

**GET** `/api/admin/me`

认证：管理员 Bearer 令牌。

响应字段：`user_id`、`username`、`role=admin`、`status=active`。

### 2.5 认证边界

- 公开浏览接口允许匿名访问；如携带有效普通用户令牌，响应可附带当前用户的评分/收藏状态。
- 评分、收藏、投稿、笔记发布、点赞、删除本人笔记必须使用普通用户令牌。
- 除公开的 `/api/admin/auth/login` 外，所有 `/api/admin/*` 接口必须使用管理员令牌；普通用户令牌一律返回 403。
- 管理员令牌不得用于普通用户写操作；普通用户令牌不得访问管理接口。
- 不提供管理员自助注册、角色提升、密码重置或 refresh API。

## 3. 公共数据字段

### 3.1 餐厅对象 Restaurant

| 字段 | 类型 | 说明 |
|---|---|---|
| restaurant_id | integer | 数据库主键 |
| name | string | 餐厅名称 |
| address | string | 地址 |
| latitude | number | GCJ-02 纬度 |
| longitude | number | GCJ-02 经度 |
| location_note | string \| null | 入口、楼层、店铺号等备注 |
| description | string \| null | 餐厅介绍 |
| cover_image_path | string \| null | 图片相对路径 |
| distance_m | number \| null | 到东南门固定点的直线距离，米 |
| is_favorited | boolean | 当前用户是否收藏；匿名时固定 false |

公共接口只返回 `status=active` 的餐厅。不得返回采集编号、OpenID、审核人内部字段或管理员凭据。

### 3.2 菜品对象 Dish

| 字段 | 类型 | 说明 |
|---|---|---|
| dish_id | integer | 数据库主键 |
| dish_name | string | 菜品名称 |
| description | string \| null | 菜品介绍 |
| price | number \| null | 价格，人民币元 |
| image_path | string \| null | 图片相对路径 |
| initial_score | number \| null | 团队初始评分，1～5 |
| user_score_average | number \| null | 用户评分算术平均 |
| user_rating_count | integer | 有效用户评分人数 |
| rating_score | number \| null | 按 w0=5 计算的综合评分 |
| my_score | number \| null | 当前用户自己的评分；匿名为 null |
| is_favorited | boolean | 当前用户是否收藏；匿名时固定 false |
| category | object | `category_id`、`category_name` |
| restaurant | object | 餐厅摘要，至少含 `restaurant_id`、`name`、`address`、`latitude`、`longitude`、`cover_image_path`、`distance_m` |

评分计算固定为：

- 初始评分和用户评分均存在：`(5 × initial_score + 用户评分总和) / (5 + user_rating_count)`。
- 无初始评分但有用户评分：取用户评分算术平均。
- 两者均无：`rating_score=null`。
- `user_score_average` 无用户评分时为 null；`user_rating_count` 无评分时为 0。
- 后端使用未舍入的综合评分排序；展示层可格式化小数，但不得用展示值排序。

### 3.3 分类对象 Category

字段：`category_id`、`category_name`、`description`、`sort_order`。

### 3.4 笔记对象 CommunityNote

公开列表/详情字段：

- `note_id`、`title`、`content`（列表可返回正文摘要 `content_excerpt`）、`created_at`
- `author`：`user_id`、`nickname`、`avatar_url`
- `images`：数组，每项含 `image_id`、`image_path`、`sort_order`
- `like_count`、`is_liked`、`is_favorited`

仅本人笔记和管理端详情额外返回 `status`、`review_comment`、`reviewed_at`、`deleted_at`。公开接口不得返回待审核、已驳回、已下架或已删除笔记。

### 3.5 管理端资源对象

管理端接口使用以下字段完整返回资源；不得返回 OpenID、密码哈希或原始管理端 token。

**AdminRestaurant**

- `restaurant_id`、`import_code`、`name`、`address`
- `latitude`、`longitude`、`location_source`、`location_accuracy_m`、`location_note`
- `description`、`cover_image_path`、`status`
- `created_by`、`updated_by`、`created_at`、`updated_at`

**AdminDish**

- `dish_id`、`import_code`、`restaurant_id`、`category_id`、`dish_name`
- `description`、`price`、`image_path`、`initial_score`、`status`
- `created_by`、`updated_by`、`created_at`、`updated_at`

**RestaurantSubmission**

- `submission_id`、`user_id`、`name`、`address`
- `latitude`、`longitude`、`location_source`、`location_accuracy_m`、`location_note`
- `description`、`cover_image_path`、`status`、`reviewer_id`、`review_note`
- `reviewed_at`、`approved_restaurant_id`、`created_at`、`updated_at`

**DishSubmission**

- `submission_id`、`user_id`、`restaurant_id`、`category_id`、`dish_name`
- `description`、`price`、`image_path`、`status`、`reviewer_id`、`review_note`
- `reviewed_at`、`approved_dish_id`、`created_at`、`updated_at`

**AdminNote**

- `note_id`、`user_id`、`title`、`content`、`status`
- `reviewer_id`、`review_comment`、`reviewed_at`、`created_at`、`updated_at`、`deleted_at`
- `author` 和 `images` 结构与 CommunityNote 一致。

`GET /api/admin/restaurants` 和详情/PATCH 返回 AdminRestaurant；`GET /api/admin/dishes` 和详情/PATCH 返回 AdminDish；投稿列表/详情返回对应的 RestaurantSubmission 或 DishSubmission；管理端笔记列表/详情返回 AdminNote。审核通过餐厅返回 `{ "submission": RestaurantSubmission, "restaurant": AdminRestaurant }`；审核通过菜品返回 `{ "submission": DishSubmission, "dish": AdminDish }`。

## 4. 首页、列表、详情与搜索

### 4.1 菜品列表

**GET** `/api/dishes`

查询参数：

| 参数 | 类型 | 规则 |
|---|---|---|
| channel | string | `recommend`（默认）、`nearby`、`latest`、`cheap` |
| category_id | integer | 可选；按主要分类筛选，`recommend` 不接受此参数 |
| page | integer | 非 recommend 频道使用，默认 1 |
| page_size | integer | 非 recommend 频道使用，默认 20，最大 100 |

规则：

- 仅返回 `dish.status=active` 且所属餐厅 `restaurant.status=active` 的菜品。
- `recommend`：每次请求随机抽取最多 30 道有效菜品作为候选，不足 30 道时全部纳入；按 `rating_score` 降序、`user_rating_count` 降序、`dish_id` 升序。无综合评分的菜品排在有评分菜品之后。一次响应返回完整候选集，不分页。
- `nearby`：按所属餐厅到东南门固定点的距离升序，再按 `dish_id` 升序。
- `latest`：按菜品 `created_at` 降序，再按 `dish_id` 降序。
- `cheap`：按 `price` 升序，价格为 null 的菜品排在有价格菜品之后，再按 `dish_id` 升序。
- 附带餐厅的 GCJ-02 坐标和固定点 `distance_m`。

### 4.2 餐厅列表和详情

**GET** `/api/restaurants?page=1&page_size=20`

- 返回全部正常上架餐厅，不做运行时半径过滤。
- 默认按东南门固定点到餐厅的 Haversine 直线距离升序，再按 `restaurant_id` 升序。
- 每项返回 Restaurant 对象，包括 GCJ-02 经纬度和 `distance_m`。

**GET** `/api/restaurants/{restaurant_id}`

返回餐厅详情和该餐厅所有正常上架菜品的 Dish 对象数组。

**GET** `/api/dishes/{dish_id}`

返回 Dish 对象及所属餐厅详情。

当前位置排序由小程序完成：用户主动选择后调用 `wx.getLocation({ type: 'gcj02' })`，分页取齐全部有效餐厅及菜品，在本地按用户坐标计算 Haversine 距离并重排。用户坐标不得作为请求参数发送给后端，不得保存或持续跟踪。

### 4.3 分类列表

**GET** `/api/categories`

返回所有 `status=active` 的 Category，按 `sort_order` 升序、`category_id` 升序。

### 4.4 搜索

**GET** `/api/search?q={keyword}`

查询参数：`q` 必填，去除首尾空格后长度 1～50；`page`、`page_size` 使用通用分页规则。两个结果集合分别按相同的 page/page_size 参数分页，`meta` 分别返回两类总数和总页数。

响应：

```json
{
  "data": {
    "dishes": [],
    "restaurants": []
  },
  "meta": {
    "page": 1,
    "page_size": 20,
    "dish_total": 0,
    "dish_total_pages": 0,
    "restaurant_total": 0,
    "restaurant_total_pages": 0
  }
}
```

- 菜品名称命中时返回对应菜品。
- 餐厅名称命中时返回对应餐厅。
- 分类名称命中时返回该分类下的有效菜品。
- 不搜索描述、`cuisine`、`tags`；不建立独立标签系统。
- 仅搜索正常上架的餐厅和菜品。

## 5. 评分和收藏

### 5.1 提交或更新评分

**POST** `/api/dishes/{dish_id}/rating`

认证：普通用户。

请求：

```json
{
  "score": 4.5
}
```

- `score`：必填数值，范围 1～5，最多两位小数。
- 同一用户对同一菜品只有一条评分；重复提交更新原评分。
- 用户只能修改自己的评分；评分立即参与综合评分，不经管理员审核。

响应字段：`dish_id`、`my_score`、`user_score_average`、`user_rating_count`、`rating_score`。

### 5.2 餐厅、菜品和笔记收藏

| 方法 | 路径 | 认证 |
|---|---|---|
| POST | `/api/restaurants/{restaurant_id}/favorite` | 普通用户 |
| DELETE | `/api/restaurants/{restaurant_id}/favorite` | 普通用户 |
| POST | `/api/dishes/{dish_id}/favorite` | 普通用户 |
| DELETE | `/api/dishes/{dish_id}/favorite` | 普通用户 |
| POST | `/api/notes/{note_id}/favorite` | 普通用户 |
| DELETE | `/api/notes/{note_id}/favorite` | 普通用户 |

所有操作均返回 `{ "data": { "is_favorited": true/false } }`。重复收藏和重复取消均按幂等成功处理。笔记收藏数量不公开。

**GET** `/api/me/favorites?type=restaurant|dish|note&page=1&page_size=20`

认证：普通用户。返回对应类型收藏对象的分页列表。

## 6. 用户投稿

### 6.1 新餐厅投稿

**POST** `/api/submissions/restaurants`

认证：普通用户。

请求：

```json
{
  "name": "餐厅名称",
  "address": "餐厅地址",
  "description": null,
  "cover_image_path": null
}
```

- `name`、`address` 必填。
- `description`、`cover_image_path` 可为 null。
- 用户不得提交坐标；新餐厅投稿坐标由管理员审核时补充。

响应：`submission_id`、`status=pending`、`created_at`。

### 6.2 新菜品投稿

**POST** `/api/submissions/dishes`

认证：普通用户。

请求：

```json
{
  "restaurant_id": 10,
  "category_id": 2,
  "dish_name": "菜品名称",
  "description": null,
  "price": 28.0,
  "image_path": null
}
```

- `restaurant_id`、`category_id`、`dish_name` 必填。
- 目标餐厅必须是存在且正常上架的正式餐厅。
- `description`、`price`、`image_path` 可为 null；价格不得小于 0。
- 用户评分不在投稿请求中。

响应：`submission_id`、`status=pending`、`created_at`。

### 6.3 我的投稿

**GET** `/api/me/submissions?type=restaurant|dish&page=1&page_size=20`

认证：普通用户。省略 `type` 时返回两类投稿的合并列表。每项含 `type`、`submission_id`、`status`、`review_note`（可空）、`created_at`、`reviewed_at` 和 `submission` 字段；`submission` 按 type 返回 RestaurantSubmission 或 DishSubmission 的字段集合。

## 7. 社区笔记

### 7.1 发布笔记

**POST** `/api/notes`

认证：普通用户。

请求：

```json
{
  "title": "笔记标题",
  "content": "笔记正文",
  "image_paths": [
    "uploads/notes/example-1.jpg",
    "uploads/notes/example-2.jpg"
  ]
}
```

- `title`、`content` 必填且去除首尾空格后不得为空。
- `image_paths` 可省略，默认空数组；最多 9 项，顺序即展示顺序。
- 不接受 `restaurant_id`、`dish_id`、`topics` 等字段。
- 创建后状态为 `pending`，审核通过前不公开。

响应：`note_id`、`status=pending`、`created_at`。

### 7.2 发现列表和详情

**GET** `/api/notes?page=1&page_size=20`

仅返回 `status=approved` 且 `deleted_at IS NULL` 的笔记，按 `created_at` 降序、`note_id` 降序。

**GET** `/api/notes/{note_id}`

仅返回审核通过且未删除的笔记详情。

### 7.3 我的笔记和删除

**GET** `/api/me/notes?page=1&page_size=20`

认证：普通用户。返回本人未删除笔记及 `status`、`review_comment`、`reviewed_at`。

**DELETE** `/api/notes/{note_id}`

认证：普通用户。只能删除本人笔记；采用逻辑删除，清理图片行、点赞和收藏关系，并对磁盘文件删除失败提供可重试清理。用户不能编辑笔记。

### 7.4 点赞和取消点赞

| 方法 | 路径 |
|---|---|
| POST | `/api/notes/{note_id}/like` |
| DELETE | `/api/notes/{note_id}/like` |

认证：普通用户。仅允许对审核通过且未删除笔记操作。重复点赞/取消均幂等。响应返回 `note_id`、`is_liked`、`like_count`。点赞数公开，收藏数不公开。

## 8. 图片上传

**POST** `/api/uploads/images`

认证：普通用户或管理员，按业务用途校验权限。

请求类型：`multipart/form-data`。

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| file | binary | 是 | 单张图片文件 |
| purpose | string | 是 | `restaurant_cover`、`dish_image` 或 `note_image` |

响应字段：`image_path`、`url`、`mime_type`、`size_bytes`。

- 支持 JPG/JPEG、PNG、WebP；服务端校验真实文件类型和可解码性，不信任扩展名或客户端 MIME。
- 文件由后端生成 UUID 文件名，保存到 `uploads/`；数据库只保存相对路径。
- 图片大小上限和压缩阈值由部署配置控制，不由客户端决定；具体数值在部署验收前配置。
- 一次请求上传一张图片；笔记多图按顺序多次上传，再将返回的 `image_path` 数组提交到笔记接口。

## 9. 管理端正式数据管理

以下接口全部要求管理员 Bearer 令牌。

### 9.1 餐厅管理

- **GET** `/api/admin/restaurants?status=active|offline&page=1&page_size=20`
- **GET** `/api/admin/restaurants/{restaurant_id}`
- **PATCH** `/api/admin/restaurants/{restaurant_id}`

PATCH 可提交字段：

```json
{
  "name": "餐厅名称",
  "address": "餐厅地址",
  "latitude": 22.799534,
  "longitude": 113.959910,
  "location_source": "admin_map_poi_search",
  "location_accuracy_m": null,
  "location_note": null,
  "description": null,
  "cover_image_path": null,
  "status": "active"
}
```

可提交字段为 `name`、`address`、`latitude`、`longitude`、`location_source`、`location_accuracy_m`、`location_note`、`description`、`cover_image_path`、`status`；所有字段可选，至少提交一个。坐标必须成对提交，均为 GCJ-02；地图 POI 搜索没有现场 GPS 精度时 `location_accuracy_m` 保持 null。允许修改的状态为 `active`、`offline`。后端写入 `updated_by` 为当前管理员的 `user_id`，成功响应返回更新后的 AdminRestaurant。

### 9.2 菜品管理

- **GET** `/api/admin/dishes?status=active|offline&restaurant_id=&category_id=&page=1&page_size=20`
- **GET** `/api/admin/dishes/{dish_id}`
- **PATCH** `/api/admin/dishes/{dish_id}`

PATCH 可提交字段：`restaurant_id`、`category_id`、`dish_name`、`description`、`price`、`image_path`、`initial_score`、`status`。所有字段可选，至少提交一个；价格不得小于 0，初始评分为 null 或 1～5，状态为 `active` 或 `offline`。后端写入 `updated_by`，成功响应返回更新后的 AdminDish。

### 9.3 投稿审核列表与详情

- **GET** `/api/admin/submissions?type=restaurant|dish&status=pending|approved|rejected&page=1&page_size=20`
- **GET** `/api/admin/submissions/restaurants/{submission_id}`
- **GET** `/api/admin/submissions/dishes/{submission_id}`

`type` 必填；`status` 默认 pending。列表包含投稿内容、投稿人摘要、提交时间和审核状态。

### 9.4 餐厅投稿审核

**POST** `/api/admin/submissions/restaurants/{submission_id}/approve`

请求：

```json
{
  "latitude": 22.799534,
  "longitude": 113.959910,
  "location_note": "商场一层东门入口附近"
}
```

- `latitude`、`longitude` 必填且为 GCJ-02。
- `location_note` 可为 null。
- 后端将 `location_source` 设为 `admin_map_poi_search`，`location_accuracy_m` 设为 null。
- 创建正式餐厅、更新投稿状态、写入审核人和审核时间必须在同一数据库事务中完成。
- 仅 pending 投稿可通过；重复审核返回 409 INVALID_STATE。

**POST** `/api/admin/submissions/restaurants/{submission_id}/reject`

请求：`{ "review_note": "驳回原因" }`。原因必填，1～500 字符。

### 9.5 菜品投稿审核

**POST** `/api/admin/submissions/dishes/{submission_id}/approve`

请求体为空对象 `{}`。创建正式菜品并更新投稿状态必须在同一事务中完成。

**POST** `/api/admin/submissions/dishes/{submission_id}/reject`

请求：`{ "review_note": "驳回原因" }`。原因必填，1～500 字符。

仅 pending 投稿允许审核；审核人和审核时间由服务端从当前管理员会话取得，不接受前端传入。审核成功/驳回响应返回更新后的对应 Submission。

## 10. 管理端社区笔记审核

以下接口全部要求管理员 Bearer 令牌。

- **GET** `/api/admin/notes?status=pending|approved|rejected|offline&page=1&page_size=20`，status 默认 pending。
- **GET** `/api/admin/notes/{note_id}`，返回完整正文、图片、作者、状态和审核信息。
- **POST** `/api/admin/notes/{note_id}/approve`，仅 pending 可通过，请求体 `{}`。
- **POST** `/api/admin/notes/{note_id}/reject`，请求 `{ "review_comment": "驳回原因" }`，1～500 字符。
- **POST** `/api/admin/notes/{note_id}/offline`，仅 approved 可下架，请求 `{}`。

服务端自动写入 `reviewer_id` 和 `reviewed_at`；审核/下架成功响应返回更新后的 AdminNote。笔记审核不得修改正文或图片；管理员不能代替用户编辑笔记。

## 11. 关键状态和事务约束

- 餐厅/菜品投稿：`pending -> approved` 或 `pending -> rejected`；驳回后重新投稿创建新记录，不复用原记录。
- 笔记：`pending -> approved` 或 `pending -> rejected`；已发布笔记可 `approved -> offline`。
- 只有 active 餐厅、active 菜品，以及 approved 且未删除笔记进入普通用户公开接口。
- 审核通过时正式记录创建和投稿审核状态更新必须在同一事务内完成，并防止重复审核。
- 所有 `reviewer_id`、`updated_by` 由服务端从管理员会话取得，禁止客户端指定。
- 用户只能修改自己的评分、收藏关系和删除自己的笔记；笔记不可编辑。
- 公开列表和详情不得泄露 OpenID、密码哈希、管理端 token、内部审核凭据或非公开投稿内容。

## 12. 实现验收清单

- [ ] 微信登录 code 服务端换取 OpenID；普通用户 JWT 7 天有效；禁用用户不能继续写入。
- [ ] 管理员 Argon2id 密码校验、5 次失败锁定 15 分钟、8 小时不透明会话、服务端撤销和账号禁用生效。
- [ ] 普通用户令牌访问任何管理员接口均返回 403；未登录管理请求返回 401。
- [ ] 每个请求和响应字段与本文一致，分页和错误响应统一。
- [ ] 首页四频道、搜索、评分和收藏规则与 V1.0 产品基线一致。
- [ ] 投稿审核事务、笔记审核、点赞/收藏唯一性和用户删除归属校验通过测试。
- [ ] 图片上传校验真实格式、大小、可解码性；路径安全且可访问。
- [ ] 华为和 iPhone 真机完成当前位置排序与 `wx.openLocation()` 导航验收。
