# 前端 V1.0 待办任务与交付要求

> 适用对象：徐同学（微信小程序前端、独立 Web 管理后台前端）  
> 目标版本：中深觅食 V1.0  
> 本文只列前端尚待完成的工作、交付要求和开发约束；后端已完成的实现不在此重复罗列。  
> 开发依据以仓库中的 V1.0 产品基线和冻结 API 契约为准。

---

## 1. 小程序前端待完成事项

### 1.1 基础请求与用户登录（优先完成）

- [ ] 完善统一请求封装：配置 API 基址、GET/POST/PATCH/DELETE、统一解析响应和错误、处理网络超时。
- [ ] 统一处理普通用户 Bearer Token，避免各页面自行拼接认证头。
- [ ] 接入微信静默登录：调用 `wx.login()`，将临时 code 发送至 `POST /api/auth/wechat`，保存后端返回的 Token 和过期时间。
- [ ] 启动时检查登录态；需要登录的操作遇到 Token 失效时，按统一流程重新登录。
- [ ] 接入 `GET /api/me`，维护当前用户状态。
- [ ] 区分公开读取与登录后写操作：公开浏览允许匿名；评分、收藏、投稿、发布笔记、点赞和删除本人笔记需要普通用户登录。

### 1.2 首页、分类、搜索和详情

- [ ] 将首页菜品数据从 Mock 切换为真实接口：`GET /api/dishes`。
- [ ] 接入四个频道：`recommend`、`nearby`、`latest`、`cheap`。推荐频道不分页；其他频道正确处理分页。
- [ ] 推荐频道按后端返回的综合评分顺序展示，不使用点赞数替代评分。
- [ ] 接入分类：`GET /api/categories`，不再把本地硬编码分类作为正式数据来源。
- [ ] 接入搜索：`GET /api/search?q=...`，结果分别展示菜品和餐厅；搜索范围仅限菜品名称、餐厅名称和分类名称。
- [ ] 接入菜品详情：`GET /api/dishes/{dish_id}`。
- [ ] 接入餐厅列表和详情：`GET /api/restaurants`、`GET /api/restaurants/{restaurant_id}`。
- [ ] 完成菜品与所属餐厅的双向跳转；餐厅详情展示其菜品列表。
- [ ] 正式餐厅和菜品按单张封面图展示，不再依赖 Mock 图集。

### 1.3 附近排序与地图导航

- [ ] 默认附近排序使用深圳校区东南门固定参考点，直接使用后端返回的距离排序结果。
- [ ] 提供用户主动切换“当前位置排序”的入口；用户主动选择后才调用 `wx.getLocation({ type: 'gcj02' })`。
- [ ] 当前位置排序需先分页取得完整有效餐厅/菜品坐标集合，再在前端本地计算直线距离并重排。
- [ ] 用户坐标只用于本次本地排序，不上传、不保存、不持续跟踪；拒绝定位或定位失败时回退到固定参考点排序。
- [ ] 地图导航继续使用微信原生 `wx.openLocation()`，传入 GCJ-02 坐标；不开发小程序内导航引擎，不接入第三方导航 SDK。

### 1.4 菜品评分与收藏

- [ ] 接入菜品评分：`POST /api/dishes/{dish_id}/rating`，支持 1～5 分、最多两位小数；再次评分更新本人原评分。
- [ ] 展示后端返回的综合评分、用户评分人数和本人评分；无评分时显示“暂无评分”，不得显示为 0 分。
- [ ] 接入餐厅、菜品、笔记收藏和取消收藏。
- [ ] 接入收藏列表：`GET /api/me/favorites?type=restaurant|dish|note`，保留三个收藏分类。
- [ ] 收藏状态以服务端为准；不得把本地 storage 当作跨设备收藏的权威数据来源。

### 1.5 图片上传与餐厅/菜品投稿

- [ ] 使用 `wx.uploadFile()` 接入 `POST /api/uploads/images`，每次上传一张图片。
- [ ] 上传用途分别使用 `restaurant_cover`、`dish_image`、`note_image`。
- [ ] 支持 JPEG/JPG、PNG、WebP；HEIC/HEIF 不支持。图片大小等提示按后端部署配置，不自行假设固定生产上限。
- [ ] 上传成功后保存返回的相对 `image_path`，后续业务提交使用该路径；返回的 `url` 仅用于预览。
- [ ] 完成“推荐餐厅”表单并接入 `POST /api/submissions/restaurants`。
- [ ] 完成“推荐菜品”表单并接入 `POST /api/submissions/dishes`。
- [ ] 餐厅投稿不要求用户填写坐标；菜品投稿必须从正式上架餐厅和有效分类中选择。
- [ ] 完成“我的发布”中的餐厅/菜品投稿记录，接入 `GET /api/me/submissions`；使用真实合并分页，不得分别分页后在前端拼接。
- [ ] 正确展示 pending、approved、rejected 状态及驳回原因。投稿成功不代表正式餐厅/菜品已经上架。

