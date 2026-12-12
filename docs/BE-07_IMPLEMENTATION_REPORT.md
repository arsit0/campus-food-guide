# BE-07 社区笔记实现报告

日期：2026-12-12。分支 backend/be-07-community-notes；基线 51913a62b71efcf4ceb772e7507255bdcfc38d42；开始 HEAD 为任务书提交 ab530c858b94793635cdae67c9aceb65f8163d19，工作区干净，保留既有历史。

## 范围

实现九条笔记路由：POST/GET /api/notes、GET/DELETE /api/notes/{note_id}、GET /api/me/notes、POST/DELETE /api/notes/{note_id}/like、POST/DELETE /api/notes/{note_id}/favorite。只在已有 GET /api/me/favorites 中替换 note 分支，无重复注册。餐厅/菜品分支和评分不变。

发布固定 pending，0～9 图、严格去重/字段白名单/文本容量。公开只有 approved 且 deleted_at 为 null，本人列表包含未删除四状态。公开/收藏返回精确 CommunityNote 字段与完整 content，本人增加规定的审核字段；作者/图片/赞数/个人状态批量读取，不返回 OpenID、内部凭据或收藏数。发现/本人按发布时间及 ID 倒序，收藏按收藏时间及 ID 倒序；计数/页/批量关联使用请求 RR 快照，无 N+1。

沿用 get_current_user、optional auth、check_user、同步 get_db、反射模型和统一响应/错误/分页。所有写入在事务内当前读重查用户 active/user。互动锁 user -> note，串行化同笔记，用复合主键参数化 upsert/delete 保持幂等、保留收藏创建时间。点赞计数用 FOR SHARE 当前读，不受初始认证快照陈旧影响。目标不可见时 POST 和 DELETE 均 404。

## 多图事务

新增 batch_reference_lease，Session 为必填且不能 None；不嵌套单图 lease。非空图片一次取得同一全局文件锁，先对所有路径复用 _validate / is_referenced（同请求 Session、无排除对象）确认 owner=user、本人、purpose=note_image、temporary、文件大小/摘要/上限和五类 DB 引用。全部通过后重查用户、插入 note 与有序图片行，flush/refresh、成功序列化、commit 均在锁内。

验证或业务失败先在锁内 rollback，外层也保证回滚，无部分 DB 行或提前归档。commit 后才逐张完整性复查并原子归档；第 k 张失败统一 500，保留完整 DB 及前面已归档图、后面 temporary 图，cleanup 依据引用/完整性修复。零图不构造存储。原单图 API 与错误行为保持兼容，增加删除任务对 note_image 新绑定的阻断。

## 删除与持久任务

删除锁序为 file -> user -> note -> children；认证初读不加业务锁，互动事务不再获取文件锁。仅本人可删除任何状态；别人/不存在 404，本人重复删除 200。保留主体、user_id、status、审核人/备注/时间、title/content，设置 DB UTC deleted_at，并在同一 DB 事务移除图片、点赞、收藏行。

在改变 DB 前，根据锁内最新图片行，将版本、note_id、owner_id、准确有序路径和 UTC 创建时间原子写入 APP_UPLOAD_METADATA_ROOT/deletions/{uuid}.json；路径必须规范 note_image 且根内。任务是私有持久数据，位于静态根外，默认元数据目录已 Git-ignored。异常历史路径拒绝操作，保留 DB/文件供核实，不访问根外。任务写入失败则不执行 DB 删除。

commit 前绝不删磁盘文件。失败残留任务由 cleanup 当前读识别 note 仍有效后安全取消，不动有效文件。commit 成功后，同一文件锁内开启同 Session 的新只读事务，FOR SHARE 核对 note 已删除且 owner 匹配，再对每张图扫描五类业务引用。无引用才先删文件后删 manifest，missing_ok 可重复；所有路径成功才删任务。部分失败保留任务，不影响其他安全路径的处理。note 缺失/owner 不符/任务损坏/查询失败均保留并报错。

