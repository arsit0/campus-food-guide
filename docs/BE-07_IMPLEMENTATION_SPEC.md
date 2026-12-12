# BE-07 社区笔记：实施任务书

日期：2026-12-12。状态：待开发，不代表实现或验收通过。

## 1. 基线、范围与依据

仓库 arsit0/campus-food-guide；分支 backend/be-07-community-notes；基线 51913a62b71efcf4ceb772e7507255bdcfc38d42（PR #13 已合并）。回归基线 659 项，Python 3.12 / MySQL 8.0.46。沿用 FastAPI、同步 SQLAlchemy、Pydantic 2、反射现有 15 张表、统一错误和分页。仅实现普通用户社区笔记闭环；不实现管理员审核、BE-01、前端或部署。不改冻结契约、数据库/Migration，不引入新服务或复杂架构。仅在本分支开发，目标 backend-v1.0，PR 不自动合并；main、dev 不动。

必读 docs/API_CONTRACT_V1.0.md §1、2、3.4、5.2、7、8、11；docs/V1.0_DEVELOPMENT_BASELINE.md §7；实施计划 BE-07；database/schema_v1.0.sql 四张笔记表；现有 security、submission_service、storage_service、engagement_service/repository、cleanup_uploads CLI 及测试。若真实契约冲突，报告具体条款，不自行修改。

## 2. API 和字段

共九条新路由及一个已有列表分支（不得重复注册同一路由）：

- POST /api/notes
- GET /api/notes
- GET /api/notes/{note_id}
- GET /api/me/notes
- DELETE /api/notes/{note_id}
- POST /api/notes/{note_id}/like
- DELETE /api/notes/{note_id}/like
- POST /api/notes/{note_id}/favorite
- DELETE /api/notes/{note_id}/favorite
- GET /api/me/favorites?type=note（替换 BE-04 临时空列表实现，餐厅/菜品分支不变）

公开发现/详情允许匿名；有效普通用户 JWT 返回本人互动状态，匿名均 false。携带无效/过期/管理员 token 按现有 optional auth 行为返回统一错误。其余均普通用户 JWT；写操作在事务内当前读重新检查 active/user 身份。所有 ID 正整数且符合 BIGINT UNSIGNED；列表 page=1,page_size=20，1～100，统一 meta。

### 发布

严格 JSON 白名单 title、content、image_paths。title/content 必填严格字符串，strip 后非空；title 存储值最多 255 字符，content UTF-8 最大 65535 字节。保留原合法正文及标题（仅用 strip 检查空白）。image_paths 省略默认 []，明确 null 非法，严格数组 0～9 项、每项严格字符串最大 500 字符，拒绝重复路径。禁止 restaurant_id/dish_id/topics/user_id/status/审核信息/时间等任何额外字段。服务端生成 pending，reviewer_id/review_comment/reviewed_at/deleted_at 为 null；图片行按输入顺序 sort_order=1..n。成功 HTTP 200 {data:{note_id,status:"pending",created_at}}。不允许编辑。

### 发现、详情、本人列表、收藏列表

公开只返回 approved 且 deleted_at IS NULL。发现和我的笔记按 created_at DESC,note_id DESC。本人列表仅本人、未删除、四种状态均可见；不通过公开详情暴露本人待审核内容。收藏列表只展示当前用户收藏且仍公开可见的笔记；历史下架收藏关系保留，不公开内容。收藏列表采用收藏 created_at DESC,note_id DESC 稳定顺序（技术约定）。所有列表真实分页、准确 total、空列表 total_pages=0，批量查询作者、图片、互动状态/计数，禁止 N+1；计数和详情使用同一请求 RR 快照。

CommunityNote 精确字段 note_id,title,content,created_at,author:{user_id,nickname,avatar_url},images:[{image_id,image_path,sort_order}],like_count,is_liked,is_favorited。列表选择返回完整 content（契约允许，不引入摘要长度决策）。图片按 sort_order ASC；无图 []；无点赞 0。本人列表额外 status,review_comment,reviewed_at,deleted_at（null 保留）。公开/收藏不返回审核字段、OpenID、内部认证数据或收藏数量。UTC ISO 8601 Z，JSON 整数/布尔值。不可见或不存在详情 404 NOT_FOUND。

