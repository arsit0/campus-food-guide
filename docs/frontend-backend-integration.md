> **历史交接资料（非 V1.0 接口依据）**  
> 本文包含早期候选 API（/v1）、旧 Store/Food 数据模型、笔记编辑/话题/餐厅菜品关联、周边检索及步行路线等方案。它们与当前已冻结的 V1.0 产品和接口契约存在冲突。  
>   
> 当前前后端实施必须遵循 [V1.0 统一开发基线](V1.0_DEVELOPMENT_BASELINE.md)、[API_CONTRACT_V1.0](API_CONTRACT_V1.0.md) 和 [后端 V1.0 模块实施计划](BACKEND_V1.0_IMPLEMENTATION_PLAN.md)。本文件仅保留作历史审查和前端原型追溯，不得据此新增或实现接口。  
>   
> ---
>
# Campus Food Guide 前后端联调总文档

审查日期 2026-12-05。依据本地 `dev` 工作区。本文记录实装基线和候选契约。[第二版需求](frontend-v2-api-requirements.md) 保留供追溯。业务接口均待后端确认，本地后端只有说明及占位文件。

## 1. 项目与当前状态

校园食刻提供校园门店与菜品浏览、搜索、收藏、探店笔记和到店导航。前端使用微信原生小程序 WXML、WXSS 和 JavaScript。

| 状态 | 内容 |
| --- | --- |
| 已有本机交互 | 四个 Tab、笔记增删改、草稿、选图排序、收藏、搜索历史、浏览记录和反馈。验证以模拟微信 API 为主。 |
| 前端已完成，使用 Mock | 首页菜品流、四频道、校区、分类、搜索、门店与同店菜品。 |
| 已有原生调用 | 微信选图、预览、设备文件保存、定位诊断和地图打开。真机授权、实际图钉和路线仍须实测。 |
| 已预留 | `services/request.js` 提供 HTTP 请求包装，页面与服务暂未调用。 |
| 尚未实现 | 真实登录及资料编辑、网络上传、跨设备笔记和收藏、服务端审核、真实周边搜索、步行路线 API、`wx.chooseLocation`。 |
| 当前缺口 | 附近频道使用示例校区距离，笔记分享只复制文字；真实门店坐标和实拍图待采集；根目录私有配置尚未被忽略。 |

## 2. 页面、路由与组件

路径相对 `miniprogram/`。候选接口编号对应第 4 节。

| 页面 | 路径 | 功能与所需数据 | 用户操作 | 候选接口 | 现有来源 | 验收 |
| --- | --- | --- | --- | --- | --- | --- |
| 首页 | `pages/home/home` | 菜品瀑布流、四频道、校区、分类、标签、最新笔记和收藏状态 | 切换、筛选、分页、搜索、收藏、进详情 | FOOD-01/03、POST-02、FAV-01/02/05 | Mock、设备笔记与本地切片 | 组合筛选及稳定分页，笔记和菜品走各自详情 |
| 发现 | `pages/discover/discover` | 笔记流、作者和封面 | 开详情或从空态发帖 | POST-02 | 设备笔记 | 仅公开已审核笔记，空态和分页正确 |
| 搜索 | `pages/search/search` | 菜品、门店结果，历史、热门词、分类和标签 | 输入、筛选、开对应详情 | FOOD-01/03、STORE-01 | Mock、设备历史，热门词从推荐生成 | 分类与标签继续筛菜品，门店单独分组，旧请求不覆盖新结果 |
| 美食详情 | `pages/detail/detail` | Food、Store、图片、同店菜品和收藏状态 | 开店、切同店菜、收藏、地图、微信菜单分享 | FOOD-02、STORE-02/03、FAV-01/02、MAP-01 | Mock、设备收藏与微信地图 | 同一 storeId 且排除自己，单价和门店人均分开 |
| 门店详情 | `pages/store/store` | Store、Food、关联 Post 与地址坐标 | 开菜品和笔记、导航、测试门店定位诊断 | STORE-02/03、POST-02、MAP-01 | Mock、设备笔记、微信地图 | 菜品与笔记正确归店，缺坐标可降级 |
| 收藏 | `pages/favorites/favorites` | Favorite 与目标摘要，菜品和笔记分组 | 切组、开详情、取消收藏；笔记在详情取消 | FAV-01–05 | 设备收藏 | 幂等、重进一致，过滤不可见目标 |
| 个人中心 | `pages/profile/profile` | User、菜品收藏数、浏览记录、关于和反馈 | 进收藏、我的发布、所浏览菜品 | AUTH-01–03、FAV-05 | 固定访客与本机数据 | 真实账号状态正确，本机数据保留策略明确 |
| 我的发布 | `pages/my-posts/my-posts` | 个人 Post 与本机草稿 | 新建、继续草稿、进详情 | POST-06 | 设备数据 | 只显示本人记录，审核状态和修改及时刷新 |
| 笔记发布 | `pages/compose/compose` | Post 表单、图片、话题、Store 与本店 Food | 选图、排序、保存、换店、发布或编辑 | STORE-01/03、IMG-01–03、POST-01/04 | 本机文件和笔记，关联由 Mock 提供 | 图序正确、换店清旧菜、失败保草稿、重试不建两帖 |
| 笔记详情 | `pages/post/post` | Post、作者、关联 Store/Food、图片及收藏 | 复制文字、进关联详情、收藏、编辑删除 | POST-03/04/05、FAV-03/04、STORE-02、FOOD-02 | 设备笔记 | 可见性正确，作者可管理，关联可跳转 |

