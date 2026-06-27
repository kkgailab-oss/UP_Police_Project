# =============================================================================
# परियोजना: जिला पुलिस दैनिक ड्यूटी प्रबन्धन पोर्टल (बलरामपुर पुलिस)
import os
import sys
import time
import warnings
import datetime as dt_module
from datetime import datetime, date
# तृतीय-पक्षीय महत्वपूर्ण लाइब्रेरीज़
from numpy import long
import streamlit as st
import pandas as pd
import mysql.connector
from mysql.connector import Error
assigned_thana = st.session_state.get('assigned_thana', 'Default_Value')
local_auto_date = st.session_state.get('local_auto_date', date.today().strftime('%Y-%m-%d'))
# सबसे ऊपर रखें (इंपोर्ट्स के नीचे)
# पांडास और सिस्टम की चेतावनियों को ब्लॉक करने के लिए सुरक्षा कवच
warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=FutureWarning)
def toggle_all_selection():
    if 'select_all_state' not in st.session_state:
        st.session_state.select_all_state = True
    st.session_state.select_all_state = not st.session_state.select_all_state
    for key in st.session_state.keys():
        if key.startswith("th_chk_pno_"):
            st.session_state[key] = st.session_state.select_all_state

# =============================================================================
# चरण 1: पोर्टल पेज कॉन्फ़िगरेशन एवं यूज़र इंटरफ़ेस (UI) एन्हांसमेंट (सॉलिड हाई-कॉन्ट्रास्ट)
# =============================================================================
st.set_page_config(
    page_title="जिला पुलिस डेली ड्यूटी पोर्टल - बलरामपुर",
    page_icon="🚓",
    layout="wide",
    initial_sidebar_state="collapsed"
)

# कमान मुख्यालय एवं सभी थानों के लिए यूनिवर्सल थीम व ग्रिड टेक्स्ट फिक्स
st.markdown("""
    <style>
    /* 1. मुख्य बैकग्राउंड - आपका पसंदीदा विंटेज लाइट क्रीम/खाकी शेड */
    .stApp, .main {
        background-color: #eaddca !important; 
        font-family: 'Noto Sans', 'Mangal', 'Segoe UI', Tahoma, sans-serif !important;
    }
    
    /* सामान्य टेक्स्ट एलिमेंट्स का रंग (डेटा ग्रिड को छुए बिना) */
    .main p, .main label, .main span:not([style*="color"]) {
        color: #000000 !important;
    }
    
    /* डिफॉल्ट हेडर, फुटर को हटाना */
    #MainMenu, header, footer, [data-testid="stHeader"], .stAppHeader {
        visibility: hidden !important;
        display: none !important;
    }
    
    .block-container {
        padding-top: 1.5rem !important;
        padding-bottom: 2rem !important;
        max-width: 96% !important;
    }
    
    /* 2. मुख्य हेडिंग और टाइटल्स - गहरा बोल्ड ब्लैक */
    h1, h2:not([style*="color"]), h3, h4, h5, h6 {
        color: #000000 !important;
        font-weight: bold !important;
    }
    
    /* 3. बटन डिज़ाइन - स्क्रीनशॉट वाला डीप सॉलिड नेवी ब्लू */
    .stButton>button {
        background-color: #002147 !important;
        color: #ffffff !important;
        border: 1px solid #002147 !important;
        border-radius: 6px !important;
        font-weight: bold !important;
        padding: 0.6rem 1rem !important;
        font-size: 16px !important;
    }
    
    .stButton>button:hover {
        background-color: #00152e !important;
        color: #ffffff !important;
    }
    
    /* 4. इनपुट बॉक्स और सेलेक्टबॉक्स */
    .stTextInput input, .stSelectbox div, .stDateInput input, .stMultiSelect div {
        border: 1px solid #cccccc !important;
        background-color: #f0f2f6 !important;
        color: #000000 !important;
        border-radius: 6px !important;
    }
    
    /* 5. 🛠️ अचूक फिक्स: स्ट्रीमलिट के डिफ़ॉल्ट डेटा ग्रिड कंटेनर को सफ़ेद और बॉर्डर देना 🛠️ */
    [data-testid="stDataFrame"], [data-testid="stTable"], .stDataFrame { 
        background-color: #ffffff !important; 
        border: 2px solid #002147 !important; 
        border-radius: 8px !important;
    }
    
    /* 6. मीट्रिक कार्ड्स फिक्स - नंबर कलर्स पूरी तरह सुरक्षित */
    .metric-card {
        background-color: #ffffff !important;
        border: 2px solid #002147 !important;
        border-left: 6px solid #002147 !important;
        border-radius: 8px;
        padding: 15px;
        text-align: center;
        margin-bottom: 10px;
    }
    .metric-card h2[style*="color"], .metric-card p[style*="color"] {
        background-color: #ffffff !important;
    }
    
    /* 7. टैब्स स्टाइलिंग - सक्रिय टैब के नीचे लाल पट्टी */
    .stTabs [data-baseweb="tab-list"] {
        background-color: transparent !important;
        border-bottom: 2px solid #000000 !important;
        padding: 2px;
    }
    .stTabs [data-baseweb="tab-list"] button {
        color: #555555 !important;
        font-size: 15px !important;
        font-weight: bold !important;
    }
    .stTabs [data-baseweb="tab-list"] button[aria-selected="true"] {
        color: #000000 !important;
        border-bottom: 3px solid #ff4b4b !important;
    }
    
    /* फ़ॉर्म्स एरिया */
    [data-testid="stForm"] {
        background-color: #fcfdfe !important;
        border: 2px solid #002147 !important;
    }
    </style>
""", unsafe_allow_html=True)

# 🛠️ जादुई थीम ओवरराइडर: जो स्ट्रीमलिट कैनवास इंजन को अंदर से मजबूर करेगा टेक्स्ट दिखाने के लिए
st.markdown("""
    <script>
    // स्ट्रीमलिट ग्रिड के अंदरूनी कॉन्फ़िगरेशन को जबरन डार्क टेक्स्ट पर रीसेट करना
    const fixStreamlitGrid = () => {
        const canvases = document.querySelectorAll('canvas');
        canvases.forEach(canvas => {
            // कैनवास रेंडरर को ब्लैक टेक्स्ट के लिए ट्रिगर करना
            canvas.style.setProperty('color', '#000000', 'important');
        });
    };
    // हर आधे सेकंड में ग्रिड चेक करना ताकि टैब बदलने पर भी काम करे
    setInterval(fixStreamlitGrid, 500);
    </script>
""", unsafe_allow_html=True)

# =============================================================================
# चरण 2: डेटाबेस कनेक्शन कोर इंजन एवं कॉन्फ़िगरेशन
# =============================================================================
DB_HOST = "localhost"
DB_USER = "root"
# DB_PASS = "Virajsri@2026"
# DB_NAME = "balrampur_police"
DB_PASS = "Virajsri2026"
DB_NAME = "blr_police"

def get_db_connection():
    try:
        connection = mysql.connector.connect(
            host=DB_HOST,
            user=DB_USER,
            password=DB_PASS,
            database=DB_NAME,
            charset='utf8mb4',
            use_unicode=True,
            auth_plugin='mysql_native_password'
        )
        return connection
    except Error as e:
        st.error(f"⚠️ डेटाबेस क्रिटिकल एरर: कनेक्शन स्थापित नहीं हो सका। विवरण: {e}")
        return None
    def toggle_all_selection():
    # यह चेक करेगा कि सेशन स्टेट बनी है या नहीं
     if 'select_all_state' not in st.session_state:
        st.session_state.select_all_state = True
    
    # स्टेट को टॉगल करें
    st.session_state.select_all_state = not st.session_state.select_all_state
    
    # चेकबॉक्स अपडेट करें
    for key in st.session_state.keys():
        if key.startswith("th_chk_pno_"):
            st.session_state[key] = st.session_state.select_all_state

