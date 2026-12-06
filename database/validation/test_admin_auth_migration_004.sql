-- 中深觅食迁移 004 最小行为与约束测试
-- 仅用于独立测试库；整个测试在事务中执行并最终 ROLLBACK。
-- 测试密码哈希是占位字符串，绝不可用于真实登录或生产管理员账号。
-- 先 USE zhongshen_food。
-- 在 CI 中由 shell 检查最后一条 SELECT 的全部结果均符合预期。

SET time_zone = '+00:00';
START TRANSACTION;

INSERT INTO app_user (openid, nickname, role, status)
VALUES (NULL, 'migration-test-admin', 'admin', 'active');
SET @test_admin_user_id = LAST_INSERT_ID();

INSERT INTO admin_credential (
    user_id, username, password_hash, status, failed_login_attempts
)
VALUES (
    @test_admin_user_id,
    'migration_test_004',
    'TEST_ONLY_NOT_A_REAL_ARGON2ID_HASH',
    'active',
    0
);

INSERT INTO admin_session (token_hash, admin_user_id, expires_at)
VALUES (
    UNHEX(SHA2('migration-004-test-token', 256)),
    @test_admin_user_id,
    DATE_ADD(UTC_TIMESTAMP(), INTERVAL 1 HOUR)
);

-- 正向路径：管理员身份、凭据和未过期会话可以关联。
SET @admin_user_count = (
    SELECT COUNT(*) FROM app_user
    WHERE user_id = @test_admin_user_id AND role = 'admin' AND status = 'active'
);
SET @credential_count = (
    SELECT COUNT(*) FROM admin_credential
    WHERE user_id = @test_admin_user_id AND username = 'migration_test_004'
);
SET @session_count = (
    SELECT COUNT(*) FROM admin_session
    WHERE admin_user_id = @test_admin_user_id
      AND token_hash = UNHEX(SHA2('migration-004-test-token', 256))
      AND revoked_at IS NULL
      AND expires_at > UTC_TIMESTAMP()
);

-- 为两个负向 CHECK 测试分别创建独立管理员身份，避免主键冲突掩盖 CHECK 结果。
INSERT INTO app_user (openid, nickname, role, status)
VALUES (NULL, 'migration-test-invalid-username', 'admin', 'active');
SET @invalid_username_user_id = LAST_INSERT_ID();

INSERT INTO app_user (openid, nickname, role, status)
VALUES (NULL, 'migration-test-invalid-attempts', 'admin', 'active');
SET @invalid_attempt_user_id = LAST_INSERT_ID();

-- 反向路径：用户名格式 CHECK 必须拒绝大写字符。
INSERT IGNORE INTO admin_credential (
    user_id, username, password_hash, status, failed_login_attempts
)
VALUES (
    @invalid_username_user_id, 'Invalid_User',
    'TEST_ONLY_NOT_A_REAL_ARGON2ID_HASH', 'active', 0
);
SET @invalid_username_inserted = ROW_COUNT();

-- 反向路径：连续失败次数不得超过 5。
INSERT IGNORE INTO admin_credential (
    user_id, username, password_hash, status, failed_login_attempts
)
VALUES (
    @invalid_attempt_user_id, 'migration_test_badcount',
    'TEST_ONLY_NOT_A_REAL_ARGON2ID_HASH', 'active', 6
);
SET @invalid_attempt_count_inserted = ROW_COUNT();

-- 反向路径：会话过期时间必须晚于创建时间。
INSERT IGNORE INTO admin_session (token_hash, admin_user_id, expires_at)
VALUES (
    UNHEX(SHA2('migration-004-expired-token', 256)),
    @test_admin_user_id,
    DATE_SUB(UTC_TIMESTAMP(), INTERVAL 1 HOUR)
);
SET @expired_session_inserted = ROW_COUNT();

-- 反向路径：会话必须引用真实管理员凭据。
INSERT IGNORE INTO admin_session (token_hash, admin_user_id, expires_at)
VALUES (
    UNHEX(SHA2('migration-004-orphan-token', 256)),
    18446744073709551614,
    DATE_ADD(UTC_TIMESTAMP(), INTERVAL 1 HOUR)
);
SET @orphan_session_inserted = ROW_COUNT();

-- 输出列应依次为：1,1,1,0,0,0,0。
SELECT
    @admin_user_count AS admin_user_count,
    @credential_count AS credential_count,
    @session_count AS session_count,
    @invalid_username_inserted AS invalid_username_inserted,
    @invalid_attempt_count_inserted AS invalid_attempt_count_inserted,
    @expired_session_inserted AS expired_session_inserted,
    @orphan_session_inserted AS orphan_session_inserted;

-- 测试数据全部回滚，不留下测试管理员、凭据或会话。
ROLLBACK;