- `app.json` 注册 10 页。原生 Custom Tab Bar 的首页、发现、收藏、个人中心使用 `switchTab`；中央加号使用 `navigateTo`。详情用 `id`，同店切菜用 `redirectTo`，搜索可接收 `category` 和 `tag`。发布成功替换为笔记详情，编辑保存返回原笔记。
- 全局组件为 `food-card`、`empty-state`、`food-image`、`post-card`、`media-gallery`、`dish-list`。门店页独立注册 `location-test`。图片错误有占位。
- `food-service.js` 同步查询菜品与门店、按 storeId 关联，兼容 dishId、foodId、id 和 unitPrice、dishPrice、price。普通 Mock 有 12 道菜、11 家店，另有搜索可见的必胜客测试组。真实接入需异步化并替换本地分页。
- `post-service.js` 使用固定本机作者，校验标题、正文、图片、话题和菜店归属。草稿、笔记、笔记收藏组合存储。 `post-images.js` 通过 chooseMedia 或 chooseImage 选图，压缩、预览、保存到设备目录并清理失去引用的文件。没有 wx.uploadFile 调用。
- `storage.js` 的键前缀为 `campus-food-guide:v1:`，键包括 campus、favorites、browsed（20）、history（10）、feedback（10）、community-v2（笔记、草稿、笔记收藏）。正式账号切换及跨设备迁移待确认。
- `store-location.js` 供菜品与门店详情共用，正常路径要求核验坐标，测试门店有独立校验。诊断保留页内最近五次。 `app.json` 声明 getLocation，位置说明 15 字符。

## 3. 实体与关系

| 实体 | 候选接口字段 | 来源与关联 |
| --- | --- | --- |
| User | id、nickname、avatarUrl | 固定本机访客；正式身份服务端映射，一个用户有多篇笔记及收藏。 |
| Store | id、name、address、openingHours、description、averageSpend、coverImage、environmentImages[]、distanceMeters、latitude、longitude、coordinateSystem、locationVerified | Mock 门店；一店多菜、多篇关联笔记。 |
| Food | id、storeId、storeName、name、category、cuisine、unitPrice、description、tags[]、coverImage、images[]、distanceMeters、publishedAt、likeCount | Mock 菜品；接口资源名 dishes，Post.dishId 引用 Food.id。 |
| Post | id、userId、author、storeId、dishId、title、body、topics[]、images[]、status、createdAt、updatedAt、version | 本机笔记；店和菜可选，选菜时需匹配所属店。 |
| Favorite | targetType（dish/post）、targetId、createdAt、target | 本机分开存储；服务端以会话识别用户，同一目标幂等。 |
| Image | imageId、url、mimeType、width、height、sizeBytes、expiresAt | 包内资源和设备文件；正式资源通过 ID 关联门店、菜品、笔记或用户，按数组顺序展示。 |

ID 为字符串，时间为 ISO 8601 UTC，价格为人民币元。单价、人均可分别为 null。前端适配 storeName 到 shopName、图片对象到 URL、距离与价格格式。数据库范式、表结构和约束由后端确认。

## 4. 候选 API

以下均为**建议接口，待后端确认**。正式域名、凭证和数据未配置，例值仅用于联调。

### AUTH-01 微信登录

**建议接口，待后端确认** · `POST /v1/auth/wechat` · 登录 否

- 请求参数（位置、类型、必填）　body.code string 是。
- 返回　HTTP 200，data 字段如下。
- 业务及调用位置　服务端交换一次性凭证；隐藏微信密钥和 session_key。个人中心拟新增登录入口。

成功响应

```json
{"code":0,"message":"success","data":{"accessToken":"<session-token>","expiresAt":"2026-12-05T10:00:00Z","user":{"id":"user_01","nickname":"校园食客","avatarUrl":null}}}
```

失败响应（HTTP 401）

```json
{"code":"AUTH_CODE_INVALID","message":"登录凭证无效","data":null,"requestId":"req_demo"}
```

### AUTH-02 获取资料

**建议接口，待后端确认** · `GET /v1/me` · 登录 是

- 请求参数（位置、类型、必填）　无。
- 返回　HTTP 200，data 字段如下。
- 业务及调用位置　通过会话识别用户。供个人中心展示。

成功响应

```json
{"code":0,"message":"success","data":{"id":"user_01","nickname":"校园食客","avatarUrl":null}}
```

失败响应（HTTP 401）

```json
{"code":"AUTH_REQUIRED","message":"请先登录","data":null,"requestId":"req_demo"}
```

### AUTH-03 更新资料

**建议接口，待后端确认** · `PATCH /v1/me` · 登录 是

