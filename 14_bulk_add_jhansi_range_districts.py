"""
14_bulk_add_jhansi_range_districts.py

झांसी परिक्षेत्र के तीनों जनपद — झांसी, जालौन, ललितपुर — एक साथ जोड़ने की स्क्रिप्ट।

चलाने से पहले:
1) 13_setup_jhansi_range_only.sql पहले से चल चुका हो।
2) तीनों Excel फ़ाइलें इसी फ़ोल्डर में भरी हुई हों:
   - thana_input_jhansi.xlsx
   - thana_input_jalaun.xlsx
   - thana_input_lalitpur.xlsx
   (हर एक में 3 कॉलम: सर्किल, थाना, CUG_मोबाइल)

चलाएँ:
    python 14_bulk_add_jhansi_range_districts.py

आउटपुट:
- DB में तीनों जिले + circles + thanas + portal_users (role='thana') + district_hq
  लॉगिन बन जाएँगे, और झांसी परिक्षेत्र से लिंक भी हो जाएँगे।
- credentials_झांसी.xlsx, credentials_जालौन.xlsx, credentials_ललितपुर.xlsx
  — तीन अलग-अलग फ़ाइलें बनेंगी, हर एक में उस जिले के सारे यूज़रनेम/पासवर्ड।
"""

import random
import string
import bcrypt
import mysql.connector
import pandas as pd
from config_db import DBConfig

DB_HOST = DBConfig.host()
DB_PORT = DBConfig.port()
DB_USER = DBConfig.user()
DB_PASS = DBConfig.password()
DB_NAME = DBConfig.database()

DISTRICTS_TO_ADD = [
    ("झांसी",   "thana_input_jhansi.xlsx"),
    ("जालौन",   "thana_input_jalaun.xlsx"),
    ("ललितपुर", "thana_input_lalitpur.xlsx"),
]

DISTRICT_RANGE_MAP = {
    "झांसी":   "झांसी परिक्षेत्र",
    "जालौन":   "झांसी परिक्षेत्र",
    "ललितपुर": "झांसी परिक्षेत्र",
}

DISTRICT_USERNAME_SLUG = {
    "झांसी":   "jhansi",
    "जालौन":   "jalaun",
    "ललितपुर": "lalitpur",
}


def generate_one_time_password(mobile_number: str) -> str:
    last4 = str(mobile_number)[-4:]
    rand2 = "".join(random.choices(string.ascii_uppercase + string.ascii_lowercase, k=2))
    return f"thana@{last4}{rand2}"


def hash_pw(plain_password: str) -> str:
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def resolve_unique_thana_name(cursor, district_id: int, district_name: str, thana_name: str) -> str:
    """पूरे DB में थाना-नाम टकराव जांचकर यूनिक बनाता है।"""
    cursor.execute(
        "SELECT COUNT(*) FROM thanas WHERE thana_name = %s AND district_id != %s",
        (thana_name, district_id)
    )
    collision_count = cursor.fetchone()[0]
    if collision_count > 0:
        unique_name = f"{thana_name} ({district_name})"
        print(f"   ⚠️ नाम टकराव मिला: '{thana_name}' पहले से किसी और जिले में है — "
              f"अपने आप नाम बदला गया: '{unique_name}'")
        return unique_name
    return thana_name


def ensure_district_range_link(cursor, conn, district_id: int, district_name: str):
    range_name = DISTRICT_RANGE_MAP.get(district_name)
    if range_name is None:
        print(f"   ⚠️ '{district_name}' के लिए DISTRICT_RANGE_MAP में कोई परिक्षेत्र नहीं मिला।")
        return

    cursor.execute("SELECT id FROM ranges WHERE range_name = %s", (range_name,))
    row = cursor.fetchone()
    if row is None:
        print(f"   ⚠️ परिक्षेत्र '{range_name}' DB में नहीं मिली। कृपया पहले 13_setup_jhansi_range_only.sql चलाएँ।")
        return
    range_id = row[0]

    cursor.execute("UPDATE districts SET range_id = %s, is_active = TRUE WHERE id = %s", (range_id, district_id))
    conn.commit()
    print(f"   ✅ '{district_name}' को '{range_name}' से जोड़ दिया गया।")


