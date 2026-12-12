# BE-06 测试报告

日期：2026-12-12。完整实际结果：**659 passed, 1 warning in 113.03s (0:01:53)**。无失败、无 skip/xfail。

## 环境与数量

- Python 3.12.10；MySQL Community Server 8.0.46，端口 33362，隔离测试 zhongshen_food；不连接生产库或真实微信。
- Pillow 12.3.0、python-multipart 0.0.34、FastAPI 0.166.0、Starlette 1.10.0、SQLAlchemy 2.1.10、pytest 8.4.2，沿用现有依赖。
- 集成基线 0323ea06f394b2c3362f702b4aa6b7724fcc0ed8，任务书起点 4e6964389d2dbc1d51ef56f73e81ceaef85b72e6，471 项基线原测试文件均未改动，完整保留有效覆盖。
- 新增 67 项 Schema/序列化单元测试、121 项真实 MySQL/API 场景，共 188 项；471 + 188 = 659。

从 backend 使用上述解释器执行：

```powershell
$env:PYTHONNOUSERSITE='1'
$env:APP_ENVIRONMENT='test'
$env:APP_DB_HOST='127.0.0.1'
$env:APP_DB_PORT='33362'
$env:RUN_DB_INTEGRATION='1'
python -m pytest -q --tb=short
```

该完整命令实测 659 passed / 113.03s。开发过程中 BE-06 阶段性单元/API 专项为 181 passed / 51.16s；后续真实并发与身份竞态选集为 15 passed / 9.09s（106 deselected，属于限定选集，不是最终完整验收）。最终完整命令包含后来新增的全部测试，没有筛选、skip 或 xfail。

## 覆盖与实际结果

| 分组 | 验证 | 结果 |
|---|---|---|
| 请求 Schema | 必填/空白/长度/类型、TEXT 字节容量、64/32 位 ID、price 布尔/字符串/负数/非有限/超范围/精度、所有额外字段 | 通过 |
| 三个 API | 两类 POST 无图/带图/null/边界合法值，GET 全量字段、时间数值/null、外层与内层一致 | 通过 |
| 身份 | 未登录、伪造/过期 JWT、管理员 Token、禁用/角色改变；user_id/状态/坐标/审核注入；A/B 用户隔离 | 通过 |
| 当前读 | 初始认证后用户禁用/角色改变；餐厅或分类在 RR 快照建立后下架，FOR SHARE 仍拒绝；锁维持到 commit | 通过 |
| 正式数据 | 只写 pending，审核字段/餐厅坐标为空；不修改正式表、评分或收藏；目录/搜索不出现投稿 | 通过 |
| 全局分页 | 同秒同 ID、restaurant 优先和同类型 ID 降序、交错跨页、单类型、空页、超大页码、非法查询 | 通过 |
| 历史与隐私 | approved/rejected、审核备注、关联正式数据下架仍可见；无他人投稿、OpenID、凭据或 Token | 通过 |
| 快照/批量 | 计数/键页后另一事务插入和改审核信息，返回仍为同一旧快照；合并页 SELECT 上限 5（含认证），无 N+1 | 通过 |
| 驳回重投 | 新 ID/pending，旧审核和旧图不变；旧 attached 图不可复用，新上传图可提交 | 通过 |
| 图片 | 其他用户/管理员、用途错误、URL/伪造路径、缺失/损坏 manifest/文件、大小/SHA-256 不符、attached/当前上限 | 通过 |
| 五类引用 | 显式传共享 Session、不传 current_reference；五类业务引用在陈旧快照下依然由当前读阻止 | 通过 |
| 事务故障 | 无图/带图 × 两类 × flush 后/序列化/commit 异常；lease 内先 rollback，不插入或归档 | 通过 |
| 提交后失败 | DB 保留 pending，temporary 图再次绑定 409；查询我的投稿可见；cleanup 验证后修复 attached | 通过 |
| 真实并发 | 过期 cleanup 等待文件锁不误删；用户/餐厅/分类禁用写入等待共享锁至提交；同图竞争且 A 归档失败，B 仍 409 | 通过 |
| 失败关闭 | 五类引用扫描真实 SQL 查询失败，500 无 SQL/秘密泄漏，拒绝写入 | 通过 |
| 数据库边界 | 既有 MySQL fixture 验证前后 15 张表、SQL 捕获无 CREATE/ALTER/DROP；未执行 create_all | 通过 |
| 全量回归 | BE-00/02/03/04/05/08a/08b 全部 471 项 | 通过 |

新测试复用现有管理员/管理对象隔离 fixture，并创建两个合成普通用户；全部待测 API 使用真实 JWT、数据库与文件系统。图片由 Pillow 生成。Mock/spy 仅观察锁序、注入明确故障点和并发边界，不替代必须执行的 MySQL 或 StorageService 行为。审核历史通过 fixture 直接构造，没有新增审核 API。

唯一 warning 为既有 Starlette/httpx TestClient 弃用提示。本轮没有为了消除提示重写测试框架。

## CI、提交与未完成事项

沿用现有 Backend CI：Python 3.12、mysql:8.0.46、RUN_DB_INTEGRATION=1、pytest -q，未更改 CI 配置。实现提交为 `d20302753d847cfdf67ba577bf3a6c914f2aa1ca`，已核实如下实际运行：

| CI | 状态 | 实际日志 |
|---|---|---|
| [Push #35](https://github.com/arsit0/campus-food-guide/actions/runs/48918942073) | completed / success | 659 passed, 1 warning in 90.05s |
| [PR #36](https://github.com/arsit0/campus-food-guide/actions/runs/48919324800) | completed / success | 659 passed, 1 warning in 114.64s |

[PR #13](https://github.com/arsit0/campus-food-guide/pull/13) 已创建，目标 backend-v1.0，保持 open / unmerged。文档补录 HEAD 的 Push/PR CI 在 PR 描述和最终交付中另行验证，不将上述实现 SHA 或旧 471 项 CI 作为最终 HEAD 验收。

PR 目标 backend-v1.0，保持打开，不自动合并。真实设备、Web/小程序人工联调和部署未执行；管理员审核、BE-07 不在本次范围，未实现。文件系统与 DB 非原子、没有幂等键等实际限制已写入实现报告和前端说明。
