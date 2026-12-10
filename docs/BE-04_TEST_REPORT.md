# BE-04 测试报告

日期：2026-12-10。

## 环境与命令

Python 3.12.10；MySQL Community Server 8.0.46；pytest 8.4.2。
使用任务工作目录内独立 MySQL 数据实例 127.0.0.1:33362；未接触已有 3306 业务库。
复用之前已安装原有 schema/002/003/004 的隔离 15 表数据库，不执行新 Migration。

backend 目录执行：

```powershell
$env:PYTHONNOUSERSITE='1'
$env:APP_DB_PORT='33362'
$env:APP_ENVIRONMENT='test'
$env:APP_WECHAT_MOCK_LOGIN_ENABLED='false'
$env:APP_USER_JWT_SECRET='local-test-only-synthetic-secret-at-least-32-bytes'
$env:RUN_DB_INTEGRATION='1'
python -m pytest -q
```

## 最终实际结果

```text
157 passed, 1 warning in 7.40s
```

无失败、无跳过；BE-00/BE-02/BE-03 原有 105 项全部通过，BE-04 新增 52 项。
唯一 warning 是上游 Starlette TestClient/httpx 弃用提示，与之前一致。

## 覆盖

| 范围 | 证据 |
|---|---|
| 评分 | 1/1.25/4.5/5；错误类型/范围/精度/非有限数/缺失/伪造身份字段；首次创建、重复更新、ID及created_at保持、updated_at变化；多用户隔离与最新聚合 |
| 公式 | 初始权重5、初始+用户、仅用户；仅初始/均无继续由BE-02原测试覆盖；复用未舍入SCORE，响应数值而非字符串 |
| 并发 | Barrier 同步两个真实独立请求：同用户重复评分、重复菜品收藏、重复餐厅收藏最终只有一条关系；不同用户同菜品并发评分保留两条独立关系 |
| 收藏 | 首次/重复POST、首次/重复DELETE；B无法删除A、B列表无A数据；评分/收藏用户从JWT数据库身份取得 |
| 下架 | offline菜品及offline餐厅下菜品评分/POST拒绝；不存在对象404；现存offline对象可DELETE；本人列表保留offline，公开详情仍404 |
| 列表 | restaurant/dish/note，个人字段和评分；相同收藏时间按ID降序、不同时间优先时间；独立总数/总页数、空页、边界和非法参数 |
| 个性化 | 匿名、用户A、用户B；四频道、菜品详情、餐厅列表/详情及嵌套菜品、搜索两类结果；Dish餐厅摘要无新增字段 |
| 认证 | 缺失、无效、过期、禁用、管理员Token；六个新接口及五个可选身份目录接口；携带坏Token不降级匿名 |
| 查询与安全 | 列表1条/100条SQL数一致：匿名2条、登录3条（含数据库身份核验）；捕获SQL无DDL、不读写note_favorite/note_like；15表清单前后不变 |
| 事务 | 模拟commit失败返回统一500、不泄露内部原文、评分回滚不遗留；其余数据库约束错误没有被IGNORE/吞掉 |

测试 fixture 使用唯一合成前缀，真实提交验证跨请求和并发行为，结束按外键顺序清理数据。
沿用 BE-03 全局真实 HTTP 禁止策略，不访问微信或使用真实凭据。
六类 API 示例由同一隔离 fixture 实际运行生成，Bearer 在保存前统一遮蔽。

远程 CI 使用原 Python 3.12/MySQL 8.0.46 配置；最终运行链接和结果在 PR 及 Git/CI 交付记录中核实。