def ensure_district_hq_login(cursor, conn, district_id: int, district_name: str):
    slug = DISTRICT_USERNAME_SLUG.get(district_name)
    if slug is None:
        return None

    username = f"district_{slug}"
    cursor.execute("SELECT id FROM portal_users WHERE username = %s", (username,))
    if cursor.fetchone() is not None:
        print(f"   ℹ️ जनपद-HQ लॉगिन '{username}' पहले से मौजूद है — कुछ नहीं बदला।")
        return None

    one_time_password = f"district@{slug[:4]}{random.randint(10, 99)}"
    cursor.execute(
        """INSERT INTO portal_users
           (username, password_hash, role, district_id, must_change_password, is_active)
           VALUES (%s, %s, 'district_hq', %s, TRUE, TRUE)""",
        (username, hash_pw(one_time_password), district_id)
    )
    conn.commit()
    print(f"   ✅ जनपद-HQ (व्यू-ओनली) लॉगिन बना: {username}")

    return {
        "जनपद": district_name,
        "सर्किल": "-- (जनपद-स्तर व्यू-ओनली) --",
        "थाना": "-- सभी थाने (सिर्फ देखना) --",
        "यूज़रनेम (CUG मोबाइल)": username,
        "डिफ़ॉल्ट (वन-टाइम) पासवर्ड": one_time_password,
    }