### 点赞与收藏

只允许对 approved、未删除笔记进行 POST 或 DELETE；其他状态/不存在均 404。重复成功幂等，使用现有复合主键约束及参数化 upsert/delete，不增加计数列。点赞响应 {data:{note_id,is_liked,like_count}}，计数与写入事务一致，使用当前读或同一事务中可靠读法避免初始认证 RR 快照造成陈旧统计；收藏 {data:{is_favorited}}，不返回收藏数。无额外请求字段，沿用空操作请求体约定。禁止伪造 user_id。获取当前用户共享锁再锁目标 note 行（建议互动写入使用 FOR UPDATE 串行化同一笔记；删除、后续审核均使用相同 note 行锁），确保删除后无新互动关系；提交前失败全部回滚。不获取文件锁的事务不得再尝试获取文件锁。

## 3. 多图发布：单文件锁、单事务

现有 reference_lease 每次取得同一个全局文件锁，不得嵌套调用。为本任务增加轻量 batch_reference_lease 或等价 helper，保持原单图 API/行为和原测试兼容。

- 非空路径列表先取得一次 storage.locked()，检查列表无重复，然后在同一锁内对每项复用 _validate 和 is_referenced(shared_session,path)，owner_type=user、owner_id=当前用户、purpose=note_image，temporary、文件完整、配置上限；五类 DB 引用当前读，无 current_reference 排除对象。禁止可选 Session 导致新业务绕过检查。
- 全部图片验证通过后才获取业务行锁、重新确认用户、创建 note 与所有 image 行。flush、refresh、序列化响应，使用同一 Session commit，始终持文件锁。零图不构造存储服务。
- 任一校验/flush/序列化/commit 失败，在释放文件锁前 rollback；不写入部分笔记或提前归档任何图片。校验期间查询异常 fail closed。
- commit 成功才归档每张图；复用完整性复查与原子 manifest 写入。若第 k 张归档失败，DB 保留完整笔记/图片行；已归档图保持 attached，未归档图 temporary，统一返回 500 并由现有 cleanup 检查 DB 引用修复，不谎称回滚。所有未归档但仍被引用的图拒绝新绑定。
- 使用 BE-05/PR12 错误码：跨用户/角色/用途 403；路径/manifest/完整性/attached 不合法 400；已引用 temporary 409；不得返回绝对路径或凭据。客户端 URL 不作为路径。

## 4. 删除笔记和持久化重试（关键）

数据库内：仅本人可删除任何状态的未删除笔记；他人/不存在返回 404，已删除本人重复请求按幂等成功处理（技术约定）。成功响应 HTTP 200 {data:{note_id,deleted:true}}（契约未规定删除响应字段，沿用统一操作响应作技术约定）。不改变原 status/reviewer_id/review_comment/reviewed_at/title/content/user_id，设置 DB UTC deleted_at；在同一事务清除 community_note_image、note_like、note_favorite 全部相关行；禁止物理删除 note。无新编辑入口。

