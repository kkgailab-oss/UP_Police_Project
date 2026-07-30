"""
यह स्क्रिप्ट उन जिलों के लिए जनपद-HQ (व्यू-ओनली) लॉगिन बनाती है जो
"जनपद-HQ अपने-आप बने" वाली सुविधा जुड़ने से पहले ही DB में बन चुके थे
(यानी बलरामपुर और बहराइच)। आगे से नए जिलों के लिए यह अपने-आप
03_bulk_add_district.py से बन जाएगा, इस स्क्रिप्ट की ज़रूरत नहीं पड़ेगी।

चलाएँ: python 08_backfill_district_hq_logins.py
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

# ✅ जितने भी पहले से मौजूद जिलों के लिए backfill करना है, यहाँ लिखें
DISTRICT_USERNAME_SLUG = {
    "बलरामपुर": "balrampur",
    "बहराइच": "bahraich",
}

OUTPUT_EXCEL = "credentials_district_hq_backfill.xlsx"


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

    for district_name, slug in DISTRICT_USERNAME_SLUG.items():
        cursor.execute("SELECT id FROM districts WHERE district_name = %s", (district_name,))
        row = cursor.fetchone()
        if row is None:
            print(f"⚠️ जिला '{district_name}' DB में नहीं मिला — छोड़ा गया।")
            continue
        district_id = row[0]

        username = f"district_{slug}"
        cursor.execute("SELECT id FROM portal_users WHERE username = %s", (username,))
        if cursor.fetchone() is not None:
            print(f"ℹ️ '{username}' पहले से मौजूद है — छोड़ा गया।")
            continue

        one_time_password = f"district@{slug[:4]}{random.randint(10, 99)}"
        cursor.execute(
            """INSERT INTO portal_users
               (username, password_hash, role, district_id, must_change_password, is_active)
               VALUES (%s, %s, 'district_hq', %s, TRUE, TRUE)""",
            (username, hash_pw(one_time_password), district_id)
        )
        conn.commit()
        print(f"✅ जनपद-HQ लॉगिन बना: {username}")

        credentials_rows.append({
            "जनपद": district_name,
            "यूज़रनेम": username,
            "डिफ़ॉल्ट (वन-टाइम) पासवर्ड": one_time_password
        })

    cursor.close()
    conn.close()

    if credentials_rows:
        pd.DataFrame(credentials_rows).to_excel(OUTPUT_EXCEL, index=False)
        print(f"\n📄 क्रेडेंशियल्स फाइल तैयार: {OUTPUT_EXCEL}")
    else:
        print("\nℹ️ कोई नया जनपद-HQ लॉगिन नहीं बना (सब पहले से मौजूद थे)।")


if __name__ == "__main__":
    main()
