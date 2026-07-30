"""
11_bulk_add_basti_range_districts.py

बस्ती परिक्षेत्र के तीनों जनपद — बस्ती, सिद्धार्थनगर, संतकबीरनगर — एक साथ जोड़ने
की स्क्रिप्ट। यह 03_bulk_add_district.py जैसी ही है, बस एक बार में 3 जिले प्रोसेस
कर देती है (बार-बार मैनुअली फ़ाइल बदलकर चलाने की ज़रूरत नहीं)।

✅ फिक्स: पुरानी 03_bulk_add_district.py स्क्रिप्ट में "संतकबीरनगर" के लिए
DISTRICT_RANGE_MAP और DISTRICT_USERNAME_SLUG में अलग-अलग spelling थी
("संतकबीरनगर" बनाम "सन्त कबीर नगर") — यहाँ दोनों जगह एक ही spelling
("संतकबीरनगर", बिना स्पेस) रखी गई है, जैसा आपने कन्फर्म किया।

चलाने से पहले:
1) 05_migration_range_zone_hierarchy.sql पहले से चल चुका हो (बस्ती परिक्षेत्र
   पहले से DB में मौजूद होनी चाहिए — आपके सिस्टम में पहले से है)।
2) तीनों Excel फ़ाइलें इसी फ़ोल्डर में हों:
   - thana_input_Basti.xlsx
   - thana_input_siddharthnagar.xlsx
   - thana_input_Santkabirnagar.xlsx
   (हर एक में 3 कॉलम: सर्किल, थाना, CUG_मोबाइल)

चलाएँ:
    pip install bcrypt mysql-connector-python openpyxl pandas --break-system-packages
    python 11_bulk_add_basti_range_districts.py

आउटपुट:
- DB में तीनों जिले + circles + thanas + portal_users (role='thana') + district_hq
  लॉगिन बन जाएँगे, और बस्ती परिक्षेत्र से लिंक भी हो जाएँगे
- credentials_बस्ती.xlsx, credentials_सिद्धार्थनगर.xlsx, credentials_संतकबीरनगर.xlsx
  — तीन अलग-अलग फ़ाइलें बनेंगी, हर एक में उस जिले के सारे यूज़रनेम/पासवर्ड
"""

import random
import string
import bcrypt
import mysql.connector
import pandas as pd

# ============================ यहाँ बदलें (ज़रूरत पड़े तो) ====================
DB_HOST = "localhost"
DB_USER = "root"
# DB_PASS = "Virajsri2026"
# DB_NAME = "blr_police"

DB_PASS = "Virajsri@2026"
DB_NAME = "balrampur_police"

# ✅ इसी क्रम में प्रोसेस होंगे — (जिला-नाम, Excel फ़ाइल का नाम)
DISTRICTS_TO_ADD = [
    ("बस्ती",         "thana_input_Basti.xlsx"),
    ("सिद्धार्थनगर",   "thana_input_siddharthnagar.xlsx"),
    ("संतकबीरनगर",    "thana_input_Santkabirnagar.xlsx"),
]

# ✅ हर जिला किस परिक्षेत्र में आता है
DISTRICT_RANGE_MAP = {
    "बलरामपुर":       "देवीपाटन परिक्षेत्र",
    "बहराइच":         "देवीपाटन परिक्षेत्र",
    "गोण्डा":          "देवीपाटन परिक्षेत्र",
    "श्रावस्ती":       "देवीपाटन परिक्षेत्र",
    "बस्ती":          "बस्ती परिक्षेत्र",
    "सिद्धार्थनगर":    "बस्ती परिक्षेत्र",
    "संतकबीरनगर":     "बस्ती परिक्षेत्र",   # ✅ फिक्स: पुराने वाले से नाम मेल कराया
    "गोरखपुर":        "गोरखपुर परिक्षेत्र",
    "देवरिया":        "गोरखपुर परिक्षेत्र",
    "महराजगंज":       "गोरखपुर परिक्षेत्र",
    "कुशीनगर":        "गोरखपुर परिक्षेत्र",
}

# ✅ जनपद-HQ (व्यू-ओनली) लॉगिन का फिक्स्ड यूज़रनेम — district_<slug>
DISTRICT_USERNAME_SLUG = {
    "बलरामपुर":       "balrampur",
    "बहराइच":         "bahraich",
    "गोण्डा":          "gonda",
    "श्रावस्ती":       "shrawasti",
    "बस्ती":          "basti",
    "सिद्धार्थनगर":    "siddharthnagar",
    "संतकबीरनगर":     "santkabirnagar",   # ✅ फिक्स: अब district_name से मेल खाता है
    "गोरखपुर":        "gorakhpur",
    "देवरिया":        "deoria",
    "महराजगंज":       "maharajganj",
    "कुशीनगर":        "kushinagar",
}
# =============================================================================


def generate_one_time_password(mobile_number: str) -> str:
    last4 = str(mobile_number)[-4:]
    rand2 = "".join(random.choices(string.ascii_uppercase + string.ascii_lowercase, k=2))
    return f"thana@{last4}{rand2}"


def hash_pw(plain_password: str) -> str:
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def resolve_unique_thana_name(cursor, district_id: int, district_name: str, thana_name: str) -> str:
    """पूरे DB में (सभी जिलों में मिलाकर) थाना-नाम टकराव जांचकर यूनिक बनाता है।"""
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
        print(f"   ⚠️ परिक्षेत्र '{range_name}' DB में नहीं मिली।")
        return
    range_id = row[0]

    cursor.execute("SELECT range_id FROM districts WHERE id = %s", (district_id,))
    current_range_id = cursor.fetchone()[0]
    if current_range_id is not None:
        print(f"   ℹ️ '{district_name}' पहले से किसी परिक्षेत्र से जुड़ा है — कुछ नहीं बदला।")
        return

    cursor.execute("UPDATE districts SET range_id = %s WHERE id = %s", (range_id, district_id))
    conn.commit()
    print(f"   ✅ '{district_name}' को '{range_name}' से जोड़ दिया गया।")


