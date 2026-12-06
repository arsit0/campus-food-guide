# V1.0 产品基线文档索引

## 1. 文档优先级

本仓库同时包含前端交接资料和正式产品/技术基线。为避免多份文档发生冲突，按以下优先级执行：

1. `docs/V1.0_DEVELOPMENT_BASELINE.md`：V1.0 总基线，汇总产品规则、数据库边界、接口和待实施事项。
2. `docs/API_CONTRACT_V1.0.md`：前后端字段级接口、请求/响应、认证和错误码的唯一接口依据。
3. `docs/PRODUCT_SPEC.md`、`docs/DECISIONS.md`：产品功能与已确认决策的详细依据。
4. `docs/DATABASE_DESIGN.md`、`docs/ER_DIAGRAM.md`、`database/`：数据库结构、关系、迁移和验收依据。
5. 其他专题规范：数据采集、图片存储、地图坐标、管理后台、开发协作。

`docs/frontend-v2-api-requirements.md`、`docs/frontend-backend-integration.md`、`docs/TEAM.md`、`docs/architecture.md` 等原有前端交接文档保留作历史和实现参考；若其接口路径、字段、功能规则或权限描述与正式 V1.0 文档冲突，必须先按正式基线整改，不得将旧候选方案当作最终约定。

## 2. 关键产品规则速览

- 首页频道：推荐、附近、最新、平价；首页推荐对象为菜品。
- 推荐：最多随机抽取 30 道有效菜品，再按综合评分排序。
- 菜品评分：初始评分权重 (w_0=5)，用户评分直接生效，可修改自己的评分。
- 搜索范围：菜品名称、餐厅名称、分类名称。
- 地图坐标：GCJ-02；校区固定参考点及当前位置排序规则以总基线为准。
- 社区笔记：正式纳入 V1.0；笔记不关联餐厅/菜品，不支持发布后编辑，需审核通过后公开。
- 收藏对象：餐厅、菜品、社区笔记。
- 管理端：独立 Web 管理后台；管理员凭据与会话表由迁移 004 增量新增。

## 3. 数据库交付入口

- `database/schema_v1.0.sql`：完整 13 张业务表空库安装脚本。
- `database/migrations/002_add_community_notes_and_favorites.sql`：社区笔记与收藏关系。
- `database/migrations/003_standardize_coordinates_to_gcj02.sql`：坐标字段语义注释调整，不转换历史坐标数值。
- `database/migrations/004_add_admin_credentials_and_sessions.sql`：管理员凭据与会话支持表。
- `database/validation/`：结构与行为验证 SQL。
- `.github/workflows/admin-auth-migration-004.yml`：MySQL 8.0.46 独立 CI 验收。

**重要：** 迁移 004 的 GitHub Actions 验收在独立空库完成，不代表任何现有开发库已执行迁移。对已有库升级前必须备份并核对结构及历史坐标来源。

## 4. 本次同步范围

本分支从团队仓库 `frontend-v2-handoff` 创建，保留原有小程序源码和前端交接资料；在此基础上增加个人方案仓库 `Sunset-Sunrise-Sun/food--` 的 V1.0 产品文档、数据库脚本、验证 SQL、Excel 模板生成脚本和管理员迁移 CI 工作流。

本次不修改小程序业务代码，不将本分支自动合并到 `main`。团队应通过 Pull Request 审查文档和数据库文件后再决定合并。