### 1.6 社区笔记

- [ ] 将本机笔记改为服务端发布，接入 `POST /api/notes`；发布字段仅为 `title`、`content`、`image_paths`。
- [ ] 笔记图片先逐张上传，使用 `purpose=note_image`，最终提交完整的 `image_paths` 数组；最多 9 张。
- [ ] 发现页接入 `GET /api/notes`，只展示审核通过且未删除的笔记。
- [ ] 笔记详情接入 `GET /api/notes/{note_id}`。
- [ ] 我的笔记接入 `GET /api/me/notes`，展示本人笔记及审核状态、驳回原因。
- [ ] 接入点赞/取消点赞：`POST/DELETE /api/notes/{note_id}/like`。
- [ ] 接入收藏/取消收藏：`POST/DELETE /api/notes/{note_id}/favorite`。
- [ ] 接入删除本人笔记：`DELETE /api/notes/{note_id}`。
- [ ] 公开展示点赞数，不展示收藏数；收藏入口统一放在收藏页面。

---

## 2. 独立 Web 管理后台待完成事项

Web 管理后台是独立前端，不在普通用户小程序中增加管理员页面。开始编码前，先向项目负责人确认 Web 前端技术栈、项目目录和启动方式；地图 POI 服务商尚未选定，不要擅自绑定具体 SDK。

### 2.1 管理员认证

- [ ] 完成独立管理员登录页：`POST /api/admin/auth/login`。
- [ ] 启动时调用 `GET /api/admin/me` 检查会话。
- [ ] 退出时调用 `POST /api/admin/auth/logout` 并清理本地 Token。
- [ ] 管理端统一使用管理员不透明 Bearer Token；不得复用小程序普通用户 JWT。
- [ ] 处理 401 失效/撤销、403 权限错误，并返回登录页。

### 2.2 餐厅与菜品管理

- [ ] 餐厅列表、详情、资料编辑、下架和重新上架：`GET/PATCH /api/admin/restaurants...`。
- [ ] 菜品列表、详情、资料编辑、下架和重新上架：`GET/PATCH /api/admin/dishes...`。
- [ ] 编辑时只提交实际修改字段；清空可空字段时显式提交 null；不要提交后端维护的只读字段。
- [ ] 餐厅坐标必须为 GCJ-02，纬度/经度不可颠倒。
- [ ] POI 搜索/选点组件待技术选型确认；在此之前先完成基础坐标字段和表单，不要假设某个地图服务商已获批准。

### 2.3 餐厅、菜品投稿审核

- [ ] 投稿列表和详情：`GET /api/admin/submissions`、对应详情接口。
- [ ] 餐厅投稿通过/驳回；通过时必须提交经核验的 GCJ-02 纬度、经度。
- [ ] 菜品投稿通过/驳回；通过前检查所属餐厅和分类。
- [ ] 展示投稿人、投稿内容、图片、提交时间、审核状态和驳回原因。
- [ ] 仅 pending 投稿显示审核操作；遇到 409 时刷新列表和详情，不盲目重复审核。

### 2.4 社区笔记审核

- [ ] 笔记列表和详情：`GET /api/admin/notes`、`GET /api/admin/notes/{note_id}`。
- [ ] 接入审核通过、驳回和下架：`POST /api/admin/notes/{note_id}/approve|reject|offline`。
- [ ] 展示完整正文、图片、作者和审核状态。
- [ ] 仅 pending 笔记可通过/驳回；仅 approved 笔记可下架。
- [ ] 已删除笔记仅供历史只读，不提供恢复或编辑入口。

---

## 3. 交付说明

### 3.1 开发顺序

建议按以下顺序分阶段交付：

1. 请求封装、普通用户登录和当前用户状态。
2. 首页、分类、搜索、餐厅/菜品列表及详情。
3. 附近排序和地图导航验收。
4. 评分与三类收藏。
5. 图片上传、餐厅/菜品投稿及我的投稿。
6. 社区笔记发布、发现、详情、互动和删除。
7. 独立 Web 管理后台：认证、餐厅/菜品管理、投稿审核、笔记审核。
8. 前后端整体联调和真机验收。

不要求一次性完成所有功能。每个阶段完成后单独提交和验收。

### 3.2 Git 分支与 PR

- 小程序从 `dev` 创建前端功能分支，建议：`frontend/miniprogram-api-v1.0`。
- Web 管理后台使用独立分支，建议：`frontend/admin-web-v1.0`。
- 一个 PR 尽量只交付一个清晰模块；小程序与 Web 管理后台不要混在一个大 PR 中。
- 前端 PR 目标分支为 `dev`。
- 不直接向 `main` 或 `backend-v1.0` 推送前端开发代码；不得覆盖后端提交。
- 开发开始前先同步最新 `dev`，确认分支和工作区状态。

### 3.3 每次交付必须包含

