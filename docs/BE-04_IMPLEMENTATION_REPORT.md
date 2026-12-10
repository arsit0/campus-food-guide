# BE-04 评分与收藏实现报告

日期：2026-12-10。开发分支 backend/be-04-rating-favorites；目标 backend-v1.0。

## 基线与范围

开发前工作区干净，fetch 后切换指定分支。最新基础提交为
0380dcea9cd4b0fed68b183c16e89982c00d80ab（BE-03 PR #7 合并后），是功能分支的祖先。
分支已有 5032e7e 实施规格提交保持不变。

实现五个写接口和一个本人收藏列表接口；扩展 BE-02 的五个公开目录接口用于个性化。
未修改 API_CONTRACT_V1.0、schema、Migration、数据库约束或前端；未调用 ORM DDL。
没有实现笔记收藏/点赞、投稿、图片或管理员功能，没有修改受保护的三个集成分支。

## 实现行为

- RatingRequest 只接受 JSON 数值 1～5、最多两位小数，拒绝字符串、布尔、null、非有限数及额外身份字段。
- dish_rating 使用参数绑定的原子 INSERT ... ON DUPLICATE KEY UPDATE score；保留 rating_id、created_at，分值变化时由数据库维护 updated_at。
- commit 成功后以新事务读取评分统计；复用 CatalogRepository 的 SCORE 表达式，初始权重固定 5，不先做展示舍入。
- favorite/dish_favorite 使用原子重复键 no-op，避免重复关系；不用 INSERT IGNORE，不忽略外键/CHECK 等其他错误。
- DELETE 同时限定当前 user_id 和目标 ID，只删除本人关系。提交异常 rollback 后由 BE-00 统一处理。
- 写入前对目标进行 FOR SHARE 状态检查，持有至事务结束；POST/评分要求菜品及餐厅 active。
- DELETE 允许现存 offline 对象，完全不存在返回 404。本人收藏列表保留 offline 对象，公开目录仍严格过滤 active。
- 收藏列表按关系 created_at DESC、目标 ID DESC 排序，分别计数分页；note 类型返回空分页，完全不读写笔记关系表。
- get_optional_current_user 复用 BE-03 get_current_user，无 Authorization 才匿名；有无效/过期/禁用/管理员 Token 时返回既有认证错误。
- 登录目录通过至多一行的当前用户评分/收藏 LEFT JOIN 批量读取状态，不产生重复目录项或 N+1。
- 匿名没有新增状态查询；Dish.restaurant 摘要不增加字段，Restaurant/Dish serializer 保持公开字段白名单及 JSON number。

## 文件清单

| 文件 | 内容 |
|---|---|
| backend/app/api/engagement.py | 六接口与认证依赖 |
| backend/app/repositories/engagement_repository.py | 目标检查、原子评分与收藏、本人 DELETE |
| backend/app/services/engagement_service.py | 事务、提交后聚合、收藏列表 |
| backend/app/schemas/engagement.py | 严格评分和收藏空请求 Schema |
| backend/app/core/security.py | 可选普通用户认证 |
| backend/app/api/catalog.py | 五个目录 GET 使用可选身份，categories 保持原样 |
| backend/app/repositories/catalog_repository.py | 批量用户 JOIN、内部收藏列表查询与排序 |
| backend/app/services/catalog_service.py | my_score/is_favorited 序列化 |
| backend/app/main.py | 注册路由 |
| backend/tests/test_engagement_unit.py | 评分精度/类型/范围与伪造字段单元测试 |
| backend/tests/test_engagement_api.py | MySQL API、并发、权限、分页、状态、SQL 计数与事务失败测试 |
| backend/README.md | BE-04 接入说明 |
| docs/BE-04_IMPLEMENTATION_REPORT.md | 本报告 |
| docs/BE-04_TEST_REPORT.md | 真实测试结果与命令 |
| docs/BE-04_API_EXAMPLES.json | 六类真实合成数据请求响应示例 |

没有新增依赖，沿用现有 Python/FastAPI/SQLAlchemy/PyJWT/httpx；原 CI 无需改动。
测试与六类示例见同目录配套文件；提交和远程 CI 记录在最终交付及 PR 中提供。

## 前端对接

评分、收藏和收藏列表请求携带普通用户 Bearer；不得提交 user_id、OpenID 或 role。
以服务端聚合值、个人评分和收藏状态为准；换账号后刷新目录与收藏列表。
公开目录仍允许匿名；无效/过期 Token 沿用 BE-03 重新登录流程，禁用用户停止重试。
笔记收藏真实功能等待 BE-07；本阶段 type=note 显示空状态。

本轮没有已知未完成的 BE-04 实施项；不将自动化测试表述为小程序真机联调。
