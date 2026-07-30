import pandas as pd
import mysql.connector

# 1. आपकी एक्सेल फाइल
excel_file = "BLR_Police_Duty_Data.xlsx" 

print("⏳ फाइल लोड की जा रही है...")
df = pd.read_excel(excel_file)

print("🔌 डेटाबेस से कनेक्ट हो रहा है...")
from config_db import DBConfig
conn = mysql.connector.connect(
    host=DBConfig.DB_HOST,
    user=DBConfig.DB_USER,
    password=DBConfig.DB_PASS,
    database=DBConfig.DB_NAME,
    charset="utf8mb4",
    use_unicode=True
)
cursor = conn.cursor()

# अपलोड करने से पहले एक बार पुरानी खराब एंट्रीज को साफ कर लेते हैं
print("🧹 पुरानी अस्थायी एंट्रीज साफ की जा रही हैं...")
cursor.execute("SET FOREIGN_KEY_CHECKS = 0;")
cursor.execute("TRUNCATE TABLE employees;")
cursor.execute("SET FOREIGN_KEY_CHECKS = 1;")
conn.commit()

print("🚀 कर्मियों का हिंदी डेटा अपलोड होना शुरू हो गया है...")
success_count = 0
error_count = 0

for index, row in df.iterrows():
    # --- समस्या 3 का इलाज: अगर PNO में #REF! या कोई टेक्स्ट है तो उसे छोड़ दें ---
    try:
        pno_val = int(row['pno_number'])
    except Exception:
        # अगर PNO नंबर नहीं है, तो इस लाइन को छोड़ कर आगे बढ़ो
        continue 
        
    name_val = str(row['emp_name']).strip() if pd.notna(row['emp_name']) else "अज्ञात कर्मचारी"
    rank_val = str(row['designation']).strip() if pd.notna(row['designation']) else None
    thana_val = str(row['Thana']).strip() if pd.notna(row['Thana']) else None
    
    # --- समस्या 2 का इलाज: मोबाइल नंबर को नंबर के बजाय टेक्स्ट (String) रूप में भेजें ताकि आउट ऑफ रेंज न हो ---
    mobile_val = None
    if pd.notna(row['mobile_number']):
        # साइंटिफिक नोटेशन (.0) हटाने के लिए और शुद्ध नंबर रखने के लिए
        mob_str = str(row['mobile_number']).split('.')[0].strip()
        if mob_str and mob_str.isdigit():
            mobile_val = mob_str

    sql = """INSERT INTO employees (pno_number, emp_name, designation, Thana, mobile_number) 
             VALUES (%s, %s, %s, %s, %s)"""
    
    val = (pno_val, name_val, rank_val, thana_val, mobile_val)
    
    try:
        cursor.execute(sql, val)
        success_count += 1
    except mysql.connector.Error as err:
        # --- समस्या 1 का इलाज: अगर डुप्लीकेट PNO है तो बस स्क्रीन पर दिखाओ, कोड क्रैश मत करो ---
        if err.errno == 1062:
            print(f"⚠️ PNO {pno_val} एक्सेल में दोबारा आया है, इसे छोड़ दिया गया।")
        else:
            print(f"❌ PNO {pno_val} में अन्य समस्या: {err}")
        error_count += 1

conn.commit()
print(f"\n✔️ बधाई हो भाई साहब! कुल {success_count} कर्मियों का डेटा शुद्ध हिंदी में सफलतापूर्वक अपलोड हो गया है।")
if error_count > 0:
    print(f"💡 नोट: {error_count} डुप्लीकेट या खराब एंट्रीज को सुरक्षा के लिए छोड़ दिया गया है।")
conn.close()