- 请求参数（位置、类型、必填）　body.nickname string 否；body.avatarImageId string|null 否；至少提交一项。
- 返回　HTTP 200，data 字段如下。
- 业务及调用位置　核验昵称和头像资源，null 移除头像。个人中心拟新增编辑入口。

成功响应

```json
{"code":0,"message":"success","data":{"id":"user_01","nickname":"校园食客","avatarUrl":null}}
```

失败响应（HTTP 422）

```json
{"code":"PROFILE_INVALID","message":"资料字段无效","data":null,"requestId":"req_demo"}
```

### STORE-01 门店列表与搜索

**建议接口，待后端确认** · `GET /v1/stores` · 登录 否

- 请求参数（位置、类型、必填）　query.keyword string 否；query.campusId string 否；query.cursor string 否；query.limit integer 否。
- 返回　HTTP 200，data 为 items[] 与 nextCursor 分页对象。
- 业务及调用位置　无词返回列表，有词匹配名称或地址。供搜索页和发布页门店选择。

成功响应

```json
{"code":0,"message":"success","data":{"items":[{"id":"store_01","name":"示例面馆","address":"示例校区美食街","description":"校园面馆","openingHours":null,"averageSpend":24,"distanceMeters":null,"coverImage":null,"environmentImages":[],"latitude":null,"longitude":null,"coordinateSystem":null,"locationVerified":false}],"nextCursor":null}}
```

失败响应（HTTP 400）

```json
{"code":"INVALID_LIMIT","message":"分页大小无效","data":null,"requestId":"req_demo"}
```

### STORE-02 门店详情

**建议接口，待后端确认** · `GET /v1/stores/{storeId}` · 登录 否

- 请求参数（位置、类型、必填）　path.storeId string 是；query.campusId string 否。
- 返回　HTTP 200，data 字段如下。
- 业务及调用位置　返回门店展示字段和核验状态。供门店、菜品详情和笔记关联。

成功响应

```json
{"code":0,"message":"success","data":{"id":"store_01","name":"示例面馆","address":"示例校区美食街","description":"校园面馆","openingHours":null,"averageSpend":24,"distanceMeters":null,"coverImage":null,"environmentImages":[],"latitude":null,"longitude":null,"coordinateSystem":null,"locationVerified":false}}
```

失败响应（HTTP 404）

```json
{"code":"STORE_NOT_FOUND","message":"门店不存在","data":null,"requestId":"req_demo"}
```

### STORE-03 门店全部菜品

**建议接口，待后端确认** · `GET /v1/stores/{storeId}/dishes` · 登录 否

- 请求参数（位置、类型、必填）　path.storeId string 是；query.keyword string 否；query.campusId string 否；query.cursor string 否；query.limit integer 否。
- 返回　HTTP 200，data 为 items[] 与 nextCursor 分页对象。
- 业务及调用位置　按店分页取齐；菜品详情排除当前项。供门店、菜品详情及发布页。

成功响应

```json
{"code":0,"message":"success","data":{"items":[{"id":"food_01","storeId":"store_01","storeName":"示例面馆","name":"红油牛肉面","unitPrice":22,"category":"正餐","cuisine":"川味","description":"红汤面","tags":["微辣"],"coverImage":{"imageId":"img_01","url":"https://media.example.com/demo.jpg","mimeType":"image/jpeg","width":1200,"height":900,"sizeBytes":180000,"expiresAt":null},"images":[{"imageId":"img_01","url":"https://media.example.com/demo.jpg","mimeType":"image/jpeg","width":1200,"height":900,"sizeBytes":180000,"expiresAt":null}],"distanceMeters":null,"publishedAt":"2026-12-05T08:00:00Z","likeCount":0}],"nextCursor":null}}
```

失败响应（HTTP 404）

```json
{"code":"STORE_NOT_FOUND","message":"门店不存在","data":null,"requestId":"req_demo"}
```

<!-- API 第 6 条结束 -->

### FOOD-01 菜品列表、搜索与筛选

**建议接口，待后端确认** · `GET /v1/dishes` · 登录 否

- 请求参数（位置、类型、必填）　query.keyword string 否；query.category string 否；query.tag string 否；query.sort string 否（recommended/nearby/recent/price_asc）；query.campusId string 否；query.cursor string 否；query.limit integer 否。
- 返回　HTTP 200，data 为 items[] 与 nextCursor 分页对象。
- 业务及调用位置　先筛选再分页，附近排序口径待确认。供首页和搜索。

成功响应

```json
{"code":0,"message":"success","data":{"items":[{"id":"food_01","storeId":"store_01","storeName":"示例面馆","name":"红油牛肉面","unitPrice":22,"category":"正餐","cuisine":"川味","description":"红汤面","tags":["微辣"],"coverImage":{"imageId":"img_01","url":"https://media.example.com/demo.jpg","mimeType":"image/jpeg","width":1200,"height":900,"sizeBytes":180000,"expiresAt":null},"images":[{"imageId":"img_01","url":"https://media.example.com/demo.jpg","mimeType":"image/jpeg","width":1200,"height":900,"sizeBytes":180000,"expiresAt":null}],"distanceMeters":null,"publishedAt":"2026-12-05T08:00:00Z","likeCount":0}],"nextCursor":null}}
```

