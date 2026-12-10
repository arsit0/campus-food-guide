# BE-08b 第一阶段实现报告

日期：2026-12-10。开发分支 backend/be-08b-admin-management；目标 backend-v1.0。

## 开发前核验

工作区干净、无他人未提交修改。切换远程已有开发分支后，HEAD与最新后端基线均为
c9c52c66117283daba779a3a4c280f457fea24d6，完全符合指定基线。
已按任务顺序阅读七份依据，并检查BE-08a认证、反射模型、Session、错误处理和既有列定义。

## 实现范围

实现六接口：

- GET /api/admin/restaurants
- GET /api/admin/restaurants/{restaurant_id}
- PATCH /api/admin/restaurants/{restaurant_id}
- GET /api/admin/dishes
- GET /api/admin/dishes/{dish_id}
- PATCH /api/admin/dishes/{dish_id}

餐厅支持可选状态和分页；菜品另支持restaurant_id/category_id组合筛选。
按负责人明确解释，status省略时不增加状态条件，返回全部状态；列表按唯一主键升序保证分页稳定。
返回契约3.5节全部字段，Decimal为JSON number，时间为UTC/Z，null字段保留。

PATCH通过exclude_unset保留未提交字段；允许可空字段显式null清空，必填字段拒绝null或空白。
请求拒绝未知字段及import_code/created_by/updated_by等只读字段。
updated_by自动使用当前管理员数据库user_id，created_by/created_at/import_code保持不变。
经纬度要求成对、有限且范围合法；前端提供GCJ-02，不进行坐标系猜测或自动转换。
数值容量/精度与既有DECIMAL列一致，文本长度/UTF-8 TEXT容量与现有列一致，拒绝静默截断或舍入。
菜品关联仅要求记录存在，允许既有offline餐厅/分类；未知关联返回400 VALIDATION_ERROR并指出字段。
目标餐厅/菜品不存在返回404 NOT_FOUND；offline目标管理员仍可查询、修改、重新上架。
餐厅下架仅修改该餐厅，绝不级联改动菜品状态；公开目录沿用既有active过滤逻辑。

## 认证与事务

所有端点使用Depends(get_current_admin, scope='function')，与get_db共用缓存的同步Session。
复用BE-08a的普通JWT拒绝、会话过期/撤销/禁用检查和锁机制，未重写认证。
业务路由/Service/Repository均无commit或rollback。Repository只flush/refresh，
由认证依赖在响应发送前提交或失败时回滚，last_used_at和业务修改同事务。
PATCH目标行FOR UPDATE，关联存在性校验持共享锁至事务结束，防止校验和写入之间被删除。
独立响应Schema明确列出允许字段，不返回OpenID、密码哈希、Token或其他身份内部数据。

## 修改文件

| 文件 | 内容 |
|---|---|
| backend/app/api/admin_management.py | 六接口、筛选/分页参数及function-scope认证 |
| backend/app/schemas/admin_management.py | PATCH白名单、null/省略规则、校验及完整响应Schema |
| backend/app/repositories/admin_management_repository.py | 既有反射模型查询、计数、稳定排序、行锁和flush/refresh |
| backend/app/services/admin_management_service.py | 引用校验、updated_by、字段序列化及统一响应 |
| backend/app/main.py | 注册新router |
| backend/tests/test_admin_management_unit.py | 无数据库Schema单元测试 |
| backend/tests/test_admin_management_api.py | 真实MySQL六接口、权限、状态、分页和事务测试 |
| backend/README.md | 第一阶段运行与接口说明 |
| docs/BE-08B_PHASE1_IMPLEMENTATION_REPORT.md | 本报告 |
| docs/BE-08B_PHASE1_TEST_REPORT.md | 完整测试结果 |
| docs/BE-08B_PHASE1_FRONTEND_GUIDE.md | Web前端对接说明 |
| docs/BE-08B_PHASE1_API_EXAMPLES.json | 六接口及错误的实际合成数据请求响应 |

无新依赖，无CI配置变更，无数据库结构或Migration修改，冻结契约保持原样。
未修改普通用户API、小程序或集成分支，未实现审核、投稿、笔记、上传、分类CRUD、批量操作或独立审计系统。

## 验收边界

本轮实现项已完成，测试和六接口示例见配套文件。未进行独立Web前端或真机联调、生产部署。
投稿和笔记审核等待BE-06/07，不在本阶段扩展。Git提交与远程CI结果在PR和最终交付记录中提供。
