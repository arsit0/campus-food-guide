# BE-03 测试报告

日期：2026-12-10。

## 环境与命令

- Python 3.12.10；MySQL Community Server 8.0.46；pytest 8.4.2；PyJWT 2.15.1。
- 使用本任务工作目录的独立 MySQL 数据目录，监听 127.0.0.1:33362。
- 复用 BE-02 已准备的隔离 15 表数据库，未访问已有 3306 数据库，未执行新 Migration。
- CI 沿用原 Python 3.12/mysql:8.0.46 服务和既有 schema/002/003/004 安装流程。

在 backend 目录运行（APP_DB_* 按隔离环境配置，JWT 密钥为合成测试值）：

```powershell
$env:APP_DB_PORT='33362'
$env:APP_ENVIRONMENT='test'
$env:APP_WECHAT_MOCK_LOGIN_ENABLED='false'
$env:APP_USER_JWT_SECRET='local-test-only-synthetic-secret-at-least-32-bytes'
$env:RUN_DB_INTEGRATION='1'
python -m pytest -q
```

## 最终实际结果

```text
105 passed, 1 warning in 3.52s
```

无失败、无跳过。包含 BE-00/BE-02 原有全部 44 项和 BE-03 新增 61 项。
唯一 warning 是当前 Starlette TestClient/httpx 上游弃用提示，未因此改变既有依赖范围。

## 覆盖与证据

| 范围 | 验证 |
|---|---|
| 微信交换 | 请求地址/参数/五秒超时；成功、40029/40163、上游错误码、非200、重定向、超时、连接失败、非法JSON、非对象、空/非法OpenID、缺配置；每次只请求一次 |
| JWT | 五个 claims、七天有效期、HS256；拒绝 none/HS384/HS512、错误签名/issuer、缺 claims、非法 sub/时间类型、过期和错误角色；缺失/短密钥拒绝 |
| 用户 | MySQL 首次创建、已有识别、不覆盖昵称头像、两个身份隔离、每次读取当前状态与角色 |
| API | 严格字段及 UTC/Z；缺/坏/过期 token、管理员不透明 token、禁用、错误角色、用户不存在；额外身份字段400且不写库；request_id |
| 并发 | 两个真实独立 MySQL Session 用 Barrier 同时首次查找，产生唯一键竞争并返回相同 user_id；恢复路径重新检查禁用/管理员状态 |
| 事务失败 | 非唯一约束错误不吞掉；提交失败不签发 token、不遗留用户、不返回内部错误原文 |
| mock | 默认关闭、仅 development 可开、固定两个身份、未知 code 拒绝、开关关闭时仍经 HTTP exchange |
| 日志 | 捕获 DEBUG 日志，检查 AppSecret、code、OpenID、session_key、JWT 及微信完整 URL 不出现；脱敏字段测试 |
| 结构与回归 | 反射 15 表，测试前后清单不变，捕获 SQL 断言无 DDL；BE-00/02 全量通过 |

自动化测试统一封锁真实 httpx.HTTPTransport，微信响应仅通过 MockTransport 注入。
API 测试使用唯一合成 OpenID，真实提交验证跨请求可见性，测试结束按前缀删除，绝不依赖真实用户。
六类认证失败/身份隔离实例见 BE-03_API_EXAMPLES.json，JWT 在保存前已遮蔽。

## 未执行的人工验收

真实微信凭据、真实 wx.login() code 及两台设备联调未执行，不将 mock 测试声称为真实微信联调通过。
发布联调前须按实施规格第 9.4 节补齐真实微信双身份人工验收。
远程 GitHub Actions 结果及 Git 提交记录在 PR 和最终交付记录中更新。
