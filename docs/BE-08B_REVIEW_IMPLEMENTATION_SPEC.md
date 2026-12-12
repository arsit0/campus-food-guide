# BE-08b 第二阶段：管理员投稿与社区笔记审核实施任务书

日期：2026-12-12。状态：待开发，不代表业务实现或验收通过。

## 1. 基线与范围

- 仓库 arsit0/campus-food-guide；仅在 backend/be-08b-admin-review 分支开发。
- 集成基线 backend-v1.0 / 596b5a0668bd7c1a1c762a4da48821b5f333b70b；PR #14 已合并；完整回归基线 841 项（合并前 Push/PR CI 已实测）。
- Python 3.12、FastAPI、同步 SQLAlchemy 2、Pydantic 2、MySQL 8.0.46；反射现有 15 张表。不得新增表、索引、Migration、DDL 或修改冻结 API 契约。
- 必读 docs/API_CONTRACT_V1.0.md §1、2、3.4、3.5、9、10、11；docs/ADMIN_WEB_CONSOLE_SPEC.md、docs/V1.0_DEVELOPMENT_BASELINE.md §7、9、docs/DECISIONS.md、docs/BACKEND_V1.0_IMPLEMENTATION_PLAN.md 的 BE-08b；database/schema_v1.0.sql 及迁移。
- 复用现有 admin_security/admin_auth、admin_management、submissions、notes、storage_service、统一响应/错误、反射模型与测试。不重写认证/存储系统，不提前 BE-01/BE-09，不做 Web 前端、地图服务商选型、分类管理 CRUD、批量操作或独立审计日志。
- 先检查 HEAD 和工作区，不覆盖队友改动。PR 目标 backend-v1.0，保持 open；main、dev、backend-v1.0 不直接修改。

## 2. 接口与响应

12 条新路由，全部要求管理员 Bearer 不透明令牌；复用 Admin = Annotated[CurrentAdmin, Depends(get_current_admin, scope='function')] 与同一 get_db Session。禁止普通 JWT、无效/过期/已撤销/禁用会话；不接受客户端身份、审核时间或状态字段。资源 ID 1..BIGINT UNSIGNED max；列表 page=1,page_size=20,范围同冻结契约；统一 data/meta，越界空页真实 total，避免巨大 offset 送入数据库。

### 2.1 投稿审核（7 条）

- GET /api/admin/submissions?type=restaurant|dish&status=pending|approved|rejected&page=1&page_size=20；type 必填，status 默认 pending。
- GET /api/admin/submissions/restaurants/{submission_id}
- GET /api/admin/submissions/dishes/{submission_id}
- POST /api/admin/submissions/restaurants/{submission_id}/approve
- POST /api/admin/submissions/restaurants/{submission_id}/reject
- POST /api/admin/submissions/dishes/{submission_id}/approve
- POST /api/admin/submissions/dishes/{submission_id}/reject

列表按 created_at DESC,submission_id DESC（技术约定）。每项为 §3.5 完整 RestaurantSubmission 或 DishSubmission，并加 author:{user_id,nickname,avatar_url}（§9.3 要求投稿人摘要，但未规定字段名；沿用 CommunityNote 的 author 结构，列表为扁平资源+author，详情、驳回和审核通过内层仍严格对应 §3.5 资源对象，不额外嵌套）。批量查作者，无 N+1，不泄露 OpenID、凭据、token。管理列表/详情可读三种状态，历史不因正式记录下架而消失。

通过餐厅返回 HTTP 200 {data:{submission:RestaurantSubmission,restaurant:AdminRestaurant}}；通过菜品返回 {data:{submission:DishSubmission,dish:AdminDish}}。驳回返回 {data:对应Submission}。复用既有 schemas 的字段、null、JSON 数值/整数、UTC Z 序列化。没有资源 404 NOT_FOUND；已有记录但不是 pending 的 approve/reject 409 INVALID_STATE；不产生第二条正式记录。

### 2.2 餐厅通过