正常磁盘或查询错误可以返回逻辑删除成功，记录安全的延后清理日志；不声称物理文件已删除。提交后进程中断也不会丢掉路径，CLI 可恢复。请求后置清理结束会 rollback 只读事务释放锁，不能回滚已提交的逻辑删除。

## CLI 与再绑定保护

cleanup_uploads 默认 dry-run，--apply 才修改；继续使用一次全局文件锁，先处理删除任务再执行原 temporary 清理。无任务时旧统计结构不变；有任务增加 deletion_tasks/candidates/paths/completed/cancelled（CLI 中均为 deletion_ 前缀）。路径处理计数含已经不存在的路径。errors 汇总处理错误，非零退出 1；dry-run 不改 DB、任务、图片或 manifest。

待处理路径不能走普通 TTL 清理；只有明确任务授权的 note_image 才允许删除 attached 文件。新单图/批量引用在文件锁内检查待删除任务，即使 manifest 仍 temporary 且图片行已移除也拒绝重新绑定（409）。任务目录不可读或任务损坏时，保守拒绝新的 note_image 引用，等待修复；其他用途不受任务扫描影响。

备份须覆盖整个私有元数据目录（含任务）和图片目录，部署要持久磁盘与正确权限。没有新服务、定时任务或新表。本地文件锁适用于本阶段单机；MySQL 与文件系统无共同原子事务。逻辑删除后 URL 文件可能在恢复前残留，UUID URL 本来就对持有者可读，不是认证私密链接。

## 修改清单

- 新增 api/notes.py、schemas/notes.py、repositories/note_repository.py、services/note_service.py 和 services/note_image_deletions.py。
- 增强 services/storage_service.py（批量 lease、任务保护和恢复）与 cli/cleanup_uploads.py（说明与统计沿用）；engagement_service.py 接通 note 收藏列表；main.py 注册九条路由。
- 新增 tests/test_notes_unit.py、test_notes_api.py、test_note_deletions.py。
- 调整 test_engagement_api.py 的过时“完全不得查询笔记表”断言，保留餐厅/菜品路径不读笔记表且旧互动不写笔记表的有效覆盖，未删除基线用例。
- README 及 BE-07_IMPLEMENTATION_REPORT.md、BE-07_TEST_REPORT.md、BE-07_API_EXAMPLES.json、BE-07_FRONTEND_GUIDE.md。

未改冻结 API、数据库结构/Migration、共享认证、前端或任何受保护分支；依然 15 张表。没有话题、评论、关联餐厅/菜品、编辑、我点赞的列表或管理员审核。

实际完整测试、提交和 CI 链接见测试报告与 PR/最终交付记录。真实设备、人工联调和部署未执行，不将 CI 等同于这些验收。PR 目标 backend-v1.0，保持打开，不自行合并。

## 第二轮整改：删除归属与目录持久化（2026-12-12）

从 PR #14 的 98fd01c0c4d7f004f6ad6e93ce67509759304609 增量修改，只涉及两个存储服务、对应测试及本报告/测试报告。未改 NoteService、NoteRepository、API 契约、认证、前端、数据库或 Migration。

删除任务在原文件锁内、原 DB 当前读和引用检查之后，使用 paths 定位图片与清单，使用 read_manifest 执行既有结构校验，再核对 image_path 完全一致、owner_type=user、owner_id=任务所有者、purpose=note_image。temporary 和 attached 均合法，兼容发布提交成功但归档未完成。所有权、用途、结构错误或图片存在但无清单时拒绝删除；保留文件与任务并累计 errors。两者都缺失视为已完成的路径；仅图片缺失时仍须验证清单归属后才清理清单。多图部分成功可保留，只有全部安全完成才移除任务，下次能够重试。数据库仍有引用时继续保留文件和任务。dry-run 也执行归属校验，但不修改数据。

atomic_write 继续使用 mkstemp、写入/flush/文件 fsync、os.replace。POSIX 在替换成功后打开目标父目录并 fsync，staging 不同目录时也同步 staging，描述符通过 finally 关闭。新增目录逐层创建并同步新目录及其父目录；存储根、私有元数据、staging、图片年月目录、删除任务目录共用这一小型辅助方法，不引入依赖。

