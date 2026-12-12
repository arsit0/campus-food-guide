# BE-06 餐厅与菜品投稿：实施任务书

日期：2026-12-12。状态：待开发；本文件不是实现或验收报告。

## 1. 基线和范围

- 仓库 arsit0/campus-food-guide。
- 分支 backend/be-06-submissions，从 backend-v1.0 的 0323ea06f394b2c3362f702b4aa6b7724fcc0ed8 创建。
- PR #12 已合并，基线完整回归为 471 项（合并前最终 Push/PR CI 实测通过）。
- 仅实现普通用户投稿及本人投稿查询；不实现管理员审核、社区笔记、正式数据导入、前端或部署。
- 继续使用 Python 3.12、FastAPI、SQLAlchemy 2 同步 Session、Pydantic 2、MySQL 8.0.46 及反射的现有 15 张表。禁止新增表、索引、Migration、DDL 或变更冻结契约。
- 不直接修改 main、dev、backend-v1.0，不重写既有历史；先检查 HEAD 与工作区。
- 完成后推送当前分支并创建目标 backend-v1.0 的 PR，保持 open，不自行合并。

## 2. 必读依据（以真实代码和冻结文档为准）

- docs/API_CONTRACT_V1.0.md 第 1、2、3.5、6、8、11 节。
- docs/BACKEND_V1.0_IMPLEMENTATION_PLAN.md 的 BE-06；docs/V1.0_DEVELOPMENT_BASELINE.md 第 9 节。
- database/schema_v1.0.sql 中 restaurant_submission、dish_submission、restaurant、category、app_user 及现有 migrations。
- backend/app/core/security.py、db/session.py、db/models.py、core/errors.py、core/responses.py。
- backend/app/services/storage_service.py（PR #12 最新重复引用防护）、admin_management_service.py、engagement_service.py 及其测试。
- 若出现真实需求冲突，报告具体条款，不自行变更 API 或数据库。

## 3. 三条 API

均仅普通用户 Bearer JWT；复用 get_current_user、共享 get_db Session，禁止客户端指定投稿者。

### 3.1 POST /api/submissions/restaurants

请求白名单：
- name：必填 JSON 字符串，1～100 字符，不接受全空白。
- address：必填 JSON 字符串，1～255 字符，不接受全空白。
- description：可省略/null，严格字符串，UTF-8 字节数不超过 TEXT 容量 65535。
- cover_image_path：可省略/null，严格字符串，最多 500 字符；非 null 时必须通过图片租约校验。

禁止提交坐标、位置来源/精度/备注、user_id、status、审核字段、正式 ID、时间戳及其他额外字段（400 VALIDATION_ERROR）。不默默丢弃非法字段。

写入 restaurant_submission：user_id 取认证身份；status=pending；坐标、位置元数据、审核字段及 approved_restaurant_id 均为 null；时间由 DB 生成。绝不创建 restaurant 正式记录。

成功 HTTP 200，统一 {data: {submission_id, status, created_at}}；status 固定 pending，时间 UTC ISO 8601。

### 3.2 POST /api/submissions/dishes

请求白名单：
- restaurant_id：必填严格 JSON 整数，1～18446744073709551615。
- category_id：必填严格 JSON 整数，1～4294967295。
- dish_name：必填严格字符串，1～100 字符，不接受全空白。
- description：同上。
- price：可省略/null，非负 JSON 数值，DECIMAL(10,2) 范围，最大 99999999.99，最多两位小数；拒绝布尔值、数字字符串、非有限值和超精度，不静默舍入。
- image_path：可省略/null，同上。

餐厅必须存在且 active；分类必须存在且 active。分类 active 是依据现有公开分类列表仅返回 active 的实现作出的技术收口，不增加分类管理功能。不存在/下架的关联使用既有 400 VALIDATION_ERROR，并给出安全的 field 信息；不得暴露其他内部信息。

禁止 user_id、评分、审核字段、status、正式 ID、时间及任何额外字段。写入 dish_submission，status=pending，审核字段及 approved_dish_id 为 null；不创建 dish，不修改评分或收藏。成功响应与 3.1 相同。

### 3.3 GET /api/me/submissions

query：type 可省略，合法值 restaurant|dish；非法值 400。page 默认 1，最小 1；page_size 默认 20，1～100。只查询当前 user_id 的记录，包含 pending/approved/rejected，不因对应正式餐厅或菜品下架而隐藏历史。

返回统一分页：
{data: {items: [...]}, meta: {page, page_size, total, total_pages}}。

每项字段严格为 type、submission_id、status、review_note、created_at、reviewed_at、submission。submission 为契约 3.5 定义的完整对应对象：
- RestaurantSubmission：submission_id,user_id,name,address,latitude,longitude,location_source,location_accuracy_m,location_note,description,cover_image_path,status,reviewer_id,review_note,reviewed_at,approved_restaurant_id,created_at,updated_at。
- DishSubmission：submission_id,user_id,restaurant_id,category_id,dish_name,description,price,image_path,status,reviewer_id,review_note,reviewed_at,approved_dish_id,created_at,updated_at。

保留 null 字段，ID 为 JSON 整数，Decimal 为 JSON 数值，时间 UTC ISO 8601 Z；不返回 OpenID、凭据、token 等内部信息。外层状态/时间与内层一致。两张表的 submission_id 可重合，前端唯一键为 (type, submission_id)。

合并列表使用真实全局分页，不得先按各类型独立分页再拼接。建议用 UNION ALL 生成带 type、id、created_at 的键集合并按全局顺序分页，然后批量按类型读取完整记录；计数及详情同一请求一致快照，避免 N+1。排序技术约定：created_at DESC，同秒 restaurant 在 dish 前，同类型 submission_id DESC。单类型同样按 created_at DESC, submission_id DESC；total 统计所有匹配记录，空结果 total_pages=0。