严格 JSON 白名单 latitude、longitude、location_note。前两者必填、非 null、有限 JSON 数值（不接受字符串/布尔），纬度 [-90,90]、经度 [-180,180]、DECIMAL(10,7) 精度；location_note 可省略/null/严格字符串 <=500 字符。禁止提交 name、address、图片、location_source、location_accuracy_m、审核字段等。后端无法仅凭数值识别坐标系/真实 POI，Web 必须核对门店并提交 GCJ-02；不执行地图请求，不假装验证了真实 POI。

从锁定的投稿记录继承 name,address,description,cover_image_path，设置正式 restaurant.status=active,import_code=null,created_by=updated_by=当前管理员 user_id。正式记录及投稿都写入相同的 latitude,longitude,location_note；location_source='admin_map_poi_search'，location_accuracy_m=null。正式记录 ID 与审核人、DB UTC 审核时间、status=approved 同事务写入投稿；review_note=null。保留用户提交内容、user_id、created_at；由数据库生成/维护正式时间戳。

### 2.3 菜品通过

请求严格空 JSON 对象 {}，不接受额外字段/数组/null；按冻结契约明确要求请求体。使用锁定投稿中的 restaurant_id/category_id/dish_name/description/price/image_path。通过前重新用当前读锁定餐厅与分类并验证 active（沿用 BE-06 已冻结实现的分类可选范围）；若不存在/下架返回既有 400 VALIDATION_ERROR，details.field 为对应 ID，投稿保持 pending。不得允许管理员借审核替换关联、改菜名/价格/图片或指定评分。

正式 dish.status=active，import_code=null，initial_score=null（用户投稿未提供团队初始评分，不虚构评分；用户后续按 BE-04 评分），created_by=updated_by=管理员 ID。创建正式记录和回填 approved_dish_id、status=approved、reviewer_id、reviewed_at 原子提交；review_note=null。

### 2.4 投稿驳回

严格白名单 review_note，必填非空白 StrictStr，1..500 字符，合法原内容不自动改写。仅 pending -> rejected；写 reviewer_id、review_note、DB UTC reviewed_at，approved_*_id 保持 null；不创建正式记录，不改图片或用户数据，不删文件。驳回后用户重新投稿仍新建记录。

### 2.5 社区笔记审核（5 条）

- GET /api/admin/notes?status=pending|approved|rejected|offline&page=1&page_size=20；status 默认 pending。
- GET /api/admin/notes/{note_id}
- POST /api/admin/notes/{note_id}/approve（严格 {}）
- POST /api/admin/notes/{note_id}/reject（严格 {review_comment:1..500字符非空白字符串}）
- POST /api/admin/notes/{note_id}/offline（严格 {}）

返回 §3.5 AdminNote：note_id,user_id,title,content,status,reviewer_id,review_comment,reviewed_at,created_at,updated_at,deleted_at,author:{user_id,nickname,avatar_url},images:[{image_id,image_path,sort_order}]，不包含公开互动字段、OpenID 等。列表按 created_at DESC,note_id DESC，批量读取作者/图片、图片按 sort_order 升序；不调用公开 detail 过滤待审内容，不使用会引入无用互动查询的 hydrate。查询使用同一 RR 快照。

技术约定：正常审核列表排除 deleted_at 非 null 的笔记；已删除笔记可凭 ID 在管理员详情查询历史（主体及审核记录保留，图片已清理），不得恢复、编辑、通过/驳回/下架；已删除笔记的任何审核操作返回 409 INVALID_STATE，不存在的 ID 返回 404。前端只为未删除且状态允许的对象显示操作按钮，后端仍独立校验。

唯一合法转换 pending -> approved/rejected、approved -> offline。重复操作、驳回后重新审核、offline -> approved 等均 409 INVALID_STATE。审核/下架写当前管理员 reviewer_id、DB UTC reviewed_at；reject 写 review_comment，其余设置 null。保留正文、作者、图片、互动关系；下架仅改变状态和审核字段，不删除图片/点赞/收藏。现有公开、本人、收藏接口自动根据状态生效；不新增用户接口。AdminNote 表达当前最后一次审核/下架信息，不新增审核历史表。

## 3. 事务、图片继承、锁序（重点）

### 3.1 投稿通过

