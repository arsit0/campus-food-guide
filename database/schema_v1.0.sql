-- 中深觅食 MySQL 初始化建表 V1.2
-- 目标：MySQL 8.0.16+；CHECK 约束从 8.0.16 起才会实际执行，精确版本待确认。
-- 说明：
-- 1. 初始评分和用户评分范围已确认采用 1~5。
-- 2. UNIQUE(user_id, dish_id) 表示每人每道菜一条有效评分；用户可修改自己的评分，后端必须校验用户归属。
-- 3. INITIAL_SCORE_WEIGHT 由后端配置提供，不写死在数据库中。
-- 4. 图片仅保存相对路径；文件放在后端 uploads/，不建立图片表。
-- 5. restaurant 与 dish 的 import_code 是初始采集编号，可空唯一；用户投稿记录允许为 NULL。
-- 6. 餐厅经纬度和校区固定参考坐标统一按 GCJ-02 解释；地图接口需要其他坐标系时必须显式转换。
-- 7. 团队初始餐厅坐标使用「经纬度查询定位助手」采集；用户投稿不需坐标，管理员地图搜索店名补录，坐标统一为 GCJ-02。
-- 8. 默认按校区固定参考点排序；用户可主动切换当前位置排序，用户坐标只在前端本地使用。
-- 9. openid 预留，微信登录和认证流程待确认。

-- 仅用于空库首次初始化；不要使用 mysql --force 忽略错误。
SET NAMES utf8mb4;
SET SESSION sql_mode = 'STRICT_TRANS_TABLES,NO_ZERO_IN_DATE,NO_ZERO_DATE,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION';

CREATE DATABASE IF NOT EXISTS zhongshen_food
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;
USE zhongshen_food;

