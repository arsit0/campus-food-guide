# BE-07 测试报告

日期：2026-12-12。第三轮整改后完整实际结果：**841 passed, 1 warning in 172.18s (0:02:52)**，第三轮基线 839 项 + 新增 2 项，无失败、无 skip/xfail。以下原实施及第二轮记录保留，第三轮详细记录见文末。

## 环境、命令与数量

- Python 3.12.10；MySQL Community Server 8.0.46，本地隔离实例端口 33362，测试库 zhongshen_food。没有访问生产库或真实微信。
- 沿用现有 FastAPI、SQLAlchemy 2、Pydantic 2、Pillow、httpx、pytest 依赖，无新增依赖。
- 基线 659 项继续通过；新增 34 单元 + 87 笔记 API/MySQL + 27 删除恢复/MySQL = 148 项；659 + 148 = 807。

从 backend 用上述解释器执行：

```powershell
$env:PYTHONNOUSERSITE='1'
$env:APP_ENVIRONMENT='test'
$env:APP_DB_HOST='127.0.0.1'
$env:APP_DB_PORT='33362'
$env:RUN_DB_INTEGRATION='1'
python -m pytest -q --tb=short
```

上述完整命令实际 807 passed / 316.98s。阶段性专项依次为：初始 Schema/API 80 passed / 25.75s；扩展发布 API 68 passed / 47.97s；删除恢复 25 passed / 25.09s；综合 BE-07 147 passed / 94.30s。之后补入 Session 必填用例和排序/隔离断言，已由最终完整 807 项覆盖，不把阶段性结果当最终总数。

基线首次运行用例本身 659 passed，但两项 BE-04 夹具收尾仍禁止任何 note 表查询，与本轮接通真实 note 收藏列表冲突。现保留餐厅/菜品操作前不得读 note 表的断言，收尾仍禁止旧路径写 note 互动表；没有删除基线用例或通过 skip/xfail 绕过问题。最终全量无收尾错误。

唯一 warning 为既有 Starlette/httpx TestClient 弃用提示，不是业务失败。本轮未重写测试框架。

## 实际覆盖

| 分组 | 验证 | 结果 |
|---|---|---|
| 请求/边界 | title/content 必填、严格类型、空白、255/TEXT 字节边界、原空格保留；0/1/9 图、10 图、重复/null/非法类型、额外字段、ID/分页越界 | 通过 |
| 可见性/隐私 | anonymous/有效/无效/过期/管理员/禁用/角色 JWT，pending/rejected/offline/deleted 不公开，A/B 私有隔离，完整字段及 null、无 OpenID/审核/收藏数量泄露 | 通过 |
| 列表 | 发布时间/ID 倒序、收藏时间排序及重复操作不重置、分页 total/空页/巨大页、全 content、作者/图片有序、RR 快照、固定查询上限无 N+1 | 通过 |
| 批量发布 | 同一文件锁全部验证后才写，owner/purpose/文件/manifest/大小/SHA-256/attached/引用/查询失败；共享 Session 必填、无排除对象、无图不构造存储 | 通过 |
| 发布故障 | 无图/带图 flush、序列化、commit 故障在锁内 rollback；第 k 张归档/完整性故障保留全部 DB 与部分清单，cleanup 修复 | 通过 |
| 当前读与并发 | 五类业务引用在陈旧快照下仍拒绝；发布用户状态变化拒绝；过期 cleanup 等待文件锁不误删，同图并发归档失败窗口仍阻止第二绑定 | 通过 |
| 互动 | 点赞/收藏/取消幂等、多人隔离和公开赞数，初始 RR 快照过旧仍返回当前计数，不可见目标 404；注入写/commit 故障无部分关系 | 通过 |
| 逻辑删除 | 本人四状态、他人/不存在/重复；保留主体与审核记录，图片/赞/收藏关系原子清空；无编辑/我点赞列表 | 通过 |
| 删除提交前 | 任务写入、flush、commit 失败保留有效 DB/文件；残留任务 dry-run 不变，apply 核实后取消不删有效图 | 通过 |
| 删除提交后 | 模拟进程中断保留任务；图片/manifest/任务文件删除失败、部分成功、已缺失路径幂等重试；逻辑成功不声称磁盘即刻清空 | 通过 |
| 删除 fail closed | 损坏 JSON/版本/owner/缺 note/错误路径、跨表引用、DB 当前读查询失败、任务目录不可读；保留任务和受保护文件并非零退出 | 通过 |
| 删除竞争 | 点赞/收藏先提交后删除，删除先锁后互动重查，均无孤儿；temporary 归档失败图的待删除任务阻止并发再绑定 | 通过 |
| CLI 与旧模块 | 默认 dry-run 无任务/图片/manifest/DB 变化，--apply 可重试，旧无任务统计兼容；原评分、餐厅/菜品收藏、上传、投稿、管理员认证/管理全回归 | 通过 |
| 数据库边界 | 隔离 fixture 逐项验证 MySQL 8.0.46、前后原有 15 表、运行 SQL 无 CREATE/ALTER/DROP；无 Migration 或 create_all | 通过 |

关键集成用例使用真实 MySQL、真实合成 JWT、真实上传 API 和本地文件系统，图片由 Pillow 生成。spy/故障注入只用于观察顺序或引入明确错误，不用 mock 替代数据库/存储实现。审核状态仅由隔离 fixture 构造，没有提前实现审核 API。

## 交付与未完成事项

基线 51913a62b71efcf4ceb772e7507255bdcfc38d42，起始任务书提交 ab530c858b94793635cdae67c9aceb65f8163d19。当前实现最终提交、Push CI、PR CI 的精确运行链接与日志数量以 PR 描述和最终交付核实，不使用旧 659 项 CI 代替本轮验收。沿用现有 Python 3.12/mysql:8.0.46/RUN_DB_INTEGRATION=1/pytest -q 工作流。

