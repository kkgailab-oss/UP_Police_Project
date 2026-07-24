-- =============================================================================
-- परिक्षेत्र (Range) + जोन (Zone) हायरार्की — माइग्रेशन स्क्रिप्ट
-- यह एक बार चलानी है। मौजूदा डेटा (districts, thanas, employees, duty_allocations,
-- portal_users) बिल्कुल सुरक्षित रहेगा — यह सिर्फ नई टेबल्स/कॉलम जोड़ती है।
-- =============================================================================

USE blr_police;

-- -----------------------------------------------------------------------------
-- 1) जोन (Zone) — सबसे ऊपर की परत
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS zones (
    id INT AUTO_INCREMENT PRIMARY KEY,
    zone_name VARCHAR(100) NOT NULL UNIQUE,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 2) परिक्षेत्र (Range) — हर परिक्षेत्र किसी एक जोन के अंदर
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ranges (
    id INT AUTO_INCREMENT PRIMARY KEY,
    range_name VARCHAR(100) NOT NULL UNIQUE,
    zone_id INT NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    FOREIGN KEY (zone_id) REFERENCES zones(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 3) districts टेबल में range_id जोड़ना (हर जिला किसी एक परिक्षेत्र के अंदर)
--    ⚠️ पुराने MySQL वर्ज़न में भी चले, इसलिए information_schema से जांचकर जोड़ रहे हैं
-- -----------------------------------------------------------------------------
SET @col_exists = (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = 'blr_police' AND TABLE_NAME = 'districts' AND COLUMN_NAME = 'range_id'
);
SET @sql_col = IF(@col_exists = 0,
    'ALTER TABLE districts ADD COLUMN range_id INT NULL',
    'SELECT "districts.range_id पहले से मौजूद है" AS info'
);
PREPARE stmt_col FROM @sql_col;
EXECUTE stmt_col;
DEALLOCATE PREPARE stmt_col;

-- FK जोड़ना (अगर पहले से न हो) — अलग से, क्योंकि IF NOT EXISTS FK पर काम नहीं करता
SET @fk_exists = (
    SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
    WHERE CONSTRAINT_SCHEMA = 'blr_police' AND TABLE_NAME = 'districts'
    AND CONSTRAINT_NAME = 'fk_districts_range'
);
SET @sql_fk = IF(@fk_exists = 0,
    'ALTER TABLE districts ADD CONSTRAINT fk_districts_range FOREIGN KEY (range_id) REFERENCES ranges(id)',
    'SELECT "fk_districts_range पहले से मौजूद है" AS info'
);
PREPARE stmt FROM @sql_fk;
EXECUTE stmt;
DEALLOCATE PREPARE stmt;

-- -----------------------------------------------------------------------------
-- 4) portal_users टेबल में range_id, zone_id जोड़ना
-- -----------------------------------------------------------------------------
SET @col_exists2 = (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = 'blr_police' AND TABLE_NAME = 'portal_users' AND COLUMN_NAME = 'range_id'
);
SET @sql_col2 = IF(@col_exists2 = 0,
    'ALTER TABLE portal_users ADD COLUMN range_id INT NULL',
    'SELECT "portal_users.range_id पहले से मौजूद है" AS info'
);
PREPARE stmt_col2 FROM @sql_col2;
EXECUTE stmt_col2;
DEALLOCATE PREPARE stmt_col2;

SET @col_exists3 = (
    SELECT COUNT(*) FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = 'blr_police' AND TABLE_NAME = 'portal_users' AND COLUMN_NAME = 'zone_id'
);
SET @sql_col3 = IF(@col_exists3 = 0,
    'ALTER TABLE portal_users ADD COLUMN zone_id INT NULL',
    'SELECT "portal_users.zone_id पहले से मौजूद है" AS info'
);
PREPARE stmt_col3 FROM @sql_col3;
EXECUTE stmt_col3;
DEALLOCATE PREPARE stmt_col3;

SET @fk_exists2 = (
    SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
    WHERE CONSTRAINT_SCHEMA = 'blr_police' AND TABLE_NAME = 'portal_users'
    AND CONSTRAINT_NAME = 'fk_portal_users_range'
);
SET @sql_fk2 = IF(@fk_exists2 = 0,
    'ALTER TABLE portal_users ADD CONSTRAINT fk_portal_users_range FOREIGN KEY (range_id) REFERENCES ranges(id)',
    'SELECT "fk_portal_users_range पहले से मौजूद है" AS info'
);
PREPARE stmt2 FROM @sql_fk2;
EXECUTE stmt2;
DEALLOCATE PREPARE stmt2;

SET @fk_exists3 = (
    SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
    WHERE CONSTRAINT_SCHEMA = 'blr_police' AND TABLE_NAME = 'portal_users'
    AND CONSTRAINT_NAME = 'fk_portal_users_zone'
);
SET @sql_fk3 = IF(@fk_exists3 = 0,
    'ALTER TABLE portal_users ADD CONSTRAINT fk_portal_users_zone FOREIGN KEY (zone_id) REFERENCES zones(id)',
    'SELECT "fk_portal_users_zone पहले से मौजूद है" AS info'
);
PREPARE stmt3 FROM @sql_fk3;
EXECUTE stmt3;
DEALLOCATE PREPARE stmt3;

-- -----------------------------------------------------------------------------
-- 5) portal_users.role में नई भूमिकाएँ जोड़ना
--    (hq_master जैसा पहले से मौजूद 'hq' रोल पूरी तरह वैसा ही रहेगा — पूरा एक्सेस)
-- -----------------------------------------------------------------------------
ALTER TABLE portal_users
    MODIFY COLUMN role ENUM('hq','circle','thana','district_hq','range_hq','zone_hq') NOT NULL;

-- -----------------------------------------------------------------------------
-- 6) जोन + 3 परिक्षेत्र सीड करना
-- -----------------------------------------------------------------------------
INSERT IGNORE INTO zones (zone_name) VALUES ('गोरखपुर जोन');
SET @zone_id = (SELECT id FROM zones WHERE zone_name = 'गोरखपुर जोन');

INSERT IGNORE INTO ranges (range_name, zone_id) VALUES
    ('देवीपाटन परिक्षेत्र', @zone_id),
    ('बस्ती परिक्षेत्र',     @zone_id),
    ('गोरखपुर परिक्षेत्र',   @zone_id);

-- -----------------------------------------------------------------------------
-- 7) मौजूदा जिलों (बलरामपुर, बहराइच) को उनके परिक्षेत्र से जोड़ना
--    (आगे नए जिले 03_bulk_add_district.py खुद अपने-आप सही परिक्षेत्र से जोड़ देगा)
-- -----------------------------------------------------------------------------
SET @range_devipatan = (SELECT id FROM ranges WHERE range_name = 'देवीपाटन परिक्षेत्र');

UPDATE districts SET range_id = @range_devipatan WHERE district_name IN ('बलरामपुर', 'बहराइच');

SELECT '✅ Range/Zone हायरार्की टेबल्स बन गईं व बलरामपुर/बहराइच जोड़ दिए गए।' AS STATUS;
