-- MySQL 8.0.46：仅修正 COMMENT，不转换或修改任何坐标值。
-- 执行前必须确认所选库；若有 WGS-84 或来源不明数据，先暂停部署并完成人工来源审查。
-- 本迁移不是数据转换方案。DDL 隐式提交；不应对未核清来源的开发库直接执行。
ALTER TABLE restaurant
  MODIFY COLUMN latitude DECIMAL(10,7) NOT NULL COMMENT 'GCJ-02 latitude in decimal degrees',
  MODIFY COLUMN longitude DECIMAL(10,7) NOT NULL COMMENT 'GCJ-02 longitude in decimal degrees';
ALTER TABLE restaurant_submission
  MODIFY COLUMN latitude DECIMAL(10,7) NULL COMMENT 'GCJ-02 latitude in decimal degrees',
  MODIFY COLUMN longitude DECIMAL(10,7) NULL COMMENT 'GCJ-02 longitude in decimal degrees';
