import pandas as pd
import mysql.connector
from mysql.connector import Error

# 1. एक्सेल फाइल का नाम और उसका रास्ता (Path)
excel_file = "BLR_Police_Duty_Data.xlsx"

try:
    # 2. पैंडाज (Pandas) के ज़रिए एक्सेल फाइल को पढ़ना
    print("🔄 एक्सेल फाइल को रीड किया जा रहा है...")
    df = pd.read_excel(excel_file, sheet_name='Employee')
    
    # कॉलम के नामों को साफ करना (अगर आगे-पीछे कोई स्पेस हो तो हट जाए)
    df.columns = df.columns.str.strip()
    
    print("✅ एक्सेल फाइल सफलतापूर्वक रीड हो गई है।")
    print(f"कुल कर्मियों की संख्या: {len(df)}")

    # 3. MySQL डेटाबेस से कनेक्शन जोड़ना
    # ⚠️ नीचे 'your_password_here' की जगह अपना असली MySQL पासवर्ड टाइप करें
    from config_db import DBConfig
    connection = mysql.connector.connect(
        host=DBConfig.DB_HOST,
        user=DBConfig.DB_USER,
        password=DBConfig.DB_PASS,
        database=DBConfig.DB_NAME
    )

    if connection.is_connected():
        cursor = connection.cursor()
        print("✅ MySQL डेटाबेस से कनेक्शन जुड़ गया है।")

        # 4. डेटा को एक-एक करके टेबल में डालना (Insert करना)
        # INSERT IGNORE का फायदा: अगर कोई PNO पहले से है, तो वह दोबारा जुड़कर गड़बड़ नहीं करेगा
        insert_query = """
        INSERT IGNORE INTO employees (pno_number, emp_name, designation,Thana, mobile_number)
        VALUES (%s, %s, %s,%s, %s)
        """

        success_count = 0
        
        # एक्सेल के हर एक रो (Row) पर लूप चलाना
        for index, row in df.iterrows():
            # ⚠️ यहाँ ध्यान दें: नीचे लिखे नाम ('PNO', 'Name', आदि) हूबहू आपकी एक्सेल शीट के कॉलम हेडिंग जैसे होने चाहिए
            pno = row['PNO']
            name = row['Name']
            designation = row.get('Designation', None) # अगर पदनाम न हो तो खाली (None) जाएगा
            Thana = row.get('Thana', None)             # अगर थाना न हो तो खाली जाएगा
            Mobile = row.get('Mobile Number', None)          # अगर मोबाइल नंबर न हो तो खाली जाएगा

            # डेटाबेस में वैल्यूज भेजना
            cursor.execute(insert_query, (pno, name, designation, Thana, Mobile))
            if cursor.rowcount > 0:
                success_count += 1

        # बदलावों को सुरक्षित (Commit) करना
        connection.commit()
        
        print(f"🎉 बधाई हो! कुल {success_count} नए कर्मियों का डेटा डेटाबेस में सफलतापूर्वक लोड हो गया है।")

except Error as e:
    print(f"❌ डेटाबेस में गड़बड़ आई: {e}")
except FileNotFoundError:
    print(f"❌ गड़बड़: '{excel_file}' फाइल आपके फोल्डर में नहीं मिली। कृपया चेक करें।")
except KeyError as k:
    print(f"❌ कॉलम का नाम मैच नहीं हुआ: कृपया चेक करें कि एक्सेल में कॉलम के नाम PNO, Name, Designation, Mobile ही हैं या कुछ और? त्रुटि: {k}")
except Exception as ex:
    print(f"❌ कोई अन्य गड़बड़ आई: {ex}")

finally:
    # कनेक्शन को बंद करना
    if 'connection' in locals() and connection.is_connected():
        cursor.close()
        connection.close()
        print("🔒 डेटाबेस कनेक्शन सुरक्षित रूप से बंद कर दिया गया है।")