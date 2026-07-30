import mysql.connector
from config_db import DBConfig

conn = mysql.connector.connect(
    host=DBConfig.DB_HOST, user=DBConfig.DB_USER, password=DBConfig.DB_PASS, database=DBConfig.DB_NAME
)
cursor = conn.cursor()
cursor.execute('SET NAMES utf8mb4;')

# सिर्फ बहराइच में टकराने वाले 5 थाने — इन्हें यूनिक नाम देंगे
duplicate_names = [
    'ए0एच0टी0 थाना',
    'कोतवाली देहात',
    'कोतवाली नगर',
    'महिला थाना',
    'साइबर क्राइम थाना'
]

cursor.execute("SELECT id FROM districts WHERE district_name = 'बहराइच'")
bahraich_id = cursor.fetchone()[0]

updated_count = 0
for old_name in duplicate_names:
    new_name = f"{old_name} (बहराइच)"
    cursor.execute(
        "UPDATE thanas SET thana_name = %s WHERE district_id = %s AND thana_name = %s",
        (new_name, bahraich_id, old_name)
    )
    if cursor.rowcount > 0:
        print(f"✅ बदला गया: '{old_name}'  →  '{new_name}'")
        updated_count += cursor.rowcount

conn.commit()
cursor.close()
conn.close()
print(f"\nकुल {updated_count} थाना नाम अपडेट हो गए।")