"""
नया जिला (जैसे बहराइच) + उसके सारे थाने + लॉगिन आईडी/वन-टाइम पासवर्ड
एक साथ जोड़ने की स्क्रिप्ट। बहराइच के बाद बाकी 10 जिलों के लिए भी यही स्क्रिप्ट
इस्तेमाल होगी — बस INPUT Excel बदल देनी है, कोड में कुछ नहीं बदलना।

✅ नई सुविधा (v2): अगर किसी नए जिले का थाना-नाम किसी दूसरे जिले में पहले से मौजूद
है (जैसे "कोतवाली नगर" कई जिलों में होता है), तो यह स्क्रिप्ट अपने आप उस नाम में
"(जिला-नाम)" जोड़ देगी — जैसे "कोतवाली नगर (बहराइच)" — ताकि पूरे सिस्टम में हर
थाना-नाम हमेशा यूनिक रहे। employees/duty_allocations टेबल थाना-नाम से ही जुड़ी
हैं, इसलिए यह यूनिकनेस बहुत ज़रूरी है — अब आपको खुद Excel में यह ध्यान रखने की
ज़रूरत नहीं, स्क्रिप्ट खुद संभाल लेगी।

-------------------------------------------------------------------------------
चलाने से पहले:
1) 01_migration_multi_district.sql चला चुके हों।
2) एक Excel फाइल बनाएँ (नाम: thana_input_bahraich.xlsx) कुल 3 कॉलम के साथ:

   कॉलम A: सर्किल        (उदा: सर्किल कैसरगंज)
   कॉलम B: थाना          (उदा: कोतवाली नगर बहराइच)   -- SP कार्यालय से सही नाम लें
   कॉलम C: CUG_मोबाइल    (उदा: 9454403101)            -- यही लॉगिन यूज़रनेम बनेगा

3) चलाएँ:
   pip install bcrypt mysql-connector-python openpyxl --break-system-packages
   python 03_bulk_add_district.py
-------------------------------------------------------------------------------
आउटपुट:
- DB में district + circles + thanas + portal_users (role='thana') बन जाएँगे
- credentials_बहराइच.xlsx नाम की फाइल बनेगी जिसमें हर थाने का यूज़रनेम +
  डिफ़ॉल्ट (वन-टाइम) पासवर्ड होगा — इसी को आप सम्बंधित थानों को भेज देंगे
"""

import random
import string
import bcrypt
import mysql.connector
import pandas as pd

# ============================ यहाँ बदलें ====================================
DISTRICT_NAME = "श्रावस्ती"                    # <-- नया जिला नाम
INPUT_EXCEL = "Thana_input_Shravasti.xlsx"     # <-- आपकी भरी हुई Excel फाइल
OUTPUT_EXCEL = f"credentials_{DISTRICT_NAME}.xlsx"

from config_db import DBConfig

DB_HOST = DBConfig.DB_HOST
DB_USER = DBConfig.DB_USER
DB_PASS = DBConfig.DB_PASS
DB_NAME = DBConfig.DB_NAME

# ✅ नई सुविधा: हर जिला किस परिक्षेत्र में आता है — यहीं से अपने-आप जुड़ जाएगा
DISTRICT_RANGE_MAP = {
    "बलरामपुर":       "देवीपाटन परिक्षेत्र",
    "बहराइच":         "देवीपाटन परिक्षेत्र",
    "गोण्डा":          "देवीपाटन परिक्षेत्र",
    "श्रावस्ती":       "देवीपाटन परिक्षेत्र",
    "बस्ती":          "बस्ती परिक्षेत्र",
    "सिद्धार्थनगर":    "बस्ती परिक्षेत्र",
    "संतकबीरनगर":  "बस्ती परिक्षेत्र",
    "गोरखपुर":        "गोरखपुर परिक्षेत्र",
    "देवरिया":        "गोरखपुर परिक्षेत्र",
    "महराजगंज":       "गोरखपुर परिक्षेत्र",
    "कुशीनगर":        "गोरखपुर परिक्षेत्र",
}