沿用管理员身份/会话锁优先（现有管理员上传/PATCH 也是该顺序），不能更改认证锁序。为简化并发与图片处理，餐厅/菜品 approve 均在同一全局 storage.locked() 内完成，先管理员鉴权锁 -> 文件锁 -> 业务当前读/行锁 -> 共享 Session commit -> 释放文件锁；不得在持有业务行锁时首次取得文件锁，也不得嵌套 reference_lease/mark_upload_attached/cleanup。reject 与 note 审核不需要文件锁。

- 在锁内 SELECT ... FOR UPDATE + populate_existing 锁定投稿，重新检查 pending、approved_*_id 未设置；并发第二次审核只能失败 409。
- 菜品通过复用 active reference 的 FOR SHARE 当前读，保持餐厅/分类状态到提交；明确固定餐厅->分类顺序。避免使用旧 RR 快照判定状态。
- 图片仅从锁定投稿记录读取，不接受客户端路径。null 无图；非 null 复用 paths/read_manifest/_validate_file，检查路径、owner_type='user'、owner_id=投稿人、purpose=restaurant_cover/dish_image、temporary 或 attached、完整性。temporary 已有投稿 DB 引用属于 BE-06 提交成功归档失败的合法恢复窗口。
- 这是从既有投稿到正式记录的受控继承，不是新上传绑定；不要调用要求 temporary 且无引用的 reference_lease，不要改 owner 或复制/移动图片，不要清除投稿原路径。仅同一次审核按服务器锁定记录继承；仍由两表引用同一合法图片。不可将此能力暴露为任意路径绑定。无图不做 manifest 读取。
- 校验失败拒绝通过（400 VALIDATION_ERROR，安全 field 信息；数据库/意外异常走 500），保留 pending，允许管理员驳回或运维核实。不因上传者后来禁用而偷偷改投稿状态；审核对象为已提交内容。
- 不需要在审核时强制重新归档 temporary manifest；保留原 BE-05 cleanup 的当前读+完整性修复能力（已有数据库引用即不按 TTL 删除），在报告说明。不要引入新的文件归档提交后故障窗口。
- 建立正式记录、flush 获取 ID、更新原投稿、flush/refresh、构造完整成功响应、同 Session commit（在文件锁内），所有动作及 last_used_at 一次提交。提交前异常在文件锁内 rollback 并向上抛出，依赖层仍保证回滚。已有 get_current_admin 正常退出会再执行无业务变更 commit；遵循 PR #12 已验收模式。其他操作由函数级管理员依赖提交；不得开启独立写 Session 或提前释放身份锁。
- 不能把重复审核的唯一性建立在普通快照、前端按钮或查找相同店名上，不新增名称去重规则。

### 3.2 笔记审核

复用 NoteRepository.locked_note 的 FOR UPDATE 当前读，同一个 note 行锁与普通用户互动/删除串行化。先检查 deleted_at，再检查状态；不改变图片、互动行或删除标志，不获取文件锁。审核响应所需作者/图片使用与锁定记录一致的读法，避免管理员鉴权已建立 RR 快照造成旧图片或错误作者；写操作可采用当前读，避免不必要的锁升级，不锁普通用户身份为 EXCLUSIVE。GET 使用普通一致快照。审核写入/flush/refresh/序列化与管理员依赖 commit 同事务。与用户删除或点赞/收藏并发时不能复活已删笔记、留下不合规互动、丢失有效审核记录。若死锁/DB 错误统一回滚，不声称成功。

### 3.3 既有餐厅 PATCH 精度语义的窄修复

§9.1、D22 和基线明确：地图 POI 搜索不是现场 GPS 精度测量；没有现场精度时 accuracy 必须 null。前阶段测试曾用 admin_map_poi_search + location_accuracy_m=0 作为合法数据，0 不应充当未知精度。本轮纠正此旧用例。技术约定：location_source='admin_map_poi_search' 表示仅地图选点，effective location_accuracy_m 必须 null；若确有现场实测，应使用对应实际来源，不能把 POI 本身说成实测。现有 PATCH 在锁定正式餐厅后，对于涉及坐标/来源/精度的变更，检查合并后的状态；冲突返回 400，要求显式 null（禁止偷偷清空未提交字段）；其他 location_source 下仍允许已有合法非负精度。无关字段修改不因遗留异常数据失败，不批量改历史。保持坐标成对、字段白名单、图片租约与事务行为不变。新增来源变更/仅精度变更/同请求清空/零和非零/其他来源回归，并在文档明确该技术约定。若实际冻结条款存在冲突，报告而不是擅自修改契约。

