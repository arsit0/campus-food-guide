# 校园食刻第二版前后端接口交接

## 当前接入状态

本仓库的 `backend/` 目前只有说明与占位文件，前端未发现可调用的门店、菜品、帖子、登录或上传接口。首页菜品继续读取原有本地演示数据。新增门店使用独立的演示实体，通过稳定 ID 与菜品关联。笔记正文、草稿、图片路径及笔记收藏只保存在当前微信小程序的数据目录和缓存中。笔记分享入口提供仅本机内容的文本复制。正式版由后端提供带权限与审核状态的分享路径。

## 实体与字段

| 实体 | 主键及关联 | 展示与业务字段 |
| --- | --- | --- |
| User | `id`，服务端维护与微信账号的映射 | `nickname`、`avatarUrl` |
| Store | `id` | `name`、`description`、`coverImage`、`environmentImages[]`、`address`、`openingHours`、`averageSpend`、`distanceMeters`、下文位置字段 |
| Dish | `id`，`storeId` 指向 Store | `name`、`unitPrice`、`category`、`cuisine`、`description`、`tags[]`、`images[]`、`coverImage`、`coverWidth`、`coverHeight`、`publishedAt` |
| Post | `id`，`userId` 指向 User，可选 `storeId`、`dishId` | `title`、`body`、有序 `images[]`、`topics[]`、`status`、`createdAt`、`updatedAt` |
| Favorite | 用户、目标类型与目标 ID 三元组唯一 | `targetType` 为 `dish` 或 `post`，`targetId`、`createdAt` |

ID 对外使用字符串；迁移旧接口时前端可将数值型主键转成字符串。菜品单价与门店人均均为人民币元，两者可独立为 `null`。选中菜品后，服务端校验并回填或核对所属门店，拒绝门店与菜品不一致的请求。同店推荐用 `storeId` 过滤，再排除当前 `dishId`。数据库交付需要实体外键、门店到菜品及笔记索引、用户和发布时间联合索引、收藏唯一约束、图片顺序与对象所有权、审核记录及可追踪的删除状态。

## 接口建议

下方路径以 `/v1` 为前缀。列表统一返回 `{ items, nextCursor }`，最后一页的 `nextCursor` 为 `null`。时间用 ISO 8601 UTC。需要用户身份的接口由服务端从会话识别用户。

| 方法和路径 | 请求 | 响应 |
| --- | --- | --- |
| POST /auth/wechat | 小程序 `wx.login` 生成的临时 `code` | `accessToken`、`expiresAt`、`user` |
| GET /dishes | `keyword`、`category`、`tag`、`campusId`、`sort`、`cursor`、`limit` | 菜品流或菜品搜索结果 |
| GET /dishes/{id} | 菜品 ID，选填 `campusId` | 菜品详情及所属 `storeId` |
| GET /stores | `keyword`、`campusId`、`cursor`、`limit` | 门店搜索列表 |
| GET /stores/{id} | 门店 ID，选填 `campusId` | 门店详情。已有服务如内嵌 `dishes[]`，页面可直接复用该列表 |
| GET /stores/{id}/dishes | `cursor`、`limit`、`keyword` | 本店菜品，支持发帖选择列表 |
| POST /post-images | 登录后 multipart 上传文件 | `imageId`、`url`、`width`、`height`、`expiresAt` |
| POST /posts | 登录，`Idempotency-Key` 及笔记内容 | `201`，新笔记和审核状态 |
| GET /posts | `storeId`、`dishId`、`topic`、`cursor`、`limit` | 已审核可见的笔记列表 |
| GET /posts/{id} | 笔记 ID | 审核通过的笔记，或作者本人获准查看的审核状态 |
| GET /me/posts | 登录，`status`、`cursor`、`limit` | 个人发布记录和审核状态 |
| PATCH /posts/{id} | 作者身份、`version` 和编辑内容 | 更新后笔记与审核状态 |
| DELETE /posts/{id} | 作者身份 | `204`，移出公开列表 |
| GET /me/favorites | 登录，`type`、`cursor`、`limit` | 菜品或笔记收藏及目标摘要 |
| PUT /me/favorites/{type}/{id} | 登录，目标类型和 ID | `204`，幂等收藏 |
| DELETE /me/favorites/{type}/{id} | 登录，目标类型和 ID | `204`，幂等取消收藏 |