def check_and_initialize_database():
    conn = get_db_connection()
    if conn is None:
        return False
    try:
        cursor = conn.cursor()
        cursor.execute("SET NAMES utf8mb4;")
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS employees (
                id INT AUTO_INCREMENT PRIMARY KEY,
                pno_number VARCHAR(50) UNIQUE NOT NULL,
                emp_name VARCHAR(150) NOT NULL,
                designation VARCHAR(100) NOT NULL,
                Thana VARCHAR(150) NOT NULL,
                mobile_number VARCHAR(20) DEFAULT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS duty_allocations (
                id INT AUTO_INCREMENT PRIMARY KEY,
                duty_date DATE NOT NULL,
                pno_number VARCHAR(50) NOT NULL,
                emp_name VARCHAR(150) NOT NULL,
                rank_name VARCHAR(100) NOT NULL,
                thana VARCHAR(150) NOT NULL,
                duty_details TEXT NOT NULL,
                leave_from DATE DEFAULT NULL,
                leave_to DATE DEFAULT NULL,
                allocated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE KEY unique_date_pno (duty_date, pno_number)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
        """)
        
        # पुरानी table में नए columns जोड़ना (migration)
        for col_sql in [
            "ALTER TABLE duty_allocations ADD COLUMN leave_from DATE DEFAULT NULL",
            "ALTER TABLE duty_allocations ADD COLUMN leave_to DATE DEFAULT NULL"
        ]:
            try:
                cursor.execute(col_sql)
            except Error:
                pass  # Column पहले से है — ignore
        
        conn.commit()
        cursor.close()
        conn.close()
        return True
    except Error as e:
        st.error(f"डेटाबेस इनिशियलाइजेशन में त्रुटि: {e}")
        if conn and conn.is_connected():
            conn.close()
        return False

check_and_initialize_database()

# =============================================================================
# चरण 3: मास्टर डेटा सूचियाँ (Master Roster Reference Data)
# =============================================================================
THANA_LIST = [
    "कोतवाली नगर", "कोतवाली देहात", "तुलसीपुर", "गैसड़ी", "पचपेड़वा", "कोतवाली जरवा", 
    "महाराजगंज", "ललिया", "हरैया", "उतरौला", "सादुल्लानगर", "रेहरा बाज़ार", 
    "गौरा चौराहा", "गैड़ास बुजुर्ग", "श्रीदत्तगंज", "ए0एच0टी0 थाना", "सीसीटीएनएस शाखा", 
    "रिजर्व पुलिस लाइन", "महिला थाना", "साइबर क्राइम थाना"
]

DUTY_TYPES = [
    "शांति व्यवस्था ड्यूटी (L&O)", "वीआईपी (VIP) – ड्यूटी", "पिकेट/गश्त", 
    "सीसीटीएनएस / कम्प्यूटर ड्यूटी", "कार्यालय ड्यूटी", "संतरी ड्यूटी", "कोर्ट ड्यूटी", 
    "समन तामीला", "तफ्तीश/जांच", "चाइल्डकेयर अवकाश", "पितृत्व अवकाश", 
    "मातृत्व अवकाश", "आकस्मिक अवकाश", "प्रसूति अवकाश", "उपार्जित अवकाश", 
    "सामान्य अवकाश", "गैर हाजिर", "निलम्बित", "अन्य"
]

USER_CREDENTIALS = {
    "hq_master":  "hq@123", 
    "9454403019": "thana@3019", 
    "9454403020": "thana@3020",
    "9454404895": "thana@4895", 
    "9454403022": "thana@3022", 
    "9454403025": "thana@3025",
    "9454403023": "thana@3023", 
    "9454403026": "thana@3026", 
    "9454403030": "thana@3030",
    "9454403021": "thana@3021", 
    "9454403024": "thana@3024", 
    "9454403027": "thana@3027",
    "9454403031": "thana@3031", 
    "7317724235": "thana@4235", 
    "9454403028": "thana@3028",
    "7398638787": "thana@8787", 
    "9454403039": "thana@3039", 
    "9454402345": "thana@2345",
    "7839855506": "thana@5506", 
    "7839855004": "thana@5004"
}

THANA_MAPPING = {
    "9454403019": "कोतवाली नगर", 
    "9454403020": "कोतवाली देहात", 
    "9454404895": "महिला थाना",
    "9454403022": "गौरा चौराहा", 
    "9454403025": "ललिया", 
    "9454403023": "हरैया",
    "9454403026": "महाराजगंज", 
    "9454403030": "तुलसीपुर", 
    "9454403021": "गैसड़ी",
    "9454403024": "कोतवाली जरवा", 
    "9454403027": "पचपेड़वा", 
    "9454403031": "उतरौला",
    "7317724235": "श्रीदत्तगंज", 
    "7398638787": "गैड़ास बुजुर्ग", 
    "9454403028": "रेहरा बाज़ार",
    "9454403039": "सादुल्लानगर", 
    "9454402345": "रिजर्व पुलिस लाइन", 
    "7839855506": "ए0एच0टी0 थाना",
    "7839855004": "साइबर क्राइम थाना"
}

# =============================================================================
# चरण 4: स्टेट मैनेजमेंट इंजन (डेटा गायब होने से बचाने वाला सुरक्षा कवच)
# =============================================================================
if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
if "user_role" not in st.session_state:
    st.session_state.user_role = None
if "search_results_df" not in st.session_state:
    st.session_state.search_results_df = None
if "current_rank_filter" not in st.session_state:
    st.session_state.current_rank_filter = "सभी"
if "executed_thana_search" not in st.session_state:
    st.session_state.executed_thana_search = ""
if "duty_points_list" not in st.session_state:
    st.session_state.duty_points_list = []
if "thana_points_list" not in st.session_state:
    st.session_state.thana_points_list = []
if "show_duty_confirm" not in st.session_state:
    st.session_state["show_duty_confirm"] = False
if "master_review_active" not in st.session_state:
    st.session_state.master_review_active = False
if "master_selected_pnos_final" not in st.session_state:
    st.session_state.master_selected_pnos_final = []

# लाइव रिपोर्ट को मेमोरी स्टेट में लॉक करना ताकि रीफ्रेश होने पर गायब न हो
if "live_report_df" not in st.session_state:
    st.session_state.live_report_df = None
if "live_report_metrics" not in st.session_state:
    st.session_state.live_report_metrics = {}

# =============================================================================
# चरण 5: गेटवे सुरक्षा कवच (Login Interface Module)
# =============================================================================
if not st.session_state.logged_in:
    st.markdown("<br><br>", unsafe_allow_html=True)
    col_c1, col_center, col_c2 = st.columns([1, 2, 1])
    
    with col_center:
        st.markdown("<h1 style='color:#002147; margin-bottom:5px; text-align:center; font-size: 32px;'>🚨 उत्तर प्रदेश पुलिस | जनपद बलरामपुर</h1>", unsafe_allow_html=True)
        st.markdown("<h3 style='margin-top:0; color:#000000; text-align:center; margin-bottom:30px; font-size: 18px;'>दैनिक ड्यूटी आवंटन एवं मॉनिटरिंग वेब पोर्टल</h3>", unsafe_allow_html=True)
        
        with st.container(border=True):
            st.markdown("<h4 style='color:#002147; margin-top:0; text-align:center;'>🔐 लॉगिन ऑथेंटिकेशन</h4>", unsafe_allow_html=True)
            username_input = st.text_input("👤 यूज़रनेम (CUG मोबाइल नंबर / HQ आईडी)", placeholder="यहाँ दर्ज करें...")
            password_input = st.text_input("🔑 पासवर्ड (Secure Password)", type="password", placeholder="••••••••")
            
            st.markdown("<br>", unsafe_allow_html=True)
            if st.button("🔓 सुरक्षा लॉगिन सत्यापित करें", use_container_width=True):
                u_clean = username_input.strip()
                p_clean = password_input.strip()
                
                if u_clean in USER_CREDENTIALS and USER_CREDENTIALS[u_clean] == p_clean:
                    st.session_state.logged_in = True
                    st.session_state.user_role = u_clean
                    st.success("✅ क्रेडेंशियल्स सत्यापित! सुरक्षित सत्र प्रारंभ हो रहा है...")
                    time.sleep(0.6)
                    st.rerun()
                else:
                    st.error("❌ अमान्य यूज़रनेम अथवा पासवर्ड! कृपया सही विवरण दर्ज करें।")

# =============================================================================
# चरण 6: मुख्य सुरक्षित कमान क्षेत्र (Authenticated Frame)
# =============================================================================
else:
    # 🕐 **नया फीचर**: लाइव डेट और टाइम डिस्प्ले (सभी पेज पर)
    # ============================================================================
    st_col_time1, st_col_time2, st_col_time3 = st.columns([1.5, 5, 1.5])
    
    with st_col_time1:
        st.write("")
    
    with st_col_time2:
        # लाइव समय और तारीख़ अपडेट करने के लिए placeholder
        time_placeholder = st.empty()
        
        # JavaScript/Streamlit से लाइव समय दिखाना
        import time as time_module
        current_time = dt_module.datetime.now()
        formatted_date = current_time.strftime("%d-%m-%Y | शुक्रवार")  # डायनेमिक डेट
        formatted_time = current_time.strftime("%H:%M:%S")
        
        time_placeholder.markdown(f"""
            <div style='text-align:center; background-color:#f0f2f6; padding:12px; border-radius:8px; 
                        border:2px solid #002147; font-weight:bold; font-size:16px; color:#002147;'>
                📅 <b>{formatted_date}</b> &nbsp; | &nbsp; ⏰ <b>{formatted_time}</b>
            </div>
        """, unsafe_allow_html=True)
    
    with st_col_time3:
        st.write("")
    
    st.markdown("<br>", unsafe_allow_html=True)
    
    col_main_title, col_logout_panel = st.columns([8, 2])
    with col_main_title:
        st.markdown("### <span style='color:#002147;'>🚓 पुलिस अधीक्षक कार्यालय, जनपद बलरामपुर</span>", unsafe_allow_html=True)
    with col_logout_panel:
        if st.button("🔒 लॉगआउट", use_container_width=True):
            st.session_state.logged_in = False
            st.session_state.user_role = None
            st.session_state.search_results_df = None
            st.session_state.live_report_df = None
            st.session_state.live_report_metrics = {}
            st.session_state.duty_points_list = []
            st.session_state.thana_points_list = []
            st.session_state.master_review_active = False
            st.success("सत्र समाप्त कर दिया गया है।")
            time.sleep(0.5)
            st.rerun()
            
    st.markdown("<hr style='border:2px solid #002147; margin-top:5px; margin-bottom:20px;'>", unsafe_allow_html=True)

    # =========================================================================
    # मॉड्यूलर सेक्शन A: मुख्यालय कमान कंसोल (HQ MASTER VIEW)
    # =========================================================================
    if st.session_state.user_role == "hq_master":
        st.markdown("<h2 style='color:#002147; margin-top:0;'>📊 कमाण्ड मुख्यालय (Admin Panel)</h2>", unsafe_allow_html=True)
        
        # 🎯 **नया फीचर**: जनपद स्तर की ड्यूटी सारांश (Master Login)
        # ============================================================================
        try:
            conn_hq_summary = get_db_connection()
            if conn_hq_summary is not None:
                cursor_hq_summary = conn_hq_summary.cursor()
                cursor_hq_summary.execute("SET NAMES utf8mb4;")
                
                # जनपद भर में आज की सभी duties
                q_hq_all = """
                    SELECT rank_name, COUNT(*) as cnt
                    FROM duty_allocations 
                    WHERE duty_date = %s
                    GROUP BY rank_name
                """
                df_hq_all = pd.read_sql(q_hq_all, conn_hq_summary, params=[date.today()])
                conn_hq_summary.close()
                
                if not df_hq_all.empty:
                    st.markdown("---")
                    st.markdown("### 📊 आज का जनपद-व्यापी ड्यूटी सारांश")
                    total_duties = df_hq_all['cnt'].sum()
                    rank_summary = " | ".join([f"{row['rank_name']}: **{row['cnt']}**" for _, row in df_hq_all.iterrows()])
                    st.warning(f"⚠️ **कुल ड्यूटी:** {total_duties} कर्मी \n📌 {rank_summary}")
                    st.markdown("---")
        except Exception as e_hq_summary:
            pass  # Silently ignore
        
        hq_tab1, hq_tab2, hq_tab3 = st.tabs([
            "📋 लाइव ड्यूटी ट्रैकर ", 
            "👮 जनपद कर्मी मास्टर खोज ", 
            "🤖 स्मार्ट ऑटो-ड्यूटी जनरेटर (HQ)"
        ])
        
       # --- मुख्यालय टैब 1: लाइव ड्यूटी ट्रैकर ---
        with hq_tab1:
            st.markdown("#### 🔍 दैनिक विंग फ़िल्टर एवं लाइव ऑडिट टूल्स")
            c1, c2, c3 = st.columns(3)
            with c1:
                target_track_date = st.date_input("ऑडिट दिनांक", date.today(), key="hq_track_date_v6")
            with c2:
                target_track_thana = st.selectbox("थाना फ़िल्टर", ["जनपद के सभी थाने"] + THANA_LIST, key="hq_track_thana_v6")
            with c3:
                target_track_duty = st.selectbox("ड्यूटी संवर्ग फ़िल्टर", ["सभी ड्यूटियाँ"] + DUTY_TYPES, key="hq_track_duty_v6")
                
            if st.button("🔍 लाइव डेटाबेस सिंक एवं रीफ्रेश करें", type="primary", use_container_width=True):
                conn = get_db_connection()
                if conn is not None:
                    try:
                        cursor = conn.cursor()
                        cursor.execute("SET NAMES utf8mb4;")
                        
                        # --- आपकी पुरानी गणना (Calculations) बिल्कुल सुरक्षित है ---
                        if target_track_thana == "जनपद के सभी थाने":
                            q_sanctioned = "SELECT COUNT(*) FROM employees"
                            s_params = []
                        else:
                            q_sanctioned = "SELECT COUNT(*) FROM employees WHERE Thana = %s"
                            s_params = [target_track_thana]
                            
                        cursor.execute(q_sanctioned, s_params)
                        allowed_strength = cursor.fetchone()[0]
                        
                        q_alloc = """
                            SELECT duty_date AS 'दिनांक', pno_number AS 'PNO नंबर', emp_name AS 'कर्मचारी का नाम', 
                                   rank_name AS 'पदनाम', thana AS 'थाना/शाखा', duty_details AS 'आवंटित ड्यूटी विवरण',
                                   leave_from AS 'अवकाश प्रारम्भ', leave_to AS 'अवकाश समाप्ति'
                            FROM duty_allocations WHERE duty_date = %s
                        """
                        alloc_params = [target_track_date]
                        
                        if target_track_thana != "जनपद के सभी थाने":
                            q_alloc += " AND thana = %s"
                            alloc_params.append(target_track_thana)
                        if target_track_duty != "सभी ड्यूटियाँ":
                            q_alloc += " AND duty_details LIKE %s"
                            alloc_params.append(f"%{target_track_duty}%")
                            
                        df_live_duty = pd.read_sql(q_alloc, conn, params=alloc_params)
                        
                        # PNO क्लीनिंग लॉजिक भी सुरक्षित है
                        if 'PNO नंबर' in df_live_duty.columns:
                            df_live_duty['PNO नंबर'] = df_live_duty['PNO नंबर'].fillna(0).astype('Int64').astype(str).replace('<NA>', '').replace('0', '')
                        
                        total_fed_count = len(df_live_duty)
                        not_fed_count = max(0, allowed_strength - total_fed_count)
                        
                        # ==============================================================================
                        # केवल यहाँ से प्रदर्शन (UI Display) का नया साफ़ लॉजिक शुरू होता है
                        # ==============================================================================
                        thana_custom_sets = set()
                        try:
                            cursor_chk = conn.cursor()
                            cursor_chk.execute("SELECT LOWER(TRIM(point_name)) FROM thana_duty_points")
                            thana_custom_sets = set([row[0] for row in cursor_chk.fetchall()])
                            cursor_chk.close()
                        except Exception as e_chk:
                            pass
                        
                        # अंग्रेजी/हिंदी मिलान को फुलप्रूफ बनाने के लिए कॉमन कीवर्ड्स
                        common_keywords = ["veer", "vinay", "chauraha", "वीर", "विनय", "चौराहा"]
                        
                        thana_duty_rows = []
                        hq_duty_rows = []
                        
                        if not df_live_duty.empty:
                            for _, row_duty in df_live_duty.iterrows():
                                r_details = str(row_duty.get('आवंटित ड्यूटी विवरण', '')).strip().lower()
                                
                                # यदि पॉइंट सीधा मैच हो या उसमें वीर विनय चौराहा जैसा कीवर्ड हो, तो वह थाना स्तर की ड्यूटी है
                                if r_details in thana_custom_sets or any(kw in r_details for kw in common_keywords):
                                    thana_duty_rows.append(row_duty)
                                else:
                                    hq_duty_rows.append(row_duty)
                            
                            formatted_date = target_track_date.strftime('%d-%m-%Y')
                            
                            # 🔄 सुधार: फिक्स नाम हटाकर इसे पूरी तरह डायनेमिक (सभी थानों हेतु यूनिवर्सल) कर दिया है
                            display_thana_name = "के समस्त थानों का संयुक्त" if target_track_thana == "जनपद के सभी थाने" else f" {target_track_thana}"
                            
                            count_thana = len(thana_duty_rows)
                            count_hq = len(hq_duty_rows)
                            
                            # 🎯 आपका विशेष बिंदु: मुख्यालय मास्टर लॉगिन पेज पर बकायदा सटीक संदेश रिपोर्टिंग
                            st.markdown("<br>", unsafe_allow_html=True)
                            if count_thana > 0 and count_hq == 0:
                                st.success(f"📢 **आज मुख्यालय स्तर से {count_thana} कर्मियों की ड्यूटी लगी है, थाना स्तर से आज की तारीख ({formatted_date}) में कोई ड्यूटी नहीं लगी है।**")
                            elif count_thana == 0 and count_hq > 0:
                                st.info(f"🏢 **आज थाना स्तर से {count_hq} कर्मियों की ड्यूटी लगी है, जनपद मुख्यालय स्तर से आज की तारीख ({formatted_date}) में कोई ड्यूटी नहीं लगी है।**")
                            elif count_thana > 0 and count_hq > 0:
                                st.success(f"📊 **आज संयुक्त ड्यूटी विवरण ➔ थाना स्तर से: {count_thana} कर्मी | जनपद मुख्यालय स्तर से: {count_hq} कर्मी (तारीख: {formatted_date})**")
                            st.markdown("---")
                            
                            # 1. थाना स्तर की ड्यूटी टेबल (शीर्षक के साथ)
                            if count_thana > 0:
                                df_thana_final = pd.DataFrame(thana_duty_rows)
                                st.markdown(f"📋 **जनपद बलरामपुर {display_thana_name} ड्यूटी चार्ट, दिनांक: {formatted_date}**")
                                st.dataframe(df_thana_final.reset_index(drop=True), use_container_width=True)
                                st.markdown("<br>", unsafe_allow_html=True)
                            
                            # 2. जनपद मुख्यालय स्तर की ड्यूटी टेबल (शीर्षक के साथ)
                            if count_hq > 0:
                                df_hq_final = pd.DataFrame(hq_duty_rows)
                                st.markdown(f"🏢 **थाना स्तर से लगाई गई  ड्यूटी, दिनांक: {formatted_date}**")
                                st.dataframe(df_hq_final.reset_index(drop=True), use_container_width=True)
                                
                            if len(thana_duty_rows) == 0 and len(hq_duty_rows) == 0:
                                st.info("💡 चयनित फ़िल्टर और तिथि के अनुसार वर्तमान में कोई ड्यूटी आवंटित नहीं पाई गई।")
                        else:
                            st.info("💡 चयनित फ़िल्टर और तिथि के अनुसार वर्तमान में कोई ड्यूटी आवंटित नहीं पाई गई।")
                            
                    except Exception as e_main:
                        st.error(f"डेटाबेस सिंक त्रुटि: {str(e_main)}")
                    finally:
                        conn.close()
        # --- मुख्यालय टैब 2: कर्मी खोज इंजन ---
        with hq_tab2:
            st.markdown("#### 🔍 एडवांस्ड सिपाही/अधिकारी खोज इंजन (क्रॉस-मैपिंग)")
            sc1, sc2, sc3 = st.columns(3)
            with sc1:
                src_thana = st.selectbox("थाना विंग चयन", ["जनपद के सभी थाने"] + THANA_LIST, key="hq_src_thana_v6")
            with sc2:
                src_pno = st.text_input("यूनिक PNO नंबर खोजें", "", placeholder="PNO दर्ज करें...", key="hq_src_pno_v6").strip()
            with sc3:
                src_name = st.text_input("नाम खोजें (वाइल्डकार्ड)", "", placeholder="नाम दर्ज करें...", key="hq_src_name_v6").strip()
                
            execute_search = st.button("🔍 कमाण्ड रिकॉर्ड डेटाबेस सर्च करें", use_container_width=True, key="hq_src_btn_v6")
            
            if not execute_search and st.session_state.executed_thana_search != src_thana:
                st.session_state.search_results_df = None
                st.session_state.current_rank_filter = "सभी"
                
            if execute_search:
                st.session_state.current_rank_filter = "सभी"
                st.session_state.executed_thana_search = src_thana
                
                conn = get_db_connection()
                if conn is not None:
                    try:
                        cursor = conn.cursor()
                        cursor.execute("SET NAMES utf8mb4;")
                        
                        base_query = "SELECT pno_number, emp_name, designation, Thana, mobile_number FROM employees WHERE 1=1"
                        query_params = []
                        
                        if src_thana != "जनपद के सभी थाने":
                            base_query += " AND Thana = %s"
                            query_params.append(src_thana)
                        if src_pno:
                            base_query += " AND pno_number LIKE %s"
                            query_params.append(f"%{src_pno}%")
                        if src_name:
                            base_query += " AND emp_name LIKE %s"
                            query_params.append(f"%{src_name}%")
                        
                        df_raw_emp = pd.read_sql(base_query, conn, params=query_params)
                        conn.close()
                        
                        if not df_raw_emp.empty:
                            df_structured = pd.DataFrame()
                            df_structured['PNO'] = df_raw_emp['pno_number']
                            df_structured['नाम'] = df_raw_emp['emp_name']
                            df_structured['पदनाम'] = df_raw_emp['designation'].fillna("अपरिभाषित")
                            df_structured['थाना'] = df_raw_emp['Thana'].fillna("अपरिभाषित")
                            df_structured['मोबाइल'] = df_raw_emp['mobile_number'].fillna("N/A")
                            
                            st.session_state.search_results_df = df_structured
                        else:
                            st.session_state.search_results_df = "EMPTY_ROSTER"
                    except Error as ex_src:
                        st.error(f"सर्च इंजन क्रैश अलर्ट: {ex_src}")
                        if conn.is_connected(): conn.close()
                        
            if st.session_state.search_results_df is not None:
                if isinstance(st.session_state.search_results_df, str) and st.session_state.search_results_df == "EMPTY_ROSTER":
                    st.warning("⚠️ कोई मिलान रिकॉर्ड स्थापित नहीं हो सका।")
                else:
                    df_master_view = st.session_state.search_results_df
                    if st.session_state.executed_thana_search == "जनपद के सभी थाने" and not src_pno and not src_name:
                        st.markdown("### 📊 जनपद बलरामपुर - थानावार एवं पदवार नफरी वर्गीकरण मैट्रिक्स")
                        crosstab_df = pd.crosstab(df_master_view['थाना'], df_master_view['पदनाम'], margins=True, margins_name='कुल कमाण्ड नफरी')
                        st.dataframe(crosstab_df, use_container_width=True)
                        st.markdown("<hr style='border-top: 1px dashed #002147;'>", unsafe_allow_html=True)
                        st.markdown("#### 👮 मास्टर सूची(समस्त थाना विवरण)")
                        st.dataframe(df_master_view, use_container_width=True)
                    else:
                        total_found_strength = len(df_master_view)
                        rank_frequency = df_master_view['पदनाम'].value_counts()
                        
                        st.markdown(f"#### 📊 {st.session_state.executed_thana_search} - रैंक-वार लाइव नफरी")
                        btn_cols = st.columns(len(rank_frequency) + 1)
                        with btn_cols[0]:
                            if st.button(f"🌐 पूरी फोर्स" if len(f"🌐 पूरी फोर्स\n\n{total_found_strength:02d}") > 10 else f"🌐 पूरी फोर्स\n\n{total_found_strength:02d}", key="hq_btn_all_f", use_container_width=True):
                                st.session_state.current_rank_filter = "सभी"
                                st.rerun()
                                
                        for idx, (r_title, r_count) in enumerate(rank_frequency.items(), start=1):
                            with btn_cols[idx]:
                                if st.button(f"👮 {r_title}\n\n{r_count:02d}", key=f"hq_btn_rk_{idx}", use_container_width=True):
                                    st.session_state.current_rank_filter = r_title
                                    st.rerun()
                                    
                        st.markdown("<br>", unsafe_allow_html=True)
                        chosen_rk = st.session_state.current_rank_filter
                        if chosen_rk != "सभी":
                            df_sub_filtered = df_master_view[df_master_view['पदनाम'] == chosen_rk]
                            st.dataframe(df_sub_filtered, use_container_width=True)
                        else:
                            st.dataframe(df_master_view, use_container_width=True)

       # --- मुख्यालय टैब 3: ऑटो ड्यूटी प्रबन्धन इंजन ---
        with hq_tab3:
            st.markdown("### 🤖 ऑटोमेटिक रैंडमाइजेशन ड्यूटी आवंटन (मुख्यालय)")
            ac1, ac2 = st.columns(2)
            with ac1:
                hq_auto_thana = st.selectbox("ऑटो ड्यूटी के लिए थाना चुनें", ["थाना चयन करें"] + THANA_LIST, key="hq_auto_th_v6")
            with ac2:
                hq_auto_date = st.date_input("ड्यूटी की तिथि", date.today(), key="hq_auto_dt_v6")
                
            if hq_auto_thana != "थाना चयन करें":
                conn = get_db_connection()
                if conn is not None:
                    try:
                        cursor = conn.cursor()
                        cursor.execute("SET NAMES utf8mb4;")
                        
                        q_all_th_emp = "SELECT pno_number, emp_name, designation FROM employees WHERE TRIM(Thana) = TRIM(%s)"
                        df_all_th_emp = pd.read_sql(q_all_th_emp, conn, params=[hq_auto_thana])
                        
                        q_busy_emp = "SELECT pno_number, duty_details, thana FROM duty_allocations WHERE duty_date = %s"
                        df_busy_emp = pd.read_sql(q_busy_emp, conn, params=[hq_auto_date])
                        conn.close()
                        
                        busy_dict_map = {}
                        if not df_busy_emp.empty:
                            df_busy_emp['pno_c'] = df_busy_emp['pno_number'].astype(str).str.strip()
                            busy_dict_map = dict(zip(df_busy_emp['pno_c'], df_busy_emp['duty_details']))
                            
                        if not df_all_th_emp.empty:
                            df_all_th_emp['PNO_Clean'] = df_all_th_emp['pno_number'].astype(str).str.strip()
                            
                            free_pool_list = []
                            busy_pool_list = []
                            
                            for _, r_emp in df_all_th_emp.iterrows():
                                p_key = r_emp['PNO_Clean']
                                if p_key in busy_dict_map:
                                    busy_pool_list.append({
                                        "PNO": p_key, "नाम": r_emp['emp_name'], "पदनाम": r_emp['designation'], "व्यस्तता कारण": busy_dict_map[p_key]
                                    })
                                else:
                                    free_pool_list.append(r_emp)
                                    
                            count_busy = len(busy_pool_list)
                            count_free = len(free_pool_list)
                            
                            st.info(f"📢 **लाइव ड्यूटी रिपोर्ट ({hq_auto_thana}):** "
                                    f"इस थाने में कुल बल **{len(df_all_th_emp)}** है। "
                                    f"इसमें से **{count_busy}** कर्मी पूर्व आवंटित ड्यूटी/अवकाश पर रिजर्व हैं। "
                                    f"मुख्यालय स्तर से ऑटो-ड्यूटी आवंटन के लिए कुल **{count_free}** बल उपलब्ध है।")
                            
                            st.markdown("<hr style='border-top: 1px solid #002147;'>", unsafe_allow_html=True)
                            st.markdown("#### 📊 पदवार वर्गीकरण एवं फ़ोर्स एक्टिवेशन चयन")
                            
                            hq_final_selected_pnos = []
                            unique_ranks = sorted(list(df_all_th_emp['designation'].unique()))
                            
                            for rk_item in unique_ranks:
                                rk_free = [x for x in free_pool_list if x['designation'] == rk_item]
                                rk_busy = [x for x in busy_pool_list if x['पदनाम'] == rk_item]
                                
                                exp_label = f"🔹 {rk_item} संवर्ग (उपलब्ध फ़ोर्स: {len(rk_free)} | थाना स्तर पर रिजर्व / ड्यूटी में लगी फोर्स: {len(rk_busy)})"
                                
                                with st.expander(exp_label):
                                    if rk_busy:
                                        st.warning(f"⚠️ इस रैंक के {len(rk_busy)} कर्मी पहले से कार्यों में लगे हैं:")
                                        st.table(pd.DataFrame(rk_busy))
                                        
                                    if rk_free:
                                        st.markdown("<p style='color:green; font-weight:bold;'>✅ ऑटो-ड्यूटी में शामिल करने के लिए सिलेक्ट करें:</p>", unsafe_allow_html=True)
                                        grid_cols = st.columns(2)
                                        for s_idx, s_row in enumerate(rk_free):
                                            target_col = grid_cols[0] if s_idx % 2 == 0 else grid_cols[1]
                                            p_code = s_row['PNO_Clean']
                                            with target_col:
                                                chk_val = st.checkbox(f"👮 {s_row['emp_name']} (PNO: {p_code})", value=True, key=f"hq_auto_select_pno_{p_code}")
                                                if chk_val: hq_final_selected_pnos.append(p_code)
                                    else:
                                        st.info("इस पदनाम के अंतर्गत कोई भी जवान वर्तमान में फ्री पूल में उपलब्ध नहीं है।")
                                        
                            st.markdown("<hr style='border-top: 1px solid #002147;'>", unsafe_allow_html=True)
                            st.markdown("#### 📍 आज के ड्यूटी पॉइंट का निर्धारण")
                            
                            # --- डेटाबेस से सिलेक्टेड थाने के पंजीकृत ड्यूटी पॉइंट्स डायनेमिकली लोड करना ---
                            db_thana_points = []
                            conn_pts = get_db_connection()
                            if conn_pts is not None:
                                try:
                                    cursor_pts = conn_pts.cursor()
                                    q_fetch_pts = "SELECT point_name FROM thana_duty_points WHERE LOWER(TRIM(thana_name)) = LOWER(TRIM(%s)) ORDER BY point_name ASC"
                                    cursor_pts.execute(q_fetch_pts, [hq_auto_thana])
                                    db_thana_points = [row[0] for row in cursor_pts.fetchall()]
                                    cursor_pts.close()
                                except Exception as e_pts_load:
                                    pass
                                finally:
                                    conn_pts.close()

                            # ड्रॉपडाउन के लिए विकल्प सूची तैयार करना
                            all_point_options = [f"📊 {hq_auto_thana} के ड्यूटी प्वाइण्ट"] + db_thana_points

                            pt_c1, pt_c2, pt_c3 = st.columns([3, 2, 1])
                            with pt_c1:
                                # टेक्स्ट इनपुट को बदलकर डायनेमिक ड्रॉपडाउन लगाया गया
                                in_pt_name = st.selectbox("पॉइंट का नाम चुनें", all_point_options, key="hq_in_pt_name_dropdown_v6")
                            with pt_c2:
                                in_pt_rank = st.selectbox("आवश्यक पदनाम श्रेणी", sorted(list(df_all_th_emp['designation'].unique())), key="hq_in_pt_rk")
                            with pt_c3:
                                in_pt_count = st.number_input("आवश्यक जवानों की संख्या", min_value=1, max_value=50, value=1, key="hq_in_pt_cnt")
                                
                            if st.button("➕ ड्यूटी पॉइंट ग्रिड में जोड़ें", use_container_width=True, key="hq_btn_add_pt_v6"):
                                if in_pt_name.strip():
                                    st.session_state.duty_points_list.append({
                                        "name": in_pt_name.strip(), "rank": in_pt_rank, "count": int(in_pt_count)
                                    })
                                    st.toast("सफलतापूर्वक पॉइंट जोड़ा गया!")
                                    st.rerun()

                            if st.session_state.duty_points_list:
                                st.markdown("##### 📋 वर्तमान मास्टर ड्यूटी आवश्यकता मैट्रिक्स:")
                                df_pts_display = pd.DataFrame(st.session_state.duty_points_list)
                                df_pts_display.columns = ['ड्यूटी पॉइंट का नाम', 'वांछित रैंक', 'आवश्यक नफरी संख्या']
                                st.table(df_pts_display)
                                
                                if st.button("🗑️ पूरी पॉइंट सूची डिलीट (साफ़) करें", key="hq_clear_pts_btn"):
                                    st.session_state.duty_points_list = []
                                    st.rerun()
                                    
                            st.markdown("<hr style='border-top: 1px solid #002147;'>", unsafe_allow_html=True)
                            
                            if st.button(f"⚡ {hq_auto_thana} हेतु ऑटो-ड्यूटी सबमिट करें", use_container_width=True, type="primary"):
                                if not st.session_state.duty_points_list:
                                    st.error("❌ ड्यूटी लगाने से पहले कृपया ऊपर कम से कम एक ड्यूटी पॉइंट अवश्य जोड़ें!")
                                elif not hq_final_selected_pnos:
                                    st.error("❌ आपने ड्यूटी आवंटन पूल से सभी जवानों को अनचेक कर दिया है!")
                                else:
                                    st.session_state.master_review_active = True
                                    st.session_state.master_selected_pnos_final = hq_final_selected_pnos
                                    st.rerun()
                                    
                            if st.session_state.get("master_review_active", False):
                                st.markdown("<div class='review-box'><h4>⚠️ अंतिम समीक्षा एवं रैंडमाइजेशन कन्फर्मेशन स्क्रीन</h4></div>", unsafe_allow_html=True)
                                if st.button("✅ हाँ, डेटा सत्यापित है - ड्यूटी सेव करें", use_container_width=True):
                                    try:
                                        import random
                                        conn = get_db_connection()
                                        cursor = conn.cursor()
                                        
                                        df_pool_final = df_all_th_emp[df_all_th_emp['PNO_Clean'].isin(st.session_state.master_selected_pnos_final)].copy()
                                        df_shuffled = df_pool_final.sample(frac=1).reset_index(drop=True)
                                        
                                        success_alloc_count = 0
                                        for target_pt in st.session_state.duty_points_list:
                                            p_name_raw = target_pt["name"]
                                            p_rank = target_pt["rank"]
                                            p_qty = target_pt["count"]
                                            
                                            df_matched_rank = df_shuffled[df_shuffled['designation'] == p_rank]
                                            if len(df_matched_rank) >= p_qty:
                                                df_selected_staff = df_matched_rank.head(p_qty)
                                                for _, r_staff in df_selected_staff.iterrows():
                                                    # 🧠 अगर 'समस्त ड्यूटी पॉइंट्स' चुना गया है, तो मास्टर लिस्ट से रैंडमली कोई एक पॉइंट चुनें
                                                    if f"{hq_auto_thana} के समस्त ड्यूटी पॉइंट्स" in p_name_raw:
                                                        if db_thana_points:
                                                            p_name = random.choice(db_thana_points)
                                                        else:
                                                            p_name = f"{hq_auto_thana} सामान्य गश्त"
                                                    else:
                                                        p_name = p_name_raw

                                                    q_upsert = """
                                                        INSERT INTO duty_allocations (duty_date, pno_number, emp_name, rank_name, thana, duty_details)
                                                        VALUES (%s, %s, %s, %s, %s, %s)
                                                        ON DUPLICATE KEY UPDATE duty_details = %s, thana = %s, emp_name = %s, rank_name = %s
                                                    """
                                                    cursor.execute(q_upsert, [
                                                        hq_auto_date, r_staff['PNO_Clean'], r_staff['emp_name'], 
                                                        p_rank, hq_auto_thana, p_name, p_name, hq_auto_thana, 
                                                        r_staff['emp_name'], p_rank
                                                    ])
                                                    success_alloc_count += 1
                                                    
                                                df_shuffled = df_shuffled[~df_shuffled['PNO_Clean'].isin(df_selected_staff['PNO_Clean'].tolist())]
                                            else:
                                                st.warning(f"⚠️ पर्याप्त संख्या में {p_rank} उपलब्ध नहीं थे।")
                                                
                                        conn.commit()
                                        cursor.close()
                                        conn.close()
                                        st.success(f"🎉 कुल {success_alloc_count} कर्मियों की ऑटो-ड्यूटी सेव कर दी गई है।")
                                        st.session_state.master_review_active = False
                                        st.session_state.duty_points_list = []
                                        time.sleep(1.5)
                                        st.rerun()
                                    except Exception as ex_auto_save:
                                        st.error(f"डेटाबेस राइटिंग एरर: {ex_auto_save}")
                        else:
                            st.error("❌ चयन के अंतर्गत कोई भी कर्मी नहीं मिला।")
                    except Exception as e_engine:
                        st.error(f"इंजन विफलता: {e_engine}")
    # =========================================================================
    # मॉड्यूलर सेक्शन B: स्थानीय थाना यूज़र व्यू (THANA USER VIEW)
    # =========================================================================
    else:
        assigned_thana = THANA_MAPPING.get(st.session_state.user_role, "अज्ञात थाना विंग")
        st.markdown(f"<h2 style='color:#002147; margin-top:0;'>🛡️ स्थानीय थाना कमाण्ड डेस्क - {assigned_thana}</h2>", unsafe_allow_html=True)
        
        thana_tab1, thana_tab2, thana_tab3 = st.tabs([
            "✍️ दैनिक ड्यूटी मैनुअल FEEDING (रजिस्टर विंग)", 
            "🤖 स्थानीय थाना ऑटो-ड्यूटी प्रबन्धन",
            "👤 कर्मी जोड़ें / विवरण"
        ])
        
        # --- थाना टैब 1: मैनुअल फीडिंग फॉर्म ---
        with thana_tab1:
            st.markdown(f"#### 📝 {assigned_thana} - दैनिक ड्यूटी मैनुअल प्रविष्टि")
            
            # 🎯 **नया फीचर**: आज की ड्यूटी सारांश (Manual + Auto)
            # ============================================================================
            try:
                conn_summary = get_db_connection()
                if conn_summary is not None:
                    cursor_summary = conn_summary.cursor()
                    cursor_summary.execute("SET NAMES utf8mb4;")
                    
                    # आज की manual duties - विस्तृत विवरण
                    q_manual_detailed = """
                        SELECT emp_name AS 'कर्मी का नाम', rank_name AS 'पदनाम', 
                               duty_details AS 'ड्यूटी विवरण',
                               leave_from AS 'अवकाश से', leave_to AS 'अवकाश तक'
                        FROM duty_allocations 
                        WHERE duty_date = %s AND thana = %s
                        ORDER BY rank_name, emp_name
                    """
                    df_manual_detailed = pd.read_sql(q_manual_detailed, conn_summary, params=[date.today(), assigned_thana])
                    conn_summary.close()
                    
                    # Display detailed tables
                    has_manual = not df_manual_detailed.empty
                    
                    if has_manual:
                        st.markdown("---")
                        st.markdown("### 📋 आज की मैनुअल ड्यूटी (विस्तृत विवरण)")
                        manual_count = len(df_manual_detailed)
                        st.info(f"✋ **कुल मैनुअल ड्यूटी:** {manual_count} कर्मी")
                        
                        # Format dataframe for display
                        df_display = df_manual_detailed.copy()
                        df_display = df_display.reset_index(drop=True)
                        st.dataframe(df_display, use_container_width=True, hide_index=True)
                    else:
                        st.info("ℹ️ आज थाना स्तर से कोई मैनुअल ड्यूटी नहीं लगी है।")
            except Exception as e_summary:
                st.warning("⚠️ ड्यूटी सारांश लोड करने में त्रुटि")
            
            # अब सारांश खंड (पहले वाला - summary by rank) को हटाने के लिए अगला कोड ढूंढते हैं
            
            conn = get_db_connection()
            df_th_employees = pd.DataFrame()
            if conn is not None:
                try:
                    cursor = conn.cursor()
                    cursor.execute("SET NAMES utf8mb4;")
                    q_th_emp = "SELECT pno_number, emp_name, designation FROM employees WHERE Thana = %s ORDER BY emp_name ASC"
                    df_th_employees = pd.read_sql(q_th_emp, conn, params=[assigned_thana])
                    conn.close()
                except Error as ex_th_e:
                    st.error(f"थाना स्टाफ फैचिंग त्रुटि: {ex_th_e}")
                    if conn.is_connected(): conn.close()
                    
            if not df_th_employees.empty:
                df_th_employees['pno_clean'] = df_th_employees['pno_number'].astype(str).str.strip()
                
                # 🎯 **नया फीचर**: आज के लिए पहले से ड्यूटी पर कर्मियों को फिल्टर करना
                # ============================================================================
                conn_filter = get_db_connection()
                busy_pnos = set()
                if conn_filter is not None:
                    try:
                        cursor_filter = conn_filter.cursor()
                        # आज की सभी ड्यूटी वाले कर्मियों को फेच करें (leave और regular दोनों)
                        q_busy = """
                            SELECT DISTINCT pno_number FROM duty_allocations 
                            WHERE (duty_date = %s OR (leave_from IS NOT NULL AND leave_to IS NOT NULL 
                            AND duty_date BETWEEN leave_from AND leave_to)) 
                            AND thana = %s
                        """
                        cursor_filter.execute(q_busy, (date.today(), assigned_thana))
                        busy_pnos = set([str(row[0]).strip() for row in cursor_filter.fetchall()])
                        cursor_filter.close()
                        conn_filter.close()
                    except:
                        pass
                
                # Available employees केवल वे जिनके पास कोई conflict नहीं है
                df_available = df_th_employees[~df_th_employees['pno_clean'].isin(busy_pnos)].copy()
                df_busy_today = df_th_employees[df_th_employees['pno_clean'].isin(busy_pnos)].copy()
                
                # UI में show करें कि कितने disabled हैं
                if not df_busy_today.empty:
                    st.warning(f"⚠️ **{len(df_busy_today)} कर्मी आज पहले से ड्यूटी/अवकाश पर हैं (उपलब्ध नहीं)**")
                
                df_th_employees['label_ui'] = df_th_employees['emp_name'] + " (" + df_th_employees['designation'] + " | PNO: " + df_th_employees['pno_clean'] + ")"
                df_available['label_ui'] = df_available['emp_name'] + " (" + df_available['designation'] + " | PNO: " + df_available['pno_clean'] + ")"
                
                ui_to_pno_map = dict(zip(df_th_employees['label_ui'], df_th_employees['pno_clean']))
                pno_to_data_map = df_th_employees.set_index('pno_clean').to_dict('index')
                
                with st.form("th_manual_form_v6"):
                    # ==============================================================================
                    # सुधार: कैलेंडर में min_value जोड़कर बैक-डेट (पुरानी तारीखें) लॉक कर दी गई हैं
                    # ==============================================================================
                    form_date = st.date_input(
                        "ड्यूटी की तारीख निर्धारित करें", 
                        date.today(), 
                        min_value=date.today(), 
                        key="th_f_date"
                    )
                    
                    st.markdown("### 🎯 **स्टेप 1:** ड्यूटी / अवकाश की मुख्य कैटेगरी")
                    form_duty_main = st.selectbox("ड्यूटी / अवकाश की मुख्य कैटेगरी चुनें", DUTY_TYPES, key="th_f_main_dt")
                    
                    # 🎯 **नया फीचर**: अवकाश सेलेक्ट होते ही तुरन्त मेसेज दिखाना (Form के अंदर से बाहर)
                    # ============================================================================
                    # Store current leave selection in session state for reactive check
                    is_leave_selected = "अवकाश" in form_duty_main
                    
                    # अवकाश के लिए - dates और एक कर्मी
                    if is_leave_selected:
                        st.error("⚠️ **अवकाश के लिए नियम:** आप एक बार में केवल 1 ही कर्मी चुन सकते हैं। ड्रॉपडाउन में से सिर्फ एक का चयन करें।")
                        lc1, lc2 = st.columns(2)
                        with lc1:
                            leave_start = st.date_input("अवकाश कब से", form_date, key="l_start")
                        with lc2:
                            leave_end = st.date_input("अवकाश कब तक", form_date, key="l_end")
                        st.session_state['leave_start'] = leave_start
                        st.session_state['leave_end'] = leave_end
                        selected_ui_labels = st.multiselect("कर्मी का चयन करें (1 ही)", df_available['label_ui'].tolist(), max_selections=1, key="th_f_staff")
                    else:
                        selected_ui_labels = st.multiselect("ड्यूटी हेतु कर्मियों का चयन करें", df_available['label_ui'].tolist(), key="th_f_staff")
                    
                    fc1, fc2 = st.columns(2)
                    with fc1:
                        form_duty_desc = st.text_input("अतिरिक्त विवरण", "", placeholder="उदा.: कोर्ट ड्यूटी", key="th_f_desc_dt").strip()
                    with fc2:
                        st.write("")
                    
                    # Duty time selection
                    if form_duty_main in ["सीसीटीएनएस / कम्प्यूटर ड्यूटी", "कार्यालय ड्यूटी"]:
                        st.markdown("#### ⏰ ड्यूटी अवधि (6-12 घंटे)")
                        dtc1, dtc2 = st.columns(2)
                        with dtc1:
                            duty_hours_start = st.time_input("प्रारम्भ", value=dt_module.time(9, 0), key="th_duty_start")
                        with dtc2:
                            duty_hours_end = st.time_input("समाप्ति", value=dt_module.time(17, 0), key="th_duty_end")
                        form_duty_desc = f"{form_duty_desc} | {duty_hours_start.strftime('%H:%M')}-{duty_hours_end.strftime('%H:%M')}" if form_duty_desc else f"{duty_hours_start.strftime('%H:%M')}-{duty_hours_end.strftime('%H:%M')}"
                    elif form_duty_main == "संतरी ड्यूटी":
                        st.markdown("#### ⏰ ड्यूटी अवधि (3-6 घंटे)")
                        stc1, stc2 = st.columns(2)
                        with stc1:
                            sentry_hours_start = st.time_input("प्रारम्भ", value=dt_module.time(6, 0), key="th_sentry_start")
                        with stc2:
                            sentry_hours_end = st.time_input("समाप्ति", value=dt_module.time(12, 0), key="th_sentry_end")
                        form_duty_desc = f"{form_duty_desc} | {sentry_hours_start.strftime('%H:%M')}-{sentry_hours_end.strftime('%H:%M')}" if form_duty_desc else f"{sentry_hours_start.strftime('%H:%M')}-{sentry_hours_end.strftime('%H:%M')}"
                    
                    st.markdown("<br>", unsafe_allow_html=True)
                    bcol1, bcol2, bcol3 = st.columns([1.5, 1.5, 1])
                    with bcol1:
                        btn_save_manual = st.form_submit_button("💾 ड्यूटी लॉक करें", use_container_width=True)
                    with bcol2:
                        btn_reset = st.form_submit_button("🔄 रीसेट करें", use_container_width=True)
                    
                    if btn_reset:
                        st.info("✅ फॉर्म रीसेट हो गया!")
                        st.rerun()
                    
                    if btn_save_manual:
                        if not selected_ui_labels:
                            st.error("❌ त्रुटि: कृपया कर्मचारियों का चयन अवश्य करें।")
                        else:
                            # 🎯 **नया फीचर**: ड्यूटी घंटों का वैलिडेशन
                            # ============================================================================
                            validation_passed = True
                            if form_duty_main in ["सीसीटीएनएस / कम्प्यूटर ड्यूटी", "कार्यालय ड्यूटी"]:
                                duty_start_hour = duty_hours_start.hour + duty_hours_start.minute / 60
                                duty_end_hour = duty_hours_end.hour + duty_hours_end.minute / 60
                                duty_duration = duty_end_hour - duty_start_hour
                                if duty_duration < 6 or duty_duration > 12:
                                    st.error(f"❌ त्रुटि: {form_duty_main} के लिए ड्यूटी अवधि 6-12 घंटे होनी चाहिए। आप {duty_duration:.1f} घंटे चुन रहे हैं।")
                                    validation_passed = False
                            elif form_duty_main == "संतरी ड्यूटी":
                                sentry_start_hour = sentry_hours_start.hour + sentry_hours_start.minute / 60
                                sentry_end_hour = sentry_hours_end.hour + sentry_hours_end.minute / 60
                                sentry_duration = sentry_end_hour - sentry_start_hour
                                if sentry_duration < 3 or sentry_duration > 6:
                                    st.error(f"❌ त्रुटि: संतरी ड्यूटी के लिए ड्यूटी अवधि 3-6 घंटे होनी चाहिए। आप {sentry_duration:.1f} घंटे चुन रहे हैं।")
                                    validation_passed = False
                            
                            if not validation_passed:
                                conn = get_db_connection()
                                if conn and conn.is_connected():
                                    conn.close()
                                st.stop()
                            
                            conn = get_db_connection()
                            if conn is not None:
                                try:
                                    cursor = conn.cursor()
                                    cursor.execute("SET NAMES utf8mb4;")
                                    full_duty_string = form_duty_main
                                    if form_duty_desc:
                                        full_duty_string += f" - {form_duty_desc}"
                                    
                                    # --- यहाँ से नया अलर्ट लॉजिक शुरू ---
                                    if "अवकाश" in form_duty_main:
                                        l_start = st.session_state.get('leave_start', form_date)
                                        l_end = st.session_state.get('leave_end', form_date)
                                    else:
                                        l_start = l_end = form_date

                                    conflict_found = False
                                    for ui_item in selected_ui_labels:
                                        t_pno = ui_to_pno_map[ui_item]
                                        cursor.execute("SELECT emp_name FROM duty_allocations WHERE pno_number = %s AND duty_date BETWEEN %s AND %s", (t_pno, l_start, l_end))
                                        if cursor.fetchone():
                                            st.error(f"❌ अलर्ट: कर्मी (PNO: {t_pno}) इस अवधि में पहले से ड्यूटी पर है!")
                                            conflict_found = True
                                            break 
                                    
                                    if conflict_found:
                                        conn.close()
                                        st.stop()
                                        
                                    inserted_counter = 0
                                    # अवकाश की dates तय करें
                                    if "अवकाश" in form_duty_main:
                                        lf = l_start
                                        lt = l_end
                                    else:
                                        lf = None
                                        lt = None

                                    for ui_item in selected_ui_labels:
                                        t_pno = ui_to_pno_map[ui_item]
                                        t_meta = pno_to_data_map[t_pno]

                                        # अवकाश के लिए हर दिन का record insert करें
                                        if lf and lt:
                                            current_d = lf
                                            while current_d <= lt:
                                                q_insert_m = """
                                                    INSERT INTO duty_allocations (duty_date, pno_number, emp_name, rank_name, thana, duty_details, leave_from, leave_to)
                                                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                                                    ON DUPLICATE KEY UPDATE duty_details=%s, leave_from=%s, leave_to=%s, thana=%s, emp_name=%s, rank_name=%s
                                                """
                                                cursor.execute(q_insert_m, [
                                                    current_d, t_pno, t_meta['emp_name'], t_meta['designation'],
                                                    assigned_thana, full_duty_string, lf, lt,
                                                    full_duty_string, lf, lt, assigned_thana, t_meta['emp_name'], t_meta['designation']
                                                ])
                                                import datetime as _dt
                                                current_d += _dt.timedelta(days=1)
                                        else:
                                            q_insert_m = """
                                                INSERT INTO duty_allocations (duty_date, pno_number, emp_name, rank_name, thana, duty_details, leave_from, leave_to)
                                                VALUES (%s, %s, %s, %s, %s, %s, NULL, NULL)
                                                ON DUPLICATE KEY UPDATE duty_details=%s, thana=%s, emp_name=%s, rank_name=%s
                                            """
                                            cursor.execute(q_insert_m, [
                                                form_date, t_pno, t_meta['emp_name'], t_meta['designation'],
                                                assigned_thana, full_duty_string,
                                                full_duty_string, assigned_thana, t_meta['emp_name'], t_meta['designation']
                                            ])
                                        inserted_counter += 1
                                        
                                    conn.commit()
                                    cursor.close()
                                    
                                    st.success(f"🎉 सफलता: {inserted_counter} जवानों का ड्यूटी रिकॉर्ड सुरक्षित लॉक हो गया है।")
                                    
                                    # 🎯 **नया फीचर**: अवकाश के लिए session state साफ़ करना (अगले अवकाश के लिए)
                                    if "अवकाश" in form_duty_main:
                                        st.info("📢 एक कर्मी का अवकाश लॉक हो गया। आप अब अगले कर्मी का अवकाश जोड़ सकते हैं।")
                                        st.session_state['leave_start'] = None
                                        st.session_state['leave_end'] = None
                                    
                                    st.markdown("---")
                                    
                                    # 🎯 **नया फीचर**: सबमिशन के बाद Dynamic Tables
                                    # ============================================================================
                                    try:
                                        cursor_display = conn.cursor()
                                        cursor_display.execute("SET NAMES utf8mb4;")
                                        
                                        # आज की सभी manual duties (इसी थाने से)
                                        q_manual_display = """
                                            SELECT emp_name AS 'कर्मी का नाम', rank_name AS 'पदनाम', 
                                                   duty_details AS 'ड्यूटी विवरण',
                                                   leave_from AS 'अवकाश से', leave_to AS 'अवकाश तक'
                                            FROM duty_allocations 
                                            WHERE duty_date = %s AND thana = %s
                                            ORDER BY rank_name, emp_name
                                        """
                                        df_manual_display = pd.read_sql(q_manual_display, conn, params=[form_date, assigned_thana])
                                        
                                        if not df_manual_display.empty:
                                            st.markdown("### ✋ मैनुअल ड्यूटी - आज का विवरण")
                                            manual_summary = df_manual_display.groupby('पदनाम').size().reset_index(name='संख्या')
                                            st.info(f"📊 कुल मैनुअल ड्यूटी: {len(df_manual_display)} कर्मी")
                                            st.dataframe(df_manual_display.reset_index(drop=True), use_container_width=True)
                                        
                                        cursor_display.close()
                                    except Exception as e_display:
                                        pass
                                    
                                    conn.close()
                                    time.sleep(0.5)
                                    st.rerun()
                                except Error as ex_m_db:
                                    st.error(f"डेटाबेस राइटिंग विफलता: {ex_m_db}")
                                    if conn.is_connected(): conn.close()
            else:
                st.warning("⚠️ रिकॉर्ड नॉट फ़ाउंड: इस थाने का कोई स्टाफ उपलब्ध नहीं है।")

       # --- थाना टैब 2: स्थानीय थाना ऑटो-ड्यूटी प्रबन्धन ---
        with thana_tab2:
            st.markdown(f"#### 🤖 {assigned_thana} - लोकल इंटेलिजेंस ऑटो-ड्यूटी आवंटन")
            local_auto_date = st.date_input(
                "आवंटन तिथि का चयन करें",
                date.today(),
                min_value=date.today(),
                key="th_auto_date_v6"
            )
            
            # ==============================================================================
            # सुधार भाग 1: थाना स्तर ड्यूटी प्वाइण्ट मैनेजमेंट (UI एवं डेटाबेस इंसर्ट इंजन)
            # ==============================================================================
            st.markdown("---")
            st.markdown("##### ➕ थाना स्तर ड्यूटी प्वाइण्ट मैनेजमेंट")
            
            col_input, col_btn = st.columns([3, 1])
            with col_input:
                new_point = st.text_input("नया ड्यूटी प्वाइण्ट नाम दर्ज करें", placeholder="उदा०: बैंक सुरक्षा, तिराहा चेकिंग", key="txt_thana_point_v6")
            with col_btn:
                st.write("")  # वर्टिकल अलाइनमेंट एलाइन करने के लिए
                st.write("") 
                if st.button("💾 सुरक्षित करें", type="secondary", use_container_width=True, key="btn_thana_point_v6"):
                    if new_point.strip() == "":
                        st.error("⚠️ कृपया प्वाइण्ट का नाम खाली न छोड़ें!")
                    else:
                        conn_pt = get_db_connection()
                        if conn_pt is not None:
                            try:
                                cursor_pt = conn_pt.cursor()
                                cursor_pt.execute("SET NAMES utf8mb4;")
                                
                                # यदि टेबल नहीं बनी होगी तो बैकएंड पर स्वतः बना देगा
                                cursor_pt.execute("""
                                    CREATE TABLE IF NOT EXISTS thana_duty_points (
                                        id INT AUTO_INCREMENT PRIMARY KEY,
                                        thana_name VARCHAR(100) NOT NULL,
                                        point_name VARCHAR(255) NOT NULL,
                                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                                        UNIQUE KEY unique_thana_point (thana_name, point_name)
                                    );
                                """)
                                
                                q_add_pt = "INSERT IGNORE INTO thana_duty_points (thana_name, point_name) VALUES (%s, %s)"
                                cursor_pt.execute(q_add_pt, [assigned_thana, new_point.strip()])
                                conn_pt.commit()
                                
                                if cursor_pt.rowcount > 0:
                                    st.success(f"🎉 '{new_point.strip()}' को सफलतापूर्वक {assigned_thana} क्षेत्र में जोड़ दिया गया है!")
                                    time.sleep(1.5)
                                    st.rerun()
                                else:
                                    st.warning(f"⚠️ यह प्वाइण्ट पहले से ही {assigned_thana} की लिस्ट में मौजूद है।")
                            except Exception as e_pt:
                                st.error(f"डेटाबेस सुरक्षित करने में त्रुटि: {str(e_pt)}")
                            finally:
                                cursor_pt.close()
                                conn_pt.close()

            # ==============================================================================
            # Excel Upload — स्मार्ट ऑटो-ड्यूटी (थाना टैब 2)
            # ==============================================================================
            st.markdown("---")
            st.markdown("##### 📊 Excel से ड्यूटी पॉइंट अपलोड करें (Smart Auto Duty)")

            with st.expander("📥 Excel फाइल अपलोड करें — ड्यूटी पॉइंट सूची", expanded=False):
                st.markdown("""
                <div style='background:#e8f4f8; padding:10px; border-radius:6px; color:#000;'>
                <b>📋 Excel फाइल का format इस प्रकार होना चाहिए:</b><br>
                Column 1: <b>ड्यूटी_प्रकार</b> (उदा: लॉ एंड ओरडर)<br>
                Column 2: <b>प्वाइण्ट_नाम</b> (उदा: बैंक सुरक्षा)<br>
                Column 3: <b>पदनाम</b> (उदा: कांस्टेबल (आरक्षी))<br>
                Column 4: <b>आवश्यक_संख्या</b> (उदा: 2)
                </div>
                """, unsafe_allow_html=True)

                uploaded_excel = st.file_uploader(
                    "Excel (.xlsx) फाइल चुनें",
                    type=["xlsx"],
                    key="excel_duty_upload"
                )

                if uploaded_excel is not None:
                    try:
                        df_excel = pd.read_excel(uploaded_excel)
                        df_excel.columns = ['ड्यूटी_प्रकार', 'प्वाइण्ट_नाम', 'पदनाम', 'आवश्यक_संख्या']
                        df_excel = df_excel.dropna(subset=['प्वाइण्ट_नाम', 'पदनाम', 'आवश्यक_संख्या'])
                        df_excel['आवश्यक_संख्या'] = df_excel['आवश्यक_संख्या'].astype(int)
                        st.success(f"✅ {len(df_excel)} ड्यूटी पॉइंट Excel से लोड हो गए!")
                        st.dataframe(df_excel, use_container_width=True)

                        if st.button("📋 Excel की सूची को ड्यूटी पॉइंट ग्रिड में जोड़ें", key="btn_excel_to_grid", use_container_width=True):
                            for _, ex_row in df_excel.iterrows():
                                st.session_state.thana_points_list.append({
                                    "name": str(ex_row['प्वाइण्ट_नाम']).strip(),
                                    "rank": str(ex_row['पदनाम']).strip(),
                                    "count": int(ex_row['आवश्यक_संख्या'])
                                })
                            # 🎯 **नया फीचर**: Excel फाइल को साफ़ करने का संकेत
                            st.session_state['excel_upload_cleared'] = True
                            st.success("✅ सभी पॉइंट ग्रिड में जोड़ दिए गए! Excel फाइल साफ़ हो गई है।")
                            st.rerun()
                    except Exception as e_xl:
                        st.error(f"❌ Excel पढ़ने में त्रुटि: {e_xl}. कृपया सही format की फाइल अपलोड करें।")

            # ==============================================================================
            # नफरी इंडिकेटर इंजन — थाना टैब 2 के अंदर
            # ==============================================================================
            st.markdown("---")
            conn_nafri = get_db_connection()
            if conn_nafri is not None:
                try:
                    cursor_nafri = conn_nafri.cursor()
                    cursor_nafri.execute("SET NAMES utf8mb4;")
                    q_l_all = "SELECT pno_number, emp_name, designation FROM employees WHERE Thana = %s ORDER BY emp_name ASC"
                    df_l_all = pd.read_sql(q_l_all, conn_nafri, params=[assigned_thana])

                    q_l_busy = """SELECT pno_number, emp_name, rank_name, duty_details,
                                        leave_from, leave_to
                                   FROM duty_allocations WHERE duty_date = %s AND thana = %s"""
                    df_l_busy = pd.read_sql(q_l_busy, conn_nafri, params=[local_auto_date, assigned_thana])
                    conn_nafri.close()

                    # busy map: pno → {details, leave_from, leave_to}
                    l_busy_map = {}
                    if not df_l_busy.empty:
                        for _, br in df_l_busy.iterrows():
                            pk = str(br['pno_number']).strip()
                            l_busy_map[pk] = {
                                'duty': br['duty_details'],
                                'leave_from': br['leave_from'],
                                'leave_to': br['leave_to']
                            }

                    if not df_l_all.empty:
                        df_l_all['PNO_Clean'] = df_l_all['pno_number'].astype(str).str.strip().apply(lambda x: x.split('.')[0])
                        l_free_pool = []
                        l_reserved_pool = []
                        l_leave_pool = []

                        for _, r_loc in df_l_all.iterrows():
                            p_k = r_loc['PNO_Clean']
                            p_k_alt = p_k + ".0"
                            bdata = l_busy_map.get(p_k) or l_busy_map.get(p_k_alt)
                            if bdata:
                                duty_str = str(bdata['duty'])
                                lf = bdata['leave_from']
                                lt = bdata['leave_to']
                                if "अवकाश" in duty_str:
                                    lf_str = lf.strftime('%d-%m-%Y') if lf and str(lf) != 'None' and str(lf) != 'NaT' else "—"
                                    lt_str = lt.strftime('%d-%m-%Y') if lt and str(lt) != 'None' and str(lt) != 'NaT' else "—"
                                    l_leave_pool.append({
                                        "PNO": p_k, "नाम": r_loc['emp_name'],
                                        "पदनाम": r_loc['designation'],
                                        "अवकाश प्रकार": duty_str,
                                        "अवकाश प्रारम्भ": lf_str,
                                        "अवकाश समाप्ति": lt_str
                                    })
                                else:
                                    l_reserved_pool.append({
                                        "PNO": p_k, "नाम": r_loc['emp_name'],
                                        "पदनाम": r_loc['designation'],
                                        "ड्यूटी स्थिति": duty_str
                                    })
                            else:
                                l_free_pool.append(r_loc)

                        st.markdown(f"📊 **थाना नफरी इंडिकेटर:** कुल कमाण्ड बल: **{len(df_l_all)}** | ड्यूटी पर: **{len(l_reserved_pool)}** | अवकाश पर: **{len(l_leave_pool)}** | उपलब्ध बल: **{len(l_free_pool)}**")

                        # अवकाश वाले कर्मी (कब से कब तक के साथ)
                        if l_leave_pool:
                            st.markdown("<p style='color:#cc6600; font-weight:bold; margin-top:10px;'>🏖️ अवकाश पर कर्मी (तिथि सहित):</p>", unsafe_allow_html=True)
                            df_leave_view = pd.DataFrame(l_leave_pool)
                            st.dataframe(df_leave_view.reset_index(drop=True), use_container_width=True)

                        if l_reserved_pool:
                            st.markdown("<p style='color:#ffc107; font-weight:bold; margin-top:10px;'>⚠️ अन्य ड्यूटियों पर रिजर्व कर्मी:</p>", unsafe_allow_html=True)
                            df_res_view = pd.DataFrame(l_reserved_pool)
                            st.markdown("""<style>div[data-testid="stDataFrame"] table { background-color: #FFFFFF !important; color: #000000 !important; }</style>""", unsafe_allow_html=True)
                            st.dataframe(df_res_view.reset_index(drop=True), use_container_width=True)

                        th_final_selected_pnos = []
                        if l_free_pool:
                            st.markdown("#### ✅ उपलब्ध बल (पदवार सूची)")

                            if 'select_all_state' not in st.session_state:
                                st.session_state.select_all_state = True
                            st.checkbox("✅ सभी पदों के कर्मियों का चयन करें (All Select/Deselect)",
                                        key="master_select_all",
                                        on_change=toggle_all_selection)

                            df_free = pd.DataFrame(l_free_pool)
                            grouped_free = df_free.groupby('designation')

                            for designation, group in grouped_free:
                                with st.expander(f"👮 पद: {designation} (कुल: {len(group)})"):
                                    cols = st.columns(2)
                                    for idx, row in group.reset_index().iterrows():
                                        p_code_l = str(row['PNO_Clean'])
                                        with cols[idx % 2]:
                                            is_checked = st.checkbox(f"{row['emp_name']} [PNO: {p_code_l}]",
                                                                     value=st.session_state.get(f"th_chk_pno_{p_code_l}", True),
                                                                     key=f"th_chk_pno_{p_code_l}")
                                            if is_checked:
                                                th_final_selected_pnos.append(p_code_l)

                            st.markdown("<hr>", unsafe_allow_html=True)
                            st.markdown("#### 🎯 स्थानीय थाना स्तर ड्यूटी पॉइंट मैपिंग")

                            ltc1, ltc2, ltc3 = st.columns([3, 2, 1])
                            with ltc1:
                                l_pt_name = st.text_input("स्थानीय पॉइंट का नाम", "", key="th_pt_name_v6")
                            with ltc2:
                                l_pt_rank = st.selectbox("वांछित पद संवर्ग", sorted(list(df_l_all['designation'].unique())), key="th_pt_rk_v6")
                            with ltc3:
                                l_pt_count = st.number_input("आवश्यक नफरी", min_value=1, value=1, key="th_pt_cnt_v6")

                            if st.button("➕ स्थानीय पॉइंट जोड़ें", key="th_btn_add_pt_v6", use_container_width=True):
                                if l_pt_name.strip():
                                    st.session_state.thana_points_list.append({"name": l_pt_name.strip(), "rank": l_pt_rank, "count": int(l_pt_count)})
                                    st.rerun()

                            if st.session_state.thana_points_list:
                                st.table(pd.DataFrame(st.session_state.thana_points_list))
                                if st.button("🗑️ स्थानीय सूची साफ़ करें", key="th_clear_pts_btn_v6", use_container_width=True):
                                    st.session_state.thana_points_list = []
                                    st.rerun()

                            if st.button(f"⚡ {assigned_thana} ऑटो-ड्यूटी इंजन संचालित करें", type="primary", use_container_width=True):
                                if not st.session_state.thana_points_list:
                                    st.error("❌ कृपया ड्यूटी पॉइंट जोड़ें!")
                                elif not th_final_selected_pnos:
                                    st.error("❌ कमाण्ड चयन पूल खाली है!")
                                else:
                                    # ── उपलब्धता Alert (पदवार संख्या) ──
                                    df_avail = pd.DataFrame(l_free_pool)
                                    avail_summary = df_avail.groupby('designation').size().reset_index(name='उपलब्ध संख्या')
                                    avail_summary.columns = ['पदनाम', 'उपलब्ध संख्या']
                                    alert_lines = " | ".join([f"{row['पदनाम']}: **{row['उपलब्ध संख्या']}**" for _, row in avail_summary.iterrows()])
                                    st.info(f"📢 **{assigned_thana} — वर्तमान उपलब्ध बल:** {alert_lines}")
                                    st.session_state['show_duty_confirm'] = True
                                    st.rerun()

                            if st.session_state.get('show_duty_confirm', False):
                                st.warning("⚠️ ऊपर दी गई उपलब्ध नफरी के अनुसार ड्यूटी आवंटन होगा। क्या आप आगे बढ़ना चाहते हैं?")
                                c_ok, c_cancel = st.columns(2)
                                with c_ok:
                                    proceed = st.button("✅ हाँ, ड्यूटी लगाएं", key="confirm_auto_duty_ok", use_container_width=True)
                                with c_cancel:
                                    if st.button("❌ रद्द करें", key="cancel_auto_duty", use_container_width=True):
                                        st.session_state['show_duty_confirm'] = False
                                        st.rerun()
                                if proceed:
                                    st.session_state['show_duty_confirm'] = False
                                    try:
                                        conn_auto = get_db_connection()
                                        cursor_auto = conn_auto.cursor()
                                        cursor_auto.execute("SET NAMES utf8mb4;")

                                        df_l_pool = df_l_all[df_l_all['PNO_Clean'].isin(th_final_selected_pnos)].copy()
                                        df_l_shuffled = df_l_pool.sample(frac=1).reset_index(drop=True)

                                        l_success_counter = 0
                                        for t_pt in st.session_state.thana_points_list:
                                            req_rk = t_pt["rank"]
                                            req_ct = t_pt["count"]
                                            req_nm = t_pt["name"]

                                            df_l_matched = df_l_shuffled[df_l_shuffled['designation'] == req_rk]
                                            if len(df_l_matched) >= req_ct:
                                                df_l_selected = df_l_matched.head(req_ct)
                                                for _, l_row in df_l_selected.iterrows():
                                                    q_l_upsert = """
                                                        INSERT INTO duty_allocations (duty_date, pno_number, emp_name, rank_name, thana, duty_details)
                                                        VALUES (%s, %s, %s, %s, %s, %s)
                                                        ON DUPLICATE KEY UPDATE duty_details = %s, thana = %s, emp_name = %s, rank_name = %s
                                                    """
                                                    cursor_auto.execute(q_l_upsert, [
                                                        local_auto_date, l_row['PNO_Clean'], l_row['emp_name'], req_rk, assigned_thana, req_nm,
                                                        req_nm, assigned_thana, l_row['emp_name'], req_rk
                                                    ])
                                                    l_success_counter += 1
                                                df_l_shuffled = df_l_shuffled[~df_l_shuffled['PNO_Clean'].isin(df_l_selected['PNO_Clean'].tolist())]
                                            else:
                                                st.warning(f"⚠️ {req_rk} कम पड़ गए।")

                                        conn_auto.commit()
                                        cursor_auto.close()
                                        
                                        st.success(f"🎉 कुल {l_success_counter} कर्मियों की ऑटो-ड्यूटी जनरेट हो गई।")
                                        st.markdown("---")
                                        
                                        # 🎯 **नया फीचर**: ऑटो सबमिशन के बाद Dynamic Tables
                                        # ============================================================================
                                        try:
                                            cursor_auto_display = conn_auto.cursor()
                                            cursor_auto_display.execute("SET NAMES utf8mb4;")
                                            
                                            # आज की सभी auto duties (इसी थाने से)
                                            q_auto_display = """
                                                SELECT emp_name AS 'कर्मी का नाम', rank_name AS 'पदनाम', 
                                                       duty_details AS 'ड्यूटी पॉइंट'
                                                FROM duty_allocations 
                                                WHERE duty_date = %s AND thana = %s
                                                ORDER BY rank_name, emp_name
                                            """
                                            df_auto_display = pd.read_sql(q_auto_display, conn_auto, params=[local_auto_date, assigned_thana])
                                            
                                            if not df_auto_display.empty:
                                                st.markdown("### 🤖 ऑटो-ड्यूटी - आज का विवरण")
                                                st.info(f"📊 कुल ऑटो-ड्यूटी: {len(df_auto_display)} कर्मी")
                                                st.dataframe(df_auto_display.reset_index(drop=True), use_container_width=True)
                                            
                                            cursor_auto_display.close()
                                        except Exception as e_auto_display:
                                            pass
                                        
                                        conn_auto.close()
                                        st.session_state.thana_points_list = []
                                        time.sleep(0.5)
                                        st.rerun()
                                    except Exception as ex_l_engine:
                                        st.error(f"त्रुटि: {ex_l_engine}")
                                        if conn_auto.is_connected(): conn_auto.close()
                        else:
                            st.warning("⚠️ कोई सिपाही फ्री पूल में उपलब्ध नहीं है।")
                except Exception as e_th_a:
                    st.error(f"सिस्टम एरर: {e_th_a}")
            else:
                st.error("डेटाबेस कनेक्शन विफल!")

        # --- थाना टैब 3: कर्मी जोड़ें / विवरण ---
        with thana_tab3:
            st.markdown(f"#### 👤 {assigned_thana} - नया कर्मी जोड़ें / कर्मी विवरण")

            # पदनाम की सूची (Designation Dropdown)
            DESIGNATION_LIST = [
                "निरीक्षक (इंस्पेक्टर)", "उप निरीक्षक (SI)", "महिला उप निरीक्षक", "सहायक उप निरीक्षक (ASI)",
                "हेड कांस्टेबल (मुख्य आरक्षी)", "कांस्टेबल (आरक्षी)",
                "महिला कांस्टेबल (महिला आरक्षी)", "ड्राइवर कांस्टेबल",
                "रीडर कांस्टेबल", "कम्प्यूटर ऑपरेटर","पी0आर0डी0","होमगार्ड", "अन्य"
            ]

            st.markdown("---")
            st.markdown("##### ➕ नया कर्मी जोड़ें")

            # नया कर्मी जोड़ने का फॉर्म
            with st.form("add_employee_form_thana"):
                ec1, ec2 = st.columns(2)
                with ec1:
                    new_pno = st.text_input(
                        "🔢 पी०एन०ओ० नंबर (PNO)",
                        placeholder="उदा० 12345678",
                        key="new_emp_pno"
                    ).strip()
                    new_designation = st.selectbox(
                        "🎖️ पदनाम (Designation)",
                        DESIGNATION_LIST,
                        key="new_emp_designation"
                    )
                with ec2:
                    new_name = st.text_input(
                        "👤 कर्मी का नाम",
                        placeholder="पूरा नाम दर्ज करें",
                        key="new_emp_name"
                    ).strip()
                    new_mobile = st.text_input(
                        "📱 मोबाइल नम्बर",
                        placeholder="10 अंकों का मोबाइल नंबर",
                        key="new_emp_mobile",
                        max_chars=10
                    ).strip()

                st.markdown("<br>", unsafe_allow_html=True)
                btn_add_emp = st.form_submit_button("💾 कर्मी जोड़ें / सेव करें", use_container_width=True)

                if btn_add_emp:
                    # Validation
                    if not new_pno:
                        st.error("❌ कृपया PNO नंबर दर्ज करें!")
                    elif not new_name:
                        st.error("❌ कृपया कर्मी का नाम दर्ज करें!")
                    elif new_mobile and (not new_mobile.isdigit() or len(new_mobile) != 10):
                        st.error("❌ मोबाइल नंबर 10 अंकों का होना चाहिए!")
                    else:
                        conn_add = get_db_connection()
                        if conn_add is not None:
                            try:
                                cursor_add = conn_add.cursor()
                                cursor_add.execute("SET NAMES utf8mb4;")

                                # पहले चेक करें कि यह PNO पहले से मौजूद तो नहीं
                                cursor_add.execute(
                                    "SELECT pno_number, emp_name, Thana FROM employees WHERE pno_number = %s",
                                    [new_pno]
                                )
                                existing = cursor_add.fetchone()

                                if existing:
                                    st.warning(f"⚠️ यह PNO ({new_pno}) पहले से डेटाबेस में दर्ज है! "
                                               f"नाम: {existing[1]}, थाना: {existing[2]}")
                                else:
                                    q_add_emp = """
                                        INSERT INTO employees 
                                        (pno_number, emp_name, designation, Thana, mobile_number)
                                        VALUES (%s, %s, %s, %s, %s)
                                    """
                                    cursor_add.execute(q_add_emp, [
                                        new_pno, new_name, new_designation,
                                        assigned_thana,
                                        new_mobile if new_mobile else None
                                    ])
                                    conn_add.commit()
                                    st.success(f"🎉 कर्मी **{new_name}** (PNO: {new_pno}) को "
                                               f"**{assigned_thana}** में सफलतापूर्वक जोड़ दिया गया!")
                                    time.sleep(1)
                                    st.rerun()
                            except Exception as e_add:
                                st.error(f"डेटाबेस सेव करने में त्रुटि: {e_add}")
                            finally:
                                if conn_add.is_connected():
                                    cursor_add.close()
                                    conn_add.close()

            # इस थाने के सभी मौजूदा कर्मियों की सूची दिखाएं
            st.markdown("---")
            st.markdown(f"##### 📋 {assigned_thana} - वर्तमान कर्मी सूची")

            conn_view = get_db_connection()
            if conn_view is not None:
                try:
                    cursor_view = conn_view.cursor()
                    cursor_view.execute("SET NAMES utf8mb4;")
                    q_view_emp = """
                        SELECT pno_number AS 'PNO नंबर', emp_name AS 'नाम', 
                               designation AS 'पदनाम', mobile_number AS 'मोबाइल नंबर'
                        FROM employees 
                        WHERE Thana = %s 
                        ORDER BY designation, emp_name ASC
                    """
                    df_thana_staff = pd.read_sql(q_view_emp, conn_view, params=[assigned_thana])
                    conn_view.close()

                    if not df_thana_staff.empty:
                        total_staff = len(df_thana_staff)
                        st.info(f"📊 **{assigned_thana}** में कुल **{total_staff}** कर्मी पंजीकृत हैं।")
                        st.dataframe(df_thana_staff.reset_index(drop=True), use_container_width=True)
                    else:
                        st.warning(f"⚠️ {assigned_thana} में अभी कोई कर्मी पंजीकृत नहीं है। ऊपर फॉर्म से जोड़ें।")
                except Exception as e_view:
                    st.error(f"कर्मी सूची लोड करने में त्रुटि: {e_view}")
                    if conn_view.is_connected():
                        conn_view.close()

            # --- कर्मी हटाएं (स्थानान्तरण) ---
            st.markdown("---")
            st.markdown("##### 🔴 स्थानान्तरित / हटाए जाने वाले कर्मी")
            st.markdown("<p style='color:#cc0000;'>⚠️ <b>सावधान:</b> यह विकल्प केवल स्थानान्तरित या सेवामुक्त कर्मियों के लिए है।</p>", unsafe_allow_html=True)

            # PNO सर्च बॉक्स
            rem_col1, rem_col2 = st.columns([3, 1])
            with rem_col1:
                search_pno_remove = st.text_input(
                    "🔍 PNO नंबर से कर्मी खोजें",
                    placeholder="PNO दर्ज करें और खोजें बटन दबाएं",
                    key="remove_emp_pno_search"
                ).strip()
            with rem_col2:
                st.write("")
                st.write("")
                btn_search_remove = st.button("🔍 खोजें", key="btn_search_remove_emp", use_container_width=True)

            if btn_search_remove or search_pno_remove:
                if not search_pno_remove:
                    st.warning("⚠️ कृपया PNO नंबर दर्ज करें!")
                else:
                    conn_srch = get_db_connection()
                    if conn_srch is not None:
                        try:
                            cursor_srch = conn_srch.cursor()
                            cursor_srch.execute("SET NAMES utf8mb4;")
                            cursor_srch.execute(
                                "SELECT pno_number, emp_name, designation, Thana, mobile_number FROM employees WHERE pno_number LIKE %s AND Thana = %s",
                                [f"%{search_pno_remove}%", assigned_thana]
                            )
                            found_emp = cursor_srch.fetchone()
                            conn_srch.close()

                            if found_emp:
                                st.session_state['remove_emp_data'] = {
                                    'pno': found_emp[0],
                                    'name': found_emp[1],
                                    'designation': found_emp[2],
                                    'thana': found_emp[3],
                                    'mobile': found_emp[4] if found_emp[4] else "उपलब्ध नहीं"
                                }
                            else:
                                st.error(f"❌ PNO '{search_pno_remove}' इस थाने ({assigned_thana}) में नहीं मिला!")
                                st.session_state.pop('remove_emp_data', None)
                        except Exception as e_srch:
                            st.error(f"खोज में त्रुटि: {e_srch}")
                            if conn_srch.is_connected(): conn_srch.close()

            # मिले हुए कर्मी का विवरण और confirm बटन
            if st.session_state.get('remove_emp_data'):
                emp = st.session_state['remove_emp_data']
                st.markdown(f"""
                <div style='background-color:#fff3cd; border:2px solid #cc0000; border-radius:8px; padding:15px; margin:10px 0;'>
                    <h4 style='color:#002147; margin-top:0;'>👮 कर्मी विवरण मिला:</h4>
                    <table style='width:100%; color:#000000;'>
                        <tr><td><b>PNO नंबर:</b></td><td>{emp['pno']}</td></tr>
                        <tr><td><b>नाम:</b></td><td>{emp['name']}</td></tr>
                        <tr><td><b>पदनाम:</b></td><td>{emp['designation']}</td></tr>
                        <tr><td><b>थाना:</b></td><td>{emp['thana']}</td></tr>
                        <tr><td><b>मोबाइल:</b></td><td>{emp['mobile']}</td></tr>
                    </table>
                </div>
                """, unsafe_allow_html=True)

                # Confirmation checkbox
                confirm_remove = st.checkbox(
                    f"✅ मैं पुष्टि करता/करती हूँ कि **{emp['name']}** (PNO: {emp['pno']}) स्थानान्तरित हो चुके हैं और इन्हें {assigned_thana} की सूची से हटाना है।",
                    key="confirm_remove_checkbox"
                )

                if confirm_remove:
                    st.warning(f"⚠️ **अंतिम चेतावनी:** एक बार हटाने के बाद कर्मी का सम्पूर्ण रिकॉर्ड इस थाने से हट जाएगा!")
                    if st.button(f"🗑️ {emp['name']} को सूची से हटाएं (स्थायी)", type="primary", key="btn_final_remove_emp", use_container_width=True):
                        conn_del = get_db_connection()
                        if conn_del is not None:
                            try:
                                cursor_del = conn_del.cursor()
                                cursor_del.execute("SET NAMES utf8mb4;")
                                cursor_del.execute(
                                    "DELETE FROM employees WHERE pno_number = %s AND Thana = %s",
                                    [emp['pno'], assigned_thana]
                                )
                                deleted_rows = cursor_del.rowcount
                                conn_del.commit()
                                cursor_del.close()
                                conn_del.close()

                                if deleted_rows > 0:
                                    st.success(f"✅ कर्मी **{emp['name']}** (PNO: {emp['pno']}) को **{assigned_thana}** की सूची से सफलतापूर्वक हटा दिया गया है।")
                                    st.session_state.pop('remove_emp_data', None)
                                    time.sleep(1.5)
                                    st.rerun()
                                else:
                                    st.error("❌ कर्मी को हटाने में असफलता! कृपया पुनः प्रयास करें।")
                            except Exception as e_del:
                                st.error(f"डेटाबेस से हटाने में त्रुटि: {e_del}")
                            finally:
                                if conn_del.is_connected(): conn_del.close()
                else:
                    st.info("ℹ️ हटाने के लिए ऊपर पुष्टि चेकबॉक्स पर टिक करें।")