# BE-08b 管理员图片引用校验实现报告

日期：2026-12-11。分支：backend/be-08b-image-reference-validation。
指定集成基线：1e8809f233c13a08e5c1ab7ae3a0085be19f4beb；开始时 HEAD 为其上的任务书提交 3acc38e5ee2cca1424feae32570a0f2b9f79d609，工作区干净。保留全部原有提交，未重置分支。

## 实现范围

仅扩展 PATCH /api/admin/restaurants/{restaurant_id} 的 cover_image_path 和 PATCH /api/admin/dishes/{dish_id} 的 image_path 校验。复用现有 get_current_admin、get_db 同步 Session 和 BE-05 LocalStorageService.reference_lease，不复制 manifest、哈希或认证逻辑。通过轻量 storage_factory 延迟构造服务，普通资料修改和无图片变化时不访问 StorageService。

新非 null 图片路径要求 owner_type=admin、owner_id=当前管理员、正确 purpose、temporary 清单、文件存在且大小/SHA-256/当前上限均通过 BE-05 校验。用途分别是 restaurant_cover 和 dish_image。归属或用途错误返回 403 FORBIDDEN；伪造路径、清单/文件缺失或损坏、附加状态不合法等返回 400 VALIDATION_ERROR。错误沿用统一响应，不暴露绝对路径或认证秘密。

字段省略不改图；null 清空 DB 路径但不删除磁盘文件；显式同一当前路径允许保留旧导入或 attached 图片，不要求其具有有效清单。所有修改继续由当前管理员写 updated_by。

## 锁与事务

新图片顺序：管理员身份/会话校验 → 普通读取目标当前路径并保存值 → reference_lease 取得文件锁与校验 → Repository SELECT FOR UPDATE（populate_existing）获取最新业务行 → 检查引用并应用 PATCH → flush / refresh → 响应序列化 → 同一个 Session.commit（仍在 lease 内）→ lease 完整性复查和原子归档 → 路由返回 → 认证依赖执行安全的空事务 commit。

文件锁先于餐厅/菜品及外键引用业务行锁；既有管理员身份锁先取得并保持到共同业务提交。未另建 Session，不在 lease 外归档，不嵌套调用文件锁服务。省略、null 和原路径继续使用原认证依赖的提交生命周期，不提前 commit。

初次读取与请求路径相同时，之后加行锁读到第三个路径则返回 409 CONFLICT，不在已有行锁下尝试取得文件锁。新图片加锁后记录已等于目标路径时，可按幂等更新完成；目标消失返回 404。

## 失败恢复

- 校验失败不改业务记录；现有认证依赖回滚同一事务。
- flush、序列化、commit 故障通过现有 get_current_admin 回滚共享 Session；业务修改及管理员会话 last_used_at 均不提交，lease 不归档。
- commit 成功后清单写入失败：接口返回 500，不声称数据库回滚；DB 和 last_used_at 已共同提交，manifest 保持 temporary。现有 cleanup 验证数据库引用与文件完整性后修复 attached，完整性失败则保留并报错。
- 文件系统与 MySQL 不具备共同原子事务；上述恢复行为保留这一实际边界。

## 前端对接

现有接口、请求/响应字段及认证方式不变。管理员先 POST /api/uploads/images，用 restaurant_cover 或 dish_image 上传，再将返回的相对 image_path 放入对应 PATCH。必须同一管理员上传；不能用 url 代替路径，不能引用普通用户或其他管理员的图片。

保持原图时省略字段或提交当前路径；清空用 null。409 后重新读取。500/网络中断后先 GET 检查当前图片是否已更新，再决定重试，因为数据库可能已提交；已附加图片不能作为另一记录的新图片复用。无新增前端代码；真机、Web 人工联调和生产部署未执行。

## 修改文件

- backend/app/api/admin_management.py：注入当前 Settings 和延迟 StorageService factory。
- backend/app/services/admin_management_service.py：统一两类 PATCH 的 lease / 行锁 / commit 编排和并发冲突检查。
- backend/tests/test_admin_management_unit.py：新增图片字段规划、锁序、提交和目标消失单元测试。
- backend/tests/test_admin_management_api.py：真实上传、真实 MySQL、权限/完整性/事务故障/并发清理测试；原全字段测试改用有效上传图片，保留原场景。
- backend/README.md：例外事务规则、对接与恢复说明。
- 本报告和 docs/BE-08B_IMAGE_REFERENCE_VALIDATION_TEST_REPORT.md。

未修改 Repository、BE-05 通用存储行为、API 契约、数据库结构/Migration、普通用户 API 或前端；未开发 BE-06/07 或审核模块。PR #10/#11 不操作，不合并任何 PR。

## 提交与 CI 记录

实现提交：`3bf3decba7652c65b983f0263b81bc7ffcb9ca69`（fix(admin): validate image references within storage lease）。原生 Git HTTPS 传输异常后，通过 GitHub Git Data API 上传完全相同的 blobs/tree/commit，逐一核对 SHA，并确认分支仍在原 parent 后才非强制快进；没有重写提交或更改作者/父节点。文档补录提交同样不改变实现逻辑。

- [Push CI #28](https://github.com/arsit0/campus-food-guide/actions/runs/48713195722)：success，448 passed, 1 warning in 52.10s。
- [PR CI #29](https://github.com/arsit0/campus-food-guide/actions/runs/48713466404)：success，448 passed, 1 warning in 61.23s。
- [PR #12](https://github.com/arsit0/campus-food-guide/pull/12)：目标 backend-v1.0，创建时 base 为指定 1e8809f，保持 open / unmerged。

以上链接对应实现提交的已验证运行；最终文档补录 HEAD 的 Push/PR CI 另在 PR 描述及最终交付中核实。完整本地测试为 448 passed（基线 396 + 新增 52），见测试报告。无未完成的本轮代码项；人工联调和部署未执行，不声称完成。
