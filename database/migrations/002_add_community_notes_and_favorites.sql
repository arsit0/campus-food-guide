-- 中深觅食 V1.0 增量迁移：新增社区笔记与收藏关系
-- Migration: 002_add_community_notes_and_favorites.sql
-- Target: MySQL 8.0.16+（项目当前验收环境 MySQL 8.0.46）
--
-- 安全边界：
-- 1. 本脚本只新增 5 张表，不 ALTER / DROP / 重建原有 8 张基础表。
-- 2. 运行前必须先选中已经完成 Phase 1 初始化的中深觅食数据库。
-- 3. 预检结果必须确认 app_user.user_id、dish.dish_id 均为 BIGINT UNSIGNED。
-- 4. CREATE TABLE IF NOT EXISTS 只避免重复建表，不会修复已存在的错误表结构；
--    执行后必须运行 database/validation/verify_002_community_tables.sql。
-- 5. MySQL DDL 会隐式提交；执行前先备份数据库。

-- ---------------------------------------------------------------------------
-- 0. Preflight: 以下查询应返回 8 个基础表，且两个外键目标列均为 bigint unsigned。
--    若不满足，停止执行，不要修改或重建基础表。
-- ---------------------------------------------------------------------------

SELECT
    COUNT(*) AS existing_base_table_count
FROM information_schema.TABLES
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_TYPE = 'BASE TABLE'
  AND TABLE_NAME IN (
      'app_user',
      'category',
      'restaurant',
      'dish',
      'favorite',
      'dish_rating',
      'restaurant_submission',
      'dish_submission'
  );

SELECT
    TABLE_NAME,
    COLUMN_NAME,
    COLUMN_TYPE,
    IS_NULLABLE
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND (
      (TABLE_NAME = 'app_user' AND COLUMN_NAME = 'user_id')
      OR
      (TABLE_NAME = 'dish' AND COLUMN_NAME = 'dish_id')
  )
ORDER BY TABLE_NAME, COLUMN_NAME;

-- ---------------------------------------------------------------------------
-- 1. community_note：笔记主体及审核状态
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS community_note (
    note_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BIGINT UNSIGNED NOT NULL,
    title VARCHAR(255) NOT NULL,
    content TEXT NOT NULL,
    status ENUM('pending', 'approved', 'rejected', 'offline')
        NOT NULL DEFAULT 'pending',
    reviewer_id BIGINT UNSIGNED NULL,
    review_comment VARCHAR(500) NULL,
    reviewed_at DATETIME NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,
    deleted_at DATETIME NULL,

    PRIMARY KEY (note_id),
    KEY idx_community_note_public (
        status,
        deleted_at,
        created_at,
        note_id
    ),
    KEY idx_community_note_user (
        user_id,
        deleted_at,
        created_at,
        note_id
    ),
    KEY idx_community_note_reviewer (reviewer_id),

    CONSTRAINT fk_community_note_user
        FOREIGN KEY (user_id)
        REFERENCES app_user(user_id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_community_note_reviewer
        FOREIGN KEY (reviewer_id)
        REFERENCES app_user(user_id)
        ON DELETE SET NULL,

    CONSTRAINT chk_community_note_title_nonempty
        CHECK (CHAR_LENGTH(TRIM(title)) > 0),

    CONSTRAINT chk_community_note_content_nonempty
        CHECK (CHAR_LENGTH(TRIM(content)) > 0)
) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci
  COMMENT='V1.0 独立社区笔记；不关联餐厅或菜品';

-- ---------------------------------------------------------------------------
-- 2. community_note_image：笔记图片路径及展示顺序
--    sort_order 只能为 1..9，且同一 note_id 下唯一，因此数据库层面最多 9 张。
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS community_note_image (
    image_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    note_id BIGINT UNSIGNED NOT NULL,
    image_path VARCHAR(500) NOT NULL,
    sort_order TINYINT UNSIGNED NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (image_id),
    UNIQUE KEY uk_community_note_image_order (note_id, sort_order),

    CONSTRAINT fk_community_note_image_note
        FOREIGN KEY (note_id)
        REFERENCES community_note(note_id)
        ON DELETE CASCADE,

    CONSTRAINT chk_community_note_image_sort_order
        CHECK (sort_order BETWEEN 1 AND 9)
) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci
  COMMENT='社区笔记图片；每篇笔记最多 9 张';

-- ---------------------------------------------------------------------------
-- 3. dish_favorite：用户收藏菜品
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS dish_favorite (
    user_id BIGINT UNSIGNED NOT NULL,
    dish_id BIGINT UNSIGNED NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (user_id, dish_id),
    KEY idx_dish_favorite_dish (dish_id),

    CONSTRAINT fk_dish_favorite_user
        FOREIGN KEY (user_id)
        REFERENCES app_user(user_id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_dish_favorite_dish
        FOREIGN KEY (dish_id)
        REFERENCES dish(dish_id)
        ON DELETE RESTRICT
) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci
  COMMENT='用户收藏菜品关系';

-- ---------------------------------------------------------------------------
-- 4. note_like：用户点赞笔记
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS note_like (
    user_id BIGINT UNSIGNED NOT NULL,
    note_id BIGINT UNSIGNED NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (user_id, note_id),
    KEY idx_note_like_note (note_id),

    CONSTRAINT fk_note_like_user
        FOREIGN KEY (user_id)
        REFERENCES app_user(user_id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_note_like_note
        FOREIGN KEY (note_id)
        REFERENCES community_note(note_id)
        ON DELETE CASCADE
) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci
  COMMENT='用户点赞社区笔记关系';

-- ---------------------------------------------------------------------------
-- 5. note_favorite：用户收藏笔记
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS note_favorite (
    user_id BIGINT UNSIGNED NOT NULL,
    note_id BIGINT UNSIGNED NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (user_id, note_id),
    KEY idx_note_favorite_note (note_id),

    CONSTRAINT fk_note_favorite_user
        FOREIGN KEY (user_id)
        REFERENCES app_user(user_id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_note_favorite_note
        FOREIGN KEY (note_id)
        REFERENCES community_note(note_id)
        ON DELETE CASCADE
) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci
  COMMENT='用户收藏社区笔记关系';

-- 迁移完成后运行：
-- database/validation/verify_002_community_tables.sql
--
-- 预期新增：
--   5 张表
--   9 个外键约束
--   3 个 CHECK 约束（全部 ENFORCED）
--   4 个关系唯一约束（dish_favorite / note_like / note_favorite 主键，
--                       community_note_image 的 note_id + sort_order 唯一键）
--
-- 注意：点赞/收藏仅允许对 approved 且未删除笔记操作，必须由后端事务校验；
--       用户删除笔记使用逻辑删除，并在同一业务事务中清理图片行、点赞和收藏关系。
