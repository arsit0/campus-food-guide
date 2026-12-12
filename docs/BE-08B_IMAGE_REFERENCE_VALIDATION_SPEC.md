# BE-08b 补充任务：管理员餐厅/菜品图片引用校验

状态：开发任务书；仅规定实施要求，不代表代码已实现或验收。
基线日期：2026-12-11。

## 1. 任务目标

在现有 BE-08b 第一阶段的管理员正式餐厅、菜品 PATCH 接口中，接入 BE-05 的图片上传所有权、用途和完整性校验。

涉及接口（路径和字段保持不变）：

- PATCH `/api/admin/restaurants/{restaurant_id}`：`cover_image_path`
- PATCH `/api/admin/dishes/{dish_id}`：`image_path`

管理员只能把自己通过 BE-05 管理员身份上传、用途正确、文件完整且仍处于 temporary 状态的图片，设置为对应正式餐厅或菜品的图片。成功提交数据库记录后，图片 manifest 才能变成 attached。

本任务是 BE-08b 的安全补充，不新增 API，不改变产品功能，不新增数据库结构。

## 2. Git 基线与约束

- 仓库：`arsit0/campus-food-guide`
- 开发分支：`backend/be-08b-image-reference-validation`
- 起始基线：`backend-v1.0` 当前提交 `1e8809f233c13a08e5c1ab7ae3a0085be19f4beb`
- 当前集成分支已包含 BE-05（PR #11）和 BE-08b 第一阶段（PR #10）。
- 先检查分支、HEAD、工作区；必须从指定基线开始，不覆盖任何未提交或已推送改动。
- 不修改 `main`、`dev`、`backend-v1.0`。
- 不修改或重写 PR #10、PR #11。
- 完成后推送本分支并创建 PR，目标 `backend-v1.0`；PR 保持打开等待审查，不自动合并。

## 3. 必须阅读的现有实现

1. `docs/API_CONTRACT_V1.0.md` 第 8、9 节。
2. `docs/BE-05_IMPLEMENTATION_SPEC.md`，特别是第 4、7 节。
3. `backend/app/api/admin_management.py`
4. `backend/app/services/admin_management_service.py`
5. `backend/app/repositories/admin_management_repository.py`
6. `backend/app/services/storage_service.py`
7. `backend/app/api/uploads.py`
8. `backend/app/core/admin_security.py` 和 `backend/app/db/session.py`
9. `backend/tests/test_admin_management_api.py`、BE-05 上传测试及现有测试 fixture。

以当前代码为准；如果任务书与实际代码不一致，暂停并报告，不得自行修改冻结契约。

## 4. 图片引用规则

### 4.1 餐厅封面

当 PATCH 请求包含非 null 的 `cover_image_path`，且其值与数据库当前餐厅记录的路径不同，必须验证：

- manifest 存在且格式有效；
- `owner_type == "admin"`；
- `owner_id == 当前登录管理员 user_id`；
- `purpose == "restaurant_cover"`；
- manifest 状态为 `temporary`；
- 图片文件存在，大小与 manifest 一致，SHA-256 一致，并满足 BE-05 当前配置上限。

校验必须使用 BE-05 的 `LocalStorageService.reference_lease(image_path, owner_type, owner_id, purpose)`，不能自行重写 manifest 解析或文件哈希校验。

### 4.2 菜品图片

当 PATCH 请求包含非 null 的 `image_path`，且其值与数据库当前菜品记录的路径不同，必须执行同样校验，但用途必须为 `dish_image`。

### 4.3 省略、清空和原路径

必须保持现有 PATCH 语义：

- 字段省略：不修改图片路径，不做图片引用校验。
- 显式传入 `null`：允许清空图片路径；不需要 manifest，不删除磁盘文件。
- 显式传入与该记录当前路径完全相同的路径：作为无变化处理；允许旧导入图片路径和已 attached 路径继续保留，不要求其具有 BE-05 manifest。
- 显式传入新的非 null 路径：必须通过上述管理员所有权、用途和文件完整性校验。
- 任意伪造路径、manifest 缺失/损坏、图片文件缺失/损坏：拒绝更新，数据库原记录不变。
- 其他管理员上传的图片、普通用户上传的图片、用途不匹配的图片：拒绝引用，返回 403 FORBIDDEN。
- 不允许把 restaurant_cover 用作菜品图，或把 dish_image 用作餐厅封面。

不得仅通过检查路径前缀或字符串格式判断图片归属。

## 5. 事务、文件锁与并发要求（重点）

BE-05 的 `reference_lease()` 文档明确要求：先取得文件锁，再取得数据库业务记录锁；数据库提交必须发生在 lease 上下文内部。遵循这一顺序，避免 cleanup 与图片引用并发时产生竞态。

### 5.1 新图片路径的正确顺序

对新的非 null 图片路径：

1. 先读取当前记录的图片路径（普通读取，不加行锁），确认目标记录存在，并保存当前路径值。
2. 进入 `storage.reference_lease(...)`，取得文件锁并校验 owner、purpose、temporary 状态和文件完整性。
3. 进入 lease 后，才通过 Repository 对目标餐厅/菜品执行 `SELECT ... FOR UPDATE`。
4. 检查记录仍存在，应用 PATCH，执行现有 flush/refresh 和响应序列化。
5. 在 lease 上下文退出前，显式调用同一个 SQLAlchemy Session 的 `commit()`。
6. lease 正常退出后，BE-05 将 manifest 原子更新为 `attached`。
7. 路由返回；现有 `get_current_admin` 依赖后续的 commit 应保持安全（空事务/无未提交业务变更），不得另建 Session。

