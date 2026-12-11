# BE-08b 图片引用校验测试报告

日期：2026-12-11。实际完整结果：**448 passed, 1 warning in 61.26s (0:01:01)**，无 skip、无 xfail。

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
