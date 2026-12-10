# BE-08a 管理员认证实现报告

日期：2026-12-10。开发分支 backend/be-08a-admin-auth；目标 backend-v1.0。

## 基线与确认记录

开始时工作区干净，远程最新 backend-v1.0 为 e0f1c51ff713103b536a13552ae321d01648295c
（BE-04 PR #8 合并后），是本功能分支的祖先；分支已有 2479dcb 管理员认证规格提交。

负责人已确认：登录 API、初始化 CLI 和测试统一采用 Migration 004 完整用户名正则
`^[a-z0-9][a-z0-9._-]{2,31}$`，首字符小写字母或数字，总长3～32，不转小写、不 trim。
这是对现有契约与数据库约束的兼容性解释，未修改 API_CONTRACT_V1.0 或 Migration 004。

## 实现

实现 POST /api/admin/auth/login、POST /api/admin/auth/logout、GET /api/admin/me，
以及 python -m app.cli.create_admin。没有管理业务、公开注册、重置密码、refresh 或上传接口。

- 使用 argon2-cffi，Argon2id memory_cost=65536 KiB、time_cost=3、parallelism=1，随机盐、PHC存储。
- 未知用户名执行固定无账户 dummy PHC verify；用户名不存在、错误密码、锁定、禁用、角色错误统一401 AUTH_INVALID。
- 登录按管理员身份行加排他锁，防止并发失败计数丢失；连续5次失败锁15分钟，到期在下一次验证前重置，成功清零。
- secrets.token_urlsafe(32) 生成32字节安全随机数，adm_前缀、无padding；数据库只保存SHA-256的32字节摘要。
- 会话有效期28800秒，UTC；成功认证更新last_used_at，logout仅写当前会话revoked_at，不删除历史。
- 实时核验app_user.role/status和admin_credential.status，发现禁用/失去角色时持锁撤销全部未撤销会话并提交后返回错误；重新启用不会恢复旧token。
- 统一锁顺序：先管理员身份，再会话；认证依赖持锁贯穿端点执行，退出与后续认证串行化，避免撤销后仍用旧快照成功。
- 可复用get_current_admin；以function scope在发送成功响应前提交，提交失败回滚并返回统一500。
- 普通用户JWT与管理不透明token分开验证；复用BE-03错误辅助函数及BE-00 Session/反射机制，不改微信/JWT流程。
- CLI交互username和两次getpass，禁止参数或环境变量传密码；无回显能力时拒绝getpass fallback；两表同事务创建，重复用户名回滚不留孤立app_user。
- 公开响应字段白名单；扩展裸adm_ token、PHC/password_hash日志脱敏，SQL继续隐藏绑定参数。

数据库只读写既有app_user/admin_credential/admin_session，没有表/约束/Migration变更、ORM DDL或默认账户。
新增argon2-cffi>=23.1,<26；FastAPI最低版本升至0.121.1以使用function scope。
依据：[FastAPI官方依赖生命周期说明](https://fastapi.tiangolo.com/advanced/advanced-dependencies/)。
原CI按requirements自动安装，无需更改工作流。

## 文件清单

| 文件 | 内容 |
|---|---|
| backend/app/api/admin_auth.py | 三个管理员认证接口 |
| backend/app/core/admin_security.py | Argon2id、dummy、Token摘要与管理员依赖 |
| backend/app/schemas/admin_auth.py | 登录和CLI共享严格校验 |
| backend/app/repositories/admin_auth_repository.py | 既有反射模型、UTC、身份/会话锁与撤销 |
| backend/app/services/admin_auth_service.py | 登录锁定、认证、logout、批量撤销、初始化事务 |
| backend/app/cli/__init__.py | CLI包 |
| backend/app/cli/create_admin.py | 无回显交互命令 |
| backend/app/db/models.py | 缓存共用反射模型集 |
| backend/app/core/logging_config.py | 管理Token/PHC脱敏 |
| backend/app/main.py | 注册管理员router |
| backend/requirements.txt | argon2-cffi与function scope所需FastAPI版本 |
| backend/README.md | 管理认证及开发依赖约定 |
| backend/tests/test_admin_auth_unit.py | 参数、哈希、Token、CLI安全边界 |
| backend/tests/test_admin_auth_api.py | MySQL认证、并发、撤销、CLI与隔离测试 |
| docs/BE-08A_IMPLEMENTATION_REPORT.md | 本报告 |
| docs/BE-08A_TEST_REPORT.md | 测试证据 |
| docs/BE-08A_CLI_GUIDE.md | 运维使用说明 |
| docs/BE-08A_API_EXAMPLES.json | 实际合成数据请求响应，敏感值已遮蔽 |

## 后续复用及边界

后续管理员端点使用Depends(get_current_admin, scope='function')，与get_db共用Session，不能提前commit释放锁。
revoke_all_admin_sessions(user_id)服务可供后续账号禁用运维调用，当前没有新增公开禁用API。
外部运维直接修改数据库状态时，在请求检测到禁用时撤销；正式禁用流程应调用该撤销方法。
真实管理员初始化/生产部署未执行；本轮测试仅用合成管理员，未启动BE-08b或BE-05上传API。
