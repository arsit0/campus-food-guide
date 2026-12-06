-- 中深觅食 V1.0 社区表行为约束回归测试
-- Run only after:
--   1) Phase 1 eight-table database is initialized
--   2) database/migrations/002_add_community_notes_and_favorites.sql is applied
--   3) database/validation/verify_002_community_tables.sql passes
--
-- This script creates a stored procedure, inserts temporary test rows inside a
-- transaction, verifies expected failures, and ROLLBACKs all test data.
-- Requires CREATE ROUTINE privilege. Run the entire file as a script.

DROP PROCEDURE IF EXISTS test_community_migration_002;

DELIMITER $$

CREATE PROCEDURE test_community_migration_002()
BEGIN
    DECLARE v_user_id BIGINT UNSIGNED;
    DECLARE v_category_id INT UNSIGNED;
    DECLARE v_restaurant_id BIGINT UNSIGNED;
    DECLARE v_dish_id BIGINT UNSIGNED;
    DECLARE v_note_id BIGINT UNSIGNED;
    DECLARE v_count INT DEFAULT 0;
    DECLARE v_expected_error TINYINT DEFAULT 0;
    DECLARE v_status VARCHAR(20);
    DECLARE v_token VARCHAR(32);

    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    START TRANSACTION;

    SET v_token = REPLACE(UUID(), '-', '');

    -- Create the minimum parent records needed by the new foreign keys.
    INSERT INTO app_user (openid, nickname)
    VALUES (CONCAT('migration-test-', v_token), 'migration test');
    SET v_user_id = LAST_INSERT_ID();

    INSERT INTO category (category_name)
    VALUES (CONCAT('mt_', v_token));
    SET v_category_id = LAST_INSERT_ID();

    INSERT INTO restaurant (name, address, latitude, longitude)
    VALUES (
        CONCAT('migration test ', v_token),
        'temporary test address',
        22.6000000,
        114.0500000
    );
    SET v_restaurant_id = LAST_INSERT_ID();

    INSERT INTO dish (restaurant_id, category_id, dish_name)
    VALUES (v_restaurant_id, v_category_id, 'migration test dish');
    SET v_dish_id = LAST_INSERT_ID();

    -- A normal note must be created in pending state.
    INSERT INTO community_note (user_id, title, content)
    VALUES (v_user_id, 'migration test note', 'temporary test content');
    SET v_note_id = LAST_INSERT_ID();

    SELECT status
      INTO v_status
      FROM community_note
     WHERE note_id = v_note_id;

    IF v_status <> 'pending' THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'FAIL: new notes must default to pending';
    END IF;

    -- Nine images with unique sort_order values must be accepted.
    INSERT INTO community_note_image (note_id, image_path, sort_order)
    SELECT
        v_note_id,
        CONCAT('migration-test/', n, '.jpg'),
        n
    FROM (
        SELECT 1 AS n UNION ALL SELECT 2 UNION ALL SELECT 3
        UNION ALL SELECT 4 UNION ALL SELECT 5 UNION ALL SELECT 6
        UNION ALL SELECT 7 UNION ALL SELECT 8 UNION ALL SELECT 9
    ) AS seq;

    SELECT COUNT(*)
      INTO v_count
      FROM community_note_image
     WHERE note_id = v_note_id;

    IF v_count <> 9 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'FAIL: nine note images should be accepted';
    END IF;

    -- Blank title must be rejected by CHECK.
    SET v_expected_error = 0;
    BEGIN
        DECLARE CONTINUE HANDLER FOR SQLEXCEPTION
            SET v_expected_error = 1;

        INSERT INTO community_note (user_id, title, content)
        VALUES (v_user_id, '   ', 'non-empty content');
    END;

    IF v_expected_error = 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'FAIL: blank note title was accepted';
    END IF;

    -- Blank content must be rejected by CHECK.
    SET v_expected_error = 0;
    BEGIN
        DECLARE CONTINUE HANDLER FOR SQLEXCEPTION
            SET v_expected_error = 1;

        INSERT INTO community_note (user_id, title, content)
        VALUES (v_user_id, 'non-empty title', '   ');
    END;

    IF v_expected_error = 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'FAIL: blank note content was accepted';
    END IF;

    -- A tenth image position must be rejected by CHECK.
    SET v_expected_error = 0;
    BEGIN
        DECLARE CONTINUE HANDLER FOR SQLEXCEPTION
            SET v_expected_error = 1;

        INSERT INTO community_note_image (note_id, image_path, sort_order)
        VALUES (v_note_id, 'migration-test/10.jpg', 10);
    END;

    IF v_expected_error = 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'FAIL: image sort_order 10 was accepted';
    END IF;

    -- A repeated image position must be rejected by UNIQUE(note_id, sort_order).
    SET v_expected_error = 0;
    BEGIN
        DECLARE CONTINUE HANDLER FOR SQLEXCEPTION
            SET v_expected_error = 1;

        INSERT INTO community_note_image (note_id, image_path, sort_order)
        VALUES (v_note_id, 'migration-test/duplicate.jpg', 1);
    END;

    IF v_expected_error = 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'FAIL: duplicate note image order was accepted';
    END IF;

    -- Each user can favorite one dish only once.
    INSERT INTO dish_favorite (user_id, dish_id)
    VALUES (v_user_id, v_dish_id);

    SET v_expected_error = 0;
    BEGIN
        DECLARE CONTINUE HANDLER FOR SQLEXCEPTION
            SET v_expected_error = 1;

        INSERT INTO dish_favorite (user_id, dish_id)
        VALUES (v_user_id, v_dish_id);
    END;

    IF v_expected_error = 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'FAIL: duplicate dish favorite was accepted';
    END IF;

    -- Each user can like one note only once.
    INSERT INTO note_like (user_id, note_id)
    VALUES (v_user_id, v_note_id);

    SET v_expected_error = 0;
    BEGIN
        DECLARE CONTINUE HANDLER FOR SQLEXCEPTION
            SET v_expected_error = 1;

        INSERT INTO note_like (user_id, note_id)
        VALUES (v_user_id, v_note_id);
    END;

    IF v_expected_error = 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'FAIL: duplicate note like was accepted';
    END IF;

    -- Each user can favorite one note only once.
    INSERT INTO note_favorite (user_id, note_id)
    VALUES (v_user_id, v_note_id);

    SET v_expected_error = 0;
    BEGIN
        DECLARE CONTINUE HANDLER FOR SQLEXCEPTION
            SET v_expected_error = 1;

        INSERT INTO note_favorite (user_id, note_id)
        VALUES (v_user_id, v_note_id);
    END;

    IF v_expected_error = 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'FAIL: duplicate note favorite was accepted';
    END IF;

    -- A missing note must be rejected by the note_like foreign key.
    SET v_expected_error = 0;
    BEGIN
        DECLARE CONTINUE HANDLER FOR SQLEXCEPTION
            SET v_expected_error = 1;

        INSERT INTO note_like (user_id, note_id)
        VALUES (v_user_id, CAST('18446744073709551615' AS UNSIGNED));
    END;

    IF v_expected_error = 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'FAIL: note_like accepted a missing note';
    END IF;

    -- Physical deletion is not the product delete flow, but FK cascades must
    -- still clean child rows if a future maintenance operation hard-deletes.
    DELETE FROM community_note
     WHERE note_id = v_note_id;

    SELECT COUNT(*)
      INTO v_count
      FROM community_note_image
     WHERE note_id = v_note_id;

    IF v_count <> 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'FAIL: note image rows did not cascade';
    END IF;

    SELECT COUNT(*)
      INTO v_count
      FROM note_like
     WHERE note_id = v_note_id;

    IF v_count <> 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'FAIL: note like rows did not cascade';
    END IF;

    SELECT COUNT(*)
      INTO v_count
      FROM note_favorite
     WHERE note_id = v_note_id;

    IF v_count <> 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT = 'FAIL: note favorite rows did not cascade';
    END IF;

    ROLLBACK;

    SELECT
        'PASS' AS result,
        'pending default; 9 images accepted; blank title/content rejected; image limit and order uniqueness enforced; duplicate dish favorite/note like/note favorite rejected; note foreign key enforced; child rows cascade on hard delete; all temporary data rolled back' AS checks;
END$$

DELIMITER ;

CALL test_community_migration_002();

DROP PROCEDURE IF EXISTS test_community_migration_002;