def ensure_district_hq_login(cursor, conn, district_id: int, district_name: str):
    slug = DISTRICT_USERNAME_SLUG.get(district_name)
    if slug is None:
        print(f"   ⚠️ '{district_name}' के लिए DISTRICT_USERNAME_SLUG में कोई नाम नहीं मिला।")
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
        "डिफ़ॉल्ट (वन-टाइम) पासवर्ड": one_time_password
    }


def process_one_district(cursor, conn, district_name: str, input_excel: str):
    print(f"\n{'='*70}\n📍 जिला प्रोसेस हो रहा है: {district_name}  (Excel: {input_excel})\n{'='*70}")

    df = pd.read_excel(input_excel)
    df.columns = ["सर्किल", "थाना", "CUG_मोबाइल"]
    df["CUG_मोबाइल"] = df["CUG_मोबाइल"].astype(str).str.strip()
    df["सर्किल"] = df["सर्किल"].astype(str).str.strip()
    df["थाना"] = df["थाना"].astype(str).str.strip()

    # ---- बेसिक वैलिडेशन ----
    errors = []
    if df["CUG_मोबाइल"].duplicated().any():
        dupes = df[df["CUG_मोबाइल"].duplicated()]["CUG_मोबाइल"].tolist()
        errors.append(f"डुप्लीकेट मोबाइल नंबर मिले: {dupes}")
    if df["थाना"].duplicated().any():
        dupes = df[df["थाना"].duplicated()]["थाना"].tolist()
        errors.append(f"डुप्लीकेट थाना नाम मिले: {dupes}")
    for _, row in df.iterrows():
        mobile_digits = row["CUG_मोबाइल"].replace(".0", "")
        if not mobile_digits.isdigit() or len(mobile_digits) != 10:
            errors.append(f"अमान्य मोबाइल नंबर: {row['CUG_मोबाइल']} (थाना: {row['थाना']})")

    if errors:
        print(f"❌ '{district_name}' की Excel में समस्याएँ मिलीं — इसे छोड़ा गया:")
        for e in errors:
            print("   -", e)
        return []

    # ---- 1) जिला ----
    cursor.execute("INSERT IGNORE INTO districts (district_name) VALUES (%s)", (district_name,))
    conn.commit()
    cursor.execute("SELECT id FROM districts WHERE district_name = %s", (district_name,))
    district_id = cursor.fetchone()[0]

    print(f"🔗 '{district_name}' को परिक्षेत्र से जोड़ रहे हैं...")
    ensure_district_range_link(cursor, conn, district_id, district_name)

    print(f"👤 '{district_name}' के लिए जनपद-HQ लॉगिन बना रहे हैं...")
    district_hq_credential_row = ensure_district_hq_login(cursor, conn, district_id, district_name)
    print()

    # ---- 2) सर्किल ----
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

    # ---- 3) थाने + 4) लॉगिन यूज़र ----
    credentials_rows = []
    inserted_thana, inserted_user, skipped = 0, 0, 0

    for _, row in df.iterrows():
        thana_name_raw = row["थाना"]
        circle_name = row["सर्किल"]
        mobile = row["CUG_मोबाइल"].replace(".0", "")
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
        inserted_user += 1

        credentials_rows.append({
            "जनपद": district_name,
            "सर्किल": circle_name,
            "थाना": thana_name,
            "यूज़रनेम (CUG मोबाइल)": mobile,
            "डिफ़ॉल्ट (वन-टाइम) पासवर्ड": one_time_password
        })

    conn.commit()

    if district_hq_credential_row is not None:
        credentials_rows.insert(0, district_hq_credential_row)

    output_excel = f"credentials_{district_name}.xlsx"
    if credentials_rows:
        pd.DataFrame(credentials_rows).to_excel(output_excel, index=False)
        print(f"\n✅ पूरा हुआ — {district_name} जिला जोड़ा गया।")
        print(f"   थाने डाले: {inserted_thana} | नए यूज़र: {inserted_user} | पहले से मौजूद: {skipped}")
        print(f"   📄 क्रेडेंशियल्स फाइल तैयार: {output_excel}")
    else:
        print(f"\nℹ️ '{district_name}' के लिए कोई नया यूज़र नहीं बना (सब पहले से मौजूद थे)।")

    return credentials_rows


def main():
    conn = mysql.connector.connect(
        host=DB_HOST, user=DB_USER, password=DB_PASS, database=DB_NAME,
        charset="utf8mb4", use_unicode=True
    )
    cursor = conn.cursor()
    cursor.execute("SET NAMES utf8mb4;")

    for district_name, input_excel in DISTRICTS_TO_ADD:
        process_one_district(cursor, conn, district_name, input_excel)

    cursor.close()
    conn.close()

    print("\n" + "="*70)
    print("🎉 सभी तीन जिले (बस्ती, सिद्धार्थनगर, संतकबीरनगर) प्रोसेस हो गए।")
    print("   हर जिले की अलग credentials_<जिला>.xlsx फ़ाइल बन चुकी है — सुरक्षित")
    print("   रखें, संबंधित थानों को भेजने के बाद डिलीट कर दें (इनमें पासवर्ड")
    print("   प्लेन-टेक्स्ट में हैं)।")
    print("="*70)


if __name__ == "__main__":
    main()