替换前失败仍清理临时文件并保留旧目标；替换后目录同步失败抛出 DirectorySyncError，明确目标已替换但目录持久化不确定。atomic_write 不撤销新目标，save 对该异常保留图片/清单恢复数据，不进入原有失败清理。任务文件替换后同步失败时，原有业务事务回滚，但任务仍保留；cleanup 核实笔记未删除后只取消任务，不误删有效图片。既有普通写入失败的清理机制保持兼容。

### 运行平台与保证边界

- 当前本地 Windows，CI 为 Ubuntu/Linux。Windows 不尝试 POSIX 目录描述符打开，继续文件 fsync 和 os.replace，不能声称目录项具有严格掉电持久化保证。
- POSIX 尝试目录 fsync；打开/同步失败会报告错误，不静默声称成功。替换后失败保留可恢复数据。实际保证仍依赖文件系统、挂载、虚拟化和存储硬件是否兑现 fsync；不提供跨平台严格掉电保证。
- 临时文件仍在调用方 staging 目录；部署必须保证 staging 与目标在支持原子 rename 的同一文件系统。跨文件系统 os.replace 失败直接报错，不退化为非原子复制。
- 辅助方法同步其新建的目录及父目录，已存在目录同步直接父目录；外部工具预先创建的更高层祖先目录及其挂载持久化由部署负责。
- 本次只加固原子写入，不承诺所有 unlink 的目录持久化，也不提供 MySQL 与文件系统共同原子事务。测试包含实际平台操作和故障注入，没有执行真实主机掉电实验。

新增 18 项 MySQL/删除恢复测试及 14 项持久化单元测试；原有 807 项保留。精确完整结果与 CI 运行链接见测试报告和 PR #14 的第二轮整改记录。

## 第三轮局部整改：目录同步失败后的重试完整性（2026-12-12）

起点为 db3459757156dcc403ad3c3a7f03a1d3481c19e0；仅调整 storage_service.py 的 make_directory、对应存储单元测试和两份 BE-07 报告，保留第二轮安全修复、业务行为及全部 839 项测试。

根因：missing 只能识别本次尚未存在的目录，不能证明已存在目录的目录项已经持久化。中间目录 mkdir 成功、其父目录 fsync 失败后，该中间目录在下次调用中被视为已有目录，原实现可能遗漏更高层父目录同步。

修复：missing 只决定哪些目录需要创建。在创建子目录之前，每次都从文件系统根到当前已存在目录，按顺序重新执行 sync_directory；随后保持原有逐层 mkdir -> 同步新目录 -> 同步父目录顺序。无论是部分目录还是所有目录已经存在，都会重放已有祖先链，不依赖前一调用的内存状态、成功标记或进程存活。任一级 OSError 原样向上报告，不吞错；调用方再次执行同一操作即可重试。额外代价是在 POSIX 每次调用都会同步已有祖先链，祖先目录须允许打开及同步。

新增参数化回归覆盖 year 和 month 两个失败层级：首次目录创建成功但其父目录同步失败，随后用新服务实例重试，明确观测 root（year.parent）再次同步、month 成功创建；之后验证文件 fsync -> os.replace -> 目标目录同步 -> staging 同步顺序。原目录创建顺序用例保留并增强为验证已有祖先链前缀及原创建/同步顺序。

Windows 仍由 sync_directory 返回“不支持”而不打开 POSIX 目录描述符；不增加严格目录项掉电持久化承诺。atomic_write、文件 fsync、目标/staging 同步、替换后错误恢复及删除所有权校验均未修改。POSIX 仍依赖文件系统/硬件兑现 fsync，本轮未执行真实掉电试验，也不提供 DB 与文件系统共同原子性。

第二轮关于“已有目录仅同步直接父目录”的描述是历史实现，现由上述祖先链重放替代；祖先路径也会尝试同步，不再将重试安全依赖于其在上次调用前是否已存在。挂载/硬件持久化边界依然由部署环境决定。
