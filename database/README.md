# 数据库交付与迁移说明（V1.0 GCJ-02 + 管理端认证）

## 1. 正式文件

- `database/schema_v1.0.sql`：完整 13 张业务表空库安装脚本，已在 MySQL Community Server 8.0.46 验收。
- `database/migrations/002_add_community_notes_and_favorites.sql`：在原八表数据库上新增五张社区/收藏业务表。
- `database/migrations/003_standardize_coordinates_to_gcj02.sql`：将 restaurant、restaurant_submission 的四个经纬度字段 COMMENT 统一为 GCJ-02；不执行坐标数值转换。
- `database/migrations/004_add_admin_credentials_and_sessions.sql`：增量新增 admin_credential、admin_session 两张管理端认证支持表；不修改原 13 张业务表。
- `database/validation/verify_002_community_tables.sql`：核验新增五张业务表的结构、外键、CHECK 和索引。
- `database/validation/test_community_migration_002.sql`：验证新增业务表的 CHECK、唯一键、外键和级联行为。
- `database/validation/inspect_coordinate_sources.sql`：已有业务库坐标来源只读审查模板；不能单凭字段值或数值范围判断坐标系。
- `database/validation/verify_004_admin_auth.sql`：只读核验迁移 004 的表、字段、索引、外键和 CHECK。
- `database/validation/test_admin_auth_migration_004.sql`：迁移 004 正向关联与反向约束测试；覆盖管理员/凭据/会话关联、用户名格式、失败次数上限、会话过期和孤立会话外键；使用事务并最终 ROLLBACK，不创建持久测试账号。
- `.github/workflows/admin-auth-migration-004.yml`：在 MySQL 8.0.46 服务容器中自动执行完整 13 表安装、迁移 004、结构核验和行为测试，并断言迁移后总表数/外键/CHECK 数量。
- `database/outputs/VALIDATION_REPORT_V1.0_GCJ02_REVISION.md`：13 张业务表 GCJ-02 修订验收摘要；不包含迁移 004 的执行结果。
- `database/templates/generate_food_data_template.py`：生成三工作表初始 Excel 模板。

`database/schema.sql` 是历史八表草案，不是 V1.0 完整安装入口；不得用它覆盖已验收数据库。

## 2. 数据库表数和验收状态

### 已完成验收的业务表基线

| 项目 | 结果 |
|---|---:|
| 业务表 | 13 张 |
| 外键 | 27 个 |
| ENFORCED CHECK | 16 个 |
| Phase 1 原测试 | 完整安装、升级后各 59/59 |
| 新增五张业务表 SQL 行为测试 | 两条路径均 PASS |
| 新增五表补充断言 | 两条路径各 26/26 |
| 完整安装与升级结构一致性 | PASS |
| 迁移 003 坐标值变化 | 无；仅修改四个字段 COMMENT |

上述结果来自独立 MySQL Community Server 8.0.46 测试环境，不代表现有开发库中的业务坐标来源已经核实。

### 迁移 004 的 CI 验收结果（MySQL 8.0.46）

| 项目 | 迁移后预期 |
|---|---:|
| 业务表 | 13 张（不变） |
| 管理端认证支持表 | 2 张 |
| 总表数 | 15 张 |
| 外键 | 29 个 |
| ENFORCED CHECK | 19 个 |

GitHub Actions 已在独立 MySQL 8.0.46 服务容器中安装完整 13 表基线、执行迁移 004、核验结构并通过正向/反向约束测试及事务回滚。CI 实测为 15 张表、29 个外键、19 个 ENFORCED CHECK。该结果不代表已对任何现有开发库执行迁移。

## 3. 全新空库安装

1. 确认目标 MySQL 版本不低于 8.0.16；当前已验收版本为 8.0.46。
2. 确认目标库 `zhongshen_food` 不存在或为空；不得对含有业务数据的库执行空库初始化。
3. 备份任何可能受影响的数据。
4. 执行完整 13 张业务表安装脚本：

```sql
SOURCE database/schema_v1.0.sql;
```

5. 按需启用管理员 Web 登录时，执行迁移 004：

```sql
SOURCE database/migrations/004_add_admin_credentials_and_sessions.sql;
```

6. 执行结构核验：

```sql
SOURCE database/validation/verify_002_community_tables.sql;
SOURCE database/validation/verify_004_admin_auth.sql;
```

7. 在独立测试库执行对应行为测试，并保存输出：

```sql
SOURCE database/validation/test_community_migration_002.sql;
SOURCE database/validation/test_admin_auth_migration_004.sql;
```