失败响应（HTTP 422）

```json
{"code":"INVALID_FILTER","message":"筛选参数无效","data":null,"requestId":"req_demo"}
```

### FOOD-02 菜品详情

**建议接口，待后端确认** · `GET /v1/dishes/{dishId}` · 登录 否

- 请求参数（位置、类型、必填）　path.dishId string 是；query.campusId string 否。
- 返回　HTTP 200，data 字段如下。
- 业务及调用位置　返回所属店、单价和图片。供菜品详情和笔记关联。

成功响应

```json
{"code":0,"message":"success","data":{"id":"food_01","storeId":"store_01","storeName":"示例面馆","name":"红油牛肉面","unitPrice":22,"category":"正餐","cuisine":"川味","description":"红汤面","tags":["微辣"],"coverImage":{"imageId":"img_01","url":"https://media.example.com/demo.jpg","mimeType":"image/jpeg","width":1200,"height":900,"sizeBytes":180000,"expiresAt":null},"images":[{"imageId":"img_01","url":"https://media.example.com/demo.jpg","mimeType":"image/jpeg","width":1200,"height":900,"sizeBytes":180000,"expiresAt":null}],"distanceMeters":null,"publishedAt":"2026-12-05T08:00:00Z","likeCount":0}}
```

失败响应（HTTP 404）

```json
{"code":"DISH_NOT_FOUND","message":"菜品不存在","data":null,"requestId":"req_demo"}
```

### FOOD-03 分类字典

**建议接口，待后端确认** · `GET /v1/categories` · 登录 否

- 请求参数（位置、类型、必填）　无。
- 返回　HTTP 200，data 字段如下。
- 业务及调用位置　名称与筛选契约一致。供首页与搜索分类栏。

成功响应

```json
{"code":0,"message":"success","data":{"items":[{"name":"正餐"}]}}
```

失败响应（HTTP 503）

```json
{"code":"CATALOG_UNAVAILABLE","message":"分类暂不可用","data":null,"requestId":"req_demo"}
```

### POST-01 发布笔记

**建议接口，待后端确认** · `POST /v1/posts` · 登录 是

- 请求参数（位置、类型、必填）　body.title string 是；body.body string 是；body.imageIds string[] 否；body.topics string[] 否；body.storeId string|null 否；body.dishId string|null 否；header.Idempotency-Key string 是。
- 返回　HTTP 201，data 字段如下。
- 业务及调用位置　校验图片权限与关联，只给菜品时回填店，同幂等键返回同一资源。供发布页。

成功响应

```json
{"code":0,"message":"success","data":{"id":"post_01","userId":"user_01","author":{"id":"user_01","nickname":"校园食客","avatarUrl":null},"storeId":"store_01","dishId":"food_01","title":"下课后来碗面","body":"红汤很香。","topics":["校园美食"],"images":[{"imageId":"img_01","url":"https://media.example.com/demo.jpg","mimeType":"image/jpeg","width":1200,"height":900,"sizeBytes":180000,"expiresAt":null}],"status":"pending_review","createdAt":"2026-12-05T08:00:00Z","updatedAt":"2026-12-05T08:00:00Z","version":1}}
```

失败响应（HTTP 422）

```json
{"code":"DISH_STORE_MISMATCH","message":"菜品不属于所选门店","data":null,"requestId":"req_demo"}
```

### POST-02 公开列表及门店笔记

**建议接口，待后端确认** · `GET /v1/posts` · 登录 否

- 请求参数（位置、类型、必填）　query.storeId string 否；query.dishId string 否；query.topic string 否；query.cursor string 否；query.limit integer 否。
- 返回　HTTP 200，data 为 items[] 与 nextCursor 分页对象。
- 业务及调用位置　只返回已通过审核且公开的笔记。供首页、发现与门店详情。

成功响应

```json
{"code":0,"message":"success","data":{"items":[{"id":"post_01","userId":"user_01","author":{"id":"user_01","nickname":"校园食客","avatarUrl":null},"storeId":"store_01","dishId":"food_01","title":"下课后来碗面","body":"红汤很香。","topics":["校园美食"],"images":[{"imageId":"img_01","url":"https://media.example.com/demo.jpg","mimeType":"image/jpeg","width":1200,"height":900,"sizeBytes":180000,"expiresAt":null}],"status":"published","createdAt":"2026-12-05T08:00:00Z","updatedAt":"2026-12-05T08:00:00Z","version":1}],"nextCursor":null}}
```

失败响应（HTTP 400）

```json
{"code":"INVALID_CURSOR","message":"游标无效","data":null,"requestId":"req_demo"}
```

### POST-03 笔记详情

**建议接口，待后端确认** · `GET /v1/posts/{postId}` · 登录 可选

- 请求参数（位置、类型、必填）　path.postId string 是。
- 返回　HTTP 200，data 字段如下。
- 业务及调用位置　未公开笔记仅授权作者可见。供详情和编辑回填。

成功响应

