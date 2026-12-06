-- 中深觅食 V1.0 增量迁移 004：管理员凭据与管理端会话
-- Target: MySQL 8.0.16+（基础 13 表已在 MySQL 8.0.46 验收）
--
-- 安全与兼容边界：
-- 1. 只新增 admin_credential、admin_session 两张管理端认证支持表。
-- 2. 不修改、不重建、不覆盖已验收的 13 张业务表。
-- 3. 不写入默认管理员账号、用户名、密码或密码哈希。
-- 4. 运行前必须备份数据库，并确认当前数据库为目标中深觅食库。
-- 5. CREATE TABLE IF NOT EXISTS 不会修复已存在的错误表结构；执行后必须运行 verify_004_admin_auth.sql。
-- 6. 数据库连接和 DATETIME 写入统一使用 UTC。
--
-- 执行顺序：
--   全新库：schema_v1.0.sql -> 本迁移 004
--   原八表库：migration 002 -> 核验至 13 张业务表；migration 003（完成坐标来源审查后）与本迁移 004 相互独立
--
-- 预检：应返回 13，且 app_user.user_id 为 BIGINT UNSIGNED。
SELECT COUNT(*) AS existing_v1_business_table_count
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
      'dish_submission',
      'community_note',
      'community_note_image',
      'dish_favorite',
      'note_like',
      'note_favorite'
  );

SELECT
    TABLE_NAME,
    COLUMN_NAME,
    COLUMN_TYPE,
    IS_NULLABLE
FROM information_schema.COLUMNS
WHERE TABLE_SCHEMA = DATABASE()
  AND TABLE_NAME = 'app_user'
  AND COLUMN_NAME IN ('user_id', 'role', 'status')
ORDER BY ORDINAL_POSITION;

-- ---------------------------------------------------------------------------
-- 1. admin_credential：管理员用户名、密码哈希与账号安全状态
--
-- 一名管理员对应一条 app_user(role='admin') 和一条 admin_credential。
-- username 统一存储为小写 ASCII；password_hash 存储 Argon2id PHC 字符串。
-- failed_login_attempts 达到 5 后锁定 15 分钟；锁定期结束后，下一次密码校验前重置计数；成功登录后清零。
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS admin_credential (
    user_id BIGINT UNSIGNED NOT NULL,
    username VARCHAR(32)
        CHARACTER SET ascii
        COLLATE ascii_bin
        NOT NULL,
    password_hash VARCHAR(255)
        CHARACTER SET ascii
        COLLATE ascii_bin
        NOT NULL,
    status ENUM('active', 'disabled') NOT NULL DEFAULT 'active',
    failed_login_attempts TINYINT UNSIGNED NOT NULL DEFAULT 0,
    locked_until DATETIME NULL,
    password_changed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_login_at DATETIME NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (user_id),
    UNIQUE KEY uk_admin_credential_username (username),

    CONSTRAINT fk_admin_credential_user
        FOREIGN KEY (user_id)
        REFERENCES app_user(user_id)
        ON DELETE RESTRICT,

    CONSTRAINT chk_admin_credential_username
        CHECK (
            CHAR_LENGTH(username) BETWEEN 3 AND 32
            AND REGEXP_LIKE(username, '^[a-z0-9][a-z0-9._-]{2,31}$', 'c')
        ),

    CONSTRAINT chk_admin_credential_failed_attempts
        CHECK (failed_login_attempts <= 5)
) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci
  COMMENT='独立 Web 管理员凭据；内部身份映射到 app_user';

-- ---------------------------------------------------------------------------
-- 2. admin_session：管理端不透明会话令牌的哈希
--
-- 原始 token 只在登录响应中返回一次；数据库仅保存 SHA-256 的 32 字节摘要。
-- 管理端 token 固定有效期 8 小时，不提供 refresh token；退出登录时写 revoked_at。
-- ---------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS admin_session (
    token_hash BINARY(32) NOT NULL,
    admin_user_id BIGINT UNSIGNED NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at DATETIME NOT NULL,
    last_used_at DATETIME NULL,
    revoked_at DATETIME NULL,

    PRIMARY KEY (token_hash),
    KEY idx_admin_session_user_expiry (
        admin_user_id,
        revoked_at,
        expires_at
    ),

    CONSTRAINT fk_admin_session_credential
        FOREIGN KEY (admin_user_id)
        REFERENCES admin_credential(user_id)
        ON DELETE CASCADE,

    CONSTRAINT chk_admin_session_expiry
        CHECK (expires_at > created_at)
) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci
  COMMENT='管理端服务端会话；仅保存不透明 token 的 SHA-256 摘要';

-- 迁移完成后运行：
-- database/validation/verify_004_admin_auth.sql
-- database/validation/test_admin_auth_migration_004.sql
--
-- 预期：原 13 张业务表保持不变，新增 2 张管理端认证支持表；
--       总表数为 15，其中业务表仍为 13。