完整安装脚本只用于空库，不要使用 `mysql --force` 忽略错误。迁移 004 的测试脚本会在事务末尾回滚测试账号、凭据和会话；仍应先在独立测试库运行。

## 4. 已有数据库升级

适用于已经完成 Phase 1、包含原八张基础表且结构与验收版本一致的数据库：

1. 先备份数据库。
2. 选择目标数据库并核对 `SELECT DATABASE(), VERSION();`。
3. 执行 `002_add_community_notes_and_favorites.sql`，新增五张业务表。
4. 执行 `verify_002_community_tables.sql` 并完成新增五表行为测试，确认 13 张业务表结构完整。
5. 坐标迁移 003 与管理员认证迁移 004 相互独立：只有在坐标来源审查完成后才执行 `003_standardize_coordinates_to_gcj02.sql`；迁移 004 可在 13 张业务表结构核验通过后单独执行。
6. 执行 `004_add_admin_credentials_and_sessions.sql`，新增两张管理端认证支持表。
7. 执行 `verify_004_admin_auth.sql` 和 `test_admin_auth_migration_004.sql`，确认结构与事务回滚测试结果。

迁移 002 只新增五张业务表，不修改原八表。迁移 003 只改变四个 COMMENT，不更新坐标值。迁移 004 只新增两张管理端认证支持表，不修改原 13 张业务表。MySQL DDL 会隐式提交，所有迁移执行前必须备份。

## 5. GCJ-02 数据语义与来源审查

- restaurant.latitude / longitude 和 restaurant_submission.latitude / longitude 均按 GCJ-02 十进制度数解释。
- 正式餐厅坐标 NOT NULL；餐厅投稿待审核阶段坐标允许 NULL。
- 不得把 WGS-84、BD-09 或来源不明的坐标直接改标签为 GCJ-02。
- 迁移 003 不含坐标数值转换，不包含业务数据 UPDATE。
- 历史 Phase 1 采集规范曾使用不同坐标语义；现有开发库的实际数据来源尚未取得完整 Excel、原始定位输出和管理员选点凭证，当前状态为待核查。
- 部署到已有业务库前，先运行只读审查模板，结合 import_code、location_source、location_note 和原始凭证逐条核实。来源不明时重新采集或取得凭证；确认其他坐标系后另行制定、审核并执行转换方案。不得猜测或自动批量转换。

## 6. 管理端认证数据规则

- `admin_credential.user_id` 一对一映射 `app_user.user_id`；管理员必须同时满足 app_user.role=admin、app_user.status=active、admin_credential.status=active。
- 管理员用户名唯一，使用小写 ASCII；密码只保存 Argon2id PHC 哈希。
- 连续 5 次密码验证失败锁定 15 分钟；锁定期结束后，下一次密码校验前重置计数；成功登录后清零。
- `admin_session` 只保存不透明管理端 token 的 SHA-256 摘要；原始 token 只在登录响应中返回一次。
- 管理端会话有效 8 小时，不提供 refresh token；退出登录撤销当前会话，禁用管理员时撤销其全部活动会话。
- 迁移 004 不插入默认管理员账号或密码。管理员账号必须由后端一次性 CLI/运维命令交互创建，不得在 SQL、仓库或日志中保存明文密码。
- 迁移 004 的结构和最小行为测试已通过独立 MySQL 8.0.46 GitHub Actions 验收；对已有数据库升级前仍须备份并核对原 13 张业务表结构。

## 7. 应用层边界

数据库结构验收不代表以下应用逻辑已实现：

- 管理员密码哈希验证、失败锁定、会话签发/撤销和角色/账号状态校验。
- 管理员初始化 CLI、密码重置运维流程和禁用账号后的会话撤销。
- 投稿审核权限和状态转换。
- 用户只能删除自己的笔记；笔记不能由用户编辑。
- 用户删除笔记时逻辑删除主体、清理图片记录/点赞/收藏关系，并对磁盘文件删除失败提供重试。
- 只有审核通过且未删除的笔记公开展示。
- 用户位置仅在主动选择当前位置排序后由小程序本地获取和计算，不上传或保存。
- 后端按冻结 API 契约实现全部字段、权限、分页、错误码和事务要求。

## 8. 图片与备份

MySQL 只保存图片相对路径；图片文件存放在后端 `uploads/`。MySQL 与 uploads/ 分开备份，并使用可配对恢复的备份批次。不得把真实用户数据、密钥或批量原始美食图片提交到仓库。

## 9. 评分规则

菜品综合评分初始评分权重固定为 `w0=5`。后端统一计算，前端不得自行传入权重或按展示值排序。没有初始评分但有用户评分时取用户评分算术平均；两者均无时综合评分为空。