```json
{"code":0,"message":"success","data":{"id":"post_01","userId":"user_01","author":{"id":"user_01","nickname":"校园食客","avatarUrl":null},"storeId":"store_01","dishId":"food_01","title":"下课后来碗面","body":"红汤很香。","topics":["校园美食"],"images":[{"imageId":"img_01","url":"https://media.example.com/demo.jpg","mimeType":"image/jpeg","width":1200,"height":900,"sizeBytes":180000,"expiresAt":null}],"status":"published","createdAt":"2026-12-05T08:00:00Z","updatedAt":"2026-12-05T08:00:00Z","version":1}}
```

失败响应（HTTP 404）

```json
{"code":"POST_NOT_VISIBLE","message":"笔记不存在或不可见","data":null,"requestId":"req_demo"}
```

<!-- API 第 12 条结束 -->

### POST-04 编辑笔记

**建议接口，待后端确认** · `PATCH /v1/posts/{postId}` · 登录 是

- 请求参数（位置、类型、必填）　path.postId string 是；body.version integer 是；POST-01 的正文字段均可选，至少一项。
- 返回　HTTP 200，data 字段如下。
- 业务及调用位置　仅作者可编辑，使用版本校验并重新送审。供编辑页。

成功响应

```json
{"code":0,"message":"success","data":{"id":"post_01","userId":"user_01","author":{"id":"user_01","nickname":"校园食客","avatarUrl":null},"storeId":"store_01","dishId":"food_01","title":"下课后来碗面","body":"红汤很香。","topics":["校园美食"],"images":[{"imageId":"img_01","url":"https://media.example.com/demo.jpg","mimeType":"image/jpeg","width":1200,"height":900,"sizeBytes":180000,"expiresAt":null}],"status":"pending_review","createdAt":"2026-12-05T08:00:00Z","updatedAt":"2026-12-05T08:00:00Z","version":2}}
```

失败响应（HTTP 409）

```json
{"code":"VERSION_CONFLICT","message":"笔记版本已变化","data":null,"requestId":"req_demo"}
```

### POST-05 删除笔记

**建议接口，待后端确认** · `DELETE /v1/posts/{postId}` · 登录 是

- 请求参数（位置、类型、必填）　path.postId string 是。
- 返回　HTTP 200，data 字段如下。
- 业务及调用位置　仅作者可删除并撤下公开内容；按策略回收图片。供笔记管理菜单。

成功响应

```json
{"code":0,"message":"success","data":{"id":"post_01","deleted":true}}
```

失败响应（HTTP 403）

```json
{"code":"POST_FORBIDDEN","message":"无权删除该笔记","data":null,"requestId":"req_demo"}
```

### POST-06 我的发布

**建议接口，待后端确认** · `GET /v1/me/posts` · 登录 是

- 请求参数（位置、类型、必填）　query.status string 否；query.cursor string 否；query.limit integer 否。
- 返回　HTTP 200，data 为 items[] 与 nextCursor 分页对象。
- 业务及调用位置　只返回本人记录，包含审核状态。供我的发布。

成功响应

```json
{"code":0,"message":"success","data":{"items":[{"id":"post_01","userId":"user_01","author":{"id":"user_01","nickname":"校园食客","avatarUrl":null},"storeId":"store_01","dishId":"food_01","title":"下课后来碗面","body":"红汤很香。","topics":["校园美食"],"images":[{"imageId":"img_01","url":"https://media.example.com/demo.jpg","mimeType":"image/jpeg","width":1200,"height":900,"sizeBytes":180000,"expiresAt":null}],"status":"pending_review","createdAt":"2026-12-05T08:00:00Z","updatedAt":"2026-12-05T08:00:00Z","version":1}],"nextCursor":null}}
```

失败响应（HTTP 401）

```json
{"code":"AUTH_REQUIRED","message":"请先登录","data":null,"requestId":"req_demo"}
```

### FAV-01 收藏菜品

**建议接口，待后端确认** · `PUT /v1/me/favorites/dish/{targetId}` · 登录 是

- 请求参数（位置、类型、必填）　path.targetId string 是。
- 返回　HTTP 200，data 字段如下。
- 业务及调用位置　幂等收藏可见资源。供首页、菜品详情与收藏页。

成功响应

```json
{"code":0,"message":"success","data":{"targetType":"dish","targetId":"food_01","favorited":true}}
```

失败响应（HTTP 404）

```json
{"code":"TARGET_NOT_VISIBLE","message":"目标不可见","data":null,"requestId":"req_demo"}
```

### FAV-02 取消收藏菜品

**建议接口，待后端确认** · `DELETE /v1/me/favorites/dish/{targetId}` · 登录 是

- 请求参数（位置、类型、必填）　path.targetId string 是。
- 返回　HTTP 200，data 字段如下。
- 业务及调用位置　幂等移除本人收藏。供首页、菜品详情与收藏页。

成功响应

```json
{"code":0,"message":"success","data":{"targetType":"dish","targetId":"food_01","favorited":false}}
```

失败响应（HTTP 401）

```json
{"code":"AUTH_REQUIRED","message":"请先登录","data":null,"requestId":"req_demo"}
```

