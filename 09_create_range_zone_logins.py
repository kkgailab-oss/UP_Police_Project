"""
यह स्क्रिप्ट 3 परिक्षेत्र (देवीपाटन, बस्ती, गोरखपुर) और 1 जोन (गोरखपुर जोन) के लिए
व्यू-ओनली फिक्स्ड-यूज़रनेम लॉगिन बनाती है। डैशबोर्ड और लॉगिन-कोड App.py में पहले से
बना हुआ है (जनपद-HQ जैसा ही जनरिक कोड) — इसलिए सिर्फ DB में यूज़र बनाना काफ़ी है।

चलाएँ: python 09_create_range_zone_logins.py
"""

import random
import bcrypt
import mysql.connector
import pandas as pd

DB_HOST = "localhost"
DB_USER = "root"
# DB_PASS = "Virajsri2026"
# DB_NAME = "blr_police"



DB_PASS = "Virajsri@2026"
DB_NAME = "balrampur_police"

# ✅ फिक्स्ड यूज़रनेम मैपिंग — परिक्षेत्र
RANGE_USERNAME_MAP = {
    "देवीपाटन परिक्षेत्र": "range_devipatan",
    "बस्ती परिक्षेत्र": "range_basti",
    "गोरखपुर परिक्षेत्र": "range_gorakhpur",
}

# ✅ फिक्स्ड यूज़रनेम मैपिंग — जोन
ZONE_USERNAME_MAP = {
    "गोरखपुर जोन": "zone_gorakhpur",
}

OUTPUT_EXCEL = "credentials_range_zone.xlsx"


def hash_pw(plain_password: str) -> str:
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def main():
    conn = mysql.connector.connect(
        host=DB_HOST, user=DB_USER, password=DB_PASS, database=DB_NAME,
        charset="utf8mb4", use_unicode=True
    )
    cursor = conn.cursor()
    cursor.execute("SET NAMES utf8mb4;")

    credentials_rows = []

    # ---- 1) परिक्षेत्र लॉगिन ----
    for range_name, username in RANGE_USERNAME_MAP.items():
        cursor.execute("SELECT id FROM ranges WHERE range_name = %s", (range_name,))
        row = cursor.fetchone()
        if row is None:
            print(f"⚠️ परिक्षेत्र '{range_name}' DB में नहीं मिली — छोड़ा गया।")
            continue
        range_id = row[0]

        cursor.execute("SELECT id FROM portal_users WHERE username = %s", (username,))
        if cursor.fetchone() is not None:
            print(f"ℹ️ '{username}' पहले से मौजूद है — छोड़ा गया।")
            continue

        one_time_password = f"range@{random.randint(1000, 9999)}"
        cursor.execute(
            """INSERT INTO portal_users
               (username, password_hash, role, range_id, must_change_password, is_active)
               VALUES (%s, %s, 'range_hq', %s, TRUE, TRUE)""",
            (username, hash_pw(one_time_password), range_id)
        )
        conn.commit()
        print(f"✅ परिक्षेत्र लॉगिन बना: {username}  ({range_name})")

        credentials_rows.append({
            "स्तर": "परिक्षेत्र",
            "नाम": range_name,
            "यूज़रनेम": username,
            "डिफ़ॉल्ट (वन-टाइम) पासवर्ड": one_time_password
        })

    # ---- 2) जोन लॉगिन ----
    for zone_name, username in ZONE_USERNAME_MAP.items():
        cursor.execute("SELECT id FROM zones WHERE zone_name = %s", (zone_name,))
        row = cursor.fetchone()
        if row is None:
            print(f"⚠️ जोन '{zone_name}' DB में नहीं मिला — छोड़ा गया।")
            continue
        zone_id = row[0]

        cursor.execute("SELECT id FROM portal_users WHERE username = %s", (username,))
        if cursor.fetchone() is not None:
            print(f"ℹ️ '{username}' पहले से मौजूद है — छोड़ा गया।")
            continue

        one_time_password = f"zone@{random.randint(1000, 9999)}"
        cursor.execute(
            """INSERT INTO portal_users
               (username, password_hash, role, zone_id, must_change_password, is_active)
               VALUES (%s, %s, 'zone_hq', %s, TRUE, TRUE)""",
            (username, hash_pw(one_time_password), zone_id)
        )
        conn.commit()
        print(f"✅ जोन लॉगिन बना: {username}  ({zone_name})")

        credentials_rows.append({
            "स्तर": "जोन",
            "नाम": zone_name,
            "यूज़रनेम": username,
            "डिफ़ॉल्ट (वन-टाइम) पासवर्ड": one_time_password
        })

    cursor.close()
    conn.close()

    if credentials_rows:
        pd.DataFrame(credentials_rows).to_excel(OUTPUT_EXCEL, index=False)
        print(f"\n📄 क्रेडेंशियल्स फाइल तैयार: {OUTPUT_EXCEL}")
    else:
        print("\nℹ️ कोई नया लॉगिन नहीं बना (सब पहले से मौजूद थे)।")


if __name__ == "__main__":
    main()
