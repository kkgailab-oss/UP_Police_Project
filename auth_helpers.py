"""
auth_helpers.py
इसे app.py वाले फ़ोल्डर में रखें और app.py के ऊपर यह लाइन जोड़ें:
    from auth_helpers import (
        verify_login, change_user_password, get_district_list,
        get_circle_list, get_thana_list, get_all_thanas_for_district
    )

मकसद: पुरानी USER_CREDENTIALS / THANA_MAPPING / CIRCLE_CREDENTIALS जैसी
hardcoded Python डिक्शनरी की जगह अब यही DB से जानकारी लाएगा — इसलिए 200 थाने
जुड़ जाने पर भी app.py में कुछ बदलने की ज़रूरत नहीं।
"""

import bcrypt
import mysql.connector
from mysql.connector import pooling
from config_db import DBConfig

_POOL = None
_POOL_KEY = None


def _get_conn():
    global _POOL, _POOL_KEY
    key = (DBConfig.host(), DBConfig.port(), DBConfig.user(), DBConfig.password(), DBConfig.database())
    if _POOL is None or _POOL_KEY != key:
        _POOL = pooling.MySQLConnectionPool(
            pool_name="up_police_pool",
            pool_size=5,
            pool_reset_session=True,
            host=key[0],
            port=key[1],
            user=key[2],
            password=key[3],
            database=key[4],
            charset="utf8mb4",
            use_unicode=True,
        )
        _POOL_KEY = key
    try:
        conn = _POOL.get_connection()
        if not conn.is_connected():
            conn.reconnect(attempts=2, delay=0)
        return conn
    except Exception:
        return mysql.connector.connect(
            host=key[0],
            port=key[1],
            user=key[2],
            password=key[3],
            database=key[4],
            charset="utf8mb4",
            use_unicode=True,
        )


def verify_login(username: str, plain_password: str):
    """
    लॉगिन जाँच। सफल होने पर dict लौटाता है:
      { 'role': 'thana'/'circle'/'hq'/'district_hq'/'range_hq'/'zone_hq',
        'thana_name': str|None, 'circle_name': str|None,
        'district_name': str|None, 'range_name': str|None, 'zone_name': str|None,
        'must_change_password': bool, 'user_id': int }
    असफल होने पर None लौटाता है।
    """
    conn = _get_conn()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SET NAMES utf8mb4;")
    cursor.execute("""
        SELECT pu.id, pu.password_hash, pu.role, pu.must_change_password, pu.is_active,
               t.thana_name, c.circle_name, d.district_name,
               r.range_name, z.zone_name
        FROM portal_users pu
        LEFT JOIN thanas t ON pu.thana_id = t.id
        LEFT JOIN circles c ON pu.circle_id = c.id
        LEFT JOIN districts d ON pu.district_id = d.id
        LEFT JOIN ranges r ON pu.range_id = r.id
        LEFT JOIN zones z ON pu.zone_id = z.id
        WHERE pu.username = %s
    """, (username.strip(),))
    row = cursor.fetchone()
    cursor.close()
    conn.close()

    if row is None or not row["is_active"]:
        return None

    stored_hash = row["password_hash"].encode("utf-8")
    if not bcrypt.checkpw(plain_password.encode("utf-8"), stored_hash):
        return None

    return {
        "user_id": row["id"],
        "role": row["role"],
        "thana_name": row["thana_name"],
        "circle_name": row["circle_name"],
        "district_name": row["district_name"],
        "range_name": row["range_name"],
        "zone_name": row["zone_name"],
        "must_change_password": bool(row["must_change_password"]),
    }


