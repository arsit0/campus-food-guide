# 管理员初始化 CLI

由有后端运行权限的负责人操作；不提供Web注册端点或默认账号。

1. 使用Python 3.12安装backend/requirements.txt。
2. 在服务端本地.env或运行环境配置APP_DB_*，核对目标数据库已有Migration004结构。命令不建表、不迁移。
3. 进入backend，在支持隐藏密码输入的交互终端执行：

```powershell
python -m app.cli.create_admin
```

4. 按提示输入username、password、confirm password。密码只经getpass读取两次，不回显；不得通过参数或环境变量传入。
5. 成功仅输出username和user_id；退出码0。验证失败/取消/终端不支持不回显时退出2；用户名重复或数据库失败退出1。

用户名使用`^[a-z0-9][a-z0-9._-]{2,31}$`：3～32字符，首字符小写字母/数字，后续允许`.`、`_`、`-`。
不trim、不转小写；admin、admin_01、a.admin可用，.admin、_admin、-admin不可用。
该规则是负责人确认的契约与Migration004兼容性解释；登录API与CLI共用同一个Schema。
密码12～128字符，按原样处理，不trim。不要在聊天、工单、命令行或日志里传真实密码。

命令在同一事务创建app_user(openid=NULL,role=admin,status=active)和admin_credential。
只保存Argon2id PHC哈希，重复username回滚全部事务，不创建孤立app_user；不会覆盖已有账户或重置密码。
首次初始化不会生成token，会话需随后通过POST /api/admin/auth/login获得。

后续Web客户端使用独立管理员Bearer token，不能使用小程序JWT；401时清理本地会话。
切勿将命令接成网络服务或自动账户seed。

## 停用与恢复已有管理员

仅负责人在服务器本地 backend 目录执行。先核对环境、库名与目标 user_id，确保仍有其他可用管理员。
命令只接受已有管理员凭据的内部用户。示例中的 123 必须替换为核准的用户 ID。

```powershell
python -m app.cli.admin_access disable credential 123
```

按实际需要选择一个范围。恢复时将 disable 改为 enable，保持原范围和用户 ID。

|范围|disable|enable|
|---|---|---|
|credential|停用管理员凭据，常规停用首选|恢复凭据|
|account|禁用关联用户账号|恢复用户账号|
|role|将管理员降为 user|仅对已核准的原管理员恢复 admin 角色|

命令锁定身份后只变更指定条件，与全部未撤销会话的撤销一起提交。恢复发生状态变化时也撤销遗留会话，重复启用已启用的条件不踢出新会话。
只有凭据和账号都 active 且角色为 admin 才能重新登录。旧令牌应返回 401 AUTH_INVALID。
退出码 0 表示提交完成，1 表示目标不存在或数据库操作失败，2 表示参数错误。连接中断时先核实状态再处理。
禁止用直接改表替代命令。直接改表停用再恢复、期间没有鉴权请求时，应用无法追溯这种历史变更。
保留原有请求鉴权兜底和独立撤销服务，不对外提供停用、恢复或重置接口。
