"""
यह स्क्रिप्ट सिर्फ ONE-TIME चलानी है।
काम: आपके app.py में जो USER_CREDENTIALS / THANA_MAPPING / CIRCLE_CREDENTIALS
डिक्शनरी hardcoded हैं, उन्हें bcrypt-hash करके नई portal_users टेबल में डाल देगी।

⚠️ ज़रूरी: 01_migration_multi_district.sql पहले चला चुके हों, तभी यह चलाएँ।

चलाने का तरीका:
    pip install bcrypt mysql-connector-python --break-system-packages
    python 02_migrate_existing_users.py
"""

import bcrypt
import mysql.connector

from config_db import DBConfig

DB_HOST = DBConfig.DB_HOST
DB_USER = DBConfig.DB_USER
DB_PASS = DBConfig.DB_PASS
DB_NAME = DBConfig.DB_NAME

# ===================== आपके app.py से ज्यों का त्यों कॉपी ===================
USER_CREDENTIALS = {
    "hq_master":  "hq@123",
    "9454403019": "thana@3019",
    "9454403020": "thana@3020",
    "9454404895": "thana@4895",
    "9454403022": "thana@3022",
    "9454403025": "thana@3025",
    "9454403023": "thana@3023",
    "9454403026": "thana@3026",
    "9454403030": "thana@3030",
    "9454403021": "thana@3021",
    "9454403024": "thana@3024",
    "9454403027": "thana@3027",
    "9454403031": "thana@3031",
    "7317724235": "thana@4235",
    "9454403028": "thana@3028",
    "7398638787": "thana@8787",
    "9454403039": "thana@3039",
    "9454402345": "thana@2345",
    "7839855506": "thana@5506",
    "7839855004": "thana@5004"
}

THANA_MAPPING = {
    "9454403019": "कोतवाली नगर",
    "9454403020": "कोतवाली देहात",
    "9454404895": "महिला थाना",
    "9454403022": "गौरा चौराहा",
    "9454403025": "ललिया",
    "9454403023": "हरैया",
    "9454403026": "महाराजगंज",
    "9454403030": "तुलसीपुर",
    "9454403021": "गैसड़ी",
    "9454403024": "कोतवाली जरवा",
    "9454403027": "पचपेड़वा",
    "9454403031": "उतरौला",
    "7317724235": "श्रीदत्तगंज",
    "7398638787": "गैड़ास बुजुर्ग",
    "9454403028": "रेहरा बाज़ार",
    "9454403039": "सादुल्लानगर",
    "9454402345": "रिजर्व पुलिस लाइन",
    "7839855506": "ए0एच0टी0 थाना",
    "7839855004": "साइबर क्राइम थाना"
}

CIRCLE_CREDENTIALS = {
    "circle_nagar": "circle@1001",
    "circle_lalia": "circle@1002",
    "circle_tulsipur": "circle@1003",
    "circle_utraula": "circle@1004"
}
# =============================================================================


def hash_pw(plain_password: str) -> str:
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def main():
    conn = mysql.connector.connect(
        host=DB_HOST, user=DB_USER, password=DB_PASS, database=DB_NAME,
        charset="utf8mb4", use_unicode=True
    )
    cursor = conn.cursor()
    cursor.execute("SET NAMES utf8mb4;")

    inserted, skipped = 0, 0

    # ---- HQ यूज़र ----
    cursor.execute("SELECT id FROM portal_users WHERE username = %s", ("hq_master",))
    if cursor.fetchone() is None:
        cursor.execute(
            """INSERT INTO portal_users
               (username, password_hash, role, must_change_password, is_active)
               VALUES (%s, %s, 'hq', FALSE, TRUE)""",
            ("hq_master", hash_pw(USER_CREDENTIALS["hq_master"]))
        )
        inserted += 1
    else:
        skipped += 1

    # ---- सर्किल यूज़र ----
    for c_username, c_pass in CIRCLE_CREDENTIALS.items():
        cursor.execute("SELECT id FROM portal_users WHERE username = %s", (c_username,))
        if cursor.fetchone() is not None:
            skipped += 1
            continue
        cursor.execute(
            """INSERT INTO portal_users
               (username, password_hash, role, must_change_password, is_active)
               VALUES (%s, %s, 'circle', FALSE, TRUE)""",
            (c_username, hash_pw(c_pass))
        )
        inserted += 1

    # ---- थाना यूज़र (मौजूदा बलरामपुर वाले — password नहीं बदलेगा) ----
    for username, plain_pass in USER_CREDENTIALS.items():
        if username == "hq_master":
            continue
        thana_name = THANA_MAPPING.get(username)
        if not thana_name:
            print(f"⚠️ {username} के लिए थाना नाम नहीं मिला — छोड़ा गया।")
            continue

        cursor.execute("SELECT id FROM thanas WHERE thana_name = %s", (thana_name,))
        row = cursor.fetchone()
        if row is None:
            print(f"⚠️ थाना '{thana_name}' thanas टेबल में नहीं मिला — पहले migration.sql सही से चला लें।")
            continue
        thana_id = row[0]

        cursor.execute("SELECT district_id, circle_id FROM thanas WHERE id = %s", (thana_id,))
        district_id, circle_id = cursor.fetchone()

        cursor.execute("SELECT id FROM portal_users WHERE username = %s", (username,))
        if cursor.fetchone() is not None:
            skipped += 1
            continue

        cursor.execute(
            """INSERT INTO portal_users
               (username, password_hash, role, district_id, circle_id, thana_id,
                must_change_password, is_active)
               VALUES (%s, %s, 'thana', %s, %s, %s, FALSE, TRUE)""",
            (username, hash_pw(plain_pass), district_id, circle_id, thana_id)
        )
        inserted += 1

    conn.commit()
    cursor.close()
    conn.close()
    print(f"✅ पूरा हुआ। नए जोड़े गए: {inserted} | पहले से मौजूद (छोड़े गए): {skipped}")


if __name__ == "__main__":
    main()