### FAV-03 收藏笔记

**建议接口，待后端确认** · `PUT /v1/me/favorites/post/{targetId}` · 登录 是

- 请求参数（位置、类型、必填）　path.targetId string 是。
- 返回　HTTP 200，data 字段如下。
- 业务及调用位置　幂等收藏可见资源。供笔记详情。

成功响应

```json
{"code":0,"message":"success","data":{"targetType":"post","targetId":"post_01","favorited":true}}
```

失败响应（HTTP 404）

```json
{"code":"TARGET_NOT_VISIBLE","message":"目标不可见","data":null,"requestId":"req_demo"}
```

<!-- API 第 18 条结束 -->

### FAV-04 取消收藏笔记

**建议接口，待后端确认** · `DELETE /v1/me/favorites/post/{targetId}` · 登录 是

- 请求参数（位置、类型、必填）　path.targetId string 是。
- 返回　HTTP 200，data 字段如下。
- 业务及调用位置　幂等移除本人收藏。供笔记详情。

成功响应

```json
{"code":0,"message":"success","data":{"targetType":"post","targetId":"post_01","favorited":false}}
```

失败响应（HTTP 401）

```json
{"code":"AUTH_REQUIRED","message":"请先登录","data":null,"requestId":"req_demo"}
```

### FAV-05 收藏列表

**建议接口，待后端确认** · `GET /v1/me/favorites` · 登录 是

- 请求参数（位置、类型、必填）　query.type string 否（dish/post）；query.cursor string 否；query.limit integer 否。
- 返回　HTTP 200，data 为 items[] 与 nextCursor 分页对象。
- 业务及调用位置　按类型返回 Food 或 Post 摘要及可见资源。供收藏页与个人中心。

成功响应

```json
{"code":0,"message":"success","data":{"items":[{"targetType":"dish","targetId":"food_01","createdAt":"2026-12-05T08:00:00Z","target":{"id":"food_01","storeId":"store_01","storeName":"示例面馆","name":"红油牛肉面","unitPrice":22,"category":"正餐","cuisine":"川味","description":"红汤面","tags":["微辣"],"coverImage":{"imageId":"img_01","url":"https://media.example.com/demo.jpg","mimeType":"image/jpeg","width":1200,"height":900,"sizeBytes":180000,"expiresAt":null},"images":[{"imageId":"img_01","url":"https://media.example.com/demo.jpg","mimeType":"image/jpeg","width":1200,"height":900,"sizeBytes":180000,"expiresAt":null}],"distanceMeters":null,"publishedAt":"2026-12-05T08:00:00Z","likeCount":0}}],"nextCursor":null}}
```

失败响应（HTTP 401）

```json
{"code":"AUTH_REQUIRED","message":"请先登录","data":null,"requestId":"req_demo"}
```

### IMG-01 单图上传

**建议接口，待后端确认** · `POST /v1/post-images` · 登录 是

- 请求参数（位置、类型、必填）　multipart.file binary 是；header.Idempotency-Key string 是。
- 返回　HTTP 201，data 字段如下。
- 业务及调用位置　校验格式、尺寸和资源归属；先存未关联图片。发布页拟接 wx.uploadFile。

成功响应

```json
{"code":0,"message":"success","data":{"imageId":"img_01","url":"https://media.example.com/demo.jpg","mimeType":"image/jpeg","width":1200,"height":900,"sizeBytes":180000,"expiresAt":null}}
```

失败响应（HTTP 413）

```json
{"code":"IMAGE_TOO_LARGE","message":"图片超过限制","data":null,"requestId":"req_demo"}
```

### IMG-02 批量上传

**建议接口，待后端确认** · `POST /v1/post-images/batch` · 登录 是

- 请求参数（位置、类型、必填）　multipart.files binary[] 是（1–9）；header.Idempotency-Key string 是。
- 返回　HTTP 200，data 字段如下。
- 业务及调用位置　候选独立端点；合法批次按索引返回各项结果，单项失败用业务码与 data:null。首轮可用客户端并发单图上传，独立端点另确认。供发布队列。

成功响应

```json
{"code":0,"message":"success","data":{"items":[{"inputIndex":0,"code":0,"message":"success","data":{"imageId":"img_01","url":"https://media.example.com/demo.jpg","mimeType":"image/jpeg","width":1200,"height":900,"sizeBytes":180000,"expiresAt":null}}]}}
```

失败响应（HTTP 422）

```json
{"code":"BATCH_INVALID","message":"图片数量或参数无效","data":null,"requestId":"req_demo"}
```

### IMG-03 删除图片

**建议接口，待后端确认** · `DELETE /v1/post-images/{imageId}` · 登录 是

- 请求参数（位置、类型、必填）　path.imageId string 是。
- 返回　HTTP 200，data 字段如下。
- 业务及调用位置　仅所有者可删除未关联资源。供发布上传队列与草稿清理。

成功响应

```json
{"code":0,"message":"success","data":{"imageId":"img_01","deleted":true}}
```

失败响应（HTTP 409）

