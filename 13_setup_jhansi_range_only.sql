-- =============================================================================
-- झांसी परिक्षेत्र (Jhansi Range) + कानपुर जोन (Kanpur Zone) — सेटअप व क्लीनअप स्क्रिप्ट
-- मकसद: पुराने जिलों (बलरामपुर, बहराइच, गोरखपुर, बस्ती आदि) और उनके पुराने लॉगिन
-- हटाकर डेटाबेस को केवल झांसी परिक्षेत्र (झांसी, जालौन, ललितपुर) के लिए तैयार करना।
-- =============================================================================

-- ⚠️ यदि आपका डेटाबेस नाम 'blr_police' है तो नीचे 'balrampur_police' की जगह 'blr_police' लिखें
USE balrampur_police;

-- -----------------------------------------------------------------------------
-- 1) पुराने (गैर-झांसी) यूज़र्स, थानों, सर्किल, जिलों, रेंज व जोन को सुरक्षित हटाना
--    (hq_master / role='hq' एडमिन लॉगिन सुरक्षित रहेगा)
-- -----------------------------------------------------------------------------
DELETE pu FROM portal_users pu
WHERE pu.role != 'hq';

DELETE FROM thanas
WHERE district_id IN (
    SELECT id FROM districts WHERE district_name NOT IN ('झांसी', 'जालौन', 'ललितपुर')
);

DELETE FROM circles
WHERE district_id IN (
    SELECT id FROM districts WHERE district_name NOT IN ('झांसी', 'जालौन', 'ललितपुर')
);

DELETE FROM districts
WHERE district_name NOT IN ('झांसी', 'जालौन', 'ललितपुर');

DELETE FROM ranges
WHERE range_name != 'झांसी परिक्षेत्र';

DELETE FROM zones
WHERE zone_name != 'कानपुर जोन';

-- -----------------------------------------------------------------------------
-- 2) कानपुर जोन व झांसी परिक्षेत्र सीड करना
-- -----------------------------------------------------------------------------
INSERT IGNORE INTO zones (zone_name, is_active) VALUES ('कानपुर जोन', TRUE);
SET @kanpur_zone_id = (SELECT id FROM zones WHERE zone_name = 'कानपुर जोन');

INSERT IGNORE INTO ranges (range_name, zone_id, is_active)
VALUES ('झांसी परिक्षेत्र', @kanpur_zone_id, TRUE);

SET @jhansi_range_id = (SELECT id FROM ranges WHERE range_name = 'झांसी परिक्षेत्र');

-- -----------------------------------------------------------------------------
-- 3) झांसी परिक्षेत्र के तीनों जनपद (झांसी, जालौन, ललितपुर) सीड व लिंक करना
-- -----------------------------------------------------------------------------
INSERT IGNORE INTO districts (district_name, range_id, is_active) VALUES
    ('झांसी',   @jhansi_range_id, TRUE),
    ('जालौन',   @jhansi_range_id, TRUE),
    ('ललितपुर', @jhansi_range_id, TRUE);

UPDATE districts
SET range_id = @jhansi_range_id, is_active = TRUE
WHERE district_name IN ('झांसी', 'जालौन', 'ललितपुर');

SELECT '✅ डेटाबेस अब केवल कानपुर जोन -> झांसी परिक्षेत्र (झांसी, जालौन, ललितपुर) के लिए तैयार है।' AS STATUS;
