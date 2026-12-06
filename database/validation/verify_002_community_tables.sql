-- 中深觅食 V1.0 社区表迁移结构验收
-- Run after database/migrations/002_add_community_notes_and_favorites.sql
-- Target: MySQL 8.0.16+

-- 1. 新增的五张表必须全部存在，且使用 InnoDB。
SELECT
    TABLE_NAME,
    ENGINE,
    TABLE_COLLATION
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME IN (
      'community_note',
      'community_note_image',
      'dish_favorite',
      'note_like',
      'note_favorite'
  )
ORDER BY TABLE_NAME;

-- 预期：5 行；ENGINE 全部为 InnoDB；TABLE_COLLATION 使用 utf8mb4。

-- 2. 新增表的外键约束数量和明细。
SELECT
    TABLE_NAME,
    CONSTRAINT_NAME,
    COLUMN_NAME,
    REFERENCED_TABLE_NAME,
    REFERENCED_COLUMN_NAME
FROM information_schema.KEY_COLUMN_USAGE
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME IN (
      'community_note',
      'community_note_image',
      'dish_favorite',
      'note_like',
      'note_favorite'
  )
  AND REFERENCED_TABLE_NAME IS NOT NULL
ORDER BY TABLE_NAME, CONSTRAINT_NAME, ORDINAL_POSITION;

-- 预期：9 条外键字段关联记录。

SELECT
    COUNT(*) AS community_foreign_key_count
FROM information_schema.TABLE_CONSTRAINTS
WHERE CONSTRAINT_SCHEMA = DATABASE()
  AND TABLE_NAME IN (
      'community_note',
      'community_note_image',
      'dish_favorite',
      'note_like',
      'note_favorite'
  )
  AND CONSTRAINT_TYPE = 'FOREIGN KEY';

-- 预期：9。

-- 3. CHECK 约束必须存在且 ENFORCED=YES。
SELECT
    tc.TABLE_NAME,
    tc.CONSTRAINT_NAME,
    cc.CHECK_CLAUSE,
    tc.ENFORCED
FROM information_schema.TABLE_CONSTRAINTS AS tc
JOIN information_schema.CHECK_CONSTRAINTS AS cc
  ON cc.CONSTRAINT_SCHEMA = tc.CONSTRAINT_SCHEMA
 AND cc.CONSTRAINT_NAME = tc.CONSTRAINT_NAME
WHERE tc.CONSTRAINT_SCHEMA = DATABASE()
  AND tc.TABLE_NAME IN (
      'community_note',
      'community_note_image'
  )
  AND tc.CONSTRAINT_TYPE = 'CHECK'
ORDER BY tc.TABLE_NAME, tc.CONSTRAINT_NAME;

-- 预期：3 行，ENFORCED 全部为 YES。

-- 4. 外键列类型必须与被引用列完全一致。
SELECT
    kcu.TABLE_NAME,
    kcu.COLUMN_NAME,
    child_col.COLUMN_TYPE AS child_column_type,
    kcu.REFERENCED_TABLE_NAME,
    kcu.REFERENCED_COLUMN_NAME,
    parent_col.COLUMN_TYPE AS parent_column_type
FROM information_schema.KEY_COLUMN_USAGE AS kcu
JOIN information_schema.COLUMNS AS child_col
  ON child_col.TABLE_SCHEMA = kcu.TABLE_SCHEMA
 AND child_col.TABLE_NAME = kcu.TABLE_NAME
 AND child_col.COLUMN_NAME = kcu.COLUMN_NAME
JOIN information_schema.COLUMNS AS parent_col
  ON parent_col.TABLE_SCHEMA = kcu.REFERENCED_TABLE_SCHEMA
 AND parent_col.TABLE_NAME = kcu.REFERENCED_TABLE_NAME
 AND parent_col.COLUMN_NAME = kcu.REFERENCED_COLUMN_NAME
WHERE kcu.TABLE_SCHEMA = DATABASE()
  AND kcu.TABLE_NAME IN (
      'community_note',
      'community_note_image',
      'dish_favorite',
      'note_like',
      'note_favorite'
  )
  AND kcu.REFERENCED_TABLE_NAME IS NOT NULL
  AND child_col.COLUMN_TYPE <> parent_col.COLUMN_TYPE;

-- 预期：0 行。

-- 5. 检查主键、唯一键和计数索引。
SELECT
    TABLE_NAME,
    INDEX_NAME,
    NON_UNIQUE,
    GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX) AS indexed_columns
FROM information_schema.STATISTICS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME IN (
      'community_note',
      'community_note_image',
      'dish_favorite',
      'note_like',
      'note_favorite'
  )
GROUP BY TABLE_NAME, INDEX_NAME, NON_UNIQUE
ORDER BY TABLE_NAME, INDEX_NAME;

-- 重点核对：
-- community_note_image：uk_community_note_image_order(note_id, sort_order)
-- dish_favorite：PRIMARY(user_id, dish_id)
-- note_like：PRIMARY(user_id, note_id)
-- note_favorite：PRIMARY(user_id, note_id)
-- 上述复合唯一键确保重复收藏/点赞不会重复计数；
-- 图片 sort_order 的 1..9 CHECK + (note_id, sort_order) 唯一键将每篇笔记图片数限制为最多 9。

-- 6. 展开五张表的最终 DDL。
SHOW CREATE TABLE community_note;
SHOW CREATE TABLE community_note_image;
SHOW CREATE TABLE dish_favorite;
SHOW CREATE TABLE note_like;
SHOW CREATE TABLE note_favorite;