def process_one_district(cursor, conn, district_name: str, input_excel: str):
    print(f"\n{'='*70}\n📍 जिला प्रोसेस हो रहा है: {district_name}  (Excel: {input_excel})\n{'='*70}")

    df = pd.read_excel(input_excel)
    df = df.dropna(how="all")
    if df.empty:
        print(f"ℹ️ '{input_excel}' अभी खाली है — पहले इसमें सर्किल, थाना और CUG_मोबाइल भरें। (जनपद-HQ लॉगिन फिर भी जाँचा जा रहा है)")
        cursor.execute("INSERT IGNORE INTO districts (district_name) VALUES (%s)", (district_name,))
        conn.commit()
        cursor.execute("SELECT id FROM districts WHERE district_name = %s", (district_name,))
        district_id = cursor.fetchone()[0]
        ensure_district_range_link(cursor, conn, district_id, district_name)
        hq_row = ensure_district_hq_login(cursor, conn, district_id, district_name)
        if hq_row:
            out_excel = f"credentials_{district_name}.xlsx"
            pd.DataFrame([hq_row]).to_excel(out_excel, index=False)
            print(f"📄 जनपद-HQ क्रेडेंशियल सेव: {out_excel}")
        return

    df.columns = ["सर्किल", "थाना", "CUG_मोबाइल"]
    df["CUG_मोबाइल"] = df["CUG_मोबाइल"].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
    df["सर्किल"] = df["सर्किल"].astype(str).str.strip()
    df["थाना"] = df["थाना"].astype(str).str.strip()

    errors = []
    if df["CUG_मोबाइल"].duplicated().any():
        dupes = df[df["CUG_मोबाइल"].duplicated()]["CUG_मोबाइल"].tolist()
        errors.append(f"डुप्लीकेट मोबाइल नंबर मिले: {dupes}")
    if df["थाना"].duplicated().any():
        dupes = df[df["थाना"].duplicated()]["थाना"].tolist()
        errors.append(f"डुप्लीकेट थाना नाम मिले: {dupes}")
    for _, row in df.iterrows():
        mobile_digits = row["CUG_मोबाइल"]
        if not mobile_digits.isdigit() or len(mobile_digits) != 10:
            errors.append(f"अमान्य मोबाइल नंबर: {row['CUG_मोबाइल']} (थाना: {row['थाना']})")

    if errors:
        print(f"❌ '{district_name}' की Excel में समस्याएँ मिलीं — इसे छोड़ा गया:")
        for e in errors:
            print("   -", e)
        return

    cursor.execute("INSERT IGNORE INTO districts (district_name) VALUES (%s)", (district_name,))
    conn.commit()
    cursor.execute("SELECT id FROM districts WHERE district_name = %s", (district_name,))
    district_id = cursor.fetchone()[0]

    ensure_district_range_link(cursor, conn, district_id, district_name)
    district_hq_credential_row = ensure_district_hq_login(cursor, conn, district_id, district_name)

    circle_id_map = {}
    for circle_name in df["सर्किल"].unique():
        cursor.execute(
            "INSERT IGNORE INTO circles (district_id, circle_name) VALUES (%s, %s)",
            (district_id, circle_name)
        )
        conn.commit()
        cursor.execute(
            "SELECT id FROM circles WHERE district_id=%s AND circle_name=%s",
            (district_id, circle_name)
        )
        circle_id_map[circle_name] = cursor.fetchone()[0]

    credentials_rows = []
    inserted_thana, inserted_user, skipped = 0, 0, 0

    for _, row in df.iterrows():
        thana_name_raw = row["थाना"]
        circle_name = row["सर्किल"]
        mobile = row["CUG_मोबाइल"]
        circle_id = circle_id_map[circle_name]

        thana_name = resolve_unique_thana_name(cursor, district_id, district_name, thana_name_raw)

        cursor.execute(
            "INSERT IGNORE INTO thanas (district_id, circle_id, thana_name) VALUES (%s, %s, %s)",
            (district_id, circle_id, thana_name)
        )
        conn.commit()
        cursor.execute(
            "SELECT id FROM thanas WHERE district_id=%s AND thana_name=%s",
            (district_id, thana_name)
        )
        thana_row = cursor.fetchone()
        if thana_row is None:
            print(f"⚠️ थाना '{thana_name}' सेव नहीं हो सका — छोड़ा गया।")
            continue
        thana_id = thana_row[0]
        inserted_thana += 1

        cursor.execute("SELECT id FROM portal_users WHERE username = %s", (mobile,))
        if cursor.fetchone() is not None:
            skipped += 1
            print(f"ℹ️ {mobile} ({thana_name}) पहले से मौजूद है — छोड़ा गया।")
            continue

        one_time_password = generate_one_time_password(mobile)
        cursor.execute(
            """INSERT INTO portal_users
               (username, password_hash, role, district_id, circle_id, thana_id,
                must_change_password, is_active)
               VALUES (%s, %s, 'thana', %s, %s, %s, TRUE, TRUE)""",
            (mobile, hash_pw(one_time_password), district_id, circle_id, thana_id)
        )
        conn.commit()
        inserted_user += 1
        credentials_rows.append({
            "जनपद": district_name,
            "सर्किल": circle_name,
            "थाना": thana_name,
            "यूज़रनेम (CUG मोबाइल)": mobile,
            "डिफ़ॉल्ट (वन-टाइम) पासवर्ड": one_time_password,
        })

    if district_hq_credential_row is not None:
        credentials_rows.append(district_hq_credential_row)

    output_excel = f"credentials_{district_name}.xlsx"
    if credentials_rows:
        pd.DataFrame(credentials_rows).to_excel(output_excel, index=False)
        print(f"📄 क्रेडेंशियल्स सेव: {output_excel}")

    print(f"✅ '{district_name}' पूर्ण: थाने={inserted_thana}, नए यूज़र={inserted_user}, छोड़े गए={skipped}")


def main():
    conn = mysql.connector.connect(
        host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASS, database=DB_NAME,
        charset="utf8mb4", use_unicode=True
    )
    cursor = conn.cursor()
    cursor.execute("SET NAMES utf8mb4;")

    for district_name, excel_file in DISTRICTS_TO_ADD:
        process_one_district(cursor, conn, district_name, excel_file)

    cursor.close()
    conn.close()
    print("\n🎉 झांसी परिक्षेत्र के सभी 3 जनपद प्रोसेस हो चुके हैं!")


if __name__ == "__main__":
    main()
