# BE-08a 测试报告

日期：2026-12-10。

## 环境和命令

Python 3.12.10，MySQL Community Server 8.0.46，pytest 8.4.2，argon2-cffi 25.1.0。
使用任务内隔离MySQL实例127.0.0.1:33362，既有15表，未连接已有3306业务库。
未运行新Migration；原CI继续从隔离空库安装既有schema/002/003/004。

backend目录执行：

```powershell
$env:PYTHONNOUSERSITE='1'
$env:APP_DB_PORT='33362'
$env:APP_ENVIRONMENT='test'
$env:APP_WECHAT_MOCK_LOGIN_ENABLED='false'
$env:APP_USER_JWT_SECRET='local-test-only-synthetic-secret-at-least-32-bytes'
$env:RUN_DB_INTEGRATION='1'
python -m pytest -q
```

## 实际结果

```text
205 passed, 1 warning in 13.07s
```

无失败、无跳过。原BE-00/02/03/04全部157项通过，BE-08a新增48项。
唯一warning是既有Starlette TestClient/httpx弃用提示。

## 覆盖

| 范围 | 证据 |
|---|---|
| 用户名/密码 | 负责人确认的完整正则；首字符、3/32边界、大小写/空白不转换、换行/非ASCII拒绝；密码12/128边界、严格字符串、不trim、额外身份字段拒绝 |
| 哈希 | Argon2id类型及65536/3/1参数；随机盐、正确/错误密码、dummy及非法PHC |
| 登录 | 正确响应字段、未知用户名与错误密码同状态/错误码/消息；dummy确实调用；禁用用户/凭据与错误角色统一401 |
| 锁定 | 5次失败锁15分钟、正确密码不能绕过锁、过期后失败计数从1重新开始、成功清零；5个独立请求并发失败最终计数5且锁定 |
| Token | 32字节随机值、adm_前缀、唯一性、SHA-256摘要存储、8小时过期、UTC响应；未知/截断/过期/已撤销拒绝 |
| 会话 | me更新last_used_at；logout仅撤销当前会话、另一会话继续有效；禁用/角色改变撤销全部会话，重新启用仍不可恢复 |
| 并发 | 持有logout事务期间发起me，认证等待锁释放后拒绝已撤销token；并发失败计数使用真实MySQL行锁 |
| 权限隔离 | 普通JWT拒绝管理me/logout；管理Token拒绝普通me、评分及收藏写入；不重写微信认证 |
| CLI | 真实两表创建、openid=NULL/admin/active；getpass读取两次、确认不符不写库、参数拒绝且不输出其值、非回显终端不可用时拒绝；重复用户名不留孤立用户 |
| 异常与保密 | 捕获日志不含密码/Token/PHC，额外脱敏单测；logout提交失败500且会话撤销回滚，不提前返回成功 |
| 结构与回归 | 唯一合成用户、结束清理；SQL捕获无DDL；15表清单前后相同；全部旧测试通过 |

CLI无回显由getpass库及禁止echo fallback实现，自动化替换getpass并验证调用及失败边界；未声称已人工测试所有操作系统终端。
所有管理员密码为测试合成值；无真实管理员操作，既有全局测试策略禁止真实HTTP。
Git/远程CI实际运行记录在PR及最终交付记录中提供。