## 4. 必须测试

真实 MySQL 8.0.46、Python 3.12、RUN_DB_INTEGRATION=1，完整保留 841 基线有效覆盖，无 skip/xfail；仅使用隔离数据库和合成图片/用户。必要时使用故障注入/并发事件，不以 mock 替代关键数据库事务。

- 12 条路由认证矩阵（未登录、普通 JWT、伪造/过期/撤销/禁用管理员、有效管理员）；禁止额外请求字段/身份/审核字段注入，路径 ID、分页、type/status、严格空对象、坐标范围/精度/类型/缺失/null、原因1..500及空白。
- 投稿列表两种类型和三状态、默认筛选、作者摘要隐私、详情完整字段、排序/同秒/分页/巨大页/空页、批量读取固定查询数、真实快照。
- 从真实普通用户投稿 API 到真实管理员通过/驳回，再到我的投稿和公开目录。餐厅坐标双表一致、GCJ-02 语义及 null accuracy；菜品 active 关联、initial_score=null、无初始评分公开规则；正式 ID、状态、审核者/创建者/修改者、UTC 时间正确；驳回不创建正式记录。
- 带图/无图通过两类投稿、真实上传+投稿+审核图片继承，提交成功但归档失败 temporary 亦可审核，cleanup 修复而非删除，历史路径保留，既有正式 PATCH 同路径幂等；错误 owner/purpose/缺失 manifest/文件损坏/hash/非法路径、查询失败，均无新正式记录。不得通过任意客户端路径复用历史图；驳回不删原图。
- flush/序列化/commit 故障，两表均回滚；真实并发双管理员 approve/approve、approve/reject、reject/reject（餐厅、菜品），仅一个合法状态转换；并发餐厅/分类下架、管理员注销/撤销/禁用，状态锁可观察，操作线性化且无部分写入；与 cleanup/管理员图片 PATCH 的锁序兼容。
- 笔记真实发布 pending -> approve/reject、approved -> offline；状态错误/重复转换/已删除拒绝；管理员详情历史可读、列表排除删除，精确 AdminNote 无私密字段；正文图片不变；公开发现/详情、我的笔记、收藏可见性、点赞/收藏状态正确；下架保留关系。
- 真实并发审核与用户删除两种先后顺序，审核与点赞/收藏/下架、并发审核；当前读防止陈旧快照，commit 失败回滚，不复活、不留孤儿、不误删。
- 既有 PATCH 精度窄修复测试及其他原模块全回归。15 张表前后一致，无 DDL/Migration；原测试仅允许调整明确错误的 POI 零精度期待（不能减少基线覆盖，说明变更）。

## 5. 交付

建议四层 admin_review 模块及 router 注册，必要的已说明窄修复；复用 existing schemas 和 repository helpers；README。
docs/BE-08B_REVIEW_IMPLEMENTATION_REPORT.md、docs/BE-08B_REVIEW_TEST_REPORT.md、docs/BE-08B_REVIEW_API_EXAMPLES.json、docs/BE-08B_REVIEW_FRONTEND_GUIDE.md。
前端说明：独立 Web 管理后台管理员 token，12 路由、列表/详情/操作、GCJ-02 POI 人工核验、驳回原因、状态错误刷新、已删历史只读、审批结果资源包装与 null 评分；不直接连 DB，不新增小程序管理员页面。未提供 POI 服务商与真实坐标核验，不声称已完成前端联调。

报告真实命令、测试数量、基线保留情况、变更清单、最终 SHA、Push CI 和 PR CI 成功日志、工作区状态。提交至本分支并创建指向 backend-v1.0 的 PR，保持 open，不自行合并。真机、人工联调、生产部署及真实掉电仍未验收，不能用自动化测试替代。
