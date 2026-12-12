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
