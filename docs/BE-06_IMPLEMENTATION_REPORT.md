# BE-06 餐厅与菜品投稿实现报告

日期：2026-12-12。分支 backend/be-06-submissions。
集成基线 0323ea06f394b2c3362f702b4aa6b7724fcc0ed8，任务书提交及开始 HEAD 为 4e6964389d2dbc1d51ef56f73e81ceaef85b72e6；开始时工作区干净。保留 PR #12 已合并的 471 项基线，不重写历史。

## 结果与实现

- POST /api/submissions/restaurants：严格白名单/字符串/长度/UTF-8 TEXT 容量校验；投稿者取普通用户认证身份，固定 pending，坐标、位置和审核字段为 null。
- POST /api/submissions/dishes：严格 JSON 整数 ID、DECIMAL(10,2) 价格，不接受字符串/布尔/非有限值/静默舍入；餐厅和分类必须存在且 active。仅创建 pending 投稿。
- GET /api/me/submissions：仅当前用户，支持单类型及合并分页，完整字段/null/JSON 数值/UTC Z 时间；保留审核历史和下架后的历史可见性。
- 正式 restaurant、dish、评分、收藏不受投稿写入影响；公开目录和搜索不包含投稿。
- 驳回重投创建新记录；带图重投必须重新上传。没有投稿编辑、删除、审核或正式创建接口。

使用现有同步反射模型、get_db/get_current_user、check_user、Settings、统一成功/错误/分页基础设施。复用既有 ID、名称、图片路径和金额容量类型。未修改共享认证、存储 helper 或数据库结构。

## 写入与锁顺序

初次普通用户认证是普通读取，不提前锁业务行。无图写入在现有请求 Session 中按 User → Restaurant → Category 顺序取得必要 FOR SHARE 当前读，populate_existing 重新核验身份与 active 状态。餐厅投稿不需要后两个引用锁。共享锁维持到提交，防止验证后禁用/下架先于事务结束。

带图使用 LocalStorageService.reference_lease(path,'user',user_id,purpose,session=shared_session)，显式传同一 Session，**不传 current_reference**。先取得文件锁，复用 owner/purpose/temporary/大小/SHA-256/五类数据库引用的当前读验证，再按上述顺序取得身份与关联锁，插入 pending，flush/refresh，生成完整成功数据并在 lease 内 commit。正常退出由已有存储服务归档 attached，无嵌套文件锁、第二个业务 Session、手动 discard 或 mark_upload_attached。

提交前业务异常在 lease 内 rollback，外层对 lease 进入/退出异常也保证 rollback。文件归档异常若发生在 commit 后，接口返回 500，已提交投稿保留，不谎称已回滚；相同图片再次绑定由既有五类当前读扫描拒绝 409，cleanup 验证完整性后修复 attached。无图不触发 StorageService。

普通用户、管理员令牌保持隔离；写入时重新核对数据库 user/status/role，不信任 JWT 声明替代当前状态。不接受客户端传入 user_id、坐标、状态、审核字段或额外字段；不把客户端 URL、导入路径作为合法新图片。

## 全局分页与一致性

Repository 对两张 submission 表以同一 user_id 过滤，UNION ALL 生成 type/rank/id/created_at 键集合，在数据库中完成全局 count 和 LIMIT/OFFSET。排序为 created_at DESC、restaurant 排在 dish 前、同类型 submission_id DESC。随后按类型各最多一次 IN 查询批量取完整 ORM 记录，再按全局键顺序组装；不会先独立分页再拼接，也不会逐项查询。

计数、键页和详情批次都使用同一请求 Session，在当前 MySQL 默认 REPEATABLE READ 下共享一致快照。没有中途 commit、第二连接业务读取或当前读混入 GET。常态完整合并页最多 5 条 SELECT（含认证）；超出尾页先由 count 判定，避免巨大 offset 溢出。空结果 total_pages=0，类型内 ID 可重合，唯一键为 (type,submission_id)。

GET 保留完整两种 Submission 字段和 null，外层审核状态/时间与内层一致，不关联公开目录可见性；响应 whitelist 不包含 OpenID、Token 或凭据。GET 不提交业务写入。

## 文件清单

- backend/app/api/submissions.py：三个路由与共享依赖。
- backend/app/schemas/submissions.py：请求白名单和完整响应 Schema。
- backend/app/repositories/submission_repository.py：反射模型、当前读/锁、写入、合并键分页及批量详情。
- backend/app/services/submission_service.py：事务、lease 和响应编排。
- backend/app/main.py：注册新路由。
- backend/tests/test_submissions_unit.py、test_submissions_api.py：单元和真实 MySQL/API/并发测试；既有测试保留。
- backend/README.md：使用与事务说明。
- docs/BE-06_IMPLEMENTATION_REPORT.md、BE-06_TEST_REPORT.md、BE-06_API_EXAMPLES.json、BE-06_FRONTEND_GUIDE.md。

没有新依赖、DDL、Migration、表/索引/约束变化；冻结契约未改，未修改 main/dev/backend-v1.0 分支或前端。

## 对接与未完成事项

三类发布入口的职责、无坐标餐厅表单、正式餐厅/active 分类选择、图片先上传、合并分页和重投说明见 FRONTEND_GUIDE；分享笔记为 BE-07 后续职责。本轮无审核接口。500/网络失败先查我的投稿，未提供幂等键，不能盲目重发。后续审核继承已有投稿图片须另行实现受控业务继承，不是本轮任意路径绑定能力。

真实设备、Web/小程序人工联调、部署、管理员审核和 BE-07 未实施。测试环境、实际数量见 TEST_REPORT；没有未完成的本轮代码项，未把 CI 成功等同于人工或部署验收。

## 提交和 CI 验证记录

实现提交：`d20302753d847cfdf67ba577bf3a6c914f2aa1ca`（feat(backend): implement BE-06 user submissions），在任务书提交之上增量完成。通过 GitHub Git Data API 上传原始 Git 对象，逐一核对 blob/tree/commit SHA，确认远程 parent 未变化后非强制快进；未重写既有提交或修改受保护分支。

- 本地完整：659 passed, 1 warning in 113.03s，471 基线 + 188 新增，无 skip/xfail。
- [Push CI #35](https://github.com/arsit0/campus-food-guide/actions/runs/48918942073)：success，659 passed, 1 warning in 90.05s。
- [PR CI #36](https://github.com/arsit0/campus-food-guide/actions/runs/48919324800)：success，659 passed, 1 warning in 114.64s。
- [PR #13](https://github.com/arsit0/campus-food-guide/pull/13)：目标 backend-v1.0，base 为指定 0323ea0；保持 open / unmerged。

以上 CI 是实现提交的实际记录。文档补录不改变实现逻辑；补录 HEAD 的 Push/PR CI 在 PR 描述及最终交付中另行核实，不以旧 SHA 运行代替。PR 等待负责人审查，不自动合并。