```json
{"code":"IMAGE_IN_USE","message":"图片仍有关联","data":null,"requestId":"req_demo"}
```

### IMG-04 获取图片 URL

**建议接口，待后端确认** · `GET /v1/images/{imageId}` · 登录 公开否、私有是

- 请求参数（位置、类型、必填）　path.imageId string 是。
- 返回　HTTP 200，data 字段如下。
- 业务及调用位置　返回授权 HTTPS URL，私有签名有到期时间。供公共图片组件和 URL 刷新。

成功响应

```json
{"code":0,"message":"success","data":{"imageId":"img_01","url":"https://media.example.com/demo.jpg","mimeType":"image/jpeg","width":1200,"height":900,"sizeBytes":180000,"expiresAt":null}}
```

失败响应（HTTP 404）

```json
{"code":"IMAGE_NOT_VISIBLE","message":"图片不存在或不可见","data":null,"requestId":"req_demo"}
```

<!-- API 第 24 条结束 -->

### MAP-01 门店地址与坐标

**建议接口，待后端确认** · `GET /v1/stores/{storeId}` · 登录 否

- 请求参数（位置、类型、必填）　path.storeId string 是；query.campusId string 否。
- 返回　HTTP 200，data 字段如下。
- 业务及调用位置　复用 STORE-02；缺失或未核验信息不提供有效定位。供门店与菜品详情导航。

成功响应

```json
{"code":0,"message":"success","data":{"id":"store_01","name":"示例面馆","address":"示例校区美食街","description":"校园面馆","openingHours":null,"averageSpend":24,"distanceMeters":null,"coverImage":null,"environmentImages":[],"latitude":null,"longitude":null,"coordinateSystem":null,"locationVerified":false}}
```

失败响应（HTTP 404）

```json
{"code":"STORE_NOT_FOUND","message":"门店不存在","data":null,"requestId":"req_demo"}
```

### MAP-02 周边门店检索

**建议接口，待后端确认** · `POST /v1/stores/nearby` · 登录 待确认，建议是

- 请求参数（位置、类型、必填）　body.latitude number 是；body.longitude number 是；body.coordinateSystem string 是（GCJ-02）；body.radiusMeters integer 是；body.keyword string 否；body.cursor string 否；body.limit integer 否。
- 返回　HTTP 200，data 为 items[] 与 nextCursor 分页对象。
- 业务及调用位置　授权后按半径搜自有已核验门店，以直线距离返回。首页附近频道待接入。

成功响应

```json
{"code":0,"message":"success","data":{"items":[{"id":"store_01","name":"示例面馆","address":"示例校区美食街","description":"校园面馆","openingHours":null,"averageSpend":24,"distanceMeters":420,"coverImage":null,"environmentImages":[],"latitude":null,"longitude":null,"coordinateSystem":null,"locationVerified":false}],"nextCursor":null}}
```

失败响应（HTTP 422）

```json
{"code":"INVALID_COORDINATES","message":"坐标无效","data":null,"requestId":"req_demo"}
```

### MAP-03 步行路线

**建议接口，待后端确认** · `POST /v1/map/walking-route` · 登录 待确认，建议是

- 请求参数（位置、类型、必填）　body.origin.latitude number 是；body.origin.longitude number 是；body.origin.coordinateSystem string 是（GCJ-02）；body.storeId string 是。
- 返回　HTTP 200，data 字段如下。
- 业务及调用位置　后端按门店核验入口调用腾讯路线 API；供门店详情拟议路线功能。

成功响应

```json
{"code":0,"message":"success","data":{"storeId":"store_01","distanceMeters":510,"durationSeconds":420}}
```

失败响应（HTTP 422）

```json
{"code":"LOCATION_UNVERIFIED","message":"门店位置尚未核验","data":null,"requestId":"req_demo"}
```

<!-- API 目录结束 -->

## 5. 图片上传与存储

手机拍摄或相册 → 微信选图 → 前端压缩和校验 → 后端上传接口 → 对象存储 → 返回图片 ID 和 URL → 数据库保存元数据与关联 → 前端按 URL 展示。

- 当前最多 9 张。超过 2 MiB 会尝试再次压缩，2 MiB 是触发值。建议单图服务端上限先用 5 MiB，队列有限并发。首批支持 JPEG、PNG；WebP 需验证设备解码、转码服务及 CDN，HEIC 要明确转换或拒绝策略。后端验证字节格式、尺寸和大小，去除 EXIF 等敏感元数据。
- 使用有序 imageIds 保存展示顺序。部分失败仅重试失败项，沿用逐图幂等键，保留成功资源和草稿。原生单文件上传先走 IMG-01，IMG-02 可延后。
- 图片使用 HTTPS URL 和稳定 imageId。私有图片鉴权后发短期 URL，公开图片受内容可见性约束。临时资源有保留期，已关联图片按引用和删帖策略回收。MySQL 仅保存元数据、关联与顺序。

## 6. API 请求规范

