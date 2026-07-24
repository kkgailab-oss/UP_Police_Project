-- =============================================================================
-- मल्टी-डिस्ट्रिक्ट सपोर्ट हेतु माइग्रेशन स्क्रिप्ट
-- इसे एक बार चलाना है (phpMyAdmin / mysql CLI से)। पुराना डेटा (employees,
-- duty_allocations आदि) बिल्कुल सुरक्षित रहेगा — यह सिर्फ नई टेबल्स जोड़ती है।
-- =============================================================================

USE blr_police;

-- -----------------------------------------------------------------------------
-- 1) जनपद (Districts)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS districts (
    id INT AUTO_INCREMENT PRIMARY KEY,
    district_name VARCHAR(100) NOT NULL UNIQUE,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 2) सर्किल (हर जनपद के अंदर कई सर्किल)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS circles (
    id INT AUTO_INCREMENT PRIMARY KEY,
    district_id INT NOT NULL,
    circle_name VARCHAR(150) NOT NULL,
    circle_username VARCHAR(50) DEFAULT NULL,   -- सर्किल लॉगिन हेतु (वैकल्पिक)
    FOREIGN KEY (district_id) REFERENCES districts(id),
    UNIQUE KEY uniq_district_circle (district_id, circle_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 3) थाना (हर सर्किल के अंदर कई थाने)
--    ⚠️ thana_name का वर्तनी (spelling) बिल्कुल वही रहनी चाहिए जो employees.Thana
--    और duty_allocations.thana कॉलम में इस्तेमाल होगी — यही दोनों को जोड़ता है।
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS thanas (
    id INT AUTO_INCREMENT PRIMARY KEY,
    district_id INT NOT NULL,
    circle_id INT NOT NULL,
    thana_name VARCHAR(150) NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    FOREIGN KEY (district_id) REFERENCES districts(id),
    FOREIGN KEY (circle_id) REFERENCES circles(id),
    UNIQUE KEY uniq_district_thana (district_id, thana_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 4) पोर्टल यूज़र्स (लॉगिन क्रेडेंशियल्स — hashed password, must_change_password)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS portal_users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) NOT NULL UNIQUE,          -- CUG मोबाइल नंबर या hq_master
    password_hash VARCHAR(255) NOT NULL,           -- bcrypt hash, कभी plain text नहीं
    role ENUM('hq','circle','thana') NOT NULL,
    district_id INT NULL,
    circle_id INT NULL,
    thana_id INT NULL,
    must_change_password BOOLEAN DEFAULT TRUE,
    is_active BOOLEAN DEFAULT TRUE,
    last_password_change TIMESTAMP NULL DEFAULT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (district_id) REFERENCES districts(id),
    FOREIGN KEY (circle_id) REFERENCES circles(id),
    FOREIGN KEY (thana_id) REFERENCES thanas(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 5) बलरामपुर (मौजूदा डेटा) को नई टेबल्स में सीड करना — ताकि पुराना कुछ न टूटे
-- -----------------------------------------------------------------------------
INSERT IGNORE INTO districts (district_name) VALUES ('बलरामपुर');

SET @balrampur_id = (SELECT id FROM districts WHERE district_name = 'बलरामपुर');

INSERT IGNORE INTO circles (district_id, circle_name, circle_username) VALUES
    (@balrampur_id, 'सर्किल नगर',      'circle_nagar'),
    (@balrampur_id, 'सर्किल ललिया',    'circle_lalia'),
    (@balrampur_id, 'सर्किल तुलसीपुर', 'circle_tulsipur'),
    (@balrampur_id, 'सर्किल उतरौला',   'circle_utraula');

-- नोट: नीचे थाना-सर्किल मैपिंग आपके CIRCLE_THANA_MAP से ली गई है
SET @c_nagar     = (SELECT id FROM circles WHERE district_id=@balrampur_id AND circle_name='सर्किल नगर');
SET @c_lalia     = (SELECT id FROM circles WHERE district_id=@balrampur_id AND circle_name='सर्किल ललिया');
SET @c_tulsipur  = (SELECT id FROM circles WHERE district_id=@balrampur_id AND circle_name='सर्किल तुलसीपुर');
SET @c_utraula   = (SELECT id FROM circles WHERE district_id=@balrampur_id AND circle_name='सर्किल उतरौला');

INSERT IGNORE INTO thanas (district_id, circle_id, thana_name) VALUES
    (@balrampur_id, @c_nagar,    'कोतवाली नगर'),
    (@balrampur_id, @c_nagar,    'कोतवाली देहात'),
    (@balrampur_id, @c_nagar,    'गौरा चौराहा'),
    (@balrampur_id, @c_nagar,    'महिला थाना'),
    (@balrampur_id, @c_nagar,    'ए0एच0टी0 थाना'),
    (@balrampur_id, @c_nagar,    'साइबर क्राइम थाना'),
    (@balrampur_id, @c_lalia,    'ललिया'),
    (@balrampur_id, @c_lalia,    'महाराजगंज'),
    (@balrampur_id, @c_lalia,    'हरैया'),
    (@balrampur_id, @c_tulsipur, 'तुलसीपुर'),
    (@balrampur_id, @c_tulsipur, 'कोतवाली जरवा'),
    (@balrampur_id, @c_tulsipur, 'गैसड़ी'),
    (@balrampur_id, @c_tulsipur, 'पचपेड़वा'),
    (@balrampur_id, @c_utraula,  'उतरौला'),
    (@balrampur_id, @c_utraula,  'रेहरा बाज़ार'),
    (@balrampur_id, @c_utraula,  'गैड़ास बुजुर्ग'),
    (@balrampur_id, @c_utraula,  'सादुल्लानगर'),
    (@balrampur_id, @c_utraula,  'श्रीदत्तगंज');

-- नोट: 'रिजर्व पुलिस लाइन' किसी सर्किल में मैप नहीं थी (आपके CIRCLE_THANA_MAP में
-- नहीं थी) — इसे किसी उचित सर्किल में डाल दें, अभी 'सर्किल नगर' में डाल रहा हूँ:
INSERT IGNORE INTO thanas (district_id, circle_id, thana_name) VALUES
    (@balrampur_id, @c_nagar, 'रिजर्व पुलिस लाइन');

-- -----------------------------------------------------------------------------
-- 6) मौजूदा यूज़रनेम/पासवर्ड को portal_users में लाना
--    ⚠️ password_hash कॉलम में अभी pipeline/स्क्रिप्ट से bcrypt hash डलेगा
--    (नीचे दी गई migrate_existing_passwords.py फाइल चलाएँ) — यहाँ SQL से सीधे
--    plain-text नहीं डाल रहे क्योंकि bcrypt hashing SQL में नहीं होती।
-- -----------------------------------------------------------------------------
-- (यह हिस्सा 02_migrate_existing_users.py स्क्रिप्ट से होगा, यहाँ सिर्फ ढांचा है)

SELECT '✅ माइग्रेशन टेबल्स सफलतापूर्वक बन गईं। अब 02_migrate_existing_users.py चलाएँ।' AS STATUS;
