-- 只读来源审查模板：不转换、不更新、不改写任何数据。
-- 在已授权的开发库中选择目标 schema 后执行，并结合 Excel/原始定位凭证逐条人工核验。
SELECT
  restaurant_id, import_code, name, address,
  latitude, longitude, location_source, location_note,
  created_at, updated_at
FROM restaurant
ORDER BY restaurant_id;

SELECT
  submission_id, user_id, name, address,
  latitude, longitude, location_source, location_note,
  status, created_at, updated_at
FROM restaurant_submission
WHERE latitude IS NOT NULL OR longitude IS NOT NULL
ORDER BY submission_id;
