# 中深觅食 V1.0 GCJ-02 修订验收摘要

日期：2026-12-06

## 修订结论

- restaurant.latitude / longitude 与 restaurant_submission.latitude / longitude 四个字段的 COMMENT 统一为 GCJ-02。
- 字段类型、精度、可空性、默认值、主键、索引、外键、CHECK 和其他业务字段均保持不变。
- 完整安装 SQL 仅调整四个坐标字段 COMMENT；迁移 003 通过两条 ALTER TABLE 更新四个完整字段定义中的 COMMENT。
- 迁移 003 不包含业务数据 UPDATE、DROP TABLE 或坐标数值转换。
- 原八表中仅 restaurant、restaurant_submission 的四个 COMMENT 变化；全部十三表中其他十一张表 DDL 原样。

## 独立 MySQL 8.0.46 实际测试

| 项目 | 结果 |
|---|---|
| 完整安装 | PASS：13 表、27 外键、16 个 ENFORCED CHECK |
| 迁移 003 | PASS |
| 四个字段 COMMENT | PASS |
| 字段定义及其他结构 | PASS：除四个指定 COMMENT 外一致 |
| 迁移前后数据值 | PASS：隔离测试数据逐值一致 |
| Phase 1 原回归 | 完整安装、迁移后各 59/59 |
| 新五表 SQL 行为测试 | 两条路径均 PASS |
| 26 项补充断言 | 两条路径各 26/26 |
| 完整结构审计 | PASS |
| 两路径结构一致 | PASS |
| 测试结束后的隔离库 | 两个测试库十三张表均为空 |
| 受保护材料 | 10 个历史文件 SHA-256 保持不变 |

## 实际开发数据来源审查

**状态：BLOCKED（上线前置事项）。**

本次材料中没有实际餐厅采集 Excel、定位助手原始输出、管理员选点凭证或开发库连接配置；未连接或修改现有开发库。因此不能确认历史业务坐标是否已经是 GCJ-02，也不能据此认定没有数据需要转换。

部署到已有业务库前，须结合原始凭证逐条核查 restaurant 和非空 restaurant_submission 坐标。确认 WGS-84/BD-09 的记录应单独备份并制定经审核的显式转换方案；来源不明时重新采集或取得凭证。不得按数值范围猜测坐标系，不得自动转换。

本报告为验收摘要，依据本次 GCJ-02 修订验收材料整理；完整执行日志和 SHA-256 保护清单随原始数据库交付包保存。另在提交前修正了 schema_v1.0.sql 头部一条关于评分修改权限的旧注释；仅改注释，全部可执行 SQL 逐字不变。
