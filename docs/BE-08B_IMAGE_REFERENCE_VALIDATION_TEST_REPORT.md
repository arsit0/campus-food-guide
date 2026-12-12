# BE-08b 图片引用校验测试报告

最新审查修复日期：2026-12-12。实际完整结果：**471 passed, 1 warning in 68.78s (0:01:08)**，无失败、无 skip/xfail。此前 448 项均保留并通过，新增 23 项。

## 2026-12-12：重复引用窗口回归

从 bd0443311ec3d59c9cb5a0d507894ed2193471b7 增量修复 [PR #12 指定评论](https://github.com/arsit0/campus-food-guide/pull/12#issuecomment-7618983647)。使用下述同一 Python 3.12.10 / MySQL 8.0.46 环境和 RUN_DB_INTEGRATION=1 执行完整 `python -m pytest -q --tb=short`，实际 **471 passed, 1 warning in 68.78s**。

| 新增场景 | 数量 | 实际结果 |
|---|---:|---|
| 共用五表扫描的固定字段、FOR SHARE 当前读及目标排除范围 | 5 单元 | 全部通过，只排除同一目标记录 |
| 餐厅/菜品 A 提交成功、归档失败；cleanup 前 B 绑定，A 重试及恢复 | 2 MySQL/API | B 返回 409，业务/last_used 回滚，manifest 不变；A 幂等，cleanup 正常修复 |
| 两类 PATCH × 五个业务图片字段已引用 temporary 图片 | 10 MySQL/API | 全部 409，DB/文件/manifest 不变 |
| 初读已建立陈旧快照，另一事务提交 A 引用后再绑定 B | 2 MySQL/API | 明确验证普通快照仍为 0，lease 当前读仍发现引用并拒绝 |
| 引用查询异常发生在目标业务行锁前 | 2 MySQL/API | 500，拒绝写入并回滚认证更新，不将查询失败当作未引用 |
| A 已提交但持文件锁时并发启动 B，随后注入归档失败 | 2 MySQL/API | B 等待文件锁后 409；仅 A 持有路径，无二次绑定 |

数量：阶段性审查通过的 448 + 新增 5 单元 + 18 真实 MySQL/API = 471。保留原有同一记录幂等、并发已等于目标、原事务 flush/序列化/commit 回滚、归档失败后 cleanup 恢复和全部 BE-05 回归。数据库仍为原有 15 张表，SQL 捕获无 DDL。首次专项运行的两项餐厅投稿夹具命名冲突已修正，最终完整运行覆盖并通过所有场景；未以 skip/xfail 掩盖失败。

本次 Push/PR CI 的确切新提交 SHA、日志数量和链接核实后更新在 PR #12 描述与最终交付。下面是初轮实现的历史记录，不作为本次 471 项验收替代。未进行真机、人工联调和生产部署，未开发 BE-06。

## 初轮测试记录（2026-12-11，448 项）

初轮实际完整结果：448 passed, 1 warning in 61.26s (0:01:01)，无 skip、无 xfail。

## 环境和数量

- Python 3.12.10；MySQL Community Server 8.0.46，本地端口 33362，隔离测试数据库 zhongshen_food。
- Pillow 12.3.0、python-multipart 0.0.34、FastAPI 0.166.0、Starlette 1.10.0、SQLAlchemy 2.1.10、pytest 8.4.2。
- 基线 396 项全部保留通过；本轮新增 14 项单元测试、38 项真实 MySQL/API 场景，共新增 52 项，总计 448 项。
- 原有两项全字段 PATCH 场景保留，图片改为真实上传路径，避免继续把伪造路径当作成功案例。无删除测试、跳过或 xfail。

从 backend 使用上述 Python 解释器执行：

```powershell
$env:PYTHONNOUSERSITE='1'
$env:APP_ENVIRONMENT='test'
$env:APP_DB_HOST='127.0.0.1'
$env:APP_DB_PORT='33362'
$env:RUN_DB_INTEGRATION='1'
python -m pytest tests/test_admin_management_unit.py tests/test_admin_management_api.py -q --tb=short
python -m pytest -q --tb=short
```

专项结果：**141 passed, 1 warning in 34.05s**。完整结果：**448 passed, 1 warning in 61.26s**。
数据库凭据为本地隔离测试配置；没有访问生产数据库或真实微信。图片均由测试代码生成，经真实上传 API、真实文件系统和 MySQL 校验。

## 新增覆盖

| 场景 | 数量 | 结果 |
|---|---:|---|
| 两类资源的省略、null、原路径、新路径、并发第三值、初读不存在、锁后消失规划与顺序 | 14 单元 | 通过；无图片变化不构造 StorageService 或提前 commit |
| 两类资源真实上传/附加、原导入路径及 attached 原路径保留、null 清空不删文件 | 2 集成 | DB 路径和 updated_by 正确、清单 attached |
| 两类资源 × 用途错误、其他管理员、普通用户、伪造路径、缺清单、坏清单、缺文件、大小不符、同长度 SHA-256 不符、attached 新引用、降低上限 | 22 集成 | 403 或 400；DB、manifest 和文件不变 |
| 两类资源 × 并发第三路径 / 加锁后已等于目标 | 4 集成 | 分别 409 不覆盖 / 200 正确附加；使用加锁后的数据库当前值 |
| 两类资源 × flush 后、序列化、commit 故障 | 6 集成 | 500，业务和 last_used_at 共同回滚，清单 temporary |
| 两类资源提交后清单写入故障与 cleanup 修复 | 2 集成 | 500；DB/last_used_at 已提交，cleanup 验证后修复 attached |
| 两类资源锁序、共享 Session、lease 内 commit 与并发过期 cleanup | 2 集成 | read → lease → 行锁 → commit → attached → auth 空 commit；cleanup 等待文件锁，未误删 |

单元使用轻量 spy；关键集成路径不 mock StorageService 实现。故障测试仅注入特定失败点。并发测试使用真实线程、文件锁、Session 和 MySQL；清理对象刻意设为过期，保证正确性来自 lease 保护。集成中捕获 Repository 行锁入口和同一请求 Session 的 commit，确认没有把业务更新拆到另一 Session。

## 回归与数据库边界

BE-00、BE-02、BE-03、BE-04、BE-08a、BE-08b 原六接口和 BE-05 上传/完整性/reference_lease/cleanup 全部回归。原有无图 PATCH 的共同提交与回滚测试继续通过。每个管理员 MySQL fixture 比较运行前后原有 15 张表，捕获 SQL 确认无 CREATE/ALTER/DROP；未修改任何数据库文件或执行 create_all。

唯一 warning 为已有 Starlette/httpx TestClient 弃用提示，不是业务失败，本轮未重写测试框架。

## Git、CI 和未完成事项

基线为 1e8809f233c13a08e5c1ab7ae3a0085be19f4beb，开发分支初始任务书提交为 3acc38e5ee2cca1424feae32570a0f2b9f79d609。实现提交为 `3bf3decba7652c65b983f0263b81bc7ffcb9ca69`。

| 本轮实现提交的 CI | 状态 | 实际日志 |
|---|---|---|
| [Push #28](https://github.com/arsit0/campus-food-guide/actions/runs/48713195722) | completed / success | 448 passed, 1 warning in 52.10s |
| [PR #29](https://github.com/arsit0/campus-food-guide/actions/runs/48713466404) | completed / success | 448 passed, 1 warning in 61.23s |

[PR #12](https://github.com/arsit0/campus-food-guide/pull/12) 已创建，目标 backend-v1.0，保持打开未合并。报告补录只修改文档；最终 HEAD 的 Push/PR CI 在最终交付及 PR 描述另行确认，不能用上述旧 SHA 运行代替最终 HEAD 检查。

沿用 Backend CI：Python 3.12、mysql:8.0.46、RUN_DB_INTEGRATION=1、pytest -q。未改 CI 配置。PR 目标 backend-v1.0，保持打开，不自动合并。

真实设备、Web 前端人工联调和生产部署未执行；未开发 BE-06/07、投稿或笔记审核。文件系统与数据库的非原子边界及客户端遇到 500 时先重新读取的处理方式已记入实现报告和 README。