- 当前 `request.js` 接收 baseUrl、path、method、data。仅按 HTTP 2xx 透传响应体，其他状态丢弃业务响应。暂无认证、显式超时和业务码解析。
- 建议 HTTPS、`/v1`、JSON UTF-8，媒体上传用 multipart。成功体 `{ "code": 0, "message": "success", "data": {} }`，失败含字符串业务码、message、data:null、requestId，可附 fieldErrors。
- HTTP 400 参数、401 会话、403 权限、404 缺失或不可见、409 冲突、413 体积、422 业务校验、429 限流、5xx 服务异常。待确认旧交接的 DELETE 204 是否保留；本文示例统一为 200 JSON。
- cursor 可省，limit 建议默认 20、最大 50，nextCursor:null 表示结束，稳定排序以 ID 作为次级键。筛选变化重置游标和旧请求。
- Bearer Token 是候选方案，续期、吊销及本机处理待确认。建议普通请求超时 10 秒、单图 30 秒，联调调整。读取可退避重试，写入须幂等或确认上次结果，异常保留编辑数据。日志不记录原始用户坐标和凭证。

## 7. 地图联调

- wx.getLocation 目前仅在必胜客测试页手动触发，采用高精度 GCJ-02，处理隐私授权和位置权限。wx.openLocation 原生地图打开已知目的地，无需先请求当前位置。无坐标或失败时可按现有逻辑回退地址。测试坐标未经核验，不能作为门店正式数据。
- wx.chooseLocation 尚未接入。未来若启用采集选点，需要确认平台开通权限、按实际使用声明接口和隐私指引。真实 AppID 的 getLocation 后台能力与真机授权状态也需独立验收。[微信定位](https://developers.weixin.qq.com/miniprogram/dev/api/location/wx.getLocation.html) · [微信选点](https://developers.weixin.qq.com/miniprogram/dev/api/location/wx.chooseLocation.html) · [微信内置地图示例](https://cloud.tencent.com/document/product/1301/90019)
- 门店提供已核验入口的 latitude、longitude、GCJ-02、地址、来源和核验日期。分别验收校区参考距离、直线距离、步行距离以及路线终点。腾讯位置 WebService 由后端代理，接入时核对上游字段及单位、配额和限流，统一输出米和秒。地图 Key 留服务端。 [腾讯位置服务路线文档](https://github.com/TencentLBS/tencentmap-webservice-skill/blob/main/references/api-direction.md)

## 8. 责任划分

- **arsit0**　前端页面、交互、展示、请求封装和错误、权限入口及真机验证。
- **Sunset-Sunrise-Sun**　数据库方案、API、认证授权、审核、上传和对象存储、持久化及地图代理。
- **Ljjlyh**　门店/菜品对应关系、内容、实拍、图片授权、经纬度与坐标系、采集来源和核验。
- **yemm11**　预留，可由团队安排联调复测和证据整理。

## 9. 联调顺序

| 阶段 | 交付 | 验收条件 | 责任人 |
| --- | --- | --- | --- |
| 1 契约 | 字段字典、接口、环境和认证决策 | P0 参数、状态、分页与空值口径明确 | Sunset-Sunrise-Sun、arsit0 |
| 2 基础查询 | 门店、菜品与分类 API，准备两菜同店样本 | 分页、筛选、详情和错误可复现 | Sunset-Sunrise-Sun、Ljjlyh |
| 3 前端接入目录 | 异步适配、环境切换和生产数据隔离 | 首页→菜品→门店→同店菜品全链路 | arsit0 |
| 4 图片上传 | 授权上传、图 ID/URL、回收 | 相册与相机、部分失败、排序及权限通过 | Sunset-Sunrise-Sun、arsit0、Ljjlyh |
| 5 登录、笔记、收藏 | 会话、发布、审核、作者和收藏权限 | 幂等、跨设备状态、审核隔离 | Sunset-Sunrise-Sun、arsit0 |
| 6 地图 | 坐标核验、原生导航，按范围接周边及路线 | 真机图钉和路线终点分别验证，失败可回退 | Ljjlyh、arsit0、Sunset-Sunrise-Sun |
| 7 全流程 | 测试记录、版本和遗留票据 | 逐项记录证据和状态 | 全体 |

阶段 4 可使用受控联调会话，或先实现阶段 5 的 AUTH-01。上传鉴权保持开启。

## 10. 待确认及安全检查

- 待确认数据库范式和结构、API 域名、分页边界、返回状态、登录认证与本机数据迁移。
- 待确认对象存储、图片访问权限、签名有效期与清理，内容审核及作者和公开可见性。
- 待确认是否启用周边检索与步行路线、腾讯地图 Key、位置处理和保留规则、团队 AppID 权限及隐私指引。
- 检查时为 dev，根 README 有既有修改，业务前端与后端骨架等大量文件未跟踪。根 `project.private.config.json` 未被当前忽略规则覆盖，提交前人工复核。项目配置已有 AppID，是否为团队共享标识待确认。源码常见明文秘密模式扫描未见匹配，不能替代完整审计。私钥、密码、Token、API Key、.env、个人配置、依赖和构建产物不得随交接上传。

参阅 [联调测试清单](frontend-backend-test-checklist.md) 和 [后端开发任务](backend-development-tasks.md)。
