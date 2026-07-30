"""
यह स्क्रिप्ट PowerShell की Hindi-encoding समस्या को दरकिनार करते हुए, सीधे Python
(जो पहले से भरोसेमंद तरीके से काम कर रहा है) से range/zone डेटा जांचती और ठीक करती है।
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

    print("===== zones टेबल =====")
    cursor.execute("SELECT id, zone_name FROM zones")
    for row in cursor.fetchall():
        print(row)

    print("\n===== ranges टेबल =====")
    cursor.execute("SELECT id, range_name, zone_id FROM ranges")
    for row in cursor.fetchall():
        print(row)

    print("\n===== districts टेबल (range_id सहित) =====")
    cursor.execute("SELECT id, district_name, range_id FROM districts")
    for row in cursor.fetchall():
        print(row)

    # ---- अब बलरामपुर/बहराइच को देवीपाटन परिक्षेत्र से जोड़ें (अगर अभी NULL हैं) ----
    cursor.execute("SELECT id FROM ranges WHERE range_name = %s", ("देवीपाटन परिक्षेत्र",))
    row = cursor.fetchone()

    if row is None:
        print("\n❌ 'देवीपाटन परिक्षेत्र' नाम की कोई range नहीं मिली — पहले जांचें कि "
              "05_migration_range_zone_hierarchy.sql सही से चली थी या नहीं।")
        cursor.close()
        conn.close()
        return

    devipatan_range_id = row[0]
    print(f"\n✅ 'देवीपाटन परिक्षेत्र' की ID मिली: {devipatan_range_id}")

    cursor.execute(
        "UPDATE districts SET range_id = %s WHERE district_name IN (%s, %s)",
        (devipatan_range_id, "बलरामपुर", "बहराइच")
    )
    conn.commit()
    print(f"✅ अपडेट हो गया — {cursor.rowcount} जिले 'देवीपाटन परिक्षेत्र' से जोड़ दिए गए।")

    print("\n===== districts टेबल (अपडेट के बाद) =====")
    cursor.execute("SELECT id, district_name, range_id FROM districts")
    for row in cursor.fetchall():
        print(row)

    cursor.close()
    conn.close()


if __name__ == "__main__":
    main()