# ✅ नई सुविधा: जनपद-HQ (व्यू-ओनली) लॉगिन का फिक्स्ड यूज़रनेम — district_<slug>
DISTRICT_USERNAME_SLUG = {
    "बलरामपुर":       "balrampur",
    "बहराइच":         "bahraich",
    "गोण्डा":          "gonda",
    "श्रावस्ती":       "shrawasti",
    "बस्ती":          "basti",
    "सिद्धार्थनगर":    "siddharthnagar",
    "सन्त कबीर नगर":  "santkabirnagar",
    "गोरखपुर":        "gorakhpur",
    "देवरिया":        "deoria",
    "महराजगंज":       "maharajganj",
    "कुशीनगर":        "kushinagar",
}
# =============================================================================


def generate_one_time_password(mobile_number: str) -> str:
    """
    हर थाने के लिए अलग-अलग, याद रखने लायक डिफ़ॉल्ट पासवर्ड बनाता है।
    पैटर्न: थाना@ + मोबाइल के आखिरी 4 अंक + 2 रैंडम अक्षर
    उदा: 9454403101 -> थाना@3101Xk
    चाहें तो पूरी तरह रैंडम भी कर सकते हैं (नीचे कमेंट में विकल्प है)।
    """
    last4 = str(mobile_number)[-4:]
    rand2 = "".join(random.choices(string.ascii_uppercase + string.ascii_lowercase, k=2))
    return f"thana@{last4}{rand2}"

    # ---- पूरी तरह रैंडम पासवर्ड चाहिए तो ऊपर की जगह यह इस्तेमाल करें ----
    # chars = string.ascii_letters + string.digits
    # return "".join(random.choices(chars, k=8))


def hash_pw(plain_password: str) -> str:
    return bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def resolve_unique_thana_name(cursor, district_id: int, district_name: str, thana_name: str) -> str:
    """
    ✅ पूरे डेटाबेस में (सभी जिलों में मिलाकर) यह थाना-नाम पहले से किसी और जिले में
    मौजूद है या नहीं जांचता। अगर मौजूद है, तो नाम में "(जिला-नाम)" जोड़कर यूनिक
    बना देता है — जैसे "कोतवाली नगर" -> "कोतवाली नगर (बहराइच)"।
    इससे employees/duty_allocations में गलत जिले का डेटा मिक्स होने से बचाव होता है।
    """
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
    """
    ✅ नई सुविधा: DISTRICT_RANGE_MAP के अनुसार जिले को उसके सही परिक्षेत्र से
    जोड़ती है (अगर पहले से range_id सेट न हो तो ही, ताकि मैन्युअल बदलाव को
    दोबारा चलाने पर ओवरराइट न करे)।
    """
    range_name = DISTRICT_RANGE_MAP.get(district_name)
    if range_name is None:
        print(f"   ⚠️ '{district_name}' के लिए DISTRICT_RANGE_MAP में कोई परिक्षेत्र "
              f"नहीं मिला — कृपया स्क्रिप्ट में यह मैपिंग जोड़ें।")
        return

    cursor.execute("SELECT id FROM ranges WHERE range_name = %s", (range_name,))
    row = cursor.fetchone()
    if row is None:
        print(f"   ⚠️ परिक्षेत्र '{range_name}' DB में नहीं मिला — पहले "
              f"05_migration_range_zone_hierarchy.sql सही से चला लें।")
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
    """
    ✅ नई सुविधा: हर जिले के लिए एक व्यू-ओनली "जनपद HQ" लॉगिन बनाती है
    (फिक्स्ड यूज़रनेम: district_<slug>)। अगर पहले से मौजूद है तो कुछ नहीं करती।
    लौटाता है: credentials row (dict) या None (अगर पहले से मौजूद था)।
    """
    slug = DISTRICT_USERNAME_SLUG.get(district_name)
    if slug is None:
        print(f"   ⚠️ '{district_name}' के लिए DISTRICT_USERNAME_SLUG में कोई नाम "
              f"नहीं मिला — जनपद-HQ लॉगिन नहीं बन सका।")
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