门店搜索只供门店浏览和关联选择。首页菜品瀑布流继续走菜品列表契约。门店详情服务已返回菜品时，前端可从详情响应筛选同店菜品。

### 请求与响应示例

以下 ID 和内容只用于说明契约。

```http
POST /v1/posts
Authorization: Bearer <session-token>
Idempotency-Key: <client-generated-unique-key>
Content-Type: application/json

{"title":"下课后来碗面","body":"红汤很香，牛肉炖得软。","topics":["校园美食"],"storeId":"store_01","dishId":"food_01","imageIds":["img_a","img_b"]}
```

```json
{
  "id": "post_a",
  "userId": "user_a",
  "storeId": "store_01",
  "dishId": "food_01",
  "title": "下课后来碗面",
  "body": "红汤很香，牛肉炖得软。",
  "topics": ["校园美食"],
  "images": [{"imageId": "img_a", "url": "https://media.example.com/img_a.jpg", "width": 1200, "height": 900}],
  "status": "pending_review",
  "createdAt": "2026-12-04T08:00:00Z",
  "updatedAt": "2026-12-04T08:00:00Z",
  "version": 1
}
```

```http
GET /v1/stores/store_01/dishes?limit=2
```

```json
{
  "items": [
    {"id":"food_01","storeId":"store_01","name":"红油牛肉面","unitPrice":22,"tags":["微辣"]},
    {"id":"food_12","storeId":"store_01","name":"晚安红油馄饨","unitPrice":18,"tags":["夜间营业"]}
  ],
  "nextCursor": null
}
```

## 图片、身份与审核

- 图片通过授权上传到对象存储；服务端校验真实 MIME、体积、数量和用户所有权，处理 EXIF 与敏感元数据，生成缩略图并保留显示顺序。前端上限九张，正式服务也需执行数量和文件限制。
- 先上传得到 `imageId`，再关联到帖子。待审核图片使用受控访问，审核通过后才供公开访问；定期回收超时未关联对象。删除笔记按留存策略回收图像。
- 登录由后端交换微信临时凭证；微信密钥保留在服务端。只能以当前用户编辑、删除自己的笔记和管理自己的收藏。
- 正文、标题、图片和话题均需审核。待审核或拒绝的内容只对作者和审核人员可见；公开列表只返回通过审核的内容。编辑后的内容重新进入审核。候审、通过、拒绝和撤下都应有明确状态。

## 位置与数据采集

采集同学补充 `storeId`、门店正式名称、详细地址、营业时间、人均消费、门头封面、环境照片及授权来源。门店坐标保存数值型 `latitude` 与 `longitude`、`coordinateSystem: "GCJ-02"`、`locationVerified`、核验日期和来源。经度范围 ±180，纬度范围 ±90。核验点应落在可达门店入口。缺字段时保持 `null` 或 `false`，演示门店不提供坐标。

前端用核验后的坐标和名称、地址调用 `wx.openLocation`，用户在微信地图内选择路线。缺坐标或接口失败时提供复制地址。定位到目的地无需先请求用户当前位置。参考 [腾讯云微信内置地图导航示例](https://cloud.tencent.com/document/product/1301/90019) 与 [微信 openLocation 文档](https://developers.weixin.qq.com/miniprogram/dev/api/location/wx.openLocation.html)。

## 错误与重试

错误体采用 `{ code, message, fieldErrors, requestId }`。用 `401` 提示重新登录，`403` 表示无权编辑，`404` 表示目标已不存在，`409` 处理版本冲突，`413` 对应图片体积，`422` 返回表单字段或关联错误，`429` 显示稍后重试。网络和 `5xx` 失败保留编辑内容并允许重试，同一次发布沿用幂等键。审核状态通过业务响应返回，客户端不把待审核状态展示为公开发布成功。
