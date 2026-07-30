"""
यह स्क्रिप्ट zones/ranges टेबल में PowerShell की एन्कोडिंग गड़बड़ी से corrupted हुए
हिंदी नामों को ठीक करती है (parameterized query से — यह तरीका districts टेबल में
पहले से काम कर चुका है, इसलिए भरोसेमंद है), फिर districts को सही परिक्षेत्र से जोड़ती है।
"""

import mysql.connector

DB_HOST = "localhost"
DB_USER = "root"
# DB_PASS = "Virajsri2026"
# DB_NAME = "blr_police"



DB_PASS = "Virajsri@2026"
DB_NAME = "balrampur_police"

def main():
    conn = mysql.connector.connect(
        host=DB_HOST, user=DB_USER, password=DB_PASS, database=DB_NAME,
        charset="utf8mb4", use_unicode=True
    )
    cursor = conn.cursor()
    cursor.execute("SET NAMES utf8mb4;")

    # ---- 1) zones टेबल ठीक करना ----
    cursor.execute("UPDATE zones SET zone_name = %s WHERE id = 1", ("गोरखपुर जोन",))
    conn.commit()
    print(f"✅ zones ठीक हुआ ({cursor.rowcount} row)")

    # ---- 2) ranges टेबल ठीक करना ----
    # ⚠️ यह मैपिंग उसी क्रम पर आधारित है जिस क्रम में 05_migration फाइल में
    # ranges INSERT हुए थे: id=1 देवीपाटन, id=2 बस्ती, id=3 गोरखपुर
    range_fix_map = {
        1: "देवीपाटन परिक्षेत्र",
        2: "बस्ती परिक्षेत्र",
        3: "गोरखपुर परिक्षेत्र",
    }
    for range_id, correct_name in range_fix_map.items():
        cursor.execute("UPDATE ranges SET range_name = %s WHERE id = %s", (correct_name, range_id))
        conn.commit()
        print(f"✅ range id={range_id} ठीक हुआ -> {correct_name} ({cursor.rowcount} row)")

    # ---- 3) districts को सही परिक्षेत्र से जोड़ना ----
    cursor.execute("SELECT id FROM ranges WHERE range_name = %s", ("देवीपाटन परिक्षेत्र",))
    row = cursor.fetchone()
    if row is None:
        print("❌ अभी भी 'देवीपाटन परिक्षेत्र' नहीं मिला — कुछ और गड़बड़ है, यह आउटपुट भेजिए।")
    else:
        devipatan_range_id = row[0]
        cursor.execute(
            "UPDATE districts SET range_id = %s WHERE district_name IN (%s, %s)",
            (devipatan_range_id, "बलरामपुर", "बहराइच")
        )
        conn.commit()
        print(f"✅ districts अपडेट हो गया — {cursor.rowcount} जिले 'देवीपाटन परिक्षेत्र' से जोड़ दिए गए।")

    # ---- 4) आखिरी सत्यापन — सब कुछ सही दिखना चाहिए ----
    print("\n===== अंतिम स्थिति =====")
    cursor.execute("SELECT id, zone_name FROM zones")
    print("zones:", cursor.fetchall())

    cursor.execute("SELECT id, range_name, zone_id FROM ranges")
    print("ranges:", cursor.fetchall())

    cursor.execute("SELECT id, district_name, range_id FROM districts")
    print("districts:", cursor.fetchall())

    cursor.close()
    conn.close()


if __name__ == "__main__":
    main()
