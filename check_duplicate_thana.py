import mysql.connector
from config_db import DBConfig

conn = mysql.connector.connect(
    host=DBConfig.DB_HOST, user=DBConfig.DB_USER, password=DBConfig.DB_PASS, database=DBConfig.DB_NAME
)
cursor = conn.cursor()
cursor.execute('SET NAMES utf8mb4;')
cursor.execute('''
    SELECT t1.thana_name, d1.district_name, d2.district_name
    FROM thanas t1
    JOIN thanas t2 ON t1.thana_name = t2.thana_name AND t1.id != t2.id
    JOIN districts d1 ON t1.district_id = d1.id
    JOIN districts d2 ON t2.district_id = d2.id
    WHERE d1.district_name = 'बहराइच'
''')
rows = cursor.fetchall()
if rows:
    print("⚠️ ये थाना-नाम टकरा रहे हैं:")
    for row in rows:
        print(f"   थाना: {row[0]}  |  जिला 1: {row[1]}  |  जिला 2: {row[2]}")
else:
    print("✅ कोई टकराव नहीं मिला।")

cursor.close()
conn.close()