## 4. 图片、事务与并发（必须遵守）

无图片：直接进入事务，提交前确认认证身份仍 active/user，关联有效。任何失败 rollback。
有图片：
1. 初始认证使用既有 get_current_user（普通读，无业务行锁）。
2. 使用当前 Settings 构造 LocalStorageService，调用 reference_lease(path, 'user', user_id, purpose, session=shared_session)；餐厅 purpose=restaurant_cover，菜品 purpose=dish_image。必须传 session，不传 current_reference（创建新记录无排除对象）。
3. 文件锁内复用 PR #12 的所有权、用途、temporary、完整性及五类 DB 引用当前读检查，禁止复制校验逻辑。
4. 在 lease 内，取得必要的当前读/行锁并重新核对当前用户 active/user（防止认证后状态改变），菜品锁定餐厅/分类并验证 active，随后插入投稿。采用固定的锁顺序；文件锁先于业务行锁，不在持有 DB 写锁时获取文件锁。共享读取使用 FOR SHARE 等当前读，避免 RR 快照掩盖并发下架/禁用；必要时 populate_existing。
5. flush、refresh、生成成功响应数据；同一个共享 Session 在 lease 内 commit；正常退出后归档 attached。无嵌套文件锁，无第二个业务 Session，无提前提交。
6. 提交前失败在 lease 内 rollback（如已进入 lease），外层也保证回滚；manifest 保持 temporary。归档阶段失败（DB 已提交）不谎称回滚成功，返回错误，DB 保留；cleanup 依据 DB 引用和完整性恢复。
7. 其他用户/角色或用途不符 403；无效路径、缺失/损坏、attached 状态等沿用 BE-05 400；已被其他业务引用但仍 temporary 返回 409 CONFLICT；DB 扫描失败 fail closed。

不得接受客户端 URL、绝对路径、历史导入路径作为新投稿图片。禁止直接调用 discard 或 mark_upload_attached 代替租约，禁止引用已附加图片创建新投稿。驳回后重投创建新行；如果需要图片则重新上传，历史原图及审核记录不变。

注意：后续 BE-08b 审核通过时，由服务端从已存在的投稿记录继承图片路径至正式记录（保留投稿历史），属于受控业务继承而非新上传绑定。届时需验证真实路径/完整性、锁及引用安全，不能要求管理员重新上传，也不能将该继承开放为任意客户端路径。本阶段不实现审核或继承。BE-07 多图需要单文件锁覆盖整个批次，不在本任务提前实现。

## 5. 实现建议

沿用现有 api/schemas/repositories/services 分层：可新增 submissions.py、submission_service.py、submission_repository.py 等同类文件并注册 router。使用现有反射模型或参数化 SQL，不执行 create_all。复用统一错误、分页、JWT 和 Settings。普通用户写入由业务服务负责 commit/rollback，GET 不提交业务变更。不得借机重构认证或存储框架；如需修改共享 helper 才能满足本任务，先报告原因和范围。

## 6. 必须验收的测试

在真实 MySQL 8.0.46（RUN_DB_INTEGRATION=1）及 Python 3.12 运行：
- 两类 POST 无图、带图、可空字段、边界合法值；真实上传 API → 投稿 → DB 与 manifest → GET 我的投稿。
- 请求白名单、缺失/空白/超长、错误类型、ID 越界、价格精度/范围、坐标和身份/状态/审核字段注入。
- 普通用户 A/B 隔离、未登录/伪造/过期 token、管理员 token、禁用/角色改变；写入时并发身份状态变化。
- 菜品餐厅与分类不存在/下架、当前读防止并发下架竞态；目标状态在事务结束前受保护。
- 只生成 pending 投稿；所有审核字段、餐厅坐标为空；正式目录、搜索及正式表不出现投稿。
- 我的投稿单类型/合并、同秒同 ID、跨页排序、空页、分页非法值、历史 approved/rejected 与正式数据下架后的可见性；完整字段、UTC、数值、null、隐私边界。
- 驳回后重投新记录，旧记录保持不变（审核状态由测试 fixture 直接构造，不提前实现审核 API）。
- 图片归属/用途/格式/manifest/文件缺失、SHA-256、已归档及被引用 temporary；非法请求不留 DB 写入。
- 注入 flush/序列化/commit 失败，保证 rollback 且不归档；注入 commit 后归档失败，DB 保留且重复绑定拒绝，cleanup 修复；真实并发 cleanup、绑定竞争及陈旧快照下的五类引用检查。
- 回归 471 项基线，新增测试全部通过，无 skip/xfail；仍为 15 张表，运行期无 CREATE/ALTER/DROP。仅合成图片和隔离 DB，不使用真实微信或生产数据。

## 7. 交付

- 实现、测试、README。
- docs/BE-06_IMPLEMENTATION_REPORT.md
- docs/BE-06_TEST_REPORT.md
- docs/BE-06_API_EXAMPLES.json（合成请求/响应）
- docs/BE-06_FRONTEND_GUIDE.md：三个发布入口、无坐标餐厅表单、已上架餐厅与分类选择、可选图片先上传后提交、我的投稿合并分页及 (type,id) 唯一键；重投新记录，500/网络失败先检查我的投稿，避免盲目重试。无公开审核接口。
- 完整 pytest 实际命令/结果、Push CI、PR CI、提交 SHA、变更清单与工作区状态；报告真实设备、人工联调、部署尚未执行。

不得将 CI 成功写成真机或人工验收通过。PR 保持打开，等待负责人审查合并。