真实设备、人工联调、生产部署未执行；管理员审核不在本轮范围。公开 UUID URL 可由持有者访问，逻辑删除后磁盘失败可暂时残留，恢复依赖持久任务、备份与 cleanup --apply。文件系统与 MySQL 不具备共同原子事务，不声称不存在该边界。PR 目标 backend-v1.0，保持打开、不合并。

## 第二轮整改专项（2026-12-12）

整改起点：98fd01c0c4d7f004f6ad6e93ce67509759304609，分支 backend/be-07-community-notes；原有 807 项测试不删除、不跳过。本轮新增 32 项：test_note_deletions.py 增加 18 项真实 MySQL/文件测试，test_storage_durability.py 增加 14 项单元测试，实际总数 839 项。

专项实际命令（同上述环境变量、同 Python 3.12.10/MySQL 8.0.46）：

```powershell
python -m pytest tests/test_storage_durability.py tests/test_note_deletions.py -q --tb=short
```

实际结果：**59 passed, 1 warning in 22.71s**（原删除测试 27 + 新删除测试 18 + 新持久化测试 14）。

| 新增覆盖 | 验证结果 |
|---|---|
| temporary/attached 两状态正确所有权 | 允许删除；清除图片、清单、任务 |
| owner_id、owner_type、purpose、image_path、status、owner_id 类型、MIME 错误 | dry-run/apply 均报错，文件与任务不变 |
| 损坏 JSON、空对象、数组清单 | 保守拒绝删除，保留图片与任务 |
| 缺清单/仅缺图片/图片清单均缺失 | 有图片无清单拒绝；有效清单可清理；两者缺失幂等完成 |
| A 任务注入 B 真实上传路径 | A 安全路径删除；B 图片与 manifest 字节完全不变；错误退出并保留任务；修复任务后重试完成且 B 文件继续不变 |
| 两图部分成功与清单修复重试 | 第一张安全删除；第二张归属错误保留；恢复后幂等完成 |
| 删除任务已替换但目录同步失败 | DB 删除不提交，有效图片/关系保留；任务可由 cleanup 安全取消 |
| 原子写入顺序 | 文件 fsync -> replace -> 目标目录同步；不同目录时再同步 staging |
| POSIX 目录操作/同步异常 | 正确打开、fsync、关闭；异常也关闭描述符 |
| Windows 策略 | 不打开目录；正常上传仍执行两次文件 fsync，清单/图片成功写入 |
| 文件 fsync/跨文件系统 replace 失败 | 保留旧目标、清理临时文件，无非原子复制 |
| 替换后目标目录/staging 同步失败 | 抛出明确异常，保留新目标 |
| 图片/清单替换后同步失败 | 保留恢复元数据；已写入图片不被错误删除；清单更新不回滚 |
| 新建目录/本机目录同步 | 验证新目录与父目录同步顺序；按实际平台执行而非 skip |

完整本地回归使用文首环境变量执行 python -m pytest -q --tb=short，实际 **839 passed, 1 warning in 176.36s (0:02:56)**；原有 807 项与新增 32 项全部通过，无 skip/xfail。真实 MySQL 8.0.46 的表集合前后保持原有 15 张，既有 DDL 语句捕获断言通过，Git 中数据库/Migration/冻结契约无变化。唯一 warning 仍为原有 Starlette/httpx 弃用提示。

Push/PR CI 的最终 SHA、运行链接和日志数量将在运行完成后记入 PR #14 第二轮整改记录，避免将旧 807 项 CI 当成本轮结果。平台保证边界详见实现报告：Windows 不承诺目录掉电持久化，POSIX 依赖底层兑现 fsync；没有真实掉电试验。

## 第三轮局部整改测试（2026-12-12）

起点 db3459757156dcc403ad3c3a7f03a1d3481c19e0；原有 839 项保留，新增 2 项参数化目录重试回归，实际总数 841 项。不改测试框架、不增加 skip/xfail。

专项命令：python -m pytest tests/test_storage_durability.py -q --tb=short。实际结果：**16 passed in 1.09s**（14 原有 + 2 新增）。

新增用例 test_directory_retry_resyncs_existing_ancestors_before_atomic_write 分别在 year.parent 和 month.parent 同步时注入 OSError，验证异常确实上抛，以及失败后已创建的目录仍存在。随后恢复正常同步、使用新实例重试，spy 委托真实平台 sync_directory，检查 year.parent 再次同步、祖先先于子目录、month 成功存在。两个场景分别覆盖 missing 非空和目录全部已存在，原 missing-only 实现均不能满足 root 被重新同步的断言。最后真实写入、fsync、replace 并观察目标和 staging 同步顺序，验证写入内容。Windows 目录同步策略仍不执行不支持的打开操作；Linux CI 使用真实目录 fsync。

原有目录创建顺序测试保留，增加已有祖先链同步前缀的精确断言；原创建顺序仍保持。原 POSIX 描述符关闭/异常测试、Windows 正常上传、替换前/后故障及所有原子写入测试继续通过。

完整本地回归使用文首命令与环境变量，Python 3.12.10 + 真实 MySQL 8.0.46，实际 **841 passed, 1 warning in 172.18s (0:02:52)**。原有 839 项与新增 2 项全部通过，无 skip/xfail；原表集合前后不变及无 DDL 断言通过。唯一 warning 为既有 Starlette/httpx 弃用提示。

Push/PR CI 的准确最终提交、运行链接与日志数量在 PR #14 第三轮整改记录核实，不使用旧运行代替。Windows 不承诺严格目录项掉电持久化；没有执行真实掉电实验。
