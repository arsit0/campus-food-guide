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
禁用运维应调用AdminAuthService.revoke_all_admin_sessions(user_id)撤销旧会话；本轮未提供公开禁用/重置接口。
切勿将命令接成网络服务或自动账户seed。
