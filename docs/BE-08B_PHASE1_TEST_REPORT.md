# BE-08b 第一阶段测试报告

日期：2026-12-10。

## 环境及执行

Python 3.12.10、MySQL Community Server 8.0.46、pytest 8.4.2。
实际使用任务隔离实例127.0.0.1:33362，已有schema/002/003/004的15张表；未访问3306业务库。

backend目录运行：

```powershell
$env:PYTHONNOUSERSITE='1'
$env:APP_DB_PORT='33362'
$env:APP_ENVIRONMENT='test'
$env:APP_WECHAT_MOCK_LOGIN_ENABLED='false'
$env:APP_USER_JWT_SECRET='local-test-only-synthetic-secret-at-least-32-bytes'
$env:RUN_DB_INTEGRATION='1'
python -m pytest -q
```

实际完整结果：

```text
304 passed, 1 warning in 37.82s
```

原有215项全部通过，新增89项Schema单元及MySQL集成用例全部通过，无失败、无跳过。
唯一warning为既有Starlette TestClient/httpx弃用提示。

## 覆盖与证据

| 范围 | 结果 |
|---|---|
| 六接口 | 列表、全部状态、详情及PATCH成功；响应精确字段集合、数字类型、UTC/Z及nullable字段保留通过 |
| 状态与分页 | status省略返回全部、active/offline分别过滤；按主键稳定分页；total/total_pages、空页、无匹配及组合筛选通过 |
| 餐厅PATCH | 全部11个允许字段、坐标成对/范围、精度、accuracy非负、状态、必填拒绝null、可空清空通过 |
| 菜品PATCH | 全部9个允许字段、记录存在校验、offline引用、价格/评分边界、nullable清空通过 |
| 省略/只读 | 未提交字段保持原值；created_by/created_at/import_code不变；updated_by自动为认证管理员；伪造/未知字段拒绝通过 |
| 校验错误 | 空PATCH、单独经纬度、非法经纬度/价格/评分/状态/类型/容量、分页/筛选错误、缺失引用400和缺失目标404通过 |
| 权限 | 六端点逐一覆盖无token401、普通JWT403、无效/过期/撤销管理token、禁用用户/凭据及role失效拒绝；禁止修改数据通过 |
| 下架/重新上架 | 餐厅下架后公开餐厅及其菜品不可见，但数据库菜品active/offline值未变化；餐厅与菜品分别重新上架恢复可见通过 |
| 事务 | 在业务flush后由独立Session观察修改及last_used_at均未提交；业务异常回滚两者；commit失败返回500且业务回滚；成功统一提交通过 |
| 结构 | SQL捕获无CREATE/ALTER/DROP；前后15表清单完全一致；没有Migration或schema改动 |
| 回归 | BE-00、BE-02、BE-03、BE-04、BE-08a及登录时序修复原215项全部通过 |

集成用例使用合成管理员及实际数据库记录，真实Bearer会话和真实提交，不用Mock代替必要MySQL行为。
异常测试仅对明确故障点注入异常，验证真实数据库回滚，不模拟查询结果。
fixture使用唯一前缀，测试后按外键顺序清理；原全局策略禁止真实HTTP，测试不依赖外部服务。

Push和PR CI继续使用原Python3.12/MySQL8.0.46工作流，实际链接和最终结果在PR及Git/CI交付记录中核实。