必须使用当前请求中与 `get_current_admin` 共享的 Session。禁止创建第二个 Session 或独立连接提交业务数据。

### 5.2 为什么需要 lease 覆盖 commit

如果只调用 `validate_upload_reference()`，随后释放文件锁，再更新数据库，cleanup 可能在两步之间删除仍处于 temporary 的图片。

如果先锁数据库行，再获取文件 lease，则会违反 BE-05 规定的锁顺序，存在死锁风险。

因此新图片路径必须用 `reference_lease()` 包住数据库行锁、flush 和 commit。

### 5.3 无图片变更时

字段省略、显式 null、或提交的路径与当前路径相同，不需要持有文件 lease。保持现有管理员认证事务行为，不为普通资料修改引入不必要的提前 commit。

对于“路径与初次读取值相同”但加行锁后发现记录已被其他请求改成第三个值的并发情况，返回 409 `CONFLICT`，不得在持有数据库行锁时再尝试取得文件锁。若加锁后记录已等于本次请求的目标路径，可按幂等无变化处理。

### 5.4 失败和崩溃行为

- manifest 校验失败：不修改数据库。
- flush/序列化/commit 失败：回滚同一个 Session；lease 不得将 manifest 标记为 attached。
- commit 成功但 manifest 更新失败/进程崩溃：数据库可能已引用图片，manifest 保持 temporary；BE-05 cleanup 应根据数据库引用和文件完整性修复为 attached。
- 不得吞掉异常并返回成功。
- 不得在 lease 外手动调用 `mark_upload_attached()`，也不得嵌套调用会再次获取同一文件锁的 StorageService 方法。

## 6. 实现边界

允许修改：

- `backend/app/api/admin_management.py`
- `backend/app/services/admin_management_service.py`
- 如确有必要，增加轻量 StorageService dependency/provider；不得复制 BE-05 逻辑。
- `backend/tests/test_admin_management_api.py`
- `backend/tests/test_admin_management_unit.py`
- 必要的后端 README 或本任务报告。

禁止：

- 修改 `docs/API_CONTRACT_V1.0.md` 的接口、字段、响应或认证规则。
- 修改 `database/schema_v1.0.sql`、任何 Migration、表、索引、约束。
- 修改 BE-05 上传接口、StorageService 的通用行为，除非发现确实阻止本任务且先报告原因。
- 修改普通用户 API、小程序或 Web 前端。
- 提前开发 BE-06、BE-07 或管理员投稿/笔记审核。
- 修改 `main`、`dev`、`backend-v1.0`。

## 7. 必须新增/调整的测试

使用真实 MySQL 8.0.46 集成测试及合成图片；不能只 Mock StorageService 来替代关键集成路径。

至少覆盖：

1. 管理员上传 `restaurant_cover` 后，成功 PATCH 餐厅封面；DB 路径更新，manifest 变为 attached。
2. 管理员上传 `dish_image` 后，成功 PATCH 菜品图片；DB 路径更新，manifest 变为 attached。
3. 餐厅使用 `dish_image`、菜品使用 `restaurant_cover`：403，DB 不变，manifest 仍 temporary。
4. 管理员 A 上传、管理员 B 引用：403，DB 不变，manifest 仍 temporary。
5. 普通用户上传的图片被管理员引用：403，DB 不变。
6. 伪造路径、manifest 缺失、manifest 内容错误：拒绝，DB 不变。
7. 图片文件缺失、大小不匹配、SHA-256 不匹配：拒绝，DB 不变，manifest 不变。
8. 字段省略时不触发 StorageService，不改变图片路径。
9. 显式 null 可以清空图片路径，不删除磁盘文件。
10. 提交与当前路径相同的旧导入路径或已 attached 路径可幂等成功，不要求 manifest。
11. 业务 flush 或 commit 故障时，DB 更新回滚，上传图片仍为 temporary；管理员会话 last_used 与业务更新保持同一事务语义。
12. commit 成功但 manifest 归档步骤故障时，接口不得报告成功；随后 cleanup 能基于数据库引用和完整性修复 manifest。
13. 并发/锁顺序测试：新的图片 lease 先于数据库目标行锁；无嵌套文件锁，不引入死锁。
14. 原有 BE-08b 六个接口全部回归。
15. BE-05 原有图片上传、reference_lease、完整性校验和 cleanup 测试全部回归。
16. 数据库仍为 15 张表，无 DDL/Migration。
17. 原集成分支的 396 项测试全部通过，不允许 skip 或 xfail 掩盖失败。

测试可通过真实 `POST /api/uploads/images` 创建图片，再将返回的 `image_path` 交给管理 PATCH；测试代码生成小型 PNG/JPEG，不提交真实图片。

## 8. 交付物与验收

交付：

- 管理餐厅/菜品 PATCH 图片引用校验。
- 更新的单元测试和 MySQL 集成测试。
- `docs/BE-08B_IMAGE_REFERENCE_VALIDATION_REPORT.md`
- `docs/BE-08B_IMAGE_REFERENCE_VALIDATION_TEST_REPORT.md`
- 简短的前端对接说明（如无 API 变化，明确现有接口不变）。

验收：

- Python 3.12 + MySQL 8.0.46。
- 基线 396 项全部回归通过，新增测试通过，无 skip/xfail。
- Push CI、PR CI 成功。
- 无 DDL、无 Migration、无契约变化。
- PR 目标为 `backend-v1.0`，保持打开等待负责人审查，不自动合并。

报告必须如实写明：提交 SHA、测试命令和数量、CI 链接、文件修改清单、事务与锁顺序说明、失败恢复行为、未完成事项。不得将尚未进行的人工联调或部署写成完成。