文件系统与 MySQL 无共同原子事务。为避免 DB commit 后崩溃丢失待删除图片路径，采用私有文件删除任务清单（不新增 DB 表）。设计简单、可恢复：
1. 初始普通用户认证不加业务写锁；删除在文件锁内重新检查用户、锁 note、校验所有权/状态、读取最新图片路径。锁顺序统一为文件锁 -> 用户 -> note -> 子关系；有 DB 行锁的事务绝不再取文件锁。为简化实现删除可总是取文件锁。
2. 在删除图片行之前，将本次 note_id、owner_id、准确路径集合原子写入私有、非静态目录的独立删除任务文件。任务写入失败则 rollback，DB 不变。使用独立子目录/文件命名，不能与上传 manifest glob 混淆。仅信任服务端从 DB 读取的路径，校验规范 note_image 路径及根目录 containment；异常历史路径保留并报告，不访问根外文件。
3. 设置 deleted_at 和删除关系后 commit，仍持文件锁。commit 前绝不删除磁盘文件。提交前失败 rollback；残留删除任务通过后续 DB 状态检查安全取消，绝不能误删仍有效笔记文件。
4. commit 成功后尝试处理任务：用新事务当前读确认对应 note 已逻辑删除且身份匹配，再用五类业务引用检查确认每张文件无任何 DB 引用。仍被引用时禁止删除、保留任务报告错误；不得把路径作为客户端输入。使用安全路径解析，删除文件后再删除对应 manifest，missing_ok 使重试幂等；失败保留任务。全部处理成功才移除任务。不要在外层文件锁中调用会再次锁定的 discard/cleanup 等方法。允许 DB 提交后文件清理失败仍返回逻辑删除成功，并记录可重试任务；报告说明 URL 文件可能暂时残留，不声称磁盘已删除。
5. 在现有 cleanup CLI 中加入处理删除任务的能力（dry-run 默认、--apply 显式）。任务恢复必须在同一全局文件锁下执行；DB 当前读验证已删除且无引用，数据库查询失败不删除，保留重试信息。未提交删除的有效 note 不删除其文件；可安全取消经核实未提交的任务。note 不存在/owner 不匹配/任务损坏时 fail closed、保留并报告。处理每项失败不得误删其余有效文件。CLI errors 非零退出，原 temporary 清理统计及行为兼容（可另增任务统计；保留旧测试预期或明确向后兼容）。
6. 防止删除任务仍存在而 temporary manifest 被新业务重新绑定：新绑定在文件锁内必须拒绝尚有有效删除任务的路径，或使用等价安全机制保证删除与重新绑定不会竞争。特别覆盖归档失败后的 temporary note_image。不要扩大为无差别清理所有 attached 文件；只有明确删除任务授权的 note_image 才可清理。

注意：私有清单必须纳入备份、忽略 Git；保持本地单机方案，不引入定时任务或新外部服务。清理执行与重试说明写 README。设计选择为技术实现，不修改冻结契约。

## 5. 测试要求

Python 3.12/MySQL 8.0.46，RUN_DB_INTEGRATION=1，保留 659 基线有效覆盖，无 skip/xfail。合成图片，隔离 DB，无真实微信/生产数据。至少覆盖：

- 0/1/9 图发布，10 图、重复、非法类型、空白标题正文、TEXT 字节边界、越界 ID、额外字段；无图不访问存储。
- 多图中任一不合法（所有权、用途、文件损坏、已有引用/attached），无部分 DB 行及提前归档；真实上传、批量单锁、并发 cleanup/绑定、共享 Session、当前读，flush/serialize/commit 失败；部分归档失败后完整 DB 与 cleanup 恢复。
- 匿名/登录/无效/过期/管理员/禁用用户，A/B 隔离，pending/rejected/offline/deleted 不公开，作者/图片/互动字段、隐私、排序分页、历史状态、无 N+1。
- 点赞收藏幂等、多人计数、取消、不可见目标拒绝；同时点赞/收藏/删除的真实事务竞争（无孤儿关系）；原餐厅/菜品收藏与评分行为不变。
- 自己各状态删除、他人拒绝、重复删除；审核和主体保留、全部子关系原子清理；提交前异常/任务写入异常不删文件；提交后进程中断/磁盘删除异常可重试；任务部分成功后重试、任务损坏、错误路径、跨表引用、DB 查询失败、dry-run 不改变文件/任务/manifest/DB，apply 幂等并报告错误；temporary 归档失败图删除与再绑定竞争。
- 前后 15 张表，无 DDL/Migration，真实 MySQL 集成回归。管理员状态仅由 fixture 构造，不提前实现审核。

## 6. 交付

新增四层 notes 模块、路由注册、接入已有 favorites note 分支、必要 StorageService/CLI 小幅增强、测试及 README。
docs/BE-07_IMPLEMENTATION_REPORT.md、docs/BE-07_TEST_REPORT.md、docs/BE-07_API_EXAMPLES.json、docs/BE-07_FRONTEND_GUIDE.md。前端说明：分享笔记、0～9 张依次上传再提交、发现和本人列表、点赞收藏、删除、审核状态；禁止 topics/关联/编辑/我点赞的笔记；500/断网先查询本人列表，POST 无幂等键。注明公开 UUID URL 访问边界与删除失败后的残留。

完整回归、Push CI、PR CI、最终 SHA、修改清单、工作区状态、未验收项；PR 指向 backend-v1.0，保持 open。不提前 BE-08b 审核。真机、人工联调、生产部署未执行不得写成完成。