def change_user_password(user_id: int, new_plain_password: str) -> bool:
    """पासवर्ड बदलता है और must_change_password को FALSE कर देता है।"""
    new_hash = bcrypt.hashpw(new_plain_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
    conn = _get_conn()
    cursor = conn.cursor()
    cursor.execute("""
        UPDATE portal_users
        SET password_hash = %s, must_change_password = FALSE, last_password_change = NOW()
        WHERE id = %s
    """, (new_hash, user_id))
    conn.commit()
    ok = cursor.rowcount > 0
    cursor.close()
    conn.close()
    return ok


def get_district_list():
    conn = _get_conn()
    cursor = conn.cursor()
    cursor.execute("SELECT district_name FROM districts WHERE is_active=TRUE ORDER BY district_name")
    result = [r[0] for r in cursor.fetchall()]
    cursor.close()
    conn.close()
    return result


def get_circle_list(district_name: str):
    conn = _get_conn()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT c.circle_name FROM circles c
        JOIN districts d ON c.district_id = d.id
        WHERE d.district_name = %s ORDER BY c.circle_name
    """, (district_name,))
    result = [r[0] for r in cursor.fetchall()]
    cursor.close()
    conn.close()
    return result


def get_thana_list(district_name: str, circle_name: str):
    conn = _get_conn()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT t.thana_name FROM thanas t
        JOIN circles c ON t.circle_id = c.id
        JOIN districts d ON t.district_id = d.id
        WHERE d.district_name = %s AND c.circle_name = %s AND t.is_active = TRUE
        ORDER BY t.thana_name
    """, (district_name, circle_name))
    result = [r[0] for r in cursor.fetchall()]
    cursor.close()
    conn.close()
    return result


def get_all_thanas_for_district(district_name: str):
    """पुराने THANA_LIST की जगह — किसी एक जिले के थाने।"""
    conn = _get_conn()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT t.thana_name FROM thanas t
        JOIN districts d ON t.district_id = d.id
        WHERE d.district_name = %s AND t.is_active = TRUE
        ORDER BY t.thana_name
    """, (district_name,))
    result = [r[0] for r in cursor.fetchall()]
    cursor.close()
    conn.close()
    return result


def get_all_thanas_across_districts():
    """
    ✅ नई सुविधा: पुराने hardcoded THANA_LIST की जगह — सभी जिलों (बलरामपुर,
    बहराइच, और आगे जुड़ने वाले सभी जिलों) के सभी थाने एक साथ लौटाता है।
    HQ (hq_master) के "थाना फ़िल्टर" ड्रॉपडाउन में इस्तेमाल होगा, ताकि नए जिले
    जुड़ते ही वो अपने आप वहां दिखने लगें — कोड में कुछ बदलने की ज़रूरत नहीं।
    """
    conn = _get_conn()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT t.thana_name FROM thanas t
        WHERE t.is_active = TRUE
        ORDER BY t.thana_name
    """)
    result = [r[0] for r in cursor.fetchall()]
    cursor.close()
    conn.close()
    return result


# =============================================================================
# ✅ नई सुविधा: परिक्षेत्र/जोन/जनपद-HQ हायरार्की — व्यू-ओनली डैशबोर्ड हेतु
# =============================================================================

def get_thanas_for_district_hq(district_name: str):
    """किसी एक जिले के सभी थाने — जनपद HQ के व्यू-ओनली डैशबोर्ड हेतु।"""
    return get_all_thanas_for_district(district_name)


def get_districts_for_range(range_name: str):
    """किसी परिक्षेत्र के अंदर आने वाले सभी जिलों के नाम।"""
    conn = _get_conn()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT d.district_name FROM districts d
        JOIN ranges r ON d.range_id = r.id
        WHERE r.range_name = %s
        ORDER BY d.district_name
    """, (range_name,))
    result = [r[0] for r in cursor.fetchall()]
    cursor.close()
    conn.close()
    return result


def get_thanas_for_range_hq(range_name: str):
    """किसी परिक्षेत्र के सभी जिलों के सभी थाने — परिक्षेत्र HQ के डैशबोर्ड हेतु।"""
    conn = _get_conn()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT t.thana_name FROM thanas t
        JOIN districts d ON t.district_id = d.id
        JOIN ranges r ON d.range_id = r.id
        WHERE r.range_name = %s AND t.is_active = TRUE
        ORDER BY t.thana_name
    """, (range_name,))
    result = [r[0] for r in cursor.fetchall()]
    cursor.close()
    conn.close()
    return result


