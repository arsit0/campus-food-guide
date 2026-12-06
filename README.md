# 中深觅食（Campus Food Guide）

微信小程序校园美食发现与分享项目。当前分支用于同步 V1.0 产品方案、数据库基线与前后端接口契约。

## V1.0 正式开发基线

- [V1.0 产品与开发基线](docs/V1.0_DEVELOPMENT_BASELINE.md)
- [产品需求说明](docs/PRODUCT_SPEC.md)
- [已确认决策记录](docs/DECISIONS.md)
- [V1.0 字段级 API 契约](docs/API_CONTRACT_V1.0.md)
- [数据库设计](docs/DATABASE_DESIGN.md)
- [ER 图](docs/ER_DIAGRAM.md)
- [数据采集规范](docs/DATA_COLLECTION_SPEC.md)
- [图片存储规范](docs/IMAGE_STORAGE.md)
- [地图与坐标采集方案](docs/LOCATION_CAPTURE_TOOL_PLAN.md)
- [Web 管理后台规范](docs/ADMIN_WEB_CONSOLE_SPEC.md)
- [前端 V2 静态审查报告](docs/FRONTEND_V2_AUDIT.md)
- [开发协作规则](docs/DEVELOPMENT_RULES.md)
- [文档索引与冲突优先级](docs/PRODUCT_BASELINE_INDEX.md)

## 数据库交付

- `database/schema_v1.0.sql`：完整 13 张业务表空库安装脚本。
- `database/migrations/002_add_community_notes_and_favorites.sql`：社区笔记与收藏关系。
- `database/migrations/003_standardize_coordinates_to_gcj02.sql`：统一坐标字段 GCJ-02 语义，不转换历史数值。
- `database/migrations/004_add_admin_credentials_and_sessions.sql`：管理员凭据与会话支持表。
- `database/validation/`：结构核验与行为测试 SQL。
- `.github/workflows/admin-auth-migration-004.yml`：MySQL 8.0.46 迁移验收工作流。

安装或升级数据库前必须阅读 [database/README.md](database/README.md)。迁移 004 的 CI 在独立测试库完成，不代表现有开发数据库已执行迁移。

## 文档优先级

本分支的 V1.0 正式基线优先于仓库中早期前端交接文档中的候选接口与旧规则。具体冲突处理见 [docs/PRODUCT_BASELINE_INDEX.md](docs/PRODUCT_BASELINE_INDEX.md)。本分支不包含或修改小程序业务源码；前端源码仍以团队原有交接分支为准。

## 分支信息

- `main`：团队仓库默认分支。
- `frontend-v2-handoff`：前端 V2 交接代码。
- `docs/product-baseline-v1.0`：V1.0 产品与技术基线同步分支，供团队审查。

本分支文档同步自 `Sunset-Sunrise-Sun/food--` 的 `main`，源基线提交：`e8ca189b068f9b5a78571906eeefe04a96c1b156`。
