# 中深觅食（Campus Food Guide）

微信小程序校园美食发现与分享项目。此仓库同时维护小程序前端代码与 V1.0 产品/技术基线文档。

## 当前开发基线

**V1.0 产品规则、数据库结构和字段级 API 契约以本分支中的以下文件为准：**

- [V1.0 产品与开发基线](docs/V1.0_DEVELOPMENT_BASELINE.md)
- [产品需求说明](docs/PRODUCT_SPEC.md)
- [已确认决策记录](docs/DECISIONS.md)
- [API_CONTRACT_V1.0](docs/API_CONTRACT_V1.0.md)
- [数据库设计](docs/DATABASE_DESIGN.md)
- [ER 图](docs/ER_DIAGRAM.md)
- [数据采集规范](docs/DATA_COLLECTION_SPEC.md)
- [图片存储规范](docs/IMAGE_STORAGE.md)
- [地图与坐标采集方案](docs/LOCATION_CAPTURE_TOOL_PLAN.md)
- [Web 管理后台规范](docs/ADMIN_WEB_CONSOLE_SPEC.md)
- [前端 V2 静态审查报告](docs/FRONTEND_V2_AUDIT.md)
- [开发协作规则](docs/DEVELOPMENT_RULES.md)
- [完整文档索引与优先级说明](docs/PRODUCT_BASELINE_INDEX.md)

## 数据库文件

- 完整 13 张业务表：`database/schema_v1.0.sql`
- 迁移 002：社区笔记与收藏关系
- 迁移 003：坐标字段统一为 GCJ-02 语义（仅更新 COMMENT，不转换历史数值）
- 迁移 004：管理员凭据与会话表
- 结构核验、行为测试和 Excel 模板生成工具：见 `database/`

数据库安装与升级前必须阅读 [database/README.md](database/README.md)。迁移 004 的 CI 验收使用独立 MySQL 8.0.46 测试库，不代表任何现有开发数据库已执行迁移。

## 前端工程

微信小程序源码位于 `miniprogram/`。现有前端接口需求与联调说明属于前期交接材料；与正式 V1.0 规则冲突时，以 [API_CONTRACT_V1.0.md](docs/API_CONTRACT_V1.0.md) 和 [V1.0_DEVELOPMENT_BASELINE.md](docs/V1.0_DEVELOPMENT_BASELINE.md) 为准。具体冲突处理见 [PRODUCT_BASELINE_INDEX.md](docs/PRODUCT_BASELINE_INDEX.md)。

## 分支说明

- `main`：团队仓库默认分支。
- `frontend-v2-handoff`：前端 V2 交接版本。
- `docs/product-baseline-v1.0-handoff`：同步 V1.0 产品与技术基线的独立分支，供团队审查；未经 PR 审查不合并到 `main`。

本分支同步自个人方案仓库 `Sunset-Sunrise-Sun/food--` 的 `main`，源基线提交：`e8ca189b068f9b5a78571906eeefe04a96c1b156`。