CREATE TABLE app_user (
  user_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  openid VARCHAR(128) NULL UNIQUE,
  nickname VARCHAR(80) NULL,
  avatar_url VARCHAR(500) NULL,
  role ENUM('user','admin') NOT NULL DEFAULT 'user',
  status ENUM('active','disabled') NOT NULL DEFAULT 'active',
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE category (
  category_id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  category_name VARCHAR(50) NOT NULL UNIQUE,
  description VARCHAR(255) NULL,
  status ENUM('active','offline') NOT NULL DEFAULT 'active',
  sort_order INT NOT NULL DEFAULT 0,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE restaurant (
  restaurant_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  import_code VARCHAR(32) NULL UNIQUE,
  name VARCHAR(100) NOT NULL,
  address VARCHAR(255) NOT NULL,
  latitude DECIMAL(10,7) NOT NULL COMMENT 'GCJ-02 latitude in decimal degrees',
  longitude DECIMAL(10,7) NOT NULL COMMENT 'GCJ-02 longitude in decimal degrees',
  location_source VARCHAR(50) NULL,
  location_accuracy_m DECIMAL(8,2) NULL COMMENT 'Reported horizontal accuracy radius in meters',
  location_note VARCHAR(500) NULL,
  description TEXT NULL,
  cover_image_path VARCHAR(500) NULL,
  status ENUM('active','offline') NOT NULL DEFAULT 'active',
  created_by BIGINT UNSIGNED NULL,
  updated_by BIGINT UNSIGNED NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY idx_restaurant_name (name),
  KEY idx_restaurant_status (status),
  KEY idx_restaurant_lat_lon (latitude, longitude),
  CONSTRAINT fk_restaurant_created_by FOREIGN KEY (created_by) REFERENCES app_user(user_id) ON DELETE SET NULL,
  CONSTRAINT fk_restaurant_updated_by FOREIGN KEY (updated_by) REFERENCES app_user(user_id) ON DELETE SET NULL,
  CONSTRAINT chk_restaurant_import_code CHECK (import_code IS NULL OR (CHAR_LENGTH(import_code) = 5 AND REGEXP_LIKE(import_code, '^R[0-9]{4}$', 'c'))),
  CONSTRAINT chk_restaurant_lat CHECK (latitude BETWEEN -90 AND 90),
  CONSTRAINT chk_restaurant_lon CHECK (longitude BETWEEN -180 AND 180),
  CONSTRAINT chk_restaurant_accuracy CHECK (location_accuracy_m IS NULL OR location_accuracy_m >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE dish (
  dish_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  import_code VARCHAR(32) NULL UNIQUE,
  restaurant_id BIGINT UNSIGNED NOT NULL,
  category_id INT UNSIGNED NOT NULL,
  dish_name VARCHAR(100) NOT NULL,
  description TEXT NULL,
  price DECIMAL(10,2) NULL,
  image_path VARCHAR(500) NULL,
  initial_score DECIMAL(3,2) NULL,
  status ENUM('active','offline') NOT NULL DEFAULT 'active',
  created_by BIGINT UNSIGNED NULL,
  updated_by BIGINT UNSIGNED NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY idx_dish_name (dish_name),
  KEY idx_dish_restaurant_status (restaurant_id, status),
  KEY idx_dish_category_status (category_id, status),
  CONSTRAINT fk_dish_restaurant FOREIGN KEY (restaurant_id) REFERENCES restaurant(restaurant_id) ON DELETE RESTRICT,
  CONSTRAINT fk_dish_category FOREIGN KEY (category_id) REFERENCES category(category_id) ON DELETE RESTRICT,
  CONSTRAINT fk_dish_created_by FOREIGN KEY (created_by) REFERENCES app_user(user_id) ON DELETE SET NULL,
  CONSTRAINT fk_dish_updated_by FOREIGN KEY (updated_by) REFERENCES app_user(user_id) ON DELETE SET NULL,
  CONSTRAINT chk_dish_import_code CHECK (import_code IS NULL OR (CHAR_LENGTH(import_code) = 5 AND REGEXP_LIKE(import_code, '^D[0-9]{4}$', 'c'))),
  CONSTRAINT chk_dish_price CHECK (price IS NULL OR price >= 0),
  CONSTRAINT chk_dish_initial_score CHECK (initial_score IS NULL OR (initial_score >= 1 AND initial_score <= 5))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE favorite (
  user_id BIGINT UNSIGNED NOT NULL,
  restaurant_id BIGINT UNSIGNED NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (user_id, restaurant_id),
  KEY idx_favorite_restaurant (restaurant_id),
  CONSTRAINT fk_favorite_user FOREIGN KEY (user_id) REFERENCES app_user(user_id) ON DELETE RESTRICT,
  CONSTRAINT fk_favorite_restaurant FOREIGN KEY (restaurant_id) REFERENCES restaurant(restaurant_id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE dish_rating (
  rating_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT UNSIGNED NOT NULL,
  dish_id BIGINT UNSIGNED NOT NULL,
  score DECIMAL(3,2) NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uk_rating_user_dish (user_id, dish_id),
  KEY idx_rating_dish (dish_id),
  CONSTRAINT fk_rating_user FOREIGN KEY (user_id) REFERENCES app_user(user_id) ON DELETE RESTRICT,
  CONSTRAINT fk_rating_dish FOREIGN KEY (dish_id) REFERENCES dish(dish_id) ON DELETE RESTRICT,
  CONSTRAINT chk_rating_score CHECK (score >= 1 AND score <= 5)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE restaurant_submission (
  submission_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT UNSIGNED NOT NULL,
  name VARCHAR(100) NOT NULL,
  address VARCHAR(255) NOT NULL,
  latitude DECIMAL(10,7) NULL COMMENT 'GCJ-02 latitude in decimal degrees',
  longitude DECIMAL(10,7) NULL COMMENT 'GCJ-02 longitude in decimal degrees',
  location_source VARCHAR(50) NULL COMMENT 'e.g. admin_map_poi_search',
  location_accuracy_m DECIMAL(8,2) NULL COMMENT 'Reported on-site accuracy; NULL for map POI search',
  location_note VARCHAR(500) NULL,
  description TEXT NULL,
  cover_image_path VARCHAR(500) NULL,
  status ENUM('pending','approved','rejected') NOT NULL DEFAULT 'pending',
  reviewer_id BIGINT UNSIGNED NULL,
  review_note VARCHAR(500) NULL,
  reviewed_at DATETIME NULL,
  approved_restaurant_id BIGINT UNSIGNED NULL UNIQUE,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY idx_rest_submit_status_created (status, created_at),
  KEY idx_rest_submit_user (user_id, created_at),
  CONSTRAINT fk_rest_submit_user FOREIGN KEY (user_id) REFERENCES app_user(user_id) ON DELETE RESTRICT,
  CONSTRAINT fk_rest_submit_reviewer FOREIGN KEY (reviewer_id) REFERENCES app_user(user_id) ON DELETE SET NULL,
  CONSTRAINT fk_rest_submit_approved FOREIGN KEY (approved_restaurant_id) REFERENCES restaurant(restaurant_id) ON DELETE RESTRICT,
  CONSTRAINT chk_rest_submit_lat CHECK (latitude IS NULL OR latitude BETWEEN -90 AND 90),
  CONSTRAINT chk_rest_submit_lon CHECK (longitude IS NULL OR longitude BETWEEN -180 AND 180),
  CONSTRAINT chk_rest_submit_coords_pair CHECK ((latitude IS NULL AND longitude IS NULL) OR (latitude IS NOT NULL AND longitude IS NOT NULL)),
  CONSTRAINT chk_rest_submit_accuracy CHECK (location_accuracy_m IS NULL OR location_accuracy_m >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE dish_submission (
  submission_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id BIGINT UNSIGNED NOT NULL,
  restaurant_id BIGINT UNSIGNED NOT NULL,
  category_id INT UNSIGNED NOT NULL,
  dish_name VARCHAR(100) NOT NULL,
  description TEXT NULL,
  price DECIMAL(10,2) NULL,
  image_path VARCHAR(500) NULL,
  status ENUM('pending','approved','rejected') NOT NULL DEFAULT 'pending',
  reviewer_id BIGINT UNSIGNED NULL,
  review_note VARCHAR(500) NULL,
  reviewed_at DATETIME NULL,
  approved_dish_id BIGINT UNSIGNED NULL UNIQUE,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY idx_dish_submit_status_created (status, created_at),
  KEY idx_dish_submit_user (user_id, created_at),
  KEY idx_dish_submit_restaurant (restaurant_id),
  CONSTRAINT fk_dish_submit_user FOREIGN KEY (user_id) REFERENCES app_user(user_id) ON DELETE RESTRICT,
  CONSTRAINT fk_dish_submit_restaurant FOREIGN KEY (restaurant_id) REFERENCES restaurant(restaurant_id) ON DELETE RESTRICT,
  CONSTRAINT fk_dish_submit_category FOREIGN KEY (category_id) REFERENCES category(category_id) ON DELETE RESTRICT,
  CONSTRAINT fk_dish_submit_reviewer FOREIGN KEY (reviewer_id) REFERENCES app_user(user_id) ON DELETE SET NULL,
  CONSTRAINT fk_dish_submit_approved FOREIGN KEY (approved_dish_id) REFERENCES dish(dish_id) ON DELETE RESTRICT,
  CONSTRAINT chk_dish_submit_price CHECK (price IS NULL OR price >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- 开发提醒：
-- 1. 审核通过时正式数据 INSERT 与投稿 UPDATE 必须在同一事务中完成。
-- 2. 审核人是否为 admin、餐厅是否 active 等业务规则由后端校验。
-- 3. 普通用户端只查询 active 餐厅和 active 菜品；餐厅下架时其菜品也不应展示。
-- 4. 默认餐厅距离按固定校区参考点计算；用户主动选择当前位置排序时，仅在前端本地计算，不上传或保存用户坐标。
-- 5. restaurant 正式表坐标必填；restaurant_submission 待审核坐标可空，管理员地图搜索补录并转换为 GCJ-02 后才能通过审核。
-- 6. 不设置初始采集半径或运行时距离半径过滤。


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