def main():
    df = pd.read_excel(INPUT_EXCEL)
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
        if not row["CUG_मोबाइल"].isdigit() or len(row["CUG_मोबाइल"]) != 10:
            errors.append(f"अमान्य मोबाइल नंबर: {row['CUG_मोबाइल']} (थाना: {row['थाना']})")

    if errors:
        print("❌ Excel में समस्याएँ मिलीं, कृपया ठीक करके दोबारा चलाएँ:")
        for e in errors:
            print("   -", e)
        return

    conn = mysql.connector.connect(
        host=DB_HOST, user=DB_USER, password=DB_PASS, database=DB_NAME,
        charset="utf8mb4", use_unicode=True
    )
    cursor = conn.cursor()
    cursor.execute("SET NAMES utf8mb4;")

    # ---- 1) जिला ----
    cursor.execute("INSERT IGNORE INTO districts (district_name) VALUES (%s)", (DISTRICT_NAME,))
    conn.commit()
    cursor.execute("SELECT id FROM districts WHERE district_name = %s", (DISTRICT_NAME,))
    district_id = cursor.fetchone()[0]

    # ✅ नई सुविधा: जिले को अपने-आप सही परिक्षेत्र से जोड़ना
    print(f"\n🔗 '{DISTRICT_NAME}' को परिक्षेत्र से जोड़ रहे हैं...")
    ensure_district_range_link(cursor, conn, district_id, DISTRICT_NAME)

    # ✅ नई सुविधा: जनपद-HQ (व्यू-ओनली) लॉगिन अपने-आप बनाना
    print(f"👤 '{DISTRICT_NAME}' के लिए जनपद-HQ लॉगिन बना रहे हैं...")
    district_hq_credential_row = ensure_district_hq_login(cursor, conn, district_id, DISTRICT_NAME)
    print()

    # ---- 2) सर्किल (Excel में जितने यूनीक सर्किल हैं, सब बना देंगे) ----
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

    # ---- 3) थाने + 4) लॉगिन यूज़र — एक साथ ----
    credentials_rows = []
    inserted_thana, inserted_user, skipped = 0, 0, 0

    for _, row in df.iterrows():
        thana_name_raw = row["थाना"]
        circle_name = row["सर्किल"]
        mobile = row["CUG_मोबाइल"]
        circle_id = circle_id_map[circle_name]

        # ✅ नई सुविधा: insert करने से पहले पूरे DB में नाम-टकराव जांच लें
        thana_name = resolve_unique_thana_name(cursor, district_id, DISTRICT_NAME, thana_name_raw)

        # थाना डालें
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

        # पहले से यूज़र मौजूद है क्या, जाँचें (दोबारा स्क्रिप्ट चलाने पर डुप्लीकेट न बने)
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
            "जनपद": DISTRICT_NAME,
            "सर्किल": circle_name,
            "थाना": thana_name,
            "यूज़रनेम (CUG मोबाइल)": mobile,
            "डिफ़ॉल्ट (वन-टाइम) पासवर्ड": one_time_password
        })

    conn.commit()
    cursor.close()
    conn.close()

    # ✅ जनपद-HQ की credential row (अगर नई बनी थी) भी शीट में जोड़ें
    if district_hq_credential_row is not None:
        credentials_rows.insert(0, district_hq_credential_row)

    # ---- वितरण हेतु Excel निकालें ----
    if credentials_rows:
        df_out = pd.DataFrame(credentials_rows)
        df_out.to_excel(OUTPUT_EXCEL, index=False)
        print(f"\n✅ पूरा हुआ — {DISTRICT_NAME} जिला जोड़ा गया।")
        print(f"   थाने डाले: {inserted_thana} | नए यूज़र: {inserted_user} | पहले से मौजूद: {skipped}")
        print(f"   📄 क्रेडेंशियल्स फाइल तैयार: {OUTPUT_EXCEL}")
        print("   ⚠️ यह फाइल सुरक्षित रखें — इसमें पासवर्ड प्लेन-टेक्स्ट में हैं, भेजने के बाद डिलीट कर दें।")
    else:
        print("ℹ️ कोई नया यूज़र नहीं बना (सब पहले से मौजूद थे)।")


if __name__ == "__main__":
    main()