def get_districts_for_zone(zone_name: str):
    """किसी जोन के अंदर आने वाले सभी जिलों के नाम (सभी परिक्षेत्रों को मिलाकर)।"""
    conn = _get_conn()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT d.district_name FROM districts d
        JOIN ranges r ON d.range_id = r.id
        JOIN zones z ON r.zone_id = z.id
        WHERE z.zone_name = %s
        ORDER BY d.district_name
    """, (zone_name,))
    result = [r[0] for r in cursor.fetchall()]
    cursor.close()
    conn.close()
    return result


# ✅ नई सुविधा: किसी जोन के अंतर्गत सभी रेंज (परिक्षेत्र) — हर एक का नाम व
# 'is_active' (यानी उस रेंज का डेटा-स्ट्रक्चर तैयार/फंक्शनल है या नहीं) दोनों
# सहित लौटाता है। जोन लॉगिन के "रेंज चुनें" ड्रॉपडाउन हेतु प्रयोग होगा।
def get_ranges_for_zone(zone_name: str):
    conn = _get_conn()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT r.range_name, r.is_active FROM ranges r
        JOIN zones z ON r.zone_id = z.id
        WHERE z.zone_name = %s
        ORDER BY r.range_name
    """, (zone_name,))
    result = [{"range_name": row[0], "is_active": bool(row[1])} for row in cursor.fetchall()]
    cursor.close()
    conn.close()
    return result


# ✅ नई सुविधा: किसी रेंज का डेटा-स्ट्रक्चर वाकई "फंक्शनल/तैयार" है या नहीं —
# ranges.is_active=1 होना चाहिए, साथ ही उस रेंज में कम से कम 1 सक्रिय जनपद
# भी जुड़ा होना चाहिए (दोनों शर्तें एक साथ)।
def is_range_functional(range_name: str) -> bool:
    conn = _get_conn()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT r.is_active, COUNT(d.id) AS district_count
        FROM ranges r
        LEFT JOIN districts d ON d.range_id = r.id AND d.is_active = TRUE
        WHERE r.range_name = %s
        GROUP BY r.id, r.is_active
    """, (range_name,))
    row = cursor.fetchone()
    cursor.close()
    conn.close()
    if row is None:
        return False
    is_active_flag, district_count = row
    return bool(is_active_flag) and district_count > 0


def get_thanas_for_zone_hq(zone_name: str):
    """किसी जोन के सभी परिक्षेत्रों के सभी जिलों के सभी थाने — जोन HQ के डैशबोर्ड हेतु।"""
    conn = _get_conn()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT t.thana_name FROM thanas t
        JOIN districts d ON t.district_id = d.id
        JOIN ranges r ON d.range_id = r.id
        JOIN zones z ON r.zone_id = z.id
        WHERE z.zone_name = %s AND t.is_active = TRUE
        ORDER BY t.thana_name
    """, (zone_name,))
    result = [r[0] for r in cursor.fetchall()]
    cursor.close()
    conn.close()
    return result


def get_thanas_for_user_scope(user_info: dict):
    """
    ✅ सुविधा-फंक्शन: verify_login() से मिले user_info को देखकर सही थाना-सूची
    अपने-आप लौटा देता है — app.py में सिर्फ यही एक फंक्शन कॉल करना है,
    role के हिसाब से अलग-अलग if/else app.py में नहीं लिखना पड़ेगा।
    """
    role = user_info["role"]
    if role == "district_hq":
        return get_thanas_for_district_hq(user_info["district_name"])
    elif role == "range_hq":
        return get_thanas_for_range_hq(user_info["range_name"])
    elif role == "zone_hq":
        return get_thanas_for_zone_hq(user_info["zone_name"])
    return []