- 修改文件清单及对应功能。
- 已接入的 API 路径、方法和字段映射。
- 本地运行方式、必要环境配置说明。
- 实际执行的测试命令和测试结果；未执行的测试明确标注“未执行”。
- 关键页面截图或演示录屏。
- 未完成事项、已知问题和阻塞依赖。
- PR 描述中注明本次修改的模块范围，避免顺带修改无关文件。

---

## 4. 开发约束

1. **文档优先级：** `docs/V1.0_DEVELOPMENT_BASELINE.md` 是产品规则基线；`docs/API_CONTRACT_V1.0.md` 是唯一字段级 API 契约。旧版候选接口文档不得作为开发依据。
2. **不改后端契约：** 不擅自更改 API 路径、HTTP 方法、字段名、字段类型、分页、错误码、认证边界和状态流转。前端使用 Service/adapter 将 snake_case 转为页面 view model。
3. **不改数据库：** 不直接连接 MySQL，不自行修改表结构、SQL Migration 或后端业务代码。发现接口或字段问题先记录复现请求、响应和影响，交由后端负责人处理。
4. **Mock 隔离：** 正式 API 模式不得在请求失败时静默回退到 Mock。若保留演示模式，必须有明确开关和“演示数据”标识，不能混入真实业务状态。
5. **权限边界：** 普通用户与管理员 Token 分开保存、分开使用；不能在前端伪造 user_id、status、reviewer_id、updated_by 或其他服务端维护字段。前端路由/按钮隐藏不能代替后端鉴权。
6. **位置隐私：** 默认不请求当前位置；仅用户主动选择后获取一次 GCJ-02 坐标。本次位置只在本地计算距离，不上传、不保存、不持续跟踪。
7. **坐标标准：** 餐厅及校区固定参考点统一使用 GCJ-02；不得混用 WGS-84、BD-09 或未经转换的坐标。
8. **图片规则：** 业务提交使用服务端返回的相对 image_path，不提交本地临时路径或客户端 URL；不把 Token 放进图片 URL。上传 URL 由部署配置提供，不从不可信 Host 推导。
9. **笔记范围：** 不增加笔记编辑、评论、话题、关注、笔记与餐厅/菜品关联或“我点赞的笔记”列表。
10. **功能范围：** 不增加复杂推荐算法、动态分类 CRUD、运行时半径过滤、小程序内导航引擎、第三方导航 SDK 或未经确认的新功能。
11. **失败处理：** 对 401、403、404、409、413、415、网络中断等情况给出明确反馈；投稿/发布请求在超时后先查询本人记录确认是否已创建，再决定是否重试，避免重复提交。
12. **安全与隐私：** 不提交 AppSecret、Token、密码、数据库连接信息、真实用户隐私数据和批量原始采集图片；本地私有配置放入被 Git 忽略的文件。
13. **验收边界：** 本地页面可运行、自动化测试通过、真实 API 联调、微信真机验收和生产部署是不同阶段；不得把其中一项表述为全部完成。

---

## 5. 开发参考文件

以下文件位于后端集成分支 `backend-v1.0`，接入前应阅读对应模块说明：

- [V1.0 产品基线](https://github.com/arsit0/campus-food-guide/blob/backend-v1.0/docs/V1.0_DEVELOPMENT_BASELINE.md)
- [冻结 API 契约](https://github.com/arsit0/campus-food-guide/blob/backend-v1.0/docs/API_CONTRACT_V1.0.md)
- [前端 V2 审查报告](https://github.com/arsit0/campus-food-guide/blob/backend-v1.0/docs/FRONTEND_V2_AUDIT.md)
- [图片上传对接说明 BE-05](https://github.com/arsit0/campus-food-guide/blob/backend-v1.0/docs/BE-05_FRONTEND_GUIDE.md)
- [餐厅/菜品投稿对接说明 BE-06](https://github.com/arsit0/campus-food-guide/blob/backend-v1.0/docs/BE-06_FRONTEND_GUIDE.md)
- [社区笔记对接说明 BE-07](https://github.com/arsit0/campus-food-guide/blob/backend-v1.0/docs/BE-07_FRONTEND_GUIDE.md)
- [管理端餐厅/菜品管理说明](https://github.com/arsit0/campus-food-guide/blob/backend-v1.0/docs/BE-08B_PHASE1_FRONTEND_GUIDE.md)
- [管理端投稿/笔记审核说明](https://github.com/arsit0/campus-food-guide/blob/backend-v1.0/docs/BE-08B_REVIEW_FRONTEND_GUIDE.md)
- [独立 Web 管理后台功能说明](https://github.com/arsit0/campus-food-guide/blob/backend-v1.0/docs/ADMIN_WEB_CONSOLE_SPEC.md)

**当前正式数据导入、HTTPS 测试域名、真机验收和生产部署尚未完成。** 前端可先使用本地/测试环境完成 API 接入；数据为空时按空状态展示，不要因此改回 Mock 作为正式数据源。
