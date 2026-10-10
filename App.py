import time
import warnings
import secrets
import bcrypt
import datetime as dt_module
from datetime import datetime, date
# तृतीय-पक्षीय महत्वपूर्ण लाइब्रेरीज़
from numpy import long
import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import mysql.connector
from mysql.connector import Error
from config_db import DBConfig

from special_duty_utils import (
    is_female_only_special_duty_type,
    is_female_designation,
    parse_duty_time_range,
    duty_ranges_overlap,
)
import auth_helpers
print(auth_helpers.__file__)
from auth_helpers import (
    verify_login, change_user_password, get_district_list,
    get_circle_list, get_thana_list, get_all_thanas_across_districts,
    get_thanas_for_district_hq, get_thanas_for_range_hq, get_thanas_for_zone_hq,
    get_districts_for_range, get_districts_for_zone,
    get_ranges_for_zone, is_range_functional
)

# ✅ नई सुविधा: मास्टर सूचियाँ (थाना/जनपद) व्यावहारिक रूप से नहीं बदलतीं —
# इन्हें 10 मिनट के लिए कैश करना सुरक्षित है, ड्यूटी डेटा पर कोई असर नहीं
@st.cache_data(ttl=600)
def get_cached_thana_list():
    return get_all_thanas_across_districts()

@st.cache_data(ttl=600)
def get_cached_district_list():
    return get_district_list()

warnings.filterwarnings("ignore", category=UserWarning)
warnings.filterwarnings("ignore", category=FutureWarning)
 
def toggle_all_selection():
    if 'select_all_state' not in st.session_state:
        st.session_state.select_all_state = True
    st.session_state.select_all_state = not st.session_state.select_all_state
    for key in st.session_state.keys():
        if key.startswith("th_chk_pno_"):
            st.session_state[key] = st.session_state.select_all_state
 
# ✅ FIX 1: PNO normalize — "231091828.0" → "231091828"
def norm_pno(v):
    s = str(v).strip()
    try:
        return str(int(float(s)))
    except Exception:
        return s
    import re as _re_busy_shared

def get_busy_employee_map(thana_list, target_date, conn=None):
    import re as _re_busy_shared
    if isinstance(thana_list, str):
        thana_list = [thana_list]
    if not thana_list:
        return set(), {}, {}

    own_conn = False
    if conn is None:
        conn = get_db_connection()
        own_conn = True
    if conn is None:
        return set(), {}, {}

    rows = []
    try:
        cursor = conn.cursor()
        cursor.execute("SET NAMES utf8mb4;")
        format_strings = ','.join(['%s'] * len(thana_list))
        yesterday = target_date - dt_module.timedelta(days=1)
        query = f"""
            SELECT DISTINCT pno_number, duty_details, duty_date, leave_from, leave_to
            FROM duty_allocations
            WHERE thana IN ({format_strings})
            AND (
                duty_date IN (%s, %s)
                OR (
                    leave_from IS NOT NULL AND leave_to IS NOT NULL
                    AND leave_from <= %s AND leave_to >= %s
                )
            )
        """
        cursor.execute(query, list(thana_list) + [target_date, yesterday, target_date, target_date])
        rows = cursor.fetchall()
        cursor.close()
    finally:
        if own_conn and conn.is_connected():
            conn.close()

    now_dt = datetime.now()
    active_by_pno = {}

    for r_pno, r_details, r_date, r_leave_from, r_leave_to in rows:
        pno_c = norm_pno(r_pno)
        text = str(r_details or "")
        r_date_only = r_date.date() if isinstance(r_date, datetime) else r_date

        if "वापसी दर्ज होना शेष" in text or (r_leave_to is not None and r_leave_to == date(2099, 12, 31)):
            active_by_pno.setdefault(pno_c, []).append((r_date_only, text, r_leave_from, r_leave_to))
            continue

        end_dt_candidate = None
        full_matches = _re_busy_shared.findall(r'(\d{2}-\d{2}-\d{4})\s+(\d{1,2}:\d{2})', text)
        if full_matches:
            last_d, last_t = full_matches[-1]
            try:
                end_dt_candidate = datetime.strptime(f"{last_d} {last_t}", "%d-%m-%Y %H:%M")
            except Exception:
                end_dt_candidate = None
        else:
            time_only_matches = _re_busy_shared.findall(r'(?<!\d)(\d{1,2}):(\d{2})(?!\d)', text)
            if time_only_matches and r_date_only:
                last_h, last_m = time_only_matches[-1]
                try:
                    end_dt_candidate = datetime.combine(r_date_only, dt_module.time(int(last_h), int(last_m)))
                except Exception:
                    end_dt_candidate = None
            elif r_leave_to:
                end_dt_candidate = datetime.combine(r_leave_to, dt_module.time(23, 59))
        if end_dt_candidate is None and r_date_only is not None and r_date_only != target_date:
            continue
        if end_dt_candidate is not None and end_dt_candidate < now_dt:
            continue

        active_by_pno.setdefault(pno_c, []).append((r_date_only, text, r_leave_from, r_leave_to))

    busy_pnos = set(active_by_pno.keys())
    busy_details_map = {}
    leave_span_map = {}
    for pno_c, entries in active_by_pno.items():
        entries_sorted = sorted(entries, key=lambda x: (x[0] is None, x[0]))
        unique_dates = sorted(set(d for d, _t, _lf, _lt in entries_sorted if d is not None))
        if len(unique_dates) == 1:
            date_label = unique_dates[0].strftime('%d-%m-%Y')
        elif len(unique_dates) > 1:
            date_label = " व ".join(d.strftime('%d-%m-%Y') for d in unique_dates)
        else:
            date_label = target_date.strftime('%d-%m-%Y')
        detail_str = " | ".join(
            f"{(d.strftime('%d-%m-%Y') if d else target_date.strftime('%d-%m-%Y'))}: {t}"
            for d, t, _lf, _lt in entries_sorted
        )
        busy_details_map[pno_c] = f"दिनांक {date_label} — {detail_str}"
        for _d, _t, lf, lt in entries_sorted:
            if lf is not None or lt is not None:
                leave_span_map[pno_c] = (lf, lt)
                break

    return busy_pnos, busy_details_map, leave_span_map
# ✅ नई सुविधा: ड्यूटी सारांश बॉक्स को रंगीन/आकर्षक बनाने हेतु हेल्पर फंक्शन
def is_duty_row_currently_active(details_text, r_date_only, r_leave_from, r_leave_to, target_date):
    """
    get_busy_employee_map() की एक ही जांच-लॉजिक को एक अकेली पंक्ति (row) पर लागू करता है —
    ताकि जिन जगहों पर एक कर्मी की कई पंक्तियाँ (पुरानी समाप्त + नई चालू) एक साथ आ सकती हैं,
    वहाँ सिर्फ वही पंक्ति रखी जाए जो असल में अभी उसे व्यस्त बना रही है।
    """
    import re as _re_row_active
    text = str(details_text or "")
    now_dt = datetime.now()

    if "वापसी दर्ज होना शेष" in text or (r_leave_to is not None and r_leave_to == date(2099, 12, 31)):
        return True

    end_dt_candidate = None
    full_matches = _re_row_active.findall(r'(\d{2}-\d{2}-\d{4})\s+(\d{1,2}:\d{2})', text)
    if full_matches:
        last_d, last_t = full_matches[-1]
        try:
            end_dt_candidate = datetime.strptime(f"{last_d} {last_t}", "%d-%m-%Y %H:%M")
        except Exception:
            end_dt_candidate = None
    else:
        time_only_matches = _re_row_active.findall(r'(?<!\d)(\d{1,2}):(\d{2})(?!\d)', text)
        if time_only_matches and r_date_only:
            last_h, last_m = time_only_matches[-1]
            try:
                end_dt_candidate = datetime.combine(r_date_only, dt_module.time(int(last_h), int(last_m)))
            except Exception:
                end_dt_candidate = None
        elif r_leave_to:
            end_dt_candidate = datetime.combine(r_leave_to, dt_module.time(23, 59))

    if end_dt_candidate is None and r_date_only is not None and r_date_only != target_date:
        return False
    if end_dt_candidate is not None and end_dt_candidate < now_dt:
        return False
    return True
def style_summary_crosstab(df, header_bg="#FFD700", header_text="#002147", cell_bg="#FFFFFF", hide_index=False):
    def _highlight_total(data):
        styles = pd.DataFrame('', index=data.index, columns=data.columns)
        if 'कुल' in data.index:
            styles.loc['कुल', :] = 'background-color:#FFECB3; font-weight:bold; color:#8B0000;'
        if 'कुल' in data.columns:
            for c in data.columns:
                if c == 'कुल':
                    styles[c] = styles[c].apply(
                        lambda v: (v + '; ' if v else '') + 'background-color:#FFECB3; font-weight:bold; color:#8B0000;'
                    )
        return styles
    # ✅ FIX: पहले table पर width:100% फ़ोर्स था, जिससे कॉलम बेवजह चौड़े होकर
    # नंबर के इर्द-गिर्द बड़ा खाली गैप दिखा रहे थे। अब table अपने कंटेंट के
    # अनुसार ही (auto) चौड़ी बनेगी, padding व font भी थोड़ा कॉम्पैक्ट किया — 
    # ताकि समरी टेबल सुगठित (compact) व साफ़-सुथरी दिखे, न कि फैली हुई।
    styler = (
        df.style
        .apply(_highlight_total, axis=None)
        .set_table_styles([
            {'selector': 'th', 'props': [('background-color', header_bg), ('color', header_text),
                                          ('font-weight', 'bold'), ('border', '1px solid #FFFFFF'),
                                          ('text-align', 'center'), ('padding', '4px 10px'),
                                          ('font-size', '13px'), ('white-space', 'nowrap')]},
            {'selector': 'td', 'props': [('border', '1px solid #B0B0B0'), ('text-align', 'center'),
                                          ('padding', '4px 10px'), ('color', '#000000'),
                                          ('font-size', '13px'), ('white-space', 'nowrap')]},
            {'selector': 'table', 'props': [('border-collapse', 'collapse'), ('width', 'auto'),
                                             ('table-layout', 'auto')]},
        ])
        .set_properties(**{'background-color': cell_bg})
    )
    if hide_index:
        try:
            styler = styler.hide(axis="index")
        except Exception:
            try:
                styler = styler.hide_index()
            except Exception:
                pass
    return styler

def render_colorful_summary_box(title_left, df_left, empty_msg_left, title_right, df_right):
    st.markdown("""
        <div style="background: linear-gradient(90deg, #002147 0%, #004080 100%); color:#FFD700;
                    padding:10px 12px; border-radius:8px 8px 0 0; font-weight:bold; font-size:17px;
                    border:2px solid #002147; border-bottom:none; text-align:center;">
            📊 लाइव ड्यूटी सारांश डैशबोर्ड
        </div>
    """, unsafe_allow_html=True)
    box_l, box_r = st.columns(2)
    with box_l:
        st.markdown(f"""
            <div style="background-color:#FFD700; color:#002147; padding:9px 12px;
                        border:3px solid #002147; border-bottom:none; font-weight:bold; text-align:center;">
                🔵 {title_left}
            </div>
        """, unsafe_allow_html=True)
        if df_left is not None and not df_left.empty:
            styled_left = style_summary_crosstab(df_left, header_bg="#5B84B1", header_text="#FFFFFF")
            st.markdown(
                f"<div style='border:2px solid #002147; padding:8px; background:#fff; overflow-x:auto;'>{styled_left.to_html()}</div>",
                unsafe_allow_html=True
            )
        else:
            st.info(empty_msg_left)
    with box_r:
        st.markdown(f"""
            <div style="background-color:#5CAD5C; color:#ffffff; padding:9px 12px;
                        border:2px solid #002147; border-bottom:none; font-weight:bold; text-align:center;">
                🟢 {title_right}
            </div>
        """, unsafe_allow_html=True)
        styled_right = style_summary_crosstab(df_right, header_bg="#5CAD5C", header_text="#FFFFFF", cell_bg="#F2FAF2", hide_index=True)
        st.markdown(
            f"<div style='border:3px solid #002147; padding:8px; background:#fff; overflow-x:auto;'>{styled_right.to_html()}</div>",
            unsafe_allow_html=True
        )

# ✅ नई सुविधा: स्क्रीनशॉट प्रारूप अनुसार एकीकृत ड्यूटी सारांश तालिका —
# क्र0सं0 | कर्मी विवरण | <हर पद का कॉलम> — 4 पंक्तियाँ:
# कुल उपलब्ध कर्मी / ड्यूटी में लगे / अवकाश पर गये / शेष कर्मी
RANK_DISPLAY_ORDER = [
    "प्रभारी निरीक्षक", "थाना प्रभारी/थानाध्यक्ष","निरीक्षक","निरीक्षक अपराध","अतिरिक्त निरीक्षक", "वरिष्ठ उप निरीक्षक", "उप निरीक्षक", "महिला उप निरीक्षक",
                              "मुख्य आरक्षी","महिला मुख्य आरक्षी", "आरक्षी", "महिला आरक्षी","रिक्रूट आरक्षी","रिक्रूट महिला आरक्षी",
                              "आरक्षी चालक", "मुख्य आरक्षी चालक", "कांस्टेबल मुंशी", "हेड मोहर्रिर","एच0सी0पी0",
                             "कम्प्यूटर ऑपरेटर ग्रेड-ए", "कम्प्यूटर ऑपरेटर ग्रेड-बी","पैरोकार","कोर्ट पैरोकार",
                             "पी0आर0डी0","पी0आर0डी0(महिला)", "होमगार्ड","होमगार्ड(महिला)",  "चौकीदार"
]

def _ordered_ranks(rank_set):
    ordered = [r for r in RANK_DISPLAY_ORDER if r in rank_set]
    remaining = sorted([r for r in rank_set if r not in RANK_DISPLAY_ORDER])
    return ordered + remaining

def render_unified_duty_summary_table(header_title, df_busy, rank_col_busy,
                                       df_all_emp, rank_col_emp,
                                       df_available_emp, rank_col_avail):
    """
    df_busy: 'श्रेणी' कॉलम सहित ड्यूटी में लगे कर्मियों का DataFrame (rank कॉलम नाम rank_col_busy)
    df_all_emp: थाने के समस्त पंजीकृत कर्मी (rank कॉलम नाम rank_col_emp)
    df_available_emp: शेष/उपलब्ध कर्मी (rank कॉलम नाम rank_col_avail)
    """
    # ✅ FIX: DB में पदनाम कहीं आगे-पीछे स्पेस सहित तो कहीं बिना स्पेस के दर्ज हैं
    # (जैसे "उप निरीक्षक " बनाम "उप निरीक्षक") — इससे एक ही पद की गिनती दो अलग
    # कॉलमों में बँट जाती थी और कुछ कॉलम टेबल के दाहिने छोर पर चले जाते थे।
    # अब गिनती से पहले पदनाम को एक-रूप (normalize) किया जाता है।
    def _norm_rank_series(df, col):
        if df is None or df.empty or col not in df.columns:
            return None
        s = df[col].astype(str).str.replace(r'\s+', ' ', regex=True).str.strip()
        return s.replace({'': 'अन्य', 'None': 'अन्य', 'nan': 'अन्य'})

    _s_total = _norm_rank_series(df_all_emp, rank_col_emp)
    total_by_rank = _s_total.value_counts().to_dict() if _s_total is not None else {}

    _s_avail = _norm_rank_series(df_available_emp, rank_col_avail)
    avail_by_rank = _s_avail.value_counts().to_dict() if _s_avail is not None else {}

    duty_by_rank, leave_by_rank = {}, {}
    if df_busy is not None and not df_busy.empty and 'श्रेणी' in df_busy.columns:
        leave_sub = df_busy[df_busy['श्रेणी'] == 'अवकाश']
        duty_sub = df_busy[df_busy['श्रेणी'] != 'अवकाश']
        _s_leave = _norm_rank_series(leave_sub, rank_col_busy)
        _s_duty = _norm_rank_series(duty_sub, rank_col_busy)
        leave_by_rank = _s_leave.value_counts().to_dict() if _s_leave is not None else {}
        duty_by_rank = _s_duty.value_counts().to_dict() if _s_duty is not None else {}

    ranks_final = _ordered_ranks(
        set(total_by_rank) | set(duty_by_rank) | set(leave_by_rank) | set(avail_by_rank)
    )

    labels = ["कुल उपलब्ध कर्मी", "ड्यूटी में लगे कर्मियों का विवरण",
              "अवकाश पर गये कर्मियों का विवरण", "शेष कर्मियों का विवरण"]
    sources = [total_by_rank, duty_by_rank, leave_by_rank, avail_by_rank]

    rows_data = []
    for idx, (label, src) in enumerate(zip(labels, sources), start=1):
        row = {"क्र0सं0": idx, "कर्मी विवरण": label}
        for rk in ranks_final:
            row[rk] = int(src.get(rk, 0))
        rows_data.append(row)

    df_unified = pd.DataFrame(rows_data)[["क्र0सं0", "कर्मी विवरण"] + ranks_final]

    st.markdown(f"""
        <div style="background: linear-gradient(90deg, #002147 0%, #004080 100%); color:#FFD700;
                    padding:10px 12px; border-radius:8px 8px 0 0; font-weight:bold; font-size:16px;
                    border:2px solid #002147; border-bottom:none; text-align:center;">
            {header_title}
        </div>
    """, unsafe_allow_html=True)

    if not ranks_final:
        st.info("💡 इस दिनांक/चयन के लिए कोई कर्मी डेटा नहीं मिला।")
        return

    styled_unified = style_summary_crosstab(
        df_unified.set_index("क्र0सं0"), header_bg="#5B84B1", header_text="#FFFFFF"
    )
    st.markdown(
        f"<div style='border:2px solid #002147; padding:8px; background:#fff; overflow-x:auto;'>{styled_unified.to_html()}</div>",
        unsafe_allow_html=True
    )

# ✅ नई सुविधा: चयनित तिथि को किन थानों ने ऑनलाइन ड्यूटी दर्ज की और किन्होंने नहीं —
# समरी बॉक्स के नीचे यह दिखाया जाएगा, हर बार डेटाबेस से लाइव जाँच होगी।
def get_thana_submission_status(thana_list, target_date):
    """
    दिए गए थाना-सूची में से बताता है कि किन थानों ने चयनित तिथि को कम से कम
    एक ड्यूटी रिकॉर्ड (मैनुअल/ऑटो/विशेष/अवकाश) दर्ज किया है और किन्होंने नहीं।
    रिटर्न: (submitted_sorted_list, not_submitted_sorted_list)
    """
    if not thana_list:
        return [], []
    submitted_set = set()
    conn_sub_chk = get_db_connection()
    if conn_sub_chk is not None:
        try:
            cursor_sub_chk = conn_sub_chk.cursor()
            cursor_sub_chk.execute("SET NAMES utf8mb4;")
            format_strings_sub = ','.join(['%s'] * len(thana_list))
            cursor_sub_chk.execute(
                f"SELECT DISTINCT thana FROM duty_allocations WHERE duty_date = %s AND thana IN ({format_strings_sub})",
                [target_date] + thana_list
            )
            submitted_set = set(row[0] for row in cursor_sub_chk.fetchall())
            cursor_sub_chk.close()
        except Exception:
            pass
        finally:
            conn_sub_chk.close()
    submitted_list = sorted([t for t in thana_list if t in submitted_set])
    not_submitted_list = sorted([t for t in thana_list if t not in submitted_set])
    return submitted_list, not_submitted_list


def render_thana_submission_status(thana_list, target_date):
    submitted_list, not_submitted_list = get_thana_submission_status(thana_list, target_date)
    st.markdown(f"""
        <div style="background:#E8F5E9; border:2px solid #2E7D32; border-radius:8px;
                    padding:10px 14px; margin-top:10px; color:#000000;">
            <b>✅ आज ({target_date.strftime('%d-%m-%Y')}) ऑनलाइन ड्यूटी लगाने वाले थाने ({len(submitted_list)}):</b>
            {', '.join(submitted_list) if submitted_list else '— कोई नहीं —'}
        </div>
        <div style="background:#FFEBEE; border:2px solid #C62828; border-radius:8px;
                    padding:10px 14px; margin-top:8px; color:#000000;">
            <b>🔴 आज ({target_date.strftime('%d-%m-%Y')}) ऑनलाइन ड्यूटी ना लगाने वाले थाने ({len(not_submitted_list)}):</b>
            {', '.join(not_submitted_list) if not_submitted_list else '— कोई नहीं —'}
        </div>
    """, unsafe_allow_html=True)

# ✅ नई सुविधा: जोन/रेंज/जनपद के किसी भी दायरे (scope) के लिए साझा (reusable)
# लाइव ड्यूटी सारांश — दिनांक चुनें, रिफ्रेश बटन दबाएं (या dropdown बदलें) तो
# तुरंत ताज़ा DB डेटा दिखेगा — कोई caching नहीं होने से यह हमेशा live रहेगा।
def render_hierarchy_live_summary(scope_label, thana_list, widget_key_prefix):
    if not thana_list:
        st.info(f"ℹ️ {scope_label} में अभी कोई थाना नहीं मिला।")
        return

    top_col1, top_col2 = st.columns([3, 1])
    with top_col1:
        view_date = st.date_input(
            f"📅 दिनांक चुनें — {scope_label}", date.today(), key=f"{widget_key_prefix}_date"
        )
    with top_col2:
        st.write("")
        st.write("")
        if st.button("🔄 रिफ्रेश करें", key=f"{widget_key_prefix}_refresh", use_container_width=True):
            st.rerun()

    conn_h2 = get_db_connection()
    if conn_h2 is None:
        return
    try:
        format_strings_h2 = ','.join(['%s'] * len(thana_list))
        cursor_h2 = conn_h2.cursor()
        cursor_h2.execute("SET NAMES utf8mb4;")

        cursor_h2.execute("SELECT LOWER(TRIM(point_name)) FROM thana_duty_points")
        custom_pts_h2 = set([r[0] for r in cursor_h2.fetchall()])

        q_emp_h2 = f"SELECT pno_number, emp_name, designation FROM employees WHERE Thana IN ({format_strings_h2})"
        df_emp_h2 = pd.read_sql(q_emp_h2, conn_h2, params=thana_list)
        df_emp_h2['pno_clean'] = df_emp_h2['pno_number'].apply(norm_pno)

        # ✅ FIX: पहले जनपद-HQ/परिक्षेत्र/जोन स्तर पर भी अपना अलग, पुराना inline
        # busy-check लॉजिक था (थाना/HQ से मेल न खाने वाला) — अब पूरे पोर्टल जैसे ही
        # साझा get_busy_employee_map() फंक्शन से — हर स्तर पर बिल्कुल एक जैसा,
        # सुसंगत (consistent) नतीजा मिलेगा, जिससे पर्यवेक्षण में कोई भ्रम न रहे।
        busy_pnos_h2, busy_details_h2, _ = get_busy_employee_map(thana_list, view_date, conn=conn_h2)
        cursor_h2.close()
        conn_h2.close()

        df_busy_h2 = df_emp_h2[df_emp_h2['pno_clean'].isin(busy_pnos_h2)].copy()
        df_busy_h2['duty_details'] = df_busy_h2['pno_clean'].map(busy_details_h2)
        df_busy_h2 = df_busy_h2.rename(columns={'designation': 'rank_name'})
        if not df_busy_h2.empty:
            kw_h2 = ["veer", "vinay", "chauraha", "वीर", "विनय", "चौराहा"]
            df_busy_h2['श्रेणी'] = df_busy_h2['duty_details'].apply(
                lambda x: categorize_duty_detail(x, custom_pts_h2, kw_h2)
            )

        df_avail_h2 = df_emp_h2[~df_emp_h2['pno_clean'].isin(busy_pnos_h2)]

        st.caption(f"🕒 अंतिम अपडेट: {datetime.now().strftime('%d-%m-%Y %H:%M:%S')}")
        render_unified_duty_summary_table(
            header_title=f"📊 {scope_label} — ड्यूटी सारांश दिनांक {view_date.strftime('%d-%m-%Y')}",
            df_busy=df_busy_h2, rank_col_busy='rank_name',
            df_all_emp=df_emp_h2, rank_col_emp='designation',
            df_available_emp=df_avail_h2, rank_col_avail='designation'
        )
        render_thana_submission_status(thana_list, view_date)
    except Exception as e_h2:
        st.error(f"डेटाबेस त्रुटि: {str(e_h2)}")
        if conn_h2.is_connected():
            conn_h2.close()
            # ✅ नई सुविधा: जनपद HQ/परिक्षेत्र/जोन स्तर के लिए — थाना स्तर के "आज की ड्यूटी
# स्थिति (लाइव)" टैब जैसा ही विस्तृत, सब-टैब वाला ड्यूटी ट्रैकर (मैनुअल/विशेष,
# ऑटो-ड्यूटी, अवकाश, बाह्य ड्यूटी वापसी-लंबित, संयुक्त सूची, शेष/उपलब्ध) — बस
# यहाँ कई थानों (thana_list) पर एक साथ, वैकल्पिक थाना-फ़िल्टर सहित।
def render_hierarchy_full_live_status(scope_label, thana_list, key_prefix):
    if not thana_list:
        st.info(f"ℹ️ {scope_label} में अभी कोई थाना नहीं मिला।")
        return

    filter_thana = st.selectbox(
        "🏢 थाना फ़िल्टर (वैकल्पिक — डिफ़ॉल्ट: समस्त थाने)",
        ["समस्त थाने"] + sorted(thana_list),
        key=f"{key_prefix}_thana_filter"
    )
    active_thana_list = thana_list if filter_thana == "समस्त थाने" else [filter_thana]
    active_scope_label = scope_label if filter_thana == "समस्त थाने" else filter_thana

    view_date = st.date_input(
        "📅 दिनांक चुनें (डिफ़ॉल्ट: आज)", date.today(),
        key=f"{key_prefix}_view_date_{date.today().isoformat()}"
    )

        # ---- सारांश टेबल ----
    df_all = pd.DataFrame()
    df_rem_available = pd.DataFrame()
    df_remaining_summary = pd.DataFrame([{'क्र0सं0': 1, 'कुल शेष कर्मी': 0}])
    try:
        conn_summary = get_db_connection()
        if conn_summary is not None:
            cursor_summary = conn_summary.cursor()
            cursor_summary.execute("SET NAMES utf8mb4;")
            # ✅ FIX: थाना नाम में आगे-पीछे स्पेस होने पर मैच फेल हो जाता था और
            # थाने के कस्टम ड्यूटी-पॉइंट कभी नहीं मिलते थे — अब strip/lower करके भेजा जा रहा है।
            fmt_pts = ','.join(['%s'] * len(active_thana_list))
            cursor_summary.execute(
                f"SELECT LOWER(TRIM(point_name)) FROM thana_duty_points WHERE LOWER(TRIM(thana_name)) IN ({fmt_pts})",
                [str(t).strip().lower() for t in active_thana_list]
            )
            custom_pts = set([r[0] for r in cursor_summary.fetchall()])

            fmt_emp = ','.join(['%s'] * len(active_thana_list))
            cursor_summary.execute(
                f"SELECT pno_number, emp_name, designation, Thana FROM employees WHERE Thana IN ({fmt_emp})",
                active_thana_list
            )
            df_rem_emp = pd.DataFrame(
                cursor_summary.fetchall(), columns=['pno_number', 'emp_name', 'designation', 'Thana']
            )
            df_rem_emp['pno_clean'] = df_rem_emp['pno_number'].apply(norm_pno)

            busy_pnos_rem, busy_details_rem, _ = get_busy_employee_map(active_thana_list, view_date, conn=conn_summary)
            conn_summary.close()

            df_all = df_rem_emp[df_rem_emp['pno_clean'].isin(busy_pnos_rem)].copy()
            df_all['duty_details'] = df_all['pno_clean'].map(busy_details_rem)
            df_all = df_all.rename(columns={'designation': 'rank_name'})[
                ['emp_name', 'pno_number', 'rank_name', 'duty_details', 'Thana']
            ]

            # ✅ FIX: यहाँ 'श्रेणी' कॉलम बनता ही नहीं था — इसलिए जनपद/परिक्षेत्र/जोन
            # स्तर की सारांश तालिका में "ड्यूटी में लगे" व "अवकाश" पंक्तियाँ हमेशा 0
            # दिखती थीं, जबकि थाना/सर्किल/HQ स्तर पर सही आती थीं। अब वहीं जैसा
            # वर्गीकरण यहाँ भी — हर स्तर पर एक जैसा नतीजा मिलेगा।
            if not df_all.empty:
                kw_hier = ["veer", "vinay", "chauraha", "वीर", "विनय", "चौराहा"]
                df_all['श्रेणी'] = df_all['duty_details'].apply(
                    lambda x: categorize_duty_detail(x, custom_pts, kw_hier)
                )

            df_rem_available = df_rem_emp[~df_rem_emp['pno_clean'].isin(busy_pnos_rem)]
            if not df_rem_available.empty:
                rem_row = {'क्र0सं0': 1}
                rem_row.update(df_rem_available['designation'].value_counts().to_dict())
                rem_row['कुल शेष कर्मी'] = df_rem_available.shape[0]
                df_remaining_summary = pd.DataFrame([rem_row])

            render_unified_duty_summary_table(
                header_title=f"📊 {active_scope_label} — ड्यूटी सारांश दिनांक {view_date.strftime('%d-%m-%Y')}",
                df_busy=df_all, rank_col_busy='rank_name',
                df_all_emp=df_rem_emp, rank_col_emp='designation',
                df_available_emp=df_rem_available, rank_col_avail='designation'
            )
            render_thana_submission_status(active_thana_list, view_date)
        else:
            st.warning("⚠️ डेटाबेस कनेक्शन नहीं मिल सका — सारांश नहीं दिखाया जा सकता।")
    # ✅ FIX: पहले यहाँ silent 'pass' था — किसी भी त्रुटि पर पूरा सारांश बिना
    # किसी संदेश के गायब हो जाता था। अब त्रुटि स्क्रीन पर दिखेगी।
    except Exception as e_hier_sum:
        st.error(f"⚠️ सारांश लोड नहीं हो सका: {e_hier_sum}")

    st.markdown("---")

    # ---- विस्तृत सब-टैब वाला लाइव ट्रैकर (आज की स्थिति) ----
    try:
        conn_top = get_db_connection()
        if conn_top is not None:
            thana_custom_pts = set()
            try:
                cursor_top = conn_top.cursor()
                cursor_top.execute("SET NAMES utf8mb4;")
                fmt_pts2 = ','.join(['%s'] * len(active_thana_list))
                cursor_top.execute(
                    f"SELECT LOWER(TRIM(point_name)) FROM thana_duty_points WHERE LOWER(TRIM(thana_name)) IN ({fmt_pts2})",
                    active_thana_list
                )
                thana_custom_pts = set([r[0] for r in cursor_top.fetchall()])
                cursor_top.close()
            except Exception:
                pass

            fmt_today = ','.join(['%s'] * len(active_thana_list))
            q_today_all = f"""
                SELECT MIN(duty_date) AS '__duty_date__', pno_number AS 'PNO_temp',
                       emp_name AS 'कर्मी का नाम', rank_name AS 'पदनाम', thana AS 'थाना',
                       duty_details AS 'ड्यूटी विवरण',
                       leave_from AS 'अवकाश से', leave_to AS 'अवकाश तक'
                FROM duty_allocations
                WHERE thana IN ({fmt_today})
                AND (
                    duty_date IN (%s, %s)
                    OR (
                        leave_from IS NOT NULL AND leave_to IS NOT NULL
                        AND leave_from <= %s AND leave_to >= %s
                    )
                )
                GROUP BY pno_number, emp_name, rank_name, thana, duty_details, leave_from, leave_to
                ORDER BY thana, rank_name, emp_name
            """
            yesterday_date_live = date.today() - dt_module.timedelta(days=1)
            df_today_all = pd.read_sql(
                q_today_all, conn_top,
                params=active_thana_list + [date.today(), yesterday_date_live, date.today(), date.today()]
            )
            conn_top.close()

            if df_today_all.empty:
                st.info(f"ℹ️ {active_scope_label} में आज कोई ड्यूटी नहीं लगी है।")
            else:
                common_keywords = ["veer", "vinay", "chauraha", "वीर", "विनय", "चौराहा"]
                df_today_all['__श्रेणी__'] = df_today_all['ड्यूटी विवरण'].apply(
                    lambda x: categorize_duty_detail(x, thana_custom_pts, common_keywords)
                )

                _today = date.today()
                df_today_all['__is_active__'] = df_today_all.apply(
                    lambda r: is_duty_row_currently_active(
                        r['ड्यूटी विवरण'], r['__duty_date__'], r['अवकाश से'], r['अवकाश तक'], _today
                    ),
                    axis=1
                )
                df_today_all = df_today_all[df_today_all['__is_active__']].reset_index(drop=True)
                df_today_all = df_today_all.drop(columns=['__duty_date__', 'PNO_temp', '__is_active__'])

                if df_today_all.empty:
                    st.info(
                        f"ℹ️ {active_scope_label} में आज की सभी ड्यूटी का समय पूरा हो चुका है — सभी कर्मी अब "
                        f"उपलब्ध सूची में हैं। पुराना रिकॉर्ड 'रिपोर्ट' टैब में देखें।"
                    )
                else:
                    def _extract_start_end_h(row):
                        start_str, end_str = extract_duty_start_end(row['ड्यूटी विवरण'])
                        if "पारी:" in str(row['ड्यूटी विवरण'] or ""):
                            return pd.Series(["", ""])
                        if not start_str and row['__श्रेणी__'] == 'अवकाश':
                            lf = row['अवकाश से']
                            lt = row['अवकाश तक']
                            start_str = lf.strftime('%d-%m-%Y') if lf and str(lf) not in ['None', 'NaT'] else ""
                            end_str = lt.strftime('%d-%m-%Y') if lt and str(lt) not in ['None', 'NaT'] else ""
                        return pd.Series([start_str, end_str])

                    df_today_all[['दिनांक और समय से', 'दिनांक और समय तक']] = df_today_all.apply(_extract_start_end_h, axis=1)
                    df_today_all['ड्यूटी विवरण'] = df_today_all['ड्यूटी विवरण'].apply(strip_duty_datetime_range)

                    df_manual_special = df_today_all[
                        df_today_all['__श्रेणी__'].isin(['मैनुअल ड्यूटी', 'विशेष ड्यूटी'])
                    ].drop(columns=['__श्रेणी__', 'अवकाश से', 'अवकाश तक'])
                    df_auto = df_today_all[df_today_all['__श्रेणी__'] == 'ऑटो-ड्यूटी'].drop(columns=['__श्रेणी__', 'अवकाश से', 'अवकाश तक'])
                    df_leave = df_today_all[df_today_all['__श्रेणी__'] == 'अवकाश'].drop(columns=['__श्रेणी__', 'दिनांक और समय से', 'दिनांक और समय तक'])

                    df_pending_return = pd.DataFrame()
                    conn_pending_ret = get_db_connection()
                    if conn_pending_ret is not None:
                        try:
                            cursor_pending_ret = conn_pending_ret.cursor()
                            cursor_pending_ret.execute("SET NAMES utf8mb4;")
                            fmt_pr = ','.join(['%s'] * len(active_thana_list))
                            cursor_pending_ret.execute(f"""
                                SELECT pno_number, emp_name, rank_name, thana, duty_details
                                FROM duty_allocations
                                WHERE thana IN ({fmt_pr}) AND duty_details LIKE '%%(वापसी दर्ज होना शेष)%%'
                                ORDER BY thana, emp_name ASC
                            """, active_thana_list)
                            _pending_ret_rows = cursor_pending_ret.fetchall()
                            cursor_pending_ret.close()
                            conn_pending_ret.close()
                            import re as _re_pending_ret_h
                            _pending_ret_list = []
                            for _pr_pno, _pr_name, _pr_rank, _pr_thana, _pr_details in _pending_ret_rows:
                                _dep_m = _re_pending_ret_h.search(
                                    r'प्रस्थान:\s*(\d{2}\.\d{2}\.\d{4}\s+\d{1,2}:\d{2})', _pr_details or ""
                                )
                                _dep_txt = _dep_m.group(1) if _dep_m else "—"
                                _pending_ret_list.append({
                                    "कर्मी का नाम": _pr_name, "पदनाम": _pr_rank, "थाना": _pr_thana,
                                    "PNO": norm_pno(_pr_pno),
                                    "ड्यूटी विवरण": strip_duty_datetime_range(_pr_details or ""),
                                    "प्रस्थान समय": _dep_txt
                                })
                            df_pending_return = pd.DataFrame(_pending_ret_list)
                        except Exception:
                            if conn_pending_ret.is_connected():
                                conn_pending_ret.close()

                    st.markdown(
                        f"📊 **कुल आज: {len(df_today_all)}** | ✋⭐ मैनुअल/विशेष: **{len(df_manual_special)}** | "
                        f"🤖 ऑटो: **{len(df_auto)}** | 🏖️ अवकाश: **{len(df_leave)}** | "
                        f"🧭 बाह्य (वापसी लंबित): **{len(df_pending_return)}**"
                    )
                    st.markdown("---")

                    df_remaining_staff = pd.DataFrame()
                    conn_remaining_pre = get_db_connection()
                    if conn_remaining_pre is not None:
                        try:
                            cursor_remaining_pre = conn_remaining_pre.cursor()
                            cursor_remaining_pre.execute("SET NAMES utf8mb4;")
                            fmt_rem = ','.join(['%s'] * len(active_thana_list))
                            q_remaining_emp = f"SELECT pno_number, emp_name, designation, Thana, mobile_number FROM employees WHERE Thana IN ({fmt_rem}) ORDER BY Thana, designation, emp_name ASC"
                            df_remaining_all_emp = pd.read_sql(q_remaining_emp, conn_remaining_pre, params=active_thana_list)
                            df_remaining_all_emp['pno_clean'] = df_remaining_all_emp['pno_number'].apply(norm_pno)

                            remaining_busy_pnos, _, _ = get_busy_employee_map(
                                active_thana_list, date.today(), conn=conn_remaining_pre
                            )
                            conn_remaining_pre.close()

                            df_remaining_staff = df_remaining_all_emp[
                                ~df_remaining_all_emp['pno_clean'].isin(remaining_busy_pnos)
                            ].copy()
                        except Exception:
                            if conn_remaining_pre.is_connected():
                                conn_remaining_pre.close()

                    live_t1, live_t2, live_t3, live_t4, live_t5, live_t6 = st.tabs([
                        f"✋⭐ **मैनुअल / विशेष ड्यूटी ({len(df_manual_special)})**",
                        f"🤖 **ऑटो-ड्यूटी ({len(df_auto)})**",
                        f"🏖️ **अवकाश ({len(df_leave)})**",
                        f"⭐ **बाह्य ड्यूटी (वापसी लंबित) ({len(df_pending_return)})**",
                        f"📊 **संयुक्त सूची ({len(df_today_all)})**",
                        f"🟢 **शेष/उपलब्ध ({len(df_remaining_staff)})**"
                    ])

                    with live_t1:
                        if not df_manual_special.empty:
                            df_m2 = df_manual_special.sort_values(by=['थाना', 'ड्यूटी विवरण'], kind='stable').reset_index(drop=True)
                            df_m2.insert(0, 'क्रम सं.', range(1, len(df_m2) + 1))
                            st.dataframe(df_m2, use_container_width=True, hide_index=True)
                        else:
                            st.info("✋⭐ आज कोई मैनुअल/विशेष ड्यूटी नहीं लगी है।")

                    with live_t2:
                        if not df_auto.empty:
                            df_a2 = df_auto.sort_values(by=['थाना', 'ड्यूटी विवरण'], kind='stable').reset_index(drop=True)
                            df_a2.insert(0, 'क्रम सं.', range(1, len(df_a2) + 1))
                            st.dataframe(df_a2, use_container_width=True, hide_index=True)
                        else:
                            st.info("🤖 आज कोई ऑटो-ड्यूटी नहीं लगी है।")

                    with live_t3:
                        if not df_leave.empty:
                            df_l2 = df_leave.sort_values(by=['थाना', 'कर्मी का नाम'], kind='stable').reset_index(drop=True)
                            df_l2.insert(0, 'क्रम सं.', range(1, len(df_l2) + 1))
                            st.dataframe(df_l2, use_container_width=True, hide_index=True)
                        else:
                            st.info("🏖️ आज कोई कर्मी अवकाश पर नहीं है।")

                    with live_t4:
                        st.caption("ℹ️ यह सूची उन कर्मियों की है जिनकी विवेचना/खेलकूद/सम्बद्धता/अन्य जगह/मुल्जिम ड्यूटी लगाते समय वापसी निश्चित नहीं बताई गई थी।")
                        if not df_pending_return.empty:
                            df_pr2 = df_pending_return.sort_values(by=['थाना', 'कर्मी का नाम'], kind='stable').reset_index(drop=True)
                            df_pr2.insert(0, 'क्रम सं.', range(1, len(df_pr2) + 1))
                            st.dataframe(df_pr2, use_container_width=True, hide_index=True)
                        else:
                            st.info("✅ फ़िलहाल कोई कर्मी 'वापसी दर्ज होना शेष' स्थिति में नहीं है।")

                    with live_t5:
                        df_combined = df_today_all.rename(columns={'__श्रेणी__': 'श्रेणी'}).drop(columns=['अवकाश से', 'अवकाश तक'])
                        cols_order = ['श्रेणी'] + [c for c in df_combined.columns if c != 'श्रेणी']
                        df_combined = df_combined[cols_order].sort_values(
                            by=['थाना', 'श्रेणी', 'ड्यूटी विवरण'], kind='stable'
                        ).reset_index(drop=True)
                        df_combined.insert(0, 'क्रम सं.', range(1, len(df_combined) + 1))
                        st.markdown(f"📊 **संयुक्त (सभी श्रेणी) सूची — {active_scope_label}, आज तक**")
                        st.dataframe(df_combined, use_container_width=True, hide_index=True)

                    with live_t6:
                        st.markdown(f"### 🟢 शेष / उपलब्ध कर्मी सूची — {active_scope_label} (कुल: {len(df_remaining_staff)})")
                        if not df_remaining_staff.empty:
                            df_remaining_display = pd.DataFrame({
                                "नाम": df_remaining_staff['emp_name'],
                                "पदनाम": df_remaining_staff['designation'],
                                "थाना": df_remaining_staff['Thana'],
                                "PNO": df_remaining_staff['pno_clean'],
                                "मोबाइल नंबर": df_remaining_staff['mobile_number'].fillna("N/A")
                            }).sort_values(by=['थाना', 'पदनाम', 'नाम'], kind='stable').reset_index(drop=True)
                            df_remaining_display.insert(0, 'क्रम सं.', range(1, len(df_remaining_display) + 1))
                            st.success(f"✅ इस समय {len(df_remaining_staff)} कर्मी किसी भी ड्यूटी/अवकाश में नहीं हैं — उपलब्ध हैं।")
                            st.dataframe(df_remaining_display, use_container_width=True, hide_index=True)
                        else:
                            st.info("ℹ️ इस समय सभी कर्मियों की ड्यूटी/अवकाश लग चुकी है — कोई कर्मी शेष नहीं है।")
    except Exception as e_top:
        st.warning(f"⚠️ ड्यूटी स्थिति लोड में त्रुटि: {e_top}")
        # ✅ नई सुविधा: लाइव ड्यूटी सूची दिखाने के साथ उसी सूची का Excel डाउनलोड बटन — Excel की
# शुरू की पंक्तियों में रिपोर्ट का शीर्षक (दायरा, श्रेणी, दिनांक, थाना, फ़िल्टर, कुल रिकॉर्ड) लिखा आता है।
def render_live_list_with_excel(df_show, category_label, category_code, scope_label,
                                thana_label, duty_filter_label, report_date, key):
    st.dataframe(df_show, use_container_width=True, hide_index=True)
    try:
        import io as _io_live_dl
        from openpyxl.styles import Font
        from openpyxl.utils import get_column_letter

        date_txt = report_date.strftime('%d-%m-%Y')
        sheet_nm = str(category_label)
        for _ch in '[]:*?/\\':
            sheet_nm = sheet_nm.replace(_ch, '-')
        sheet_nm = sheet_nm[:28]

        live_buf = _io_live_dl.BytesIO()
        with pd.ExcelWriter(live_buf, engine='openpyxl') as writer:
            # पंक्ति 1-6 में शीर्षक, पंक्ति 7 खाली, पंक्ति 8 से असली डेटा
            df_show.to_excel(writer, index=False, sheet_name=sheet_nm, startrow=7)
            ws = writer.sheets[sheet_nm]
            title_rows = [
                f"ड्यूटी रिपोर्ट — {category_label}",
                f"दिनांक: {date_txt}",
                f"दायरा: {scope_label}   |   थाना/शाखा: {thana_label}",
                f"ड्यूटी संवर्ग फ़िल्टर: {duty_filter_label}",
                f"कुल रिकॉर्ड: {len(df_show)}",
                f"डाउनलोड समय: {datetime.now().strftime('%d-%m-%Y %H:%M:%S')}",
            ]
            for r_idx, txt in enumerate(title_rows, start=1):
                ws.cell(row=r_idx, column=1, value=txt).font = Font(bold=(r_idx <= 2), size=14 if r_idx == 1 else 11)
            for cell in ws[8]:
                cell.font = Font(bold=True)
            for c_idx, col_name in enumerate(df_show.columns, start=1):
                longest = max([len(str(col_name))] + [len(str(v)) for v in df_show[col_name].head(500).tolist()])
                ws.column_dimensions[get_column_letter(c_idx)].width = min(max(longest + 2, 12), 60)

                # बटन को हाइलाइट करना: पीला बैकग्राउंड + गुलाबी (पिंक) बोल्ड अक्षर व बॉर्डर
        import re as _re_live_dl
        _css_key = _re_live_dl.sub(r'[^A-Za-z0-9_-]', '-', str(key))
        st.markdown(
            f"""<style>
            .st-key-{_css_key} button {{ background-color: #FFEB3B !important; border: 2px solid #E91E63 !important; border-radius: 8px !important; }}
            .st-key-{_css_key} button * {{ color: #C2185B !important; font-weight: 800 !important; }}
            .st-key-{_css_key} button:hover {{ background-color: #FFF59D !important; border-color: #AD1457 !important; }}
            </style>""",
            unsafe_allow_html=True
        )
        st.download_button(
            label=f"**⬇️ {category_label} — Excel डाउनलोड ({date_txt})**",
            data=live_buf.getvalue(),
            file_name=f"Live_Duty_{category_code}_{report_date.strftime('%Y%m%d')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
            key=key
        )
    except Exception as e_live_dl:
        st.caption(f"⚠️ Excel फ़ाइल तैयार नहीं हो सकी: {e_live_dl}")
        # ✅ नई सुविधा: जोन/परिक्षेत्र/जनपद-HQ (व्यू-ओनली) के लिए — बिल्कुल HQ मास्टर के
# "लाइव ड्यूटी ट्रैकर" टैब जैसा पूरा ट्रैकर (पदवार नाम-विवरण, समरी Excel, दैनिक विंग
# फ़िल्टर एवं लाइव ऑडिट टूल्स, 6 सब-टैब) — सिर्फ "थाने की पूरी ड्यूटी डिलीट" विकल्प नहीं है।
# दायरा (scope) THANA_LIST की जगह उस लॉगिन की thana_list तक सीमित रहता है।
def render_hierarchy_hq_style_tracker(scope_label, thana_list, key_prefix):
    if not thana_list:
        st.info(f"ℹ️ {scope_label} में अभी कोई थाना नहीं मिला।")
        return

    fmt_scope = ','.join(['%s'] * len(thana_list))
    all_thanas_label = "इस दायरे के सभी थाने"

    # ---------------- 1) ड्यूटी सारांश ----------------
    hq_summary_view_date = date.today()   # सारांश हमेशा सिर्फ़ आज की तारीख का
    _sum_key = f"{key_prefix}_summary_date_fixed_{hq_summary_view_date.isoformat()}"
    st.markdown(
        f"""<style>
        .st-key-{_sum_key} [data-testid="stWidgetLabel"] p {{ display: inline-block; background-color: #FFEB3B !important; color: #C2185B !important; font-weight: 800 !important; opacity: 1 !important; border-radius: 6px; padding: 2px 10px; }}
        </style>""",
        unsafe_allow_html=True
    )
    st.date_input("**📅 सारांश दिनांक (केवल आज की — बदली नहीं जा सकती)**", hq_summary_view_date, disabled=True, key=_sum_key)

    df_hq_all = pd.DataFrame()
    df_hq_rem_available = pd.DataFrame()
    df_hq_crosstab = None
    df_hq_remaining_summary = pd.DataFrame([{'क्र0सं0': 1, 'कुल शेष कर्मी': 0}])
    try:
        conn_hq_summary = get_db_connection()
        if conn_hq_summary is not None:
            cursor_hq_summary = conn_hq_summary.cursor()
            cursor_hq_summary.execute("SET NAMES utf8mb4;")
            cursor_hq_summary.execute("SELECT LOWER(TRIM(point_name)) FROM thana_duty_points")
            hq_summary_custom_pts = set([r[0] for r in cursor_hq_summary.fetchall()])

            cursor_hq_summary.execute(
                f"SELECT pno_number, emp_name, designation, Thana FROM employees WHERE Thana IN ({fmt_scope})",
                list(thana_list)
            )
            df_hq_rem_emp = pd.DataFrame(
                cursor_hq_summary.fetchall(), columns=['pno_number', 'emp_name', 'designation', 'Thana']
            )
            df_hq_rem_emp['pno_clean'] = df_hq_rem_emp['pno_number'].apply(norm_pno)

            hq_busy_pnos_rem, hq_busy_details_rem, _ = get_busy_employee_map(
                thana_list, hq_summary_view_date, conn=conn_hq_summary
            )
            conn_hq_summary.close()

            df_hq_all = df_hq_rem_emp[df_hq_rem_emp['pno_clean'].isin(hq_busy_pnos_rem)].copy()
            df_hq_all['duty_details'] = df_hq_all['pno_clean'].map(hq_busy_details_rem)
            df_hq_all = df_hq_all.rename(columns={'designation': 'rank_name', 'Thana': 'thana'})[
                ['emp_name', 'pno_number', 'rank_name', 'duty_details', 'thana']
            ]

            df_hq_rem_available = df_hq_rem_emp[~df_hq_rem_emp['pno_clean'].isin(hq_busy_pnos_rem)]
            if not df_hq_rem_available.empty:
                hq_rem_row = {'क्र0सं0': 1}
                hq_rem_row.update(df_hq_rem_available['designation'].value_counts().to_dict())
                hq_rem_row['कुल शेष कर्मी'] = df_hq_rem_available.shape[0]
                df_hq_remaining_summary = pd.DataFrame([hq_rem_row])

            if not df_hq_all.empty:
                hq_summary_keywords = ["veer", "vinay", "chauraha", "वीर", "विनय", "चौराहा"]
                df_hq_all['श्रेणी'] = df_hq_all['duty_details'].apply(
                    lambda x: categorize_duty_detail(x, hq_summary_custom_pts, hq_summary_keywords)
                )
                df_hq_crosstab = pd.crosstab(
                    df_hq_all['श्रेणी'], df_hq_all['rank_name'],
                    margins=True, margins_name='कुल'
                )

            st.caption(f"🕒 अंतिम अपडेट: {datetime.now().strftime('%d-%m-%Y %H:%M:%S')}")
            render_unified_duty_summary_table(
                header_title=f"📊 {scope_label} — ड्यूटी सारांश दिनांक {hq_summary_view_date.strftime('%d-%m-%Y')}",
                df_busy=df_hq_all, rank_col_busy='rank_name',
                df_all_emp=df_hq_rem_emp, rank_col_emp='designation',
                df_available_emp=df_hq_rem_available, rank_col_avail='designation'
            )
            render_thana_submission_status(thana_list, hq_summary_view_date)
    except Exception as e_hq_sum:
        st.error(f"⚠️ सारांश लोड नहीं हो सका: {e_hq_sum}")

    # ---------------- 2) पदवार कर्मी-नाम विवरण ----------------
    st.markdown(f"#### 🔍 पदवार कर्मी-नाम विवरण ({scope_label})")
    hq_drill_col1, hq_drill_col2 = st.columns(2)
    with hq_drill_col1:
        st.markdown("**🔵 ड्यूटी में लगे कर्मी — पद चुनें**")
        hq_busy_ranks = sorted(df_hq_all['rank_name'].unique().tolist()) if not df_hq_all.empty else []
        if hq_busy_ranks:
            hq_selected_busy_rank = st.selectbox(
                "पद", ["-- पद चुनें --"] + hq_busy_ranks, key=f"{key_prefix}_summary_busy_rank_select"
            )
            if hq_selected_busy_rank != "-- पद चुनें --":
                df_names_busy_hq = df_hq_all[df_hq_all['rank_name'] == hq_selected_busy_rank][
                    ['emp_name', 'pno_number', 'thana']
                ].reset_index(drop=True)
                df_names_busy_hq.columns = ['नाम', 'PNO', 'थाना']
                df_names_busy_hq['PNO'] = df_names_busy_hq['PNO'].apply(norm_pno)
                df_names_busy_hq.insert(0, 'क्रम सं.', range(1, len(df_names_busy_hq) + 1))
                st.success(f"✅ कुल {len(df_names_busy_hq)} कर्मी:")
                st.dataframe(df_names_busy_hq, hide_index=True, use_container_width=True)
        else:
            st.caption("इस दिनांक को कोई ड्यूटी दर्ज नहीं है।")
    with hq_drill_col2:
        st.markdown("**🟢 शेष/उपलब्ध कर्मी — पद चुनें**")
        hq_avail_ranks = sorted(df_hq_rem_available['designation'].unique().tolist()) if not df_hq_rem_available.empty else []
        if hq_avail_ranks:
            hq_selected_avail_rank = st.selectbox(
                "पद", ["-- पद चुनें --"] + hq_avail_ranks, key=f"{key_prefix}_summary_avail_rank_select"
            )
            if hq_selected_avail_rank != "-- पद चुनें --":
                df_avail_display_hq = df_hq_rem_available[
                    df_hq_rem_available['designation'] == hq_selected_avail_rank
                ][['emp_name', 'pno_clean']].reset_index(drop=True)
                df_avail_display_hq.columns = ['नाम', 'PNO']
                df_avail_display_hq.insert(0, 'क्रम सं.', range(1, len(df_avail_display_hq) + 1))
                st.success(f"✅ कुल {len(df_avail_display_hq)} कर्मी:")
                st.dataframe(df_avail_display_hq, hide_index=True, use_container_width=True)
        else:
            st.caption("इस दिनांक को कोई कर्मी शेष नहीं है।")

    # ---------------- 3) समरी Excel डाउनलोड ----------------
    try:
        import io as _io_hq_summary_h
        hq_summary_excel_buf = _io_hq_summary_h.BytesIO()
        with pd.ExcelWriter(hq_summary_excel_buf, engine='openpyxl') as writer:
            if df_hq_crosstab is not None:
                df_hq_crosstab.to_excel(writer, sheet_name='ड्यूटी में लगे (पदवार)')
            df_hq_remaining_summary.to_excel(writer, sheet_name='शेष उपलब्ध (पदवार)', index=False)
        hq_summary_excel_buf.seek(0)
        st.download_button(
            label="⬇️ समरी Excel में डाउनलोड करें",
            data=hq_summary_excel_buf,
            file_name=f"duty_summary_{str(scope_label).replace(' ', '_')}_{hq_summary_view_date.strftime('%Y%m%d')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
            key=f"{key_prefix}_summary_download_btn"
        )
    except Exception:
        pass

    # ---------------- 4) दैनिक विंग फ़िल्टर एवं लाइव ऑडिट टूल्स ----------------
    st.markdown("---")
    st.markdown("#### 🔍 दैनिक ड्यूटी रिपोर्ट (तारीखवार)")
    c1, c2, c3 = st.columns(3)
    with c1:
        target_track_date = st.date_input("रिपोर्ट दिनांक", date.today(), key=f"{key_prefix}_track_date")
    with c2:
        target_track_thana = st.selectbox(
            "थाना फ़िल्टर", [all_thanas_label] + list(thana_list), key=f"{key_prefix}_track_thana"
        )
    with c3:
        target_track_duty = st.selectbox(
            "ड्यूटी संवर्ग फ़िल्टर", ["सभी ड्यूटियाँ"] + DUTY_TYPES, key=f"{key_prefix}_track_duty"
        )

    # (नोट: HQ वाला "थाने की पूरी ड्यूटी डिलीट करें" विकल्प जानबूझकर यहाँ नहीं रखा — व्यू-ओनली)
    st.markdown("---")
    if st.button("🔍 **लाइव ड्यूटी चेक करें**", type="primary", use_container_width=True, key=f"{key_prefix}_live_check_btn"):
        st.session_state[f"{key_prefix}_live_check_open"] = True
    if st.session_state.get(f"{key_prefix}_live_check_open", False):
        conn = get_db_connection()
        if conn is not None:
            try:
                cursor = conn.cursor()
                cursor.execute("SET NAMES utf8mb4;")

                scope_thanas_now = list(thana_list) if target_track_thana == all_thanas_label else [target_track_thana]
                fmt_now = ','.join(['%s'] * len(scope_thanas_now))

                q_alloc = f"""
                    SELECT duty_date AS 'दिनांक', pno_number AS 'PNO नंबर',
                           emp_name AS 'कर्मचारी का नाम', rank_name AS 'पदनाम',
                           thana AS 'थाना/शाखा', duty_details AS 'आवंटित ड्यूटी विवरण',
                           leave_from AS 'अवकाश प्रारम्भ', leave_to AS 'अवकाश समाप्ति'
                    FROM duty_allocations WHERE duty_date = %s AND thana IN ({fmt_now})
                """
                alloc_params = [target_track_date] + scope_thanas_now
                if target_track_duty != "सभी ड्यूटियाँ":
                    q_alloc += " AND duty_details LIKE %s"
                    alloc_params.append(f"%{target_track_duty}%")

                df_live_duty = pd.read_sql(q_alloc, conn, params=alloc_params)
                if 'PNO नंबर' in df_live_duty.columns:
                    df_live_duty['PNO नंबर'] = df_live_duty['PNO नंबर'].fillna(0).astype('Int64').astype(str).replace('<NA>', '').replace('0', '')

                thana_custom_sets = set()
                try:
                    cursor_chk = conn.cursor()
                    cursor_chk.execute("SELECT LOWER(TRIM(point_name)) FROM thana_duty_points")
                    thana_custom_sets = set([row[0] for row in cursor_chk.fetchall()])
                    cursor_chk.close()
                except Exception:
                    pass

                common_keywords = ["veer", "vinay", "chauraha", "वीर", "विनय", "चौराहा"]

                formatted_date_str = target_track_date.strftime('%d-%m-%Y')
                display_thana_name = f"{scope_label} के समस्त थानों का संयुक्त" if target_track_thana == all_thanas_label else f" {target_track_thana}"

                if df_live_duty.empty:
                    st.info("💡 चयनित फ़िल्टर और तिथि के अनुसार कोई ड्यूटी नहीं मिली।")
                else:
                    df_live_duty['__श्रेणी__'] = df_live_duty['आवंटित ड्यूटी विवरण'].apply(
                        lambda x: categorize_duty_detail(x, thana_custom_sets, common_keywords)
                    )

                    df_manual = df_live_duty[df_live_duty['__श्रेणी__'] == 'मैनुअल ड्यूटी'].drop(columns='__श्रेणी__')
                    df_auto = df_live_duty[df_live_duty['__श्रेणी__'] == 'ऑटो-ड्यूटी'].drop(columns='__श्रेणी__')
                    df_leave = df_live_duty[df_live_duty['__श्रेणी__'] == 'अवकाश'].drop(columns='__श्रेणी__')
                    df_special = df_live_duty[df_live_duty['__श्रेणी__'] == 'विशेष ड्यूटी'].drop(columns='__श्रेणी__')

                    count_manual, count_auto, count_leave, count_special = len(df_manual), len(df_auto), len(df_leave), len(df_special)

                    st.markdown("<br>", unsafe_allow_html=True)
                    st.success(
                        f"📊 **कुल ड्यूटी रिकॉर्ड ({formatted_date_str}):** "
                        f"मैनुअल: **{count_manual}** | ऑटो: **{count_auto}** | "
                        f"अवकाश: **{count_leave}** | विशेष ड्यूटी: **{count_special}**"
                    )
                    st.markdown("---")

                    # शेष/उपलब्ध कर्मी गणना (टैब लेबल में संख्या दिखाने हेतु पहले ही)
                    df_hq_remaining_staff = pd.DataFrame()
                    conn_hq_remaining_pre = get_db_connection()
                    if conn_hq_remaining_pre is not None:
                        try:
                            cursor_hq_remaining_pre = conn_hq_remaining_pre.cursor()
                            cursor_hq_remaining_pre.execute("SET NAMES utf8mb4;")
                            cursor_hq_remaining_pre.execute(
                                f"SELECT pno_number, emp_name, designation, Thana, mobile_number FROM employees WHERE Thana IN ({fmt_now}) ORDER BY Thana, designation, emp_name ASC",
                                scope_thanas_now
                            )
                            df_hq_remaining_all_emp = pd.DataFrame(
                                cursor_hq_remaining_pre.fetchall(),
                                columns=['pno_number', 'emp_name', 'designation', 'Thana', 'mobile_number']
                            )
                            df_hq_remaining_all_emp['pno_clean'] = df_hq_remaining_all_emp['pno_number'].apply(norm_pno)

                            hq_remaining_busy_pnos_pre, _, _ = get_busy_employee_map(
                                scope_thanas_now, target_track_date, conn=conn_hq_remaining_pre
                            )
                            conn_hq_remaining_pre.close()

                            df_hq_remaining_staff = df_hq_remaining_all_emp[
                                ~df_hq_remaining_all_emp['pno_clean'].isin(hq_remaining_busy_pnos_pre)
                            ].copy()
                        except Exception:
                            if conn_hq_remaining_pre.is_connected():
                                conn_hq_remaining_pre.close()

                    live_sub1, live_sub2, live_sub3, live_sub4, live_sub5, live_sub6 = st.tabs([
                        f"🏢 मैनुअल ({count_manual})",
                        f"🤖 ऑटो-ड्यूटी ({count_auto})",
                        f"🏖️ अवकाश ({count_leave})",
                        f"⭐ विशेष ड्यूटी ({count_special})",
                        f"📊 संयुक्त सूची ({len(df_live_duty)})",
                        f"🟢 शेष/उपलब्ध ({len(df_hq_remaining_staff)})"
                    ])

                    with live_sub1:
                        if count_manual > 0:
                            df_m = df_manual.sort_values(by='आवंटित ड्यूटी विवरण', kind='stable').reset_index(drop=True)
                            df_m.insert(0, 'क्रम सं.', range(1, len(df_m) + 1))
                            st.markdown(f"🏢 **थाना स्तर से लगाई गई मैनुअल ड्यूटी — {display_thana_name}, दिनांक: {formatted_date_str}**")
                            render_live_list_with_excel(df_m, "मैनुअल ड्यूटी", "Manual", scope_label, target_track_thana, target_track_duty, target_track_date, f"{key_prefix}_live_dl_manual")
                        else:
                            st.info("📌 कोई मैनुअल ड्यूटी रिकॉर्ड नहीं मिला।")

                    with live_sub2:
                        if count_auto > 0:
                            df_a = df_auto.sort_values(by='आवंटित ड्यूटी विवरण', kind='stable').reset_index(drop=True)
                            df_a.insert(0, 'क्रम सं.', range(1, len(df_a) + 1))
                            st.markdown(f"📋 **{display_thana_name} ड्यूटी चार्ट (ऑटो-ड्यूटी), दिनांक: {formatted_date_str}**")
                            render_live_list_with_excel(df_a, "ऑटो-ड्यूटी", "Auto", scope_label, target_track_thana, target_track_duty, target_track_date, f"{key_prefix}_live_dl_auto")
                        else:
                            st.info("📌 कोई ऑटो-ड्यूटी रिकॉर्ड नहीं मिला।")

                    with live_sub3:
                        if count_leave > 0:
                            df_l = df_leave.sort_values(by='कर्मचारी का नाम', kind='stable').reset_index(drop=True)
                            df_l.insert(0, 'क्रम सं.', range(1, len(df_l) + 1))
                            st.markdown(f"🏖️ **अवकाश पर गए कर्मी — {display_thana_name}, दिनांक: {formatted_date_str}**")
                            render_live_list_with_excel(df_l, "अवकाश पर कर्मी", "Leave", scope_label, target_track_thana, target_track_duty, target_track_date, f"{key_prefix}_live_dl_leave")
                        else:
                            st.info("📌 इस तिथि को कोई कर्मी अवकाश पर नहीं है।")

                    with live_sub4:
                        if count_special > 0:
                            df_s = df_special.sort_values(by='कर्मचारी का नाम', kind='stable').reset_index(drop=True)
                            df_s.insert(0, 'क्रम सं.', range(1, len(df_s) + 1))
                            st.markdown(f"⭐ **विशेष ड्यूटी सूची — {display_thana_name}, दिनांक: {formatted_date_str}**")
                            render_live_list_with_excel(df_s, "विशेष ड्यूटी", "Special", scope_label, target_track_thana, target_track_duty, target_track_date, f"{key_prefix}_live_dl_special")
                        else:
                            st.info("📌 इस तिथि को कोई विशेष ड्यूटी दर्ज नहीं है।")

                    with live_sub5:
                        df_combined = df_live_duty.rename(columns={'__श्रेणी__': 'श्रेणी'})
                        cols_order = ['श्रेणी'] + [c for c in df_combined.columns if c != 'श्रेणी']
                        df_combined = df_combined[cols_order].sort_values(
                            by=['श्रेणी', 'आवंटित ड्यूटी विवरण'], kind='stable'
                        ).reset_index(drop=True)
                        df_combined.insert(0, 'क्रम सं.', range(1, len(df_combined) + 1))
                        st.markdown(f"📊 **संयुक्त (सभी श्रेणी) सूची — {display_thana_name}, दिनांक: {formatted_date_str}**")
                        render_live_list_with_excel(df_combined, "संयुक्त सूची (सभी श्रेणी)", "Combined", scope_label, target_track_thana, target_track_duty, target_track_date, f"{key_prefix}_live_dl_combined")
                    with live_sub6:
                        st.markdown(f"### 🟢 शेष / उपलब्ध कर्मी सूची — {display_thana_name}, दिनांक: {formatted_date_str} (कुल: {len(df_hq_remaining_staff)})")
                        if not df_hq_remaining_staff.empty:
                            df_hq_remaining_display = pd.DataFrame({
                                "नाम": df_hq_remaining_staff['emp_name'],
                                "पदनाम": df_hq_remaining_staff['designation'],
                                "थाना": df_hq_remaining_staff['Thana'],
                                "PNO": df_hq_remaining_staff['pno_clean'],
                                "मोबाइल नंबर": df_hq_remaining_staff['mobile_number'].fillna("N/A")
                            }).sort_values(by=['थाना', 'पदनाम', 'नाम'], kind='stable').reset_index(drop=True)
                            df_hq_remaining_display.insert(0, 'क्रम सं.', range(1, len(df_hq_remaining_display) + 1))
                            st.success(f"✅ इस समय {len(df_hq_remaining_staff)} कर्मी किसी भी ड्यूटी/अवकाश में नहीं हैं — उपलब्ध हैं।")
                            render_live_list_with_excel(df_hq_remaining_display, "शेष-उपलब्ध कर्मी (ड्यूटी-अवकाश में नहीं)", "Remaining", scope_label, target_track_thana, target_track_duty, target_track_date, f"{key_prefix}_live_dl_remaining")
                        else:
                            st.info("ℹ️ इस समय चयनित फ़िल्टर के अनुसार सभी कर्मियों की ड्यूटी/अवकाश लग चुकी है — कोई कर्मी शेष नहीं है।")
            except Exception as e_main:
                st.error(f"डेटाबेस सिंक त्रुटि: {str(e_main)}")
            finally:
                conn.close()

# ✅ FIX: यह फंक्शन पहले गलती से norm_pno के अंदर (अप्रयुक्त/टूटा हुआ) था — अब सही जगह पर,
# ☰ एक्सपैंड/कोलैप्स बटन सहित। यही फंक्शन HQ व थाना दोनों के टैब मेनू बनाएगा।
def render_sidebar_nav(nav_key, options, title="📂 मेनू", skip_heading_for=None):
    """
    options: [(key, label), ...] की सूची।
    साइडबार में बटन दिखाता है (Streamlit के अपने "<<"/">>" तीर से खुलता/बंद होता है),
    चयनित बटन को हल्के पीले रंग में हाइलाइट करता है (type='primary' आधारित —
    पोज़िशन आधारित तरीके से भरोसेमंद), मुख्य क्षेत्र में चयनित टैब का नाम हेडिंग
    के रूप में दिखाता है, और सिर्फ चयनित 'key' को वापस करता है।
    """
    valid_keys = [k for k, _ in options]
    labels_map = dict(options)
    if nav_key not in st.session_state or st.session_state[nav_key] not in valid_keys:
        st.session_state[nav_key] = valid_keys[0]

    st.sidebar.markdown(f"### {title}")
    for opt_key, opt_label in options:
        is_active = (opt_key == st.session_state[nav_key])
        if st.sidebar.button(
            opt_label, key=f"{nav_key}_btn_{opt_key}", use_container_width=True,
            type=("primary" if is_active else "secondary")
        ):
            st.session_state[nav_key] = opt_key
            st.rerun()

    st.markdown("""
        <style>
        section[data-testid="stSidebar"] button[kind="primary"] {
            background-color: #FFF3B0 !important;
            color: #000000 !important;
            border: 2px solid #FFD700 !important;
            font-weight: bold !important;
        }
        section[data-testid="stSidebar"] button[kind="primary"]:hover {
            background-color: #FFE580 !important;
            color: #000000 !important;
        }
        </style>
    """, unsafe_allow_html=True)

    if st.session_state[nav_key] not in (skip_heading_for or []):
        st.markdown(
            f"<h3 style='color:#002147; border-left:6px solid #FFD700; padding-left:12px; margin-top:0;'>"
            f"{labels_map[st.session_state[nav_key]]}</h3>",
            unsafe_allow_html=True
        )
        st.markdown("<hr style='margin-top:0;'>", unsafe_allow_html=True)

    # ✅ नई सुविधा: "साप्ताहिक अवकाश" वाले नेव-बटन को हमेशा गुलाबी रंग में अलग दिखाना,
    # चाहे वह सक्रिय (चयनित) हो या न हो — ताकि इस पर ध्यान आसानी से जाए।
    components.html("""
        <script>
        (function() {
            function pinkify() {
                try {
                    var pDoc = window.parent.document;
                    var btns = pDoc.querySelectorAll('section[data-testid="stSidebar"] button');
                    btns.forEach(function(b) {
                        if (b.innerText && b.innerText.indexOf('साप्ताहिक अवकाश') !== -1) {
                            b.style.setProperty('background-color', '#FF4FA3', 'important');
                            b.style.setProperty('color', '#ffffff', 'important');
                            b.style.setProperty('border', '2px solid #C2186B', 'important');
                            b.style.setProperty('font-weight', 'bold', 'important');
                        }
                    });
                } catch (e) {}
            }
            pinkify();
            setInterval(pinkify, 800);
        })();
        </script>
    """, height=0)

    return st.session_state[nav_key]

def extract_duty_start_end(duty_details_text):
    """
    ड्यूटी विवरण में से 'DD-MM-YYYY HH:MM से DD-MM-YYYY HH:MM' पैटर्न निकालता है।
    न मिले तो खाली स्ट्रिंग ("", "") लौटाता है।
    """
    import re
    text = str(duty_details_text or "")
    m = re.search(r'(\d{2}-\d{2}-\d{4}\s+\d{1,2}:\d{2})\s+से\s+(\d{2}-\d{2}-\d{4}\s+\d{1,2}:\d{2})', text)
    if m:
        return m.group(1), m.group(2)
    return "", ""

def strip_duty_datetime_range(duty_details_text):
    """
    सिर्फ डिस्प्ले के लिए — ड्यूटी विवरण में से '| DD-MM-YYYY HH:MM से DD-MM-YYYY HH:MM' या
    '- DD-MM-YYYY HH:MM से DD-MM-YYYY HH:MM' हिस्सा हटा देता है (क्योंकि यह अलग कॉलम में
    पहले से दिख रहा है)। ✅ FIX: पहले सिर्फ '|' वाला पैटर्न हटता था, अब '-' वाला भी हटेगा
    (जैसे कार्यालय/कम्प्यूटर/संतरी ड्यूटी में '-' के बाद दिनांक जुड़ती है)।
    """
    import re
    text = str(duty_details_text or "")
    text = text.lstrip("\u200b")  # ✅ Excel-ऑटो पहचान-चिह्न हटाएं (वैसे भी अदृश्य होता है)
    text = re.sub(
        r'\s*[\|\-]\s*\d{2}-\d{2}-\d{4}\s+\d{1,2}:\d{2}\s+से\s+\d{2}-\d{2}-\d{4}\s+\d{1,2}:\d{2}',
        '', text
    )
    return text.strip()

def categorize_duty_detail(duty_details_text, thana_custom_point_set=None, keyword_list=None):
    """
    ड्यूटी विवरण को 4 श्रेणियों में वर्गीकृत करता है:
    'अवकाश', 'विशेष ड्यूटी', 'ऑटो-ड्यूटी', 'मैनुअल ड्यूटी'
    """
    text = str(duty_details_text or "")
    text_lower = text.strip().lower()

    # 0) ✅ नई सुविधा: Excel के माध्यम से लगाई गई ड्यूटी — हमेशा "ऑटो-ड्यूटी" में गिनी जाएगी
    # (चाहे उसका ड्यूटी प्रकार 'विशेष ड्यूटी' सूची में से भी क्यों न हो)। यह पहचान अदृश्य
    # चिह्न (zero-width character) से होती है, जो डिस्प्ले में कहीं नहीं दिखता।
    if text.startswith("\u200b"):
        return "ऑटो-ड्यूटी"

    # 1) अवकाश / गैर हाजिर / निलम्बित

    # 1) अवकाश / गैर हाजिर / निलम्बित
    leave_markers = ["अवकाश", "गैर हाजिर", "निलम्बित"]
    if any(marker in text for marker in leave_markers):
        return "अवकाश"

    # 2) विशेष ड्यूटी (संतरी, होमगार्ड, महिला हेल्पडेस्क, मेडिकल आदि)
    # ✅ FIX: पहले 'sp_name in text' — यानी टेक्स्ट में कहीं भी वह शब्द मिल जाए — से
    # चेक होता था। इससे मैनुअल ड्यूटी के "अतिरिक्त विवरण" (free-text) में गलती से
    # आया कोई शब्द (जैसे "डाक ड्यूटी", "निगरानी ड्यूटी", "मिशन शक्ति") भी पूरी entry
    # को "विशेष ड्यूटी" में डाल देता था। असल में हर duty-text हमेशा ड्यूटी-टाइप के
    # नाम से ही शुरू होता है (मैनुअल हो या विशेष) — इसलिए अब सिर्फ यह जाँचा जाएगा
    # कि टेक्स्ट उसी नाम से "शुरू" होता है या नहीं — बीच में कहीं भी मिलने से नहीं।
    for sp_name in SPECIAL_DUTY_TYPES:
        if text.startswith(sp_name):
            return "विशेष ड्यूटी"

    # 3) ऑटो-ड्यूटी (थाना कस्टम पॉइंट या सामान्य कीवर्ड से मैच)
    thana_custom_point_set = thana_custom_point_set or set()
    keyword_list = keyword_list or ["veer", "vinay", "chauraha", "वीर", "विनय", "चौराहा"]
    if text_lower in thana_custom_point_set or any(kw in text_lower for kw in keyword_list):
        return "ऑटो-ड्यूटी"

    # 4) डिफ़ॉल्ट रूप से मैनुअल ड्यूटी
    return "मैनुअल ड्यूटी"

def build_time_range_for_selection(selected_date, start_time=None, end_time=None):
    start_dt = datetime.combine(selected_date, start_time or dt_module.time(0, 0))
    end_dt = datetime.combine(selected_date, end_time or dt_module.time(23, 59))
    return start_dt, end_dt


def is_duty_conflicting_with_existing(existing_duty_date, existing_duty_details, target_duty_date, target_start_dt=None, target_end_dt=None):
    if existing_duty_date is None:
        return False

    existing_date = existing_duty_date.date() if isinstance(existing_duty_date, datetime) else existing_duty_date
    if existing_date != target_duty_date:
        return False

    target_start_dt, target_end_dt = build_time_range_for_selection(target_duty_date, target_start_dt.time() if target_start_dt else None, target_end_dt.time() if target_end_dt else None) if target_start_dt and target_end_dt else (datetime.combine(target_duty_date, dt_module.time(0, 0)), datetime.combine(target_duty_date, dt_module.time(23, 59)))

    existing_range = parse_duty_time_range(existing_duty_details or "")
    if existing_range is None:
        return True

    existing_start, existing_end = existing_range
    return duty_ranges_overlap(existing_start, existing_end, target_start_dt, target_end_dt)

# ✅ नई सुविधा: किसी थाने के लिए उपलब्ध समस्त "नामित ड्यूटी प्रकार" (स्थायी 3 + थाना-विशिष्ट
# कस्टम) की सूची लौटाता है — इसी सूची से "कर्मी जोड़ें" ड्रॉपडाउन और Excel रोटेशन दोनों काम करेंगे।
@st.cache_data(ttl=30)
def get_designated_duty_type_options(thana_name):
    custom_types = []
    conn_ddt = get_db_connection()
    if conn_ddt is not None:
        try:
            cursor_ddt = conn_ddt.cursor()
            cursor_ddt.execute("SET NAMES utf8mb4;")
            cursor_ddt.execute(
                "SELECT duty_type_name FROM thana_designated_duty_types WHERE thana_name = %s ORDER BY duty_type_name ASC",
                [thana_name]
            )
            custom_types = [row[0] for row in cursor_ddt.fetchall()]
            cursor_ddt.close()
        except Exception:
            pass
        finally:
            conn_ddt.close()
    return DESIGNATED_DUTY_TYPES + [c for c in custom_types if c not in DESIGNATED_DUTY_TYPES]
def update_weekly_off_cycle(thana_name, pno_number, emp_name, rank_name, duty_date, duty_point_text):
    """
    हर बार गैर-अवकाश (मैनुअल/ऑटो) ड्यूटी लगने पर साप्ताहिक अवकाश चक्र अपडेट करता है —
    चक्र की पहली ड्यूटी-तिथि से +6 दिन बाद अवकाश तय होता है; चक्र के भीतर दोबारा ड्यूटी
    लगने से अवकाश-तिथि नहीं बदलती; अवकाश-तिथि निकलने के बाद अगली ड्यूटी नया चक्र शुरू करती है।
    """
    # ✅ नई सुविधा: होमगार्ड/पी0आर0डी0 (व उनके महिला वैरिएंट) का साप्ताहिक अवकाश-चक्र
    # बिल्कुल नहीं बनेगा — इन पदनामों पर साप्ताहिक अवकाश लागू ही नहीं होता।
    if str(rank_name or "").strip() in {"होमगार्ड", "होमगार्ड(महिला)", "पी0आर0डी0", "पी0आर0डी0(महिला)"}:
        return
    pno_clean = norm_pno(pno_number)
    conn_wo = get_db_connection()
    if conn_wo is None:
        return
    try:
        cursor_wo = conn_wo.cursor()
        cursor_wo.execute("SET NAMES utf8mb4;")

        cursor_wo.execute(
            "SELECT mobile_number FROM employees WHERE pno_number = %s AND Thana = %s",
            [pno_clean, thana_name]
        )
        mob_row = cursor_wo.fetchone()
        mobile_val = mob_row[0] if mob_row and mob_row[0] else "N/A"

        cursor_wo.execute(
            "SELECT cycle_start_date, weekly_off_date FROM weekly_off_tracking WHERE thana_name = %s AND pno_number = %s",
            [thana_name, pno_clean]
        )
        existing_row = cursor_wo.fetchone()

        if existing_row is None or existing_row[1] is None or duty_date > existing_row[1]:
            new_cycle_start = duty_date
            new_off_date = duty_date + dt_module.timedelta(days=6)
        else:
            new_cycle_start = existing_row[0]
            new_off_date = existing_row[1]

        cursor_wo.execute("""
            INSERT INTO weekly_off_tracking
            (thana_name, pno_number, emp_name, mobile_number, rank_name,
             cycle_start_date, weekly_off_date, duty_point, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW())
            ON DUPLICATE KEY UPDATE
            emp_name=%s, mobile_number=%s, rank_name=%s,
            cycle_start_date=%s, weekly_off_date=%s, duty_point=%s, updated_at=NOW()
        """, [
            thana_name, pno_clean, emp_name, mobile_val, rank_name,
            new_cycle_start, new_off_date, duty_point_text,
            emp_name, mobile_val, rank_name,
            new_cycle_start, new_off_date, duty_point_text
        ])

        conn_wo.commit()
        cursor_wo.close()
        conn_wo.close()
    except Exception:
        try:
            if conn_wo.is_connected():
                conn_wo.close()
        except Exception:
            pass

# ✅ नई सुविधा: यदि किसी कर्मी का पहले से तय साप्ताहिक अवकाश (weekly_off_date)
# आने वाली 'from_date' (अवकाश/गैर हाजिर/निलम्बित शुरू होने की तारीख़) पर या उसके
# बाद है, तो उसे weekly_off_tracking से हटा दिया जाता है — ताकि बीच में अवकाश आने
# पर पुराना चक्र स्वतः रद्द हो जाए। दोबारा ड्यूटी पर आने पर लगातार 6 नए दिन पूरे
# होने पर ही अगला साप्ताहिक अवकाश-चक्र फिर से शुरू होगा (पुराना progress नहीं गिनेगा)।
def cancel_upcoming_weekly_off_if_needed(thana_name, pno_number, from_date):
    pno_clean = norm_pno(pno_number)
    conn_cwo = get_db_connection()
    if conn_cwo is None:
        return
    try:
        cursor_cwo = conn_cwo.cursor()
        cursor_cwo.execute("SET NAMES utf8mb4;")
        cursor_cwo.execute("""
            DELETE FROM weekly_off_tracking
            WHERE thana_name = %s AND pno_number = %s AND weekly_off_date >= %s
        """, [thana_name, pno_clean, from_date])
        conn_cwo.commit()
        cursor_cwo.close()
        conn_cwo.close()
    except Exception:
        try:
            if conn_cwo.is_connected():
                conn_cwo.close()
        except Exception:
            pass

# =============================================================================
# चरण 1: पोर्टल पेज कॉन्फ़िगरेशन
# =============================================================================
st.set_page_config(
    page_title="जिला पुलिस डेली ड्यूटी पोर्टल - बलरामपुर",
    page_icon="🚓",
    layout="wide",
    initial_sidebar_state="expanded"
)
 
st.markdown("""
    <style>
    .stApp, .main {
        background-color: #eaddca !important;
        font-family: 'Noto Sans', 'Mangal', 'Segoe UI', Tahoma, sans-serif !important;
    }
    .main p, .main label, .main span:not([style*="color"]) {
        color: #000000 !important;
    }
    /* ✅ FIX: .stAppHeader को कभी display:none मत करें — इसी के अंदर साइडबार का
    "<<"/">>" कोलैप्स/एक्सपैंड तीर बटन होता है। सिर्फ MainMenu व footer छिपाएँगे। */
    #MainMenu, footer {
        visibility: hidden !important;
        display: none !important;
    }
    [data-testid="stHeader"], .stAppHeader {
        background: transparent !important;
        height: 2.5rem !important;
        min-height: 2.5rem !important;
    }
    /* ✅ साइडबार की चौड़ाई तय — कोई transform/display/visibility जबरदस्ती नहीं,
    ताकि तीर से खुलना/बंद होना Streamlit के अपने तरीके से सामान्य रूप से चले। */
    section[data-testid="stSidebar"] {
        min-width: 280px;
    }
    /* ✅ नई सुविधा: हर पेज (लॉगिन पेज सहित तथा लॉगिन के बाद के सभी पेज) के मुख्य
    कंटेंट-क्षेत्र के चारों ओर एक हल्का, सुरुचिपूर्ण (elegant) बॉर्डर — ताकि पेज
    "बोरिंग/खाली" न दिखें। .block-container Streamlit के हर पेज का मुख्य रैपर
    होता है, इसलिए यहाँ एक जगह बदलाव करने से पूरे पोर्टल में अपने-आप लागू हो
    जाएगा — किसी अलग पेज या टैब में अलग से कुछ नहीं करना पड़ेगा। */
    .block-container {
        padding-top: 1.5rem !important;
        padding-bottom: 2rem !important;
        max-width: 96% !important;
        margin-top: 12px !important;
        margin-bottom: 12px !important;
        border: 2px solid #002147 !important;
        border-radius: 14px !important;
        background-color: #f7f2e7 !important;
        box-shadow: 0 3px 10px rgba(0,33,71,0.15) !important;
        padding-left: 1.8rem !important;
        padding-right: 1.8rem !important;
    }
    h1, h2:not([style*="color"]), h3, h4, h5, h6 {
        color: #000000 !important;
        font-weight: bold !important;
    }
    .stButton>button {
        background-color: #002147 !important;
        color: #ffffff !important;
        border: 1px solid #002147 !important;
        border-radius: 6px !important;
        font-weight: bold !important;
        padding: 0.3rem 1rem !important;
        font-size: 16px !important;
    }
    .stButton>button:hover {
        background-color: #00152e !important;
        color: #ffffff !important;
    }
    .stTextInput input, .stSelectbox div, .stDateInput input, .stMultiSelect div {
        border: 1px solid #cccccc !important;
        background-color: #f0f2f6 !important;
        color: #000000 !important;
        border-radius: 6px !important;
    }
    [data-testid="stDataFrame"], [data-testid="stTable"], .stDataFrame {
        background-color: #ffffff !important;
        border: 2px solid #002147 !important;
        border-radius: 8px !important;
    }
    .metric-card {
        background-color: #ffffff !important;
        border: 2px solid #002147 !important;
        border-left: 6px solid #002147 !important;
        border-radius: 8px;
        padding: 15px;
        text-align: center;
        margin-bottom: 10px;
    }
    /* ✅ FIX: available counter style */
    .available-counter {
        background: linear-gradient(135deg, #002147 0%, #004080 100%);
        color: #ffffff !important;
        border-radius: 10px;
        padding: 14px 18px;
        margin: 10px 0 14px 0;
        font-size: 17px;
        font-weight: bold;
        text-align: center;
        border: 2px solid #001030;
        box-shadow: 0 2px 8px rgba(0,33,71,0.15);
    }
    .available-counter span {
        color: #FFD700 !important;
        font-size: 22px;
    }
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
    [data-testid="stForm"] {
        background-color: #fcfdfe !important;
        border: 2px solid #002147 !important;
    }
    /* ✅ नई सुविधा: हर पेज पर दो सेक्शन/लाइन के बीच जो बड़ा खाली स्पेस अपने-आप आ
    जाता है (Streamlit का डिफ़ॉल्ट vertical gap), उसे कॉम्पैक्ट करना — ताकि पेज
    ज़्यादा भरा-भरा व साफ़ दिखे, बीच में बेवजह खाली जगह न दिखे। यह भी एक ही जगह
    से पूरे पोर्टल (हर टैब, हर पेज) पर अपने-आप लागू होगा। */
    div[data-testid="stVerticalBlock"] > div[data-testid="stElementContainer"] {
        margin-bottom: 0.35rem !important;
    }
    div[data-testid="stVerticalBlockBorderWrapper"] {
        gap: 0.35rem !important;
    }
    hr {
        margin-top: 0.5rem !important;
        margin-bottom: 0.5rem !important;
    }
    div[data-testid="stMarkdownContainer"] p {
        margin-bottom: 0.3rem !important;
    }
    div[data-testid="stVerticalBlock"] {
        gap: 0.5rem !important;
    }
    /* ✅ नई सुविधा: सिर्फ "मैनुअल ड्यूटी / अवकाश फीडिंग" टैब को रंग — मार्कर के ठीक
    बाद वाले stTabs पर ही असर, बाकी पोर्टल के किसी भी st.tabs() पर कोई असर नहीं। */
    div[data-testid="stElementContainer"]:has(> div.th-cat-tabs-marker) + div[data-testid="stElementContainer"]
        div[data-baseweb="tab-list"] button:nth-child(1),
    div[data-testid="stVerticalBlockBorderWrapper"]:has(div.th-cat-tabs-marker) + div
        div[data-baseweb="tab-list"] button:nth-child(1) {
        color: #0B6E1E !important;
        font-weight: 800 !important;
    }
    div[data-testid="stElementContainer"]:has(> div.th-cat-tabs-marker) + div[data-testid="stElementContainer"]
        div[data-baseweb="tab-list"] button:nth-child(1) * ,
    div[data-testid="stVerticalBlockBorderWrapper"]:has(div.th-cat-tabs-marker) + div
        div[data-baseweb="tab-list"] button:nth-child(1) * {
        color: #0B6E1E !important;
        font-weight: 800 !important;
        font-size: 1.05rem !important;
    }
    div[data-testid="stElementContainer"]:has(> div.th-cat-tabs-marker) + div[data-testid="stElementContainer"]
        div[data-baseweb="tab-list"] button:nth-child(2) * ,
    div[data-testid="stVerticalBlockBorderWrapper"]:has(div.th-cat-tabs-marker) + div
        div[data-baseweb="tab-list"] button:nth-child(2) * {
        color: #D6006D !important;
        font-weight: 800 !important;
        font-size: 1.05rem !important;
    }
        </style></style>
    <div style="position:fixed; bottom:0; left:0; width:100%; background-color:#002147;
                padding:6px 0; z-index:99999; border-top:2px solid #FFD700;
                box-shadow:0 -2px 8px rgba(0,0,0,0.25); overflow:hidden;">
        <marquee behavior="scroll" direction="left" scrollamount="6"
                  style="color:#FFD700; font-weight:bold; font-size:14px;
                         font-family:'Noto Sans','Mangal','Segoe UI',Tahoma,sans-serif;">
            📅 <span id="live-clock-date">...</span> &nbsp;|&nbsp; ⏰ <span id="live-clock-time">00:00:00</span>
            &nbsp;&nbsp;&nbsp;&nbsp; 🚓 developed by Balrampur Police 🚓
        </marquee>
    </div>
    """, unsafe_allow_html=True)

components.html("""
    <script>
        (function() {
            var hindiDays = ['रविवार','सोमवार','मंगलवार','बुधवार','गुरुवार','शुक्रवार','शनिवार'];
            function padZ(n) { return n < 10 ? '0' + n : '' + n; }
            function tick() {
                try {
                    var now  = new Date();
                    var dd   = padZ(now.getDate());
                    var mm   = padZ(now.getMonth() + 1);
                    var yyyy = now.getFullYear();
                    var day  = hindiDays[now.getDay()];
                    var hh   = padZ(now.getHours());
                    var mi   = padZ(now.getMinutes());
                    var ss   = padZ(now.getSeconds());
                    var pDoc = window.parent.document;
                    var dateEl = pDoc.getElementById('live-clock-date');
                    var timeEl = pDoc.getElementById('live-clock-time');
                    if (dateEl) dateEl.textContent = dd + '-' + mm + '-' + yyyy + ' | ' + day;
                    if (timeEl) timeEl.textContent = hh + ':' + mi + ':' + ss;
                } catch (e) {}
            }
            tick();
            setInterval(tick, 1000);
        })();
    </script>
""", height=0)
# =============================================================================
# चरण 2: डेटाबेस कनेक्शन
# =============================================================================
DB_HOST = DBConfig.DB_HOST
DB_USER = DBConfig.DB_USER
DB_PASS = DBConfig.DB_PASS
DB_NAME = DBConfig.DB_NAME
 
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
        for col_sql in [
            "ALTER TABLE duty_allocations ADD COLUMN leave_from DATE DEFAULT NULL",
            "ALTER TABLE duty_allocations ADD COLUMN leave_to DATE DEFAULT NULL",
            "ALTER TABLE duty_allocations ADD COLUMN allocated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
        ]:
            try:
                cursor.execute(col_sql)
            except Error:
                pass

        # ✅ नई सुविधा: कर्मी की "नामित ड्यूटी प्रकार" (कार्यालय/कम्प्यूटर/अन्य ड्यूटी) संग्रहित करने हेतु कॉलम
        # ✅ नई सुविधा: कर्मी की "नामित ड्यूटी प्रकार" (कार्यालय/कम्प्यूटर/अन्य ड्यूटी) एवं
        # होमगार्ड/पी0आर0डी0 हेतु "पारी" (दिन/रात्रि) संग्रहित करने हेतु कॉलम
        for col_sql_emp in [
            "ALTER TABLE employees ADD COLUMN designated_duty_type VARCHAR(50) DEFAULT NULL",
            "ALTER TABLE employees ADD COLUMN shift_type VARCHAR(20) DEFAULT NULL"
        ]:
            try:
                cursor.execute(col_sql_emp)
            except Error:
                pass

        # ✅ नई सुविधा: ड्यूटी संशोधन / निरस्तीकरण / प्रतिस्थापन अनुरोध टेबल
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS duty_modification_requests (
                id INT AUTO_INCREMENT PRIMARY KEY,
                request_type VARCHAR(30) NOT NULL,
                duty_source VARCHAR(10) NOT NULL,
                duty_date DATE NOT NULL,
                pno_number VARCHAR(50) NOT NULL,
                emp_name VARCHAR(150) NOT NULL,
                rank_name VARCHAR(100) NOT NULL,
                thana VARCHAR(150) NOT NULL,
                old_duty_details TEXT,
                new_duty_details TEXT,
                replacement_pno VARCHAR(50) DEFAULT NULL,
                replacement_name VARCHAR(150) DEFAULT NULL,
                reason VARCHAR(500) NOT NULL,
                status VARCHAR(20) DEFAULT 'लंबित',
                requested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                reviewed_at TIMESTAMP NULL DEFAULT NULL,
                reviewed_by VARCHAR(50) DEFAULT NULL,
                admin_remark VARCHAR(500) DEFAULT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
        """)

        # ✅ नई सुविधा: थाना-वार कस्टम "नामित ड्यूटी प्रकार" (जैसे कार्यालय ड्यूटी की
        # तरह थाना खुद नए नामित ड्यूटी प्रकार जोड़ सके)
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS thana_designated_duty_types (
                id INT AUTO_INCREMENT PRIMARY KEY,
                thana_name VARCHAR(150) NOT NULL,
                duty_type_name VARCHAR(100) NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE KEY unique_thana_duty_type (thana_name, duty_type_name)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
        """)

        # ✅ नई सुविधा: नामित ड्यूटी प्रकार में राउण्ड-रॉबिन रोटेशन ट्रैकिंग — हर कर्मी की
        # हर नामित ड्यूटी प्रकार में "अंतिम बार कब ड्यूटी लगी" यह दर्ज रहेगा, ताकि अगली बार
        # सबसे पहले उन्हीं को प्राथमिकता मिले जिनकी बारी सबसे पुरानी है / कभी नहीं आई।
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS designated_duty_rotation (
                id INT AUTO_INCREMENT PRIMARY KEY,
                thana_name VARCHAR(150) NOT NULL,
                pno_number VARCHAR(50) NOT NULL,
                duty_type_name VARCHAR(100) NOT NULL,
                last_used_date DATE DEFAULT NULL,
                UNIQUE KEY unique_thana_pno_duty (thana_name, pno_number, duty_type_name)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
        """)
        # ✅ नई सुविधा: साप्ताहिक अवकाश ट्रैकिंग — हर कर्मी का मौजूदा "6-दिन-चक्र" व
        # उससे बनने वाली अगली साप्ताहिक अवकाश तिथि यहाँ दर्ज रहेगी।
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS weekly_off_tracking (
                id INT AUTO_INCREMENT PRIMARY KEY,
                thana_name VARCHAR(150) NOT NULL,
                pno_number VARCHAR(50) NOT NULL,
                emp_name VARCHAR(150) NOT NULL,
                mobile_number VARCHAR(20) DEFAULT NULL,
                rank_name VARCHAR(100) NOT NULL,
                cycle_start_date DATE NOT NULL,
                weekly_off_date DATE NOT NULL,
                duty_point VARCHAR(500) DEFAULT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                UNIQUE KEY unique_thana_pno_wo (thana_name, pno_number)
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
        """)
        conn.commit()
        cursor.close()
        conn.close()
        return True
    except Error as e:
        st.error(f"डेटाबेस इनिशियलाइजेशन में त्रुटि: {e}")
        if conn and conn.is_connected():
            conn.close()
        return False
    except Error as e:
        st.error(f"डेटाबेस इनिशियलाइजेशन में त्रुटि: {e}")
        if conn and conn.is_connected():
            conn.close()
        return False


# ✅ नई सुविधा: DB में किसी भी कर्मी के पदनाम में आगे-पीछे लगा छिपा हुआ स्पेस
# एक बार साफ़ करना — इसी वजह से ऑटो-ड्यूटी में "उप निरीक्षक" जैसे पद मैच नहीं
# हो पा रहे थे (Excel/इंजन वाली सूची में स्पेस नहीं, DB में स्पेस के साथ सेव था)।
def fix_designation_whitespace():
    conn = get_db_connection()
    if conn is None:
        return
    try:
        cursor = conn.cursor()
        cursor.execute("SET NAMES utf8mb4;")
        cursor.execute("UPDATE employees SET designation = TRIM(designation)")
        conn.commit()
        cursor.close()
        conn.close()
    except Exception:
        if conn and conn.is_connected():
            conn.close()


# ✅ FIX 2: DB में पुराने "231091828.0" PNO को एक बार fix करें
def fix_pno_float_format():
    conn = get_db_connection()
    if conn is None:
        return
    try:
        cursor = conn.cursor()
        cursor.execute("SET NAMES utf8mb4;")
        cursor.execute("""
            UPDATE duty_allocations
            SET pno_number = REGEXP_REPLACE(pno_number, '\\.0$', '')
            WHERE pno_number REGEXP '\\.0$'
        """)
        cursor.execute("""
            UPDATE employees
            SET pno_number = REGEXP_REPLACE(pno_number, '\\.0$', '')
            WHERE pno_number REGEXP '\\.0$'
        """)
        conn.commit()
        cursor.close()
        conn.close()
    except Exception:
        if conn and conn.is_connected():
            conn.close()
 
check_and_initialize_database()
fix_pno_float_format()
fix_designation_whitespace()
    
# ✅ FIX 2: DB में पुराने "231091828.0" PNO को एक बार fix करें
def fix_pno_float_format():
    conn = get_db_connection()
    if conn is None:
        return
    try:
        cursor = conn.cursor()
        cursor.execute("SET NAMES utf8mb4;")
        cursor.execute("""
            UPDATE duty_allocations
            SET pno_number = REGEXP_REPLACE(pno_number, '\\.0$', '')
            WHERE pno_number REGEXP '\\.0$'
        """)
        cursor.execute("""
            UPDATE employees
            SET pno_number = REGEXP_REPLACE(pno_number, '\\.0$', '')
            WHERE pno_number REGEXP '\\.0$'
        """)
        conn.commit()
        cursor.close()
        conn.close()
    except Exception:
        if conn and conn.is_connected():
            conn.close()
 
check_and_initialize_database()
fix_pno_float_format()
 
# =============================================================================
# चरण 3: मास्टर डेटा सूचियाँ
# =============================================================================
THANA_LIST = get_cached_thana_list()
# =============================================================================
# ✅ नई सुविधा: लॉगिन पेज हेतु जनपद → सर्किल → थाना कैस्केडिंग चयन डेटा
# =============================================================================
DISTRICT_LIST = ["-- कृपया अपना जनपद चुनें --"] + get_cached_district_list()
 
SPECIAL_DUTY_TYPES = [
     "संतरी ड्यूटी",
    "होमगार्ड ड्यूटी",
    "पी0आर0डी0 ड्यूटी",
    "सम्बद्धता ड्यूटी",
    "विवेचना कार्य",
    "खेलकूद ड्यूटी",
    "अन्य जगह ड्यूटी",
    # ✅ नई सुविधा: मुल्जिम ड्यूटी — "अन्य जगह ड्यूटी" जैसी ही (निश्चित समय भी,
    # वापसी-अनिश्चित भी) — नीचे OPEN_ENDED_DUTY_TYPES में भी जोड़ी गई है।
    "मुल्जिम ड्यूटी",
    "महिला हेल्पडेस्क ड्यूटी",
    "साइबर हेल्पडेस्क ड्यूटी",
    "मेडिकल ड्यूटी (पुरुष)",
    "मेडिकल ड्यूटी (महिला)",
    "निगरानी ड्यूटी",
    "डाक ड्यूटी",
    "मिशन शक्ति टीम ड्यूटी",
    "थाना प्रभारी/थानाध्यक्ष हमराह ड्यूटी",
    "जनशिकायत हेल्पडेस्क ड्यूटी",
    "सी0सी0यू0 टीम",
    "सी0पी0यू0 टीम (कम्युनिटी पुलिसिंग यूनिट)"
]

DUTY_TYPES = [
    "शांति व्यवस्था ड्यूटी (L&O)", "आकस्मिक ड्यूटी","पहरा ड्यूटी","दिवसाधिकारी","रात्रिधिकारी", "वीआईपी (VIP) – ड्यूटी","रात्रि गश्त","फुट पैट्रोलिंग / पैदल गश्त", "पिकेट/गश्त",
    "सीसीटीएनएस / कम्प्यूटर ड्यूटी", "कार्यालय ड्यूटी","रिजर्व ड्यूटी", "संतरी ड्यूटी", "कोर्ट ड्यूटी",
    "समन तामीला", "तफ्तीश/जांच", "चाइल्डकेयर अवकाश", "पितृत्व अवकाश",
    "मातृत्व अवकाश", "आकस्मिक अवकाश", "प्रसूति अवकाश", "उपार्जित अवकाश",
    "सामान्य अवकाश", "मेडिकल अवकाश", "गैर हाजिर", "निलम्बित", "अन्य"
] + SPECIAL_DUTY_TYPES

# ✅ नई सुविधा: कर्मी जोड़ते समय नामित की जाने वाली ड्यूटी प्रकार सूची
DESIGNATED_DUTY_TYPES = ["कार्यालय ड्यूटी", "अन्य ड्यूटी"]
DESIGNATED_DUTY_TYPE_OPTIONS = ["-- लागू नहीं (सामान्य ड्यूटी हेतु) --"] + DESIGNATED_DUTY_TYPES
 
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

# ✅ नई सुविधा: सर्किल कार्यालय लॉगिन — हर सर्किल की अपनी यूज़र आई0डी0/पासवर्ड
CIRCLE_CREDENTIALS = {
    "circle_nagar": "circle@1001",
    "circle_lalia": "circle@1002",
    "circle_tulsipur": "circle@1003",
    "circle_utraula": "circle@1004"
}

CIRCLE_MAPPING = {
    "circle_nagar": "सर्किल नगर",
    "circle_lalia": "सर्किल ललिया",
    "circle_tulsipur": "सर्किल तुलसीपुर",
    "circle_utraula": "सर्किल उतरौला"
}
 
# =============================================================================
# चरण 4: स्टेट मैनेजमेंट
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
if "live_report_df" not in st.session_state:
    st.session_state.live_report_df = None
if "live_report_metrics" not in st.session_state:
    st.session_state.live_report_metrics = {}
# ✅ FIX: multiselect key counter — हर सफल save के बाद +1
if "multiselect_key_counter" not in st.session_state:
    st.session_state.multiselect_key_counter = 0
if "excel_grid_btn_counter" not in st.session_state:
    st.session_state.excel_grid_btn_counter = 0
# ✅ FIX: Tab1 में selected date track करने के लिए
if "tab1_last_date" not in st.session_state:
    st.session_state.tab1_last_date = None
 
# =============================================================================
# चरण 5: Login
# =============================================================================
if not st.session_state.logged_in:
    st.markdown("<br><br>", unsafe_allow_html=True)
    col_c1, col_center, col_c2 = st.columns([0.5, 3, 0.5])

    if "hq_direct_login" not in st.session_state:
        st.session_state.hq_direct_login = False
    if "circle_direct_login" not in st.session_state:
        st.session_state.circle_direct_login = False
    if "hierarchy_direct_login" not in st.session_state:
        st.session_state.hierarchy_direct_login = False

    with col_center:
        st.markdown("<h1 style='color:#002147; margin-bottom:5px; text-align:center; font-size: 32px;'>🚨 जनपद बलरामपुर पुलिस, उत्तर प्रदेश</h1>", unsafe_allow_html=True)
        st.markdown("<h3 style='margin-top:0; color:#000000; text-align:center; margin-bottom:30px; font-size: 18px;'>दैनिक ड्यूटी आवंटन एवं मॉनिटरिंग वेब पोर्टल</h3>", unsafe_allow_html=True)

        with st.container(border=True):
            # =====================================================================
            # ✅ HQ मास्टर हेतु सीधा लॉगिन शॉर्टकट (थाना चयन से बचने के लिए)
            # =====================================================================
            if st.session_state.hq_direct_login:
                st.markdown("<h4 style='color:#002147; margin-top:0; text-align:center;'>🏛️ एडमिन (HQ) लॉगिन</h4>", unsafe_allow_html=True)
                if st.button("🔙 जनपद/सर्किल/थाना चयन पर वापस जाएं", use_container_width=True):
                    st.session_state.hq_direct_login = False
                    st.rerun()
                st.markdown("<br>", unsafe_allow_html=True)
                username_input = st.text_input("👤 यूज़रनेम (HQ आईडी)", placeholder="यहाँ दर्ज करें...", key="hq_login_username")
                password_input = st.text_input("🔑 पासवर्ड (Secure Password)", type="password", placeholder="••••••••", key="hq_login_password")

                st.markdown("<br>", unsafe_allow_html=True)
                if st.button("🔓 सुरक्षा लॉगिन सत्यापित करें", use_container_width=True, key="hq_login_btn"):
                    u_clean = username_input.strip()
                    p_clean = password_input.strip()
                    user_info = verify_login(u_clean, p_clean)
                    if user_info is not None and u_clean == "hq_master" and user_info["role"] == "hq":
                        st.session_state.logged_in = True
                        st.session_state.user_role = u_clean
                        st.session_state.user_id = user_info["user_id"]
                        st.session_state.must_change_password = user_info["must_change_password"]
                        st.success("✅ क्रेडेंशियल्स सत्यापित! सुरक्षित सत्र प्रारंभ हो रहा है...")
                        time.sleep(0.6)
                        st.rerun()
                    else:
                        st.error("❌ अमान्य यूज़रनेम अथवा पासवर्ड! कृपया सही विवरण दर्ज करें।")

            # =====================================================================
            # ✅ नई सुविधा: सर्किल कार्यालय हेतु सीधा लॉगिन (जनपद/थाना चयन से बचने हेतु)
            # =====================================================================
            # =====================================================================
            # ✅ नई सुविधा: जनपद HQ / परिक्षेत्र / जोन (व्यू-ओनली) लॉगिन
            # =====================================================================
            elif st.session_state.hierarchy_direct_login:
                st.markdown("<h4 style='color:#002147; margin-top:0; text-align:center;'>🏢 जनपद HQ / परिक्षेत्र / जोन लॉगिन (व्यू-ओनली)</h4>", unsafe_allow_html=True)
                if st.button("🔙 जनपद/सर्किल/थाना चयन पर वापस जाएं", use_container_width=True, key="hierarchy_back_btn"):
                    st.session_state.hierarchy_direct_login = False
                    st.rerun()
                st.markdown("<br>", unsafe_allow_html=True)
                username_input = st.text_input(
                    "👤 यूज़रनेम", placeholder="जैसे district_bahraich / range_devipatan / zone_gorakhpur",
                    key="hierarchy_login_username"
                )
                password_input = st.text_input(
                    "🔑 पासवर्ड", type="password", placeholder="••••••••", key="hierarchy_login_password"
                )

                st.markdown("<br>", unsafe_allow_html=True)
                if st.button("🔓 सुरक्षा लॉगिन सत्यापित करें", use_container_width=True, key="hierarchy_login_btn"):
                    u_clean = username_input.strip()
                    p_clean = password_input.strip()
                    user_info = verify_login(u_clean, p_clean)
                    if user_info is not None and user_info["role"] in ("district_hq", "range_hq", "zone_hq"):
                        scope_name = (
                            user_info["district_name"] if user_info["role"] == "district_hq"
                            else user_info["range_name"] if user_info["role"] == "range_hq"
                            else user_info["zone_name"]
                        )
                        st.session_state.logged_in = True
                        st.session_state.user_role = u_clean
                        st.session_state.user_id = user_info["user_id"]
                        st.session_state.must_change_password = user_info["must_change_password"]
                        st.session_state.hierarchy_role = user_info["role"]
                        st.session_state.hierarchy_scope_name = scope_name
                        st.success("✅ क्रेडेंशियल्स सत्यापित! सुरक्षित सत्र प्रारंभ हो रहा है...")
                        time.sleep(0.6)
                        st.rerun()
                    else:
                        st.error("❌ अमान्य यूज़रनेम अथवा पासवर्ड! कृपया सही विवरण दर्ज करें।")

            # =====================================================================
            # ✅ थाना उपयोगकर्ता हेतु जनपद → सर्किल → थाना कैस्केडिंग चयन
            # =====================================================================
            else:
                st.markdown("<h4 style='color:#002147; margin-top:0; margin-bottom:8px; text-align:center;'>📍 जनपद / सर्किल / थाना चयन</h4>", unsafe_allow_html=True)

                lc1, lc2, lc3 = st.columns(3)
                with lc1:
                    selected_district = st.selectbox(
                        "🗺️ जनपद चुनें", DISTRICT_LIST, key="login_district_select"
                    )

                selected_circle = "-- कृपया सर्किल चुनें --"
                selected_thana_login = "-- कृपया थाना चुनें --"

                if selected_district == "-- कृपया अपना जनपद चुनें --":
                    st.caption("ℹ️ कृपया आगे बढ़ने हेतु पहले अपना जनपद चुनें।")
                else:
                    with lc2:
                        circle_options = ["-- कृपया सर्किल चुनें --"] + get_circle_list(selected_district)
                        selected_circle = st.selectbox(
                            "🧭 सर्किल चुनें", circle_options, key="login_circle_select"
                        )

                    if selected_circle == "-- कृपया सर्किल चुनें --":
                        st.caption("ℹ️ कृपया आगे बढ़ने हेतु सर्किल चुनें।")
                    else:
                        with lc3:
                            thana_options = ["-- कृपया थाना चुनें --"] + get_thana_list(selected_district, selected_circle)
                            selected_thana_login = st.selectbox(
                                "🏢 थाना चुनें", thana_options, key="login_thana_select"
                            )

                        if selected_thana_login == "-- कृपया थाना चुनें --":
                            st.caption("ℹ️ कृपया आगे बढ़ने हेतु थाना चुनें।")
                        else:
                            st.markdown(
                                f"<p style='color:#1a7a1a; font-weight:bold; margin:6px 0;'>"
                                f"✅ चयनित: {selected_district} → {selected_circle} → {selected_thana_login}</p>",
                                unsafe_allow_html=True
                            )
                            st.markdown("<hr style='margin:8px 0; border-top: 1px dashed #002147;'>", unsafe_allow_html=True)

                            lg1, lg2 = st.columns(2)
                            with lg1:
                                username_input = st.text_input("👤 यूज़रनेम (CUG मोबाइल नंबर)", placeholder="यहाँ दर्ज करें...", key="th_login_username")
                            with lg2:
                                password_input = st.text_input("🔑 पासवर्ड", type="password", placeholder="••••••••", key="th_login_password")

                            if st.button("🔓 सुरक्षा लॉगिन सत्यापित करें", use_container_width=True, key="th_login_btn"):
                                u_clean = username_input.strip()
                                p_clean = password_input.strip()
                                user_info = verify_login(u_clean, p_clean)
                                if user_info is None or user_info["role"] != "thana":
                                    st.error("❌ अमान्य यूज़रनेम अथवा पासवर्ड! कृपया सही विवरण दर्ज करें।")
                                elif user_info["thana_name"] != selected_thana_login:
                                    st.error(
                                        f"❌ अमान्य यूज़रनेम अथवा पासवर्ड! कृपया सही विवरण दर्ज करें। "
                                        f"(यह क्रेडेंशियल्स चयनित थाना **{selected_thana_login}** से मेल नहीं खाते।)"
                                    )
                                else:
                                    st.session_state.logged_in = True
                                    st.session_state.user_role = u_clean
                                    st.session_state.user_id = user_info["user_id"]
                                    st.session_state.must_change_password = user_info["must_change_password"]
                                    st.session_state.assigned_thana_from_db = user_info["thana_name"]
                                    # ✅ नई सुविधा: जनपद-नाम भी सेशन में सेव — ताकि लॉगिन के बाद
                                    # वाले हेडर में सिर्फ इसी जनपद व थाने का नाम दिखे, "बलरामपुर
                                    # पुलिस पोर्टल" जैसा हार्डकोडेड नाम न आए।
                                    st.session_state.assigned_district_from_db = selected_district
                                    st.success("✅ क्रेडेंशियल्स सत्यापित! सुरक्षित सत्र प्रारंभ हो रहा है...")
                                    time.sleep(0.6)
                                    st.rerun()
                st.markdown("<hr style='margin:10px 0; border-top: 1px dashed #999999;'>", unsafe_allow_html=True)
                if st.button("🏛️ एडमिन लॉगिन", use_container_width=True, key="hq_shortcut_btn"):
                    st.session_state.hq_direct_login = True
                    st.rerun()
                if st.button("🧭 सर्किल कार्यालय उपयोगकर्ता हैं? यहाँ क्लिक करें", use_container_width=True, key="circle_shortcut_btn"):
                    st.session_state.circle_direct_login = True
                    st.rerun()
                if st.button("🏢 जनपद एडमिन / परिक्षेत्र एडमिन / जोन एडमिन उपयोगकर्ता हैं? यहाँ क्लिक करें", use_container_width=True, key="hierarchy_shortcut_btn"):
                    st.session_state.hierarchy_direct_login = True
                    st.rerun()
# =============================================================================
# चरण 6: Authenticated Frame
# =============================================================================
else:
    # ✅ FIX: पहले यहाँ एक अप्रयुक्त (खाली) कॉलम-लाइन थी जो सिर्फ बेवजह खाली जगह बना
    # रही थी — हटा दी गई, ताकि पेज ऊपर से ज़्यादा कॉम्पैक्ट दिखे।
    # ---------------------------------------------------------------------
    # ✅ नई सुविधा: पहली बार लॉगिन पर अनिवार्य पासवर्ड बदलना
    # ---------------------------------------------------------------------
    if st.session_state.get("must_change_password", False):
        col_pc1, col_pc2, col_pc3 = st.columns([1, 2, 1])
        with col_pc2:
            st.markdown("<br>", unsafe_allow_html=True)
            st.warning("🔐 सुरक्षा हेतु आपको पहली बार लॉगिन पर अपना पासवर्ड अवश्य बदलना होगा।")
            with st.container(border=True):
                st.markdown("### 🔑 नया पासवर्ड सेट करें")
                new_pw1 = st.text_input("नया पासवर्ड", type="password", key="force_new_pw1")
                new_pw2 = st.text_input("नया पासवर्ड दोबारा दर्ज करें", type="password", key="force_new_pw2")
                st.caption("✅ पासवर्ड कम से कम 8 अक्षर का हो, और आसानी से अंदाज़ा न लगाया जा सके ऐसा रखें।")

                if st.button("✅ पासवर्ड सेव करें और आगे बढ़ें", use_container_width=True, type="primary"):
                    if not new_pw1 or not new_pw2:
                        st.error("❌ कृपया दोनों फ़ील्ड भरें।")
                    elif len(new_pw1) < 8:
                        st.error("❌ पासवर्ड कम से कम 8 अक्षर का होना चाहिए।")
                    elif new_pw1 != new_pw2:
                        st.error("❌ दोनों पासवर्ड मेल नहीं खा रहे।")
                    else:
                        success = change_user_password(st.session_state.user_id, new_pw1)
                        if success:
                            st.session_state.must_change_password = False
                            st.success("🎉 पासवर्ड सफलतापूर्वक बदल दिया गया! पोर्टल खुल रहा है...")
                            time.sleep(1.2)
                            st.rerun()
                        else:
                            st.error("❌ पासवर्ड सेव नहीं हो सका, कृपया दोबारा प्रयास करें।")
        st.stop()
    col_main_title, col_refresh_panel, col_logout_panel = st.columns([7, 1.5, 1.5])
    with col_main_title:
        # ✅ FIX: पहले यह हेडर हमेशा "बलरामपुर पुलिस ड्यूटी पोर्टल" ही दिखाता था —
        # चाहे किसी भी जनपद/परिक्षेत्र/जोन/थाने का यूज़र लॉगिन करे। अब यह भूमिका
        # (role) के अनुसार डायनामिक है — सिर्फ HQ मास्टर लॉगिन में यह स्थिर नाम
        # दिखेगा; बाकी सभी (थाना/जनपद-HQ/परिक्षेत्र/जोन/सर्किल) में सिर्फ उनके
        # अपने जनपद/परिक्षेत्र/जोन/थाने का नाम दिखेगा — "बलरामपुर पुलिस पोर्टल"
        # शब्द नहीं आएगा। नीचे मार्की (स्क्रॉलिंग पट्टी) जान-बूझकर नहीं बदली गई।
        if st.session_state.user_role == "hq_master":
            portal_header_text = "🚓बलरामपुर पुलिस ड्यूटी पोर्टल यू0पी0"
        elif st.session_state.get("hierarchy_role") in ("district_hq", "range_hq", "zone_hq"):
            portal_header_text = f"🚓{st.session_state.hierarchy_scope_name} पुलिस ड्यूटी पोर्टल"
        elif st.session_state.user_role in CIRCLE_MAPPING:
            portal_header_text = f"🚓{CIRCLE_MAPPING.get(st.session_state.user_role, '')} पुलिस ड्यूटी पोर्टल"
        else:
            _header_district = st.session_state.get("assigned_district_from_db") or "बलरामपुर"
            _header_thana = (
                st.session_state.get("assigned_thana_from_db")
                or THANA_MAPPING.get(st.session_state.user_role, "")
            )
            portal_header_text = f"🚓{_header_district} पुलिस — {_header_thana}"
        st.markdown(f"### <span style='color:#002147;'>{portal_header_text}</span>", unsafe_allow_html=True)
    with col_refresh_panel:
        # ✅ नई सुविधा: बिना लॉगआउट किए तुरंत ताज़ा डेटा — चूंकि कहीं भी caching
        # (st.cache_data) इस्तेमाल नहीं है, इसलिए सिर्फ rerun करने से हर जगह
        # डेटाबेस से नवीनतम (fresh) जानकारी अपने आप आ जाएगी।
        if st.button("🔄 डेटा रिफ्रेश करें", use_container_width=True):
            st.rerun()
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
            st.session_state.multiselect_key_counter = 0
            st.session_state.tab1_last_date = None
            # ✅ FIX: हायरार्की (जनपद-HQ/परिक्षेत्र/जोन) से जुड़े वेरिएबल भी साफ़ करना
            # ज़रूरी है, वरना अगली बार थाना/HQ लॉगिन करने पर भी पुराना हायरार्की-रोल
            # चिपका रह जाता है और गलत डैशबोर्ड खुल जाता है।
            st.session_state.user_id = None
            st.session_state.must_change_password = False
            st.session_state.hierarchy_role = None
            st.session_state.hierarchy_scope_name = None
            st.session_state.assigned_thana_from_db = None
            # ✅ FIX: "आज की तारीख़" वाले date_input widgets की session में जमी हुई
            # पुरानी वैल्यू भी logout पर पूरी तरह साफ़ कर दें — ताकि उसी टैब में
            # दोबारा लॉगिन करने पर भी सही "आज" की तारीख़ से शुरुआत हो।
            for _stale_key in list(st.session_state.keys()):
                if _stale_key.startswith("th_summary_view_date") or _stale_key.startswith("hq_summary_view_date"):
                    del st.session_state[_stale_key]
            st.success("सत्र समाप्त कर दिया गया है।")
            time.sleep(0.5)
            st.rerun()
 
    st.markdown("<hr style='border:2px solid #002147; margin-top:5px; margin-bottom:20px;'>", unsafe_allow_html=True)
 
    # =========================================================================
    # HQ MASTER VIEW
    # =========================================================================
    if st.session_state.user_role == "hq_master":
        st.markdown("<h2 style='color:#002147; margin-top:0;'>📊 कमाण्ड मुख्यालय (Admin Panel)</h2>", unsafe_allow_html=True)
 
        # ✅ नई सुविधा: लंबित ड्यूटी संशोधन अनुरोध की सूचना (नोटिफिकेशन)
        # ✅ FIX: ड्यूटी संशोधन अनुरोध अब थाना स्तर से ही स्वीकृत/अस्वीकृत होते हैं —
        # इसलिए HQ पर अब सिर्फ "इतिहास" टैब रहेगा, लंबित अनुरोध / नोटिफिकेशन बैज हटा दिया गया।
        hq_nav_options = [
            ("tab1", "📋 लाइव ड्यूटी ट्रैकर"),
            ("tab2", "👮 जनपद कर्मी मास्टर खोज"),
            ("tab3", "🤖 स्मार्ट ऑटो-ड्यूटी जनरेटर (HQ)"),
            ("tab4", "📅 रिपोर्ट"),
            ("tab5", "📜 ड्यूटी संशोधन अनुरोध इतिहास"),
            ("tab6", "⭐ विशेष ड्यूटी"),
            ("tab7", "🗓️ साप्ताहिक अवकाश (जनपद स्तर)"),
            ("tab8", "🔑 यूज़र लॉगिन/पासवर्ड प्रबंधन"),
        ]
        hq_selected_nav = render_sidebar_nav("hq_nav_key", hq_nav_options, title="📂 मुख्यालय मेनू")
 
        # --- HQ Tab 1: Live Duty Tracker ---
        if hq_selected_nav == "tab1":
            # ✅ नई सुविधा: जनपद का ड्यूटी सारांश — अब दिनांक चुनने का विकल्प भी है
            hq_summary_view_date = date.today()   # सारांश हमेशा सिर्फ़ आज की तारीख का
            _hq_sum_key = f"hq_summary_view_date_fixed_{hq_summary_view_date.isoformat()}"
            st.markdown(
                f"""<style>
                .st-key-{_hq_sum_key} [data-testid="stWidgetLabel"] p {{ display: inline-block; background-color: #FFEB3B !important; color: #C2185B !important; font-weight: 800 !important; opacity: 1 !important; border-radius: 6px; padding: 2px 10px; }}
                </style>""",
                unsafe_allow_html=True
            )
            st.date_input("**📅 सारांश दिनांक (केवल आज की — बदली नहीं जा सकती)**", hq_summary_view_date, disabled=True, key=_hq_sum_key)

            df_hq_all = pd.DataFrame()
            df_hq_rem_available = pd.DataFrame()
            df_hq_crosstab = None
            df_hq_remaining_summary = pd.DataFrame([{'क्र0सं0': 1, 'कुल शेष कर्मी': 0}])
            try:
                conn_hq_summary = get_db_connection()
                if conn_hq_summary is not None:
                    cursor_hq_summary = conn_hq_summary.cursor()
                    cursor_hq_summary.execute("SET NAMES utf8mb4;")
                    cursor_hq_summary.execute("SELECT LOWER(TRIM(point_name)) FROM thana_duty_points")
                    hq_summary_custom_pts = set([r[0] for r in cursor_hq_summary.fetchall()])

                    cursor_hq_summary.execute("SELECT pno_number, emp_name, designation, Thana FROM employees")
                    df_hq_rem_emp = pd.DataFrame(
                        cursor_hq_summary.fetchall(), columns=['pno_number', 'emp_name', 'designation', 'Thana']
                    )
                    df_hq_rem_emp['pno_clean'] = df_hq_rem_emp['pno_number'].apply(norm_pno)

                    # ✅ FIX: पहले 'df_hq_all' सिर्फ duty_date = आज वाली पंक्तियाँ लाता था — इसलिए
                    # जिन कर्मियों की विशेष ड्यूटी (सम्बद्धता/विवेचना/खेलकूद/अन्य जगह ड्यूटी) कई दिन
                    # पहले शुरू हुई थी और अभी भी चालू है (leave_from/leave_to सीमा में), वे यहाँ
                    # "ड्यूटी में लगे" सूची में कभी नहीं दिखते थे — न व्यस्त, न उपलब्ध। अब पूरे पोर्टल
                    # जैसे ही साझा फंक्शन से — सही व हर जगह सुसंगत नतीजा मिलेगा।
                    hq_busy_pnos_rem, hq_busy_details_rem, _ = get_busy_employee_map(
                        THANA_LIST, hq_summary_view_date, conn=conn_hq_summary
                    )
                    conn_hq_summary.close()

                    df_hq_all = df_hq_rem_emp[df_hq_rem_emp['pno_clean'].isin(hq_busy_pnos_rem)].copy()
                    df_hq_all['duty_details'] = df_hq_all['pno_clean'].map(hq_busy_details_rem)
                    df_hq_all = df_hq_all.rename(columns={'designation': 'rank_name', 'Thana': 'thana'})[
                        ['emp_name', 'pno_number', 'rank_name', 'duty_details', 'thana']
                    ]

                    df_hq_rem_available = df_hq_rem_emp[~df_hq_rem_emp['pno_clean'].isin(hq_busy_pnos_rem)]
                    if not df_hq_rem_available.empty:
                        hq_rem_row = {'क्र0सं0': 1}
                        hq_rem_row.update(df_hq_rem_available['designation'].value_counts().to_dict())
                        hq_rem_row['कुल शेष कर्मी'] = df_hq_rem_available.shape[0]
                        df_hq_remaining_summary = pd.DataFrame([hq_rem_row])

                    if not df_hq_all.empty:
                        hq_summary_keywords = ["veer", "vinay", "chauraha", "वीर", "विनय", "चौराहा"]
                        df_hq_all['श्रेणी'] = df_hq_all['duty_details'].apply(
                            lambda x: categorize_duty_detail(x, hq_summary_custom_pts, hq_summary_keywords)
                        )
                        df_hq_crosstab = pd.crosstab(
                            df_hq_all['श्रेणी'], df_hq_all['rank_name'],
                            margins=True, margins_name='कुल'
                        )

                    st.caption(f"🕒 अंतिम अपडेट: {datetime.now().strftime('%d-%m-%Y %H:%M:%S')}")
                    render_unified_duty_summary_table(
                        header_title=f"📊 जनपद बलरामपुर — ड्यूटी सारांश दिनांक {hq_summary_view_date.strftime('%d-%m-%Y')}",
                        df_busy=df_hq_all, rank_col_busy='rank_name',
                        df_all_emp=df_hq_rem_emp, rank_col_emp='designation',
                        df_available_emp=df_hq_rem_available, rank_col_avail='designation'
                    )
                    render_thana_submission_status(THANA_LIST, hq_summary_view_date)
            except Exception:
                pass

            # ✅ नई सुविधा: पदवार नाम-सूची (ड्रॉपडाउन से) + Excel डाउनलोड
            st.markdown("#### 🔍 पदवार कर्मी-नाम विवरण (जनपद स्तर)")
            hq_drill_col1, hq_drill_col2 = st.columns(2)
            with hq_drill_col1:
                st.markdown("**🔵 ड्यूटी में लगे कर्मी — पद चुनें**")
                hq_busy_ranks = sorted(df_hq_all['rank_name'].unique().tolist()) if not df_hq_all.empty else []
                if hq_busy_ranks:
                    hq_selected_busy_rank = st.selectbox(
                        "पद", ["-- पद चुनें --"] + hq_busy_ranks, key="hq_summary_busy_rank_select"
                    )
                    if hq_selected_busy_rank != "-- पद चुनें --":
                        df_names_busy_hq = df_hq_all[df_hq_all['rank_name'] == hq_selected_busy_rank][
                            ['emp_name', 'pno_number', 'thana']
                        ].reset_index(drop=True)
                        df_names_busy_hq.columns = ['नाम', 'PNO', 'थाना']
                        df_names_busy_hq['PNO'] = df_names_busy_hq['PNO'].apply(norm_pno)
                        df_names_busy_hq.insert(0, 'क्रम सं.', range(1, len(df_names_busy_hq) + 1))
                        st.success(f"✅ कुल {len(df_names_busy_hq)} कर्मी:")
                        st.dataframe(df_names_busy_hq, hide_index=True, use_container_width=True)
                else:
                    st.caption("इस दिनांक को कोई ड्यूटी दर्ज नहीं है।")
            with hq_drill_col2:
                st.markdown("**🟢 शेष/उपलब्ध कर्मी — पद चुनें**")
                hq_avail_ranks = sorted(df_hq_rem_available['designation'].unique().tolist()) if not df_hq_rem_available.empty else []
                if hq_avail_ranks:
                    hq_selected_avail_rank = st.selectbox(
                        "पद", ["-- पद चुनें --"] + hq_avail_ranks, key="hq_summary_avail_rank_select"
                    )
                    if hq_selected_avail_rank != "-- पद चुनें --":
                        df_avail_display_hq = df_hq_rem_available[
                            df_hq_rem_available['designation'] == hq_selected_avail_rank
                        ][['emp_name', 'pno_clean']].reset_index(drop=True)
                        df_avail_display_hq.columns = ['नाम', 'PNO']
                        df_avail_display_hq.insert(0, 'क्रम सं.', range(1, len(df_avail_display_hq) + 1))
                        st.success(f"✅ कुल {len(df_avail_display_hq)} कर्मी:")
                        st.dataframe(df_avail_display_hq, hide_index=True, use_container_width=True)
                else:
                    st.caption("इस दिनांक को कोई कर्मी शेष नहीं है।")

            # ✅ नई सुविधा: समरी Excel डाउनलोड
            try:
                import io as _io_hq_summary
                hq_summary_excel_buf = _io_hq_summary.BytesIO()
                with pd.ExcelWriter(hq_summary_excel_buf, engine='openpyxl') as writer:
                    if df_hq_crosstab is not None:
                        df_hq_crosstab.to_excel(writer, sheet_name='ड्यूटी में लगे (पदवार)')
                    df_hq_remaining_summary.to_excel(writer, sheet_name='शेष उपलब्ध (पदवार)', index=False)
                hq_summary_excel_buf.seek(0)
                st.download_button(
                    label="⬇️ समरी Excel में डाउनलोड करें",
                    data=hq_summary_excel_buf,
                    file_name=f"duty_summary_HQ_{hq_summary_view_date.strftime('%Y%m%d')}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                    key="hq_summary_download_btn"
                )
            except Exception:
                pass

            st.markdown("---")
            st.markdown("#### 🔍 दैनिक विंग फ़िल्टर एवं लाइव ऑडिट टूल्स")
            c1, c2, c3 = st.columns(3)
            with c1:
                target_track_date = st.date_input("ऑडिट दिनांक", date.today(), key="hq_track_date_v6")
            with c2:
                target_track_thana = st.selectbox("थाना फ़िल्टर", ["जनपद के सभी थाने"] + THANA_LIST, key="hq_track_thana_v6")
            with c3:
                target_track_duty = st.selectbox("ड्यूटी संवर्ग फ़िल्टर", ["सभी ड्यूटियाँ"] + DUTY_TYPES, key="hq_track_duty_v6")
 # ✅ नई सुविधा: किसी थाने की किसी दिनांक की समस्त ड्यूटी (मैनुअल+ऑटो+विशेष+अवकाश)
            # को एक झटके में डिलीट करना — गलत ड्यूटी लगने की स्थिति में उपयोग हेतु।
            # डिलीट होते ही सम्बंधित सभी कर्मी उस दिनांक के लिए स्वतः "उपलब्ध" सूची में आ जाएंगे
            # और थाना दुबारा सही ड्यूटी लगा सकेगा।
            st.markdown("---")
            with st.expander("🗑️ किसी थाने की पूरी ड्यूटी डिलीट करें (आपातकालीन सुधार)", expanded=False):
                st.warning(
                    "⚠️ यह विकल्प चयनित दिनांक की चयनित थाने की **समस्त ड्यूटी (मैनुअल + ऑटो + विशेष + अवकाश)** "
                    "स्थायी रूप से हटा देगा। इसके बाद सभी सम्बंधित कर्मी उस दिनांक के लिए पुनः 'उपलब्ध' सूची में "
                    "आ जायेंगे और सम्बंधित थाना दुबारा सही ड्यूटी लगा सकेगा।"
                )
                del_c1, del_c2 = st.columns(2)
                with del_c1:
                    del_target_date = st.date_input("🗑️ डिलीट हेतु दिनांक चुनें", date.today(), key="hq_del_date_v1")
                with del_c2:
                    del_target_thana = st.selectbox(
                        "🗑️ डिलीट हेतु थाना चुनें",
                        ["-- थाना चयन करें --"] + THANA_LIST,
                        key="hq_del_thana_v1"
                    )

                if del_target_thana != "-- थाना चयन करें --":
                    conn_del_preview = get_db_connection()
                    del_preview_count = 0
                    if conn_del_preview is not None:
                        try:
                            cursor_del_preview = conn_del_preview.cursor()
                            cursor_del_preview.execute("SET NAMES utf8mb4;")
                            cursor_del_preview.execute(
                                "SELECT COUNT(*) FROM duty_allocations WHERE duty_date = %s AND thana = %s",
                                [del_target_date, del_target_thana]
                            )
                            del_preview_count = cursor_del_preview.fetchone()[0]
                            cursor_del_preview.close()
                            conn_del_preview.close()
                        except Exception as e_del_prev:
                            st.error(f"प्रीव्यू त्रुटि: {e_del_prev}")
                            if conn_del_preview.is_connected():
                                conn_del_preview.close()

                    if del_preview_count == 0:
                        st.info(
                            f"ℹ️ {del_target_thana} में दिनांक {del_target_date.strftime('%d-%m-%Y')} को "
                            f"कोई ड्यूटी रिकॉर्ड नहीं मिला।"
                        )
                    else:
                        st.error(
                            f"🔴 {del_target_thana} में दिनांक {del_target_date.strftime('%d-%m-%Y')} को कुल "
                            f"**{del_preview_count}** ड्यूटी रिकॉर्ड मिले, जो डिलीट होंगे।"
                        )
                        confirm_del_duty = st.checkbox(
                            f"✅ मैं पुष्टि करता/करती हूँ कि {del_target_thana} की दिनांक "
                            f"{del_target_date.strftime('%d-%m-%Y')} की समस्त ड्यूटी हटानी है।",
                            key="hq_del_confirm_v1"
                        )
                        if confirm_del_duty:
                            if st.button(
                                f"🗑️ हाँ, {del_target_thana} की {del_target_date.strftime('%d-%m-%Y')} "
                                f"की पूरी ड्यूटी स्थायी रूप से डिलीट करें",
                                type="primary", use_container_width=True, key="hq_del_btn_v1"
                            ):
                                conn_del_duty = get_db_connection()
                                if conn_del_duty is not None:
                                    try:
                                        cursor_del_duty = conn_del_duty.cursor()
                                        cursor_del_duty.execute("SET NAMES utf8mb4;")
                                        cursor_del_duty.execute(
                                            "DELETE FROM duty_allocations WHERE duty_date = %s AND thana = %s",
                                            [del_target_date, del_target_thana]
                                        )
                                        deleted_del_rows = cursor_del_duty.rowcount
                                        conn_del_duty.commit()
                                        cursor_del_duty.close()
                                        conn_del_duty.close()
                                        st.success(
                                            f"🎉 {del_target_thana} की दिनांक {del_target_date.strftime('%d-%m-%Y')} "
                                            f"की {deleted_del_rows} ड्यूटी रिकॉर्ड सफलतापूर्वक डिलीट हो गईं। "
                                            f"अब सभी सम्बंधित कर्मी उपलब्ध सूची में हैं।"
                                        )
                                        time.sleep(1.5)
                                        st.rerun()
                                    except Exception as e_del_duty:
                                        st.error(f"डिलीट त्रुटि: {e_del_duty}")
                                        if conn_del_duty.is_connected():
                                            conn_del_duty.close()
            st.markdown("---")
            if st.button("🔍 **लाइव ड्यूटी चेक करें**", type="primary", use_container_width=True):
                st.session_state["hq_live_check_open_v1"] = True
            if st.session_state.get("hq_live_check_open_v1", False):
                conn = get_db_connection()
                if conn is not None:
                    try:
                        cursor = conn.cursor()
                        cursor.execute("SET NAMES utf8mb4;")
 
                        if target_track_thana == "जनपद के सभी थाने":
                            q_sanctioned = "SELECT COUNT(*) FROM employees"
                            s_params = []
                        else:
                            q_sanctioned = "SELECT COUNT(*) FROM employees WHERE Thana = %s"
                            s_params = [target_track_thana]
                        cursor.execute(q_sanctioned, s_params)
                        allowed_strength = cursor.fetchone()[0]
 
                        q_alloc = """
                            SELECT duty_date AS 'दिनांक', pno_number AS 'PNO नंबर',
                                   emp_name AS 'कर्मचारी का नाम', rank_name AS 'पदनाम',
                                   thana AS 'थाना/शाखा', duty_details AS 'आवंटित ड्यूटी विवरण',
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
                        if 'PNO नंबर' in df_live_duty.columns:
                            df_live_duty['PNO नंबर'] = df_live_duty['PNO नंबर'].fillna(0).astype('Int64').astype(str).replace('<NA>', '').replace('0', '')

                        thana_custom_sets = set()
                        try:
                            cursor_chk = conn.cursor()
                            cursor_chk.execute("SELECT LOWER(TRIM(point_name)) FROM thana_duty_points")
                            thana_custom_sets = set([row[0] for row in cursor_chk.fetchall()])
                            cursor_chk.close()
                        except Exception:
                            pass

                        common_keywords = ["veer", "vinay", "chauraha", "वीर", "विनय", "चौराहा"]

                        formatted_date_str = target_track_date.strftime('%d-%m-%Y')
                        display_thana_name = "के समस्त थानों का संयुक्त" if target_track_thana == "जनपद के सभी थाने" else f" {target_track_thana}"

                        if df_live_duty.empty:
                            st.info("💡 चयनित फ़िल्टर और तिथि के अनुसार कोई ड्यूटी नहीं मिली।")
                        else:
                            # ✅ हर पंक्ति को श्रेणी दें
                            df_live_duty['__श्रेणी__'] = df_live_duty['आवंटित ड्यूटी विवरण'].apply(
                                lambda x: categorize_duty_detail(x, thana_custom_sets, common_keywords)
                            )

                            df_manual = df_live_duty[df_live_duty['__श्रेणी__'] == 'मैनुअल ड्यूटी'].drop(columns='__श्रेणी__')
                            df_auto = df_live_duty[df_live_duty['__श्रेणी__'] == 'ऑटो-ड्यूटी'].drop(columns='__श्रेणी__')
                            df_leave = df_live_duty[df_live_duty['__श्रेणी__'] == 'अवकाश'].drop(columns='__श्रेणी__')
                            df_special = df_live_duty[df_live_duty['__श्रेणी__'] == 'विशेष ड्यूटी'].drop(columns='__श्रेणी__')

                            count_manual, count_auto, count_leave, count_special = len(df_manual), len(df_auto), len(df_leave), len(df_special)

                            st.markdown("<br>", unsafe_allow_html=True)
                            st.success(
                                f"📊 **कुल ड्यूटी रिकॉर्ड ({formatted_date_str}):** "
                                f"मैनुअल: **{count_manual}** | ऑटो: **{count_auto}** | "
                                f"अवकाश: **{count_leave}** | विशेष ड्यूटी: **{count_special}**"
                            )
                            st.markdown("---")

                            # ---- टैब के रूप में अलग-अलग टेबल + संयुक्त टेबल ----
                           # ✅ शेष/उपलब्ध कर्मी गणना — टैब लेबल में संख्या दिखाने हेतु पहले ही निकाल लें
                            df_hq_remaining_staff = pd.DataFrame()
                            conn_hq_remaining_pre = get_db_connection()
                            if conn_hq_remaining_pre is not None:
                                try:
                                    cursor_hq_remaining_pre = conn_hq_remaining_pre.cursor()
                                    cursor_hq_remaining_pre.execute("SET NAMES utf8mb4;")

                                    if target_track_thana == "जनपद के सभी थाने":
                                        cursor_hq_remaining_pre.execute(
                                            "SELECT pno_number, emp_name, designation, Thana, mobile_number FROM employees ORDER BY Thana, designation, emp_name ASC"
                                        )
                                    else:
                                        cursor_hq_remaining_pre.execute(
                                            "SELECT pno_number, emp_name, designation, Thana, mobile_number FROM employees WHERE Thana = %s ORDER BY designation, emp_name ASC",
                                            [target_track_thana]
                                        )
                                    df_hq_remaining_all_emp = pd.DataFrame(
                                        cursor_hq_remaining_pre.fetchall(),
                                        columns=['pno_number', 'emp_name', 'designation', 'Thana', 'mobile_number']
                                    )
                                    df_hq_remaining_all_emp['pno_clean'] = df_hq_remaining_all_emp['pno_number'].apply(norm_pno)

                                    # ✅ FIX: पहले यहाँ अपना अलग, पुराना inline busy-check लॉजिक था
                                    # (ऊपर वाले सारांश-बॉक्स से अलग तरीका) — जिससे उसी पेज पर
                                    # ऊपर का सारांश व नीचे "शेष/उपलब्ध" टैब अलग-अलग संख्या दिखा
                                    # सकते थे। अब पूरे पोर्टल जैसे ही साझा get_busy_employee_map()
                                    # फंक्शन से — हर जगह बिल्कुल एक जैसा, सुसंगत नतीजा मिलेगा।
                                    hq_remaining_scope_thanas = THANA_LIST if target_track_thana == "जनपद के सभी थाने" else [target_track_thana]
                                    hq_remaining_busy_pnos_pre, _, _ = get_busy_employee_map(
                                        hq_remaining_scope_thanas, target_track_date, conn=conn_hq_remaining_pre
                                    )
                                    conn_hq_remaining_pre.close()

                                    df_hq_remaining_staff = df_hq_remaining_all_emp[
                                        ~df_hq_remaining_all_emp['pno_clean'].isin(hq_remaining_busy_pnos_pre)
                                    ].copy()
                                except Exception:
                                    if conn_hq_remaining_pre.is_connected():
                                        conn_hq_remaining_pre.close()

                            live_sub1, live_sub2, live_sub3, live_sub4, live_sub5, live_sub6 = st.tabs([
                                f"🏢 मैनुअल ({count_manual})",
                                f"🤖 ऑटो-ड्यूटी ({count_auto})",
                                f"🏖️ अवकाश ({count_leave})",
                                f"⭐ विशेष ड्यूटी ({count_special})",
                                f"📊 संयुक्त सूची ({len(df_live_duty)})",
                                f"🟢 शेष/उपलब्ध ({len(df_hq_remaining_staff)})"
                            ])

                            with live_sub1:
                                if count_manual > 0:
                                    df_m = df_manual.sort_values(by='आवंटित ड्यूटी विवरण', kind='stable').reset_index(drop=True)
                                    df_m.insert(0, 'क्रम सं.', range(1, len(df_m) + 1))
                                    st.markdown(f"🏢 **थाना स्तर से लगाई गई मैनुअल ड्यूटी — {display_thana_name}, दिनांक: {formatted_date_str}**")
                                    render_live_list_with_excel(df_m, "मैनुअल ड्यूटी", "Manual", "जनपद बलरामपुर", target_track_thana, target_track_duty, target_track_date, "hq_live_dl_manual")
                                else:
                                    st.info("📌 कोई मैनुअल ड्यूटी रिकॉर्ड नहीं मिला।")

                            with live_sub2:
                                if count_auto > 0:
                                    df_a = df_auto.sort_values(by='आवंटित ड्यूटी विवरण', kind='stable').reset_index(drop=True)
                                    df_a.insert(0, 'क्रम सं.', range(1, len(df_a) + 1))
                                    st.markdown(f"📋 **जनपद बलरामपुर {display_thana_name} ड्यूटी चार्ट (ऑटो-ड्यूटी), दिनांक: {formatted_date_str}**")
                                    render_live_list_with_excel(df_a, "ऑटो-ड्यूटी", "Auto", "जनपद बलरामपुर", target_track_thana, target_track_duty, target_track_date, "hq_live_dl_auto")
                                else:
                                    st.info("📌 कोई ऑटो-ड्यूटी रिकॉर्ड नहीं मिला।")

                            with live_sub3:
                                if count_leave > 0:
                                    df_l = df_leave.sort_values(by='कर्मचारी का नाम', kind='stable').reset_index(drop=True)
                                    df_l.insert(0, 'क्रम सं.', range(1, len(df_l) + 1))
                                    st.markdown(f"🏖️ **अवकाश पर गए कर्मी — {display_thana_name}, दिनांक: {formatted_date_str}**")
                                    render_live_list_with_excel(df_l, "अवकाश पर कर्मी", "Leave", "जनपद बलरामपुर", target_track_thana, target_track_duty, target_track_date, "hq_live_dl_leave")
                                else:
                                    st.info("📌 इस तिथि को कोई कर्मी अवकाश पर नहीं है।")

                            with live_sub4:
                                if count_special > 0:
                                    df_s = df_special.sort_values(by='कर्मचारी का नाम', kind='stable').reset_index(drop=True)
                                    df_s.insert(0, 'क्रम सं.', range(1, len(df_s) + 1))
                                    st.markdown(f"⭐ **विशेष ड्यूटी सूची — {display_thana_name}, दिनांक: {formatted_date_str}**")
                                    render_live_list_with_excel(df_s, "विशेष ड्यूटी", "Special", "जनपद बलरामपुर", target_track_thana, target_track_duty, target_track_date, "hq_live_dl_special")
                                else:
                                    st.info("📌 इस तिथि को कोई विशेष ड्यूटी दर्ज नहीं है।")

                            with live_sub5:
                                df_combined = df_live_duty.rename(columns={'__श्रेणी__': 'श्रेणी'})
                                cols_order = ['श्रेणी'] + [c for c in df_combined.columns if c != 'श्रेणी']
                                df_combined = df_combined[cols_order].sort_values(
                                    by=['श्रेणी', 'आवंटित ड्यूटी विवरण'], kind='stable'
                                ).reset_index(drop=True)
                                df_combined.insert(0, 'क्रम सं.', range(1, len(df_combined) + 1))
                                st.markdown(f"📊 **संयुक्त (सभी श्रेणी) सूची — {display_thana_name}, दिनांक: {formatted_date_str}**")
                                render_live_list_with_excel(df_combined, "संयुक्त सूची (सभी श्रेणी)", "Combined", "जनपद बलरामपुर", target_track_thana, target_track_duty, target_track_date, "hq_live_dl_combined")
                            with live_sub6:
                                st.markdown(f"### 🟢 शेष / उपलब्ध कर्मी सूची — {display_thana_name}, दिनांक: {formatted_date_str} (कुल: {len(df_hq_remaining_staff)})")
                                if not df_hq_remaining_staff.empty:
                                    df_hq_remaining_display = pd.DataFrame({
                                        "नाम": df_hq_remaining_staff['emp_name'],
                                        "पदनाम": df_hq_remaining_staff['designation'],
                                        "थाना": df_hq_remaining_staff['Thana'],
                                        "PNO": df_hq_remaining_staff['pno_clean'],
                                        "मोबाइल नंबर": df_hq_remaining_staff['mobile_number'].fillna("N/A")
                                    }).sort_values(by=['थाना', 'पदनाम', 'नाम'], kind='stable').reset_index(drop=True)
                                    df_hq_remaining_display.insert(0, 'क्रम सं.', range(1, len(df_hq_remaining_display) + 1))
                                    st.success(f"✅ इस समय {len(df_hq_remaining_staff)} कर्मी किसी भी ड्यूटी/अवकाश में नहीं हैं — उपलब्ध हैं।")
                                    render_live_list_with_excel(df_hq_remaining_display, "शेष-उपलब्ध कर्मी (ड्यूटी-अवकाश में नहीं)", "Remaining", "जनपद बलरामपुर", target_track_thana, target_track_duty, target_track_date, "hq_live_dl_remaining")
                                else:
                                    st.info("ℹ️ इस समय चयनित फ़िल्टर के अनुसार सभी कर्मियों की ड्यूटी/अवकाश लग चुकी है — कोई कर्मी शेष नहीं है।")
                    except Exception as e_main:
                        st.error(f"डेटाबेस सिंक त्रुटि: {str(e_main)}")
                    finally:
                        conn.close()
 
        # --- HQ Tab 2: Staff Search ---
        # --- HQ Tab 2: Staff Search ---
        elif hq_selected_nav == "tab2":
            st.markdown("#### 🔍 एडवांस्ड सिपाही/अधिकारी खोज इंजन (क्रॉस-मैपिंग)")

            # ✅ नई सुविधा: किसी थाने के समस्त कर्मियों का डेटा एक साथ डिलीट करना
            # (ताकि थाना Excel से दोबारा सही/नया डेटा अपलोड कर सके)
            with st.expander("🗑️ किसी थाने के समस्त कर्मियों का डेटा डिलीट करें (आपातकालीन)", expanded=False):
                st.warning(
                    "⚠️ यह विकल्प चयनित थाने के **समस्त पंजीकृत कर्मियों** (एवं उनकी सभी पुरानी ड्यूटी/अवकाश रिकॉर्ड) "
                    "को स्थायी रूप से हटा देगा। इसका प्रयोग तभी करें जब उस थाने का डेटा दोबारा (Excel के माध्यम से) "
                    "अपलोड करना हो।"
                )
                del_emp_thana = st.selectbox(
                    "🗑️ थाना चुनें", ["-- थाना चयन करें --"] + THANA_LIST, key="hq_del_emp_thana_v1"
                )
                if del_emp_thana != "-- थाना चयन करें --":
                    conn_del_emp_prev = get_db_connection()
                    del_emp_count = 0
                    if conn_del_emp_prev is not None:
                        try:
                            cursor_del_emp_prev = conn_del_emp_prev.cursor()
                            cursor_del_emp_prev.execute(
                                "SELECT COUNT(*) FROM employees WHERE Thana = %s", [del_emp_thana]
                            )
                            del_emp_count = cursor_del_emp_prev.fetchone()[0]
                            cursor_del_emp_prev.close()
                            conn_del_emp_prev.close()
                        except Exception as e_del_emp_prev:
                            st.error(f"प्रीव्यू त्रुटि: {e_del_emp_prev}")
                            if conn_del_emp_prev.is_connected():
                                conn_del_emp_prev.close()

                    if del_emp_count == 0:
                        st.info(f"ℹ️ {del_emp_thana} में कोई कर्मी पंजीकृत नहीं मिला।")
                    else:
                        st.error(f"🔴 {del_emp_thana} में कुल **{del_emp_count}** कर्मी मिले, जो डिलीट होंगे (उनकी समस्त ड्यूटी सहित)।")
                        confirm_del_emp = st.checkbox(
                            f"✅ मैं पुष्टि करता/करती हूँ कि {del_emp_thana} के समस्त {del_emp_count} कर्मी व उनका डेटा हटाना है।",
                            key="hq_del_emp_confirm_v1"
                        )
                        if confirm_del_emp:
                            if st.button(
                                f"🗑️ हाँ, {del_emp_thana} के समस्त कर्मी स्थायी रूप से डिलीट करें",
                                type="primary", use_container_width=True, key="hq_del_emp_btn_v1"
                            ):
                                conn_del_emp = get_db_connection()
                                if conn_del_emp is not None:
                                    try:
                                        cursor_del_emp = conn_del_emp.cursor()
                                        cursor_del_emp.execute("SET NAMES utf8mb4;")
                                        # ✅ FIX: employees डिलीट करने से पहले employee_leaves (Foreign
                                        # Key संदर्भ) के रिकॉर्ड भी हटाना अनिवार्य है, वरना डिलीट फेल होगा।
                                        cursor_del_emp.execute(
                                            "DELETE FROM employee_leaves WHERE pno_number IN (SELECT pno_number FROM employees WHERE Thana = %s)",
                                            [del_emp_thana]
                                        )
                                        # ✅ पहले उस थाने की समस्त duty_allocations (Foreign Key की वजह से)
                                        cursor_del_emp.execute(
                                            "DELETE FROM duty_allocations WHERE thana = %s", [del_emp_thana]
                                        )
                                        cursor_del_emp.execute(
                                            "DELETE FROM employees WHERE Thana = %s", [del_emp_thana]
                                        )
                                        deleted_emp_rows = cursor_del_emp.rowcount
                                        conn_del_emp.commit()
                                        cursor_del_emp.close()
                                        conn_del_emp.close()
                                        st.success(
                                            f"🎉 {del_emp_thana} के समस्त कर्मी व उनका ड्यूटी डेटा सफलतापूर्वक डिलीट हो गया। "
                                            f"अब यह थाना Excel से नया डेटा अपलोड कर सकता है।"
                                        )
                                        time.sleep(1.5)
                                        st.rerun()
                                    except Exception as e_del_emp:
                                        st.error(f"डिलीट त्रुटि: {e_del_emp}")
                                        if conn_del_emp.is_connected():
                                            conn_del_emp.close()
            with st.expander("🗑️ किसी थाने के विशेष पद (डेजिग्नेशन) के कर्मियों का डेटा डिलीट करें (आपातकालीन)", expanded=False):
                st.warning(
                    "⚠️ यह विकल्प चयनित थाने के चयनित **पद (डेजिग्नेशन)** के समस्त कर्मियों (एवं उनकी सभी पुरानी "
                    "ड्यूटी/अवकाश रिकॉर्ड) को ही स्थायी रूप से हटाएगा — बाकी पदों के कर्मी सुरक्षित रहेंगे। "
                    "इसका प्रयोग तब करें जब सिर्फ किसी एक पद (जैसे होमगार्ड) का डेटा दोबारा अपलोड करना हो।"
                )
                del_rank_thana = st.selectbox(
                    "🗑️ थाना चुनें", ["-- थाना चयन करें --"] + THANA_LIST, key="hq_del_rank_thana_v1"
                )

                del_rank_designation_options = ["-- पद चयन करें --"]
                if del_rank_thana != "-- थाना चयन करें --":
                    conn_del_rank_opts = get_db_connection()
                    if conn_del_rank_opts is not None:
                        try:
                            cursor_del_rank_opts = conn_del_rank_opts.cursor()
                            cursor_del_rank_opts.execute("SET NAMES utf8mb4;")
                            cursor_del_rank_opts.execute(
                                "SELECT DISTINCT designation FROM employees WHERE Thana = %s ORDER BY designation ASC",
                                [del_rank_thana]
                            )
                            db_present_designations = [row[0] for row in cursor_del_rank_opts.fetchall()]
                            cursor_del_rank_opts.close()
                            conn_del_rank_opts.close()

                            # ✅ FIX: DESIGNATION_LIST यहाँ scope में उपलब्ध नहीं थी, इसलिए
                            # पूरी मान्य पद-सूची सीधे यहीं परिभाषित कर दी गई है।
                            FULL_DESIGNATION_LIST_FOR_DELETE = [
                                "प्रभारी निरीक्षक", "थाना प्रभारी/थानाध्यक्ष","निरीक्षक","निरीक्षक अपराध","अतिरिक्त निरीक्षक", "वरिष्ठ उप निरीक्षक", "उप निरीक्षक", "महिला उप निरीक्षक",
                                                          "मुख्य आरक्षी","महिला मुख्य आरक्षी", "आरक्षी", "महिला आरक्षी","रिक्रूट आरक्षी","रिक्रूट महिला आरक्षी",
                                                          "आरक्षी चालक", "मुख्य आरक्षी चालक", "कांस्टेबल मुंशी", "हेड मोहर्रिर","एच0सी0पी0",
                                                         "कम्प्यूटर ऑपरेटर ग्रेड-ए", "कम्प्यूटर ऑपरेटर ग्रेड-बी","पैरोकार","कोर्ट पैरोकार",
                                                         "पी0आर0डी0","पी0आर0डी0(महिला)", "होमगार्ड","होमगार्ड(महिला)",  "चौकीदार"
                            ]
                            merged_designations = sorted(set(FULL_DESIGNATION_LIST_FOR_DELETE) | set(db_present_designations))
                            del_rank_designation_options += merged_designations
                        except Exception as e_del_rank_opts:
                            st.error(f"पद सूची लोड त्रुटि: {e_del_rank_opts}")
                            if conn_del_rank_opts.is_connected():
                                conn_del_rank_opts.close()

                del_rank_designation = st.selectbox(
                    "🗑️ पद (डेजिग्नेशन) चुनें", del_rank_designation_options, key="hq_del_rank_designation_v1"
                )

                if del_rank_thana != "-- थाना चयन करें --" and del_rank_designation != "-- पद चयन करें --":
                    conn_del_rank_prev = get_db_connection()
                    del_rank_count = 0
                    if conn_del_rank_prev is not None:
                        try:
                            cursor_del_rank_prev = conn_del_rank_prev.cursor()
                            cursor_del_rank_prev.execute(
                                "SELECT COUNT(*) FROM employees WHERE Thana = %s AND designation = %s",
                                [del_rank_thana, del_rank_designation]
                            )
                            del_rank_count = cursor_del_rank_prev.fetchone()[0]
                            cursor_del_rank_prev.close()
                            conn_del_rank_prev.close()
                        except Exception as e_del_rank_prev:
                            st.error(f"प्रीव्यू त्रुटि: {e_del_rank_prev}")
                            if conn_del_rank_prev.is_connected():
                                conn_del_rank_prev.close()

                    if del_rank_count == 0:
                        st.info(f"ℹ️ {del_rank_thana} में पद '{del_rank_designation}' का कोई कर्मी पंजीकृत नहीं मिला।")
                    else:
                        st.error(
                            f"🔴 {del_rank_thana} में पद **{del_rank_designation}** के कुल **{del_rank_count}** कर्मी मिले, "
                            f"जो डिलीट होंगे (उनकी समस्त ड्यूटी सहित)।"
                        )
                        confirm_del_rank = st.checkbox(
                            f"✅ मैं पुष्टि करता/करती हूँ कि {del_rank_thana} के पद '{del_rank_designation}' के समस्त "
                            f"{del_rank_count} कर्मी व उनका डेटा हटाना है।",
                            key="hq_del_rank_confirm_v1"
                        )
                        if confirm_del_rank:
                            if st.button(
                                f"🗑️ हाँ, {del_rank_thana} के पद '{del_rank_designation}' के समस्त कर्मी स्थायी रूप से डिलीट करें",
                                type="primary", use_container_width=True, key="hq_del_rank_btn_v1"
                            ):
                                conn_del_rank = get_db_connection()
                                if conn_del_rank is not None:
                                    try:
                                        cursor_del_rank = conn_del_rank.cursor()
                                        cursor_del_rank.execute("SET NAMES utf8mb4;")
                                        # ✅ पहले उस थाने-पद के समस्त कर्मियों के PNO निकालें, फिर उनकी
                                        # duty_allocations हटाएं (Foreign Key की वजह से पहले यह जरूरी है)
                                        cursor_del_rank.execute(
                                            "SELECT pno_number FROM employees WHERE Thana = %s AND designation = %s",
                                            [del_rank_thana, del_rank_designation]
                                        )
                                        del_rank_pnos = [row[0] for row in cursor_del_rank.fetchall()]
                                        if del_rank_pnos:
                                            format_strings = ','.join(['%s'] * len(del_rank_pnos))
                                            cursor_del_rank.execute(
                                                f"DELETE FROM duty_allocations WHERE thana = %s AND pno_number IN ({format_strings})",
                                                [del_rank_thana] + del_rank_pnos
                                            )
                                        cursor_del_rank.execute(
                                            "DELETE FROM employees WHERE Thana = %s AND designation = %s",
                                            [del_rank_thana, del_rank_designation]
                                        )
                                        deleted_rank_rows = cursor_del_rank.rowcount
                                        conn_del_rank.commit()
                                        cursor_del_rank.close()
                                        conn_del_rank.close()
                                        st.success(
                                            f"🎉 {del_rank_thana} के पद '{del_rank_designation}' के समस्त {deleted_rank_rows} "
                                            f"कर्मी व उनका ड्यूटी डेटा सफलतापूर्वक डिलीट हो गया। बाकी पदों के कर्मी सुरक्षित हैं।"
                                        )
                                        time.sleep(1.5)
                                        st.rerun()
                                    except Exception as e_del_rank:
                                        st.error(f"डिलीट त्रुटि: {e_del_rank}")
                                        if conn_del_rank.is_connected():
                                            conn_del_rank.close()
            st.markdown("---")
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
                        st.error(f"सर्च इंजन एरर: {ex_src}")
                        if conn.is_connected(): conn.close()
 
            if st.session_state.search_results_df is not None:
                if isinstance(st.session_state.search_results_df, str) and st.session_state.search_results_df == "EMPTY_ROSTER":
                    st.warning("⚠️ कोई मिलान रिकॉर्ड नहीं मिला।")
                else:
                    df_master_view = st.session_state.search_results_df
                    if st.session_state.executed_thana_search == "जनपद के सभी थाने" and not src_pno and not src_name:
                        st.markdown("### 📊 जनपद बलरामपुर - थानावार एवं पदवार कर्मी वर्गीकरण मैट्रिक्स")
                        crosstab_df = pd.crosstab(df_master_view['थाना'], df_master_view['पदनाम'], margins=True, margins_name='कुल बल / कर्मी')
                        st.dataframe(crosstab_df, use_container_width=True)
                        st.markdown("<hr style='border-top: 1px dashed #002147;'>", unsafe_allow_html=True)
                        st.markdown("#### 👮 मास्टर सूची (समस्त थाना विवरण)")
                        st.dataframe(df_master_view, use_container_width=True)
                    else:
                        total_found_strength = len(df_master_view)
                        rank_frequency = df_master_view['पदनाम'].value_counts()
                        st.markdown(f"#### 📊 {st.session_state.executed_thana_search} - रैंक-वार लाइव नफरी")
                        btn_cols = st.columns(len(rank_frequency) + 1)
                        with btn_cols[0]:
                            if st.button(f"🌐 पूरी फोर्स\n\n{total_found_strength:02d}", key="hq_btn_all_f", use_container_width=True):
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
 
        # --- HQ Tab 3: Auto Duty ---
        elif hq_selected_nav == "tab3":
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
                        if not df_all_th_emp.empty:
                            df_all_th_emp['designation'] = df_all_th_emp['designation'].astype(str).str.strip()
                        busy_pnos_hq_auto, busy_dict_map, _ = get_busy_employee_map(
                            hq_auto_thana, hq_auto_date, conn=conn
                        )
                        conn.close()
                        hq_just_freed_pnos = set()
 
                        if not df_all_th_emp.empty:
                            df_all_th_emp['PNO_Clean'] = df_all_th_emp['pno_number'].apply(norm_pno)
                            free_pool_list = []
                            busy_pool_list = []
 
                            for _, r_emp in df_all_th_emp.iterrows():
                                p_key = r_emp['PNO_Clean']
                                if p_key in busy_dict_map:
                                    busy_pool_list.append({
                                        "PNO": p_key, "नाम": r_emp['emp_name'],
                                        "पदनाम": r_emp['designation'],
                                        "व्यस्तता कारण": busy_dict_map[p_key]
                                    })
                                else:
                                    free_pool_list.append(r_emp)
 
                            count_busy = len(busy_pool_list)
                            count_free = len(free_pool_list)
 
                            st.info(f"📢 **{hq_auto_thana}:** कुल बल **{len(df_all_th_emp)}** | रिजर्व: **{count_busy}** | उपलब्ध: **{count_free}**")
                            st.markdown("---")
                            st.markdown("#### 📊 पदवार वर्गीकरण एवं फ़ोर्स एक्टिवेशन चयन")
 
                            hq_final_selected_pnos = []
                            unique_ranks = sorted(list(df_all_th_emp['designation'].unique()))
 
                            for rk_item in unique_ranks:
                                rk_free = [x for x in free_pool_list if x['designation'] == rk_item]
                                rk_busy = [x for x in busy_pool_list if x['पदनाम'] == rk_item]
                                exp_label = f"🔹 {rk_item} संवर्ग (उपलब्ध फ़ोर्स: {len(rk_free)} | रिजर्व: {len(rk_busy)})"
                                with st.expander(exp_label):
                                    if rk_busy:
                                        st.warning(f"⚠️ {len(rk_busy)} कर्मी पहले से लगे हैं:")
                                        st.table(pd.DataFrame(rk_busy))
                                    if rk_free:
                                        st.markdown("<p style='color:green; font-weight:bold;'>✅ ऑटो-ड्यूटी में शामिल करें:</p>", unsafe_allow_html=True)
                                        grid_cols = st.columns(2)
                                        for s_idx, s_row in enumerate(rk_free):
                                            target_col = grid_cols[0] if s_idx % 2 == 0 else grid_cols[1]
                                            p_code = s_row['PNO_Clean']
                                            with target_col:
                                                chk_val = st.checkbox(f"👮 {s_row['emp_name']} (PNO: {p_code})", value=True, key=f"hq_auto_select_pno_{p_code}")
                                                if chk_val:
                                                    hq_final_selected_pnos.append(p_code)
                                    else:
                                        st.info("इस पदनाम में कोई फ्री कर्मी नहीं।")
 
                            st.markdown("---")
                            st.markdown("#### 📍 आज के ड्यूटी पॉइंट का निर्धारण")
 
                            db_thana_points = []
                            conn_pts = get_db_connection()
                            if conn_pts is not None:
                                try:
                                    cursor_pts = conn_pts.cursor()
                                    q_fetch_pts = "SELECT point_name FROM thana_duty_points WHERE LOWER(TRIM(thana_name)) = LOWER(TRIM(%s)) ORDER BY point_name ASC"
                                    cursor_pts.execute(q_fetch_pts, [hq_auto_thana])
                                    db_thana_points = [row[0] for row in cursor_pts.fetchall()]
                                    cursor_pts.close()
                                except Exception:
                                    pass
                                finally:
                                    conn_pts.close()
 
                            all_point_options = [f"📊 {hq_auto_thana} के ड्यूटी प्वाइण्ट"] + db_thana_points
                            pt_c1, pt_c2, pt_c3 = st.columns([3, 2, 1])
                            with pt_c1:
                                in_pt_name = st.selectbox("पॉइंट का नाम चुनें", all_point_options, key="hq_in_pt_name_dropdown_v6")
                            with pt_c2:
                                in_pt_rank = st.selectbox("आवश्यक पदनाम", sorted(list(df_all_th_emp['designation'].unique())), key="hq_in_pt_rk")
                            with pt_c3:
                                in_pt_count = st.number_input("आवश्यक संख्या", min_value=1, max_value=50, value=1, key="hq_in_pt_cnt")
 
                            if st.button("➕ ड्यूटी पॉइंट जोड़ें", use_container_width=True, key="hq_btn_add_pt_v6"):
                                if in_pt_name.strip():
                                    st.session_state.duty_points_list.append({
                                        "name": in_pt_name.strip(), "rank": in_pt_rank, "count": int(in_pt_count)
                                    })
                                    st.toast("पॉइंट जोड़ा गया!")
                                    st.rerun()
                                    st.session_state.duty_points_list.append({
                                        "name": in_pt_name.strip(), "rank": in_pt_rank, "count": int(in_pt_count)
                                    })
                                    st.toast("पॉइंट जोड़ा गया!")
                                    st.rerun()
 
                            if st.session_state.duty_points_list:
                                df_pts_display = pd.DataFrame(st.session_state.duty_points_list)
                                df_pts_display.columns = ['ड्यूटी पॉइंट का नाम', 'वांछित रैंक', 'आवश्यक नफरी संख्या']
                                st.table(df_pts_display)
                                if st.button("🗑️ पूरी पॉइंट सूची डिलीट करें", key="hq_clear_pts_btn"):
                                    st.session_state.duty_points_list = []
                                    st.rerun()
 
                            st.markdown("---")
                            if st.button(f"⚡ {hq_auto_thana} हेतु ऑटो-ड्यूटी सबमिट करें", use_container_width=True, type="primary"):
                                if not st.session_state.duty_points_list:
                                    st.error("❌ कम से कम एक ड्यूटी पॉइंट जोड़ें!")
                                elif not hq_final_selected_pnos:
                                    st.error("❌ कोई कर्मी चयनित नहीं है!")
                                else:
                                    st.session_state.master_review_active = True
                                    st.session_state.master_selected_pnos_final = hq_final_selected_pnos
                                    st.rerun()
 
                            if st.session_state.get("master_review_active", False):
                                st.markdown("<h4>⚠️ अंतिम समीक्षा एवं रैंडमाइजेशन कन्फर्मेशन</h4>", unsafe_allow_html=True)
                                if st.button("✅ हाँ, डेटा सत्यापित है - ड्यूटी सेव करें", use_container_width=True):
                                    try:
                                        import random
                                        conn = get_db_connection()
                                        cursor = conn.cursor()
                                        df_pool_final = df_all_th_emp[df_all_th_emp['PNO_Clean'].isin(st.session_state.master_selected_pnos_final)].copy()
                                        # ✅ FIX: "अभी-अभी टाइम-ओवर से फ्री हुए" कर्मियों को
                                        # प्राथमिकता में सबसे नीचे रखें (HQ ऑटो-ड्यूटी में भी)।
                                        df_pool_final['just_freed_flag'] = df_pool_final['PNO_Clean'].apply(
                                            lambda p: p in hq_just_freed_pnos
                                        )
                                        df_shuffled = (
                                            df_pool_final.sample(frac=1)
                                            .sort_values(by='just_freed_flag', kind='stable')
                                            .reset_index(drop=True)
                                        )
                                        success_alloc_count = 0
                                        for target_pt in st.session_state.duty_points_list:
                                            p_name_raw = target_pt["name"]
                                            p_rank = target_pt["rank"]
                                            p_qty = target_pt["count"]
                                            df_matched_rank = df_shuffled[df_shuffled['designation'] == p_rank]
                                            if len(df_matched_rank) >= p_qty:
                                                df_selected_staff = df_matched_rank.head(p_qty)
                                                for _, r_staff in df_selected_staff.iterrows():
                                                    if f"{hq_auto_thana} के समस्त ड्यूटी पॉइंट्स" in p_name_raw:
                                                        p_name = random.choice(db_thana_points) if db_thana_points else f"{hq_auto_thana} सामान्य गश्त"
                                                    else:
                                                        p_name = p_name_raw
                                                    q_upsert = """
                                                        INSERT INTO duty_allocations (duty_date, pno_number, emp_name, rank_name, thana, duty_details)
                                                        VALUES (%s, %s, %s, %s, %s, %s)
                                                        ON DUPLICATE KEY UPDATE duty_details=%s, thana=%s, emp_name=%s, rank_name=%s
                                                    """
                                                    cursor.execute(q_upsert, [
                                                        hq_auto_date, r_staff['PNO_Clean'], r_staff['emp_name'],
                                                        p_rank, hq_auto_thana, p_name,
                                                        p_name, hq_auto_thana, r_staff['emp_name'], p_rank
                                                    ])
                                                    success_alloc_count += 1
                                                df_shuffled = df_shuffled[~df_shuffled['PNO_Clean'].isin(df_selected_staff['PNO_Clean'].tolist())]
                                            else:
                                                st.warning(f"⚠️ {p_rank} की पर्याप्त संख्या नहीं।")
                                        conn.commit()
                                        cursor.close()
                                        conn.close()
                                        st.success(f"🎉 {success_alloc_count} कर्मियों की ड्यूटी सेव हो गई।")
                                        st.session_state.master_review_active = False
                                        st.session_state.duty_points_list = []
                                        time.sleep(1.5)
                                        st.rerun()
                                    except Exception as ex_auto_save:
                                        st.error(f"एरर: {ex_auto_save}")
                        else:
                            st.error("❌ कोई कर्मी नहीं मिला।")
                    except Exception as e_engine:
                        st.error(f"इंजन विफलता: {e_engine}")
                        # --- HQ Tab 4: दिनांक रेंज रिपोर्ट (Excel डाउनलोड सहित) ---
        elif hq_selected_nav == "tab4":
            st.markdown("### 📅 दिनांक रेंज रिपोर्ट — पुराना डेटा खोजें एवं Excel डाउनलोड करें")
            rc1, rc2, rc3 = st.columns(3)
            with rc1:
                range_from_date = st.date_input("📅 तिथि (From)", date.today(), key="hq_range_from_v6")
            with rc2:
                range_to_date = st.date_input("📅 तिथि (To)", date.today(), key="hq_range_to_v6")
            with rc3:
                range_thana = st.selectbox("थाना फ़िल्टर", ["जनपद के सभी थाने"] + THANA_LIST, key="hq_range_thana_v6")

            rc4, rc5 = st.columns(2)
            with rc4:
                range_rank = st.selectbox(
                    "पदनाम फ़िल्टर",
                    ["प्रभारी निरीक्षक", "थाना प्रभारी/थानाध्यक्ष","निरीक्षक","निरीक्षक अपराध","अतिरिक्त निरीक्षक", "वरिष्ठ उप निरीक्षक", "उप निरीक्षक", "महिला उप निरीक्षक",
                                              "मुख्य आरक्षी","महिला मुख्य आरक्षी", "आरक्षी", "महिला आरक्षी","रिक्रूट आरक्षी","रिक्रूट महिला आरक्षी",
                                              "आरक्षी चालक", "मुख्य आरक्षी चालक", "कांस्टेबल मुंशी", "हेड मोहर्रिर","एच0सी0पी0",
                                             "कम्प्यूटर ऑपरेटर ग्रेड-ए", "कम्प्यूटर ऑपरेटर ग्रेड-बी","पैरोकार","कोर्ट पैरोकार",
                                             "पी0आर0डी0","पी0आर0डी0(महिला)", "होमगार्ड","होमगार्ड(महिला)",  "चौकीदार"],
                    key="hq_range_rank_v6"
                )
            with rc5:
                range_duty = st.selectbox("ड्यूटी संवर्ग फ़िल्टर", ["सभी ड्यूटियाँ"] + DUTY_TYPES, key="hq_range_duty_v6")

            if st.button("🔍 रेंज रिपोर्ट निकालें", type="primary", use_container_width=True, key="hq_range_search_btn_v6"):
                if range_from_date > range_to_date:
                    st.error("❌ 'From' दिनांक 'To' दिनांक से बाद की नहीं हो सकती!")
                else:
                    conn_range = get_db_connection()
                    if conn_range is not None:
                        try:
                            q_range = """
                                SELECT duty_date AS 'दिनांक', pno_number AS 'PNO नंबर',
                                       emp_name AS 'कर्मचारी का नाम', rank_name AS 'पदनाम',
                                       thana AS 'थाना/शाखा', duty_details AS 'आवंटित ड्यूटी विवरण',
                                       leave_from AS 'अवकाश प्रारम्भ', leave_to AS 'अवकाश समाप्ति'
                                FROM duty_allocations
                                WHERE duty_date BETWEEN %s AND %s
                            """
                            range_params = [range_from_date, range_to_date]
                            if range_thana != "जनपद के सभी थाने":
                                q_range += " AND thana = %s"
                                range_params.append(range_thana)
                            if range_rank != "सभी पदनाम":
                                q_range += " AND rank_name = %s"
                                range_params.append(range_rank)
                            if range_duty != "सभी ड्यूटियाँ":
                                q_range += " AND duty_details LIKE %s"
                                range_params.append(f"%{range_duty}%")
                            q_range += " ORDER BY duty_date ASC, thana ASC, duty_details ASC"

                            df_range_report = pd.read_sql(q_range, conn_range, params=range_params)
                            conn_range.close()

                            if df_range_report.empty:
                                st.info("💡 चयनित तिथि रेंज व फ़िल्टर के अनुसार कोई ड्यूटी रिकॉर्ड नहीं मिला।")
                                st.session_state.live_report_df = None
                            else:
                                if 'PNO नंबर' in df_range_report.columns:
                                    df_range_report['PNO नंबर'] = df_range_report['PNO नंबर'].apply(norm_pno)
                                df_range_report.insert(0, 'क्रम सं.', range(1, len(df_range_report) + 1))
                                st.session_state.live_report_df = df_range_report
                                st.success(f"✅ कुल {len(df_range_report)} ड्यूटी रिकॉर्ड मिले (तिथि: {range_from_date.strftime('%d-%m-%Y')} से {range_to_date.strftime('%d-%m-%Y')})")
                        except Exception as e_range:
                            st.error(f"रिपोर्ट त्रुटि: {e_range}")
                            if conn_range.is_connected(): conn_range.close()

            if st.session_state.get('live_report_df') is not None:
                df_show_range = st.session_state.live_report_df
                st.dataframe(df_show_range, use_container_width=True, hide_index=True)

                import io
                excel_buffer = io.BytesIO()
                with pd.ExcelWriter(excel_buffer, engine='openpyxl') as writer:
                    df_show_range.to_excel(writer, index=False, sheet_name='ड्यूटी रिपोर्ट')
                excel_buffer.seek(0)

                st.download_button(
                    label="⬇️ Excel में डाउनलोड करें",
                    data=excel_buffer,
                    file_name=f"duty_report_{range_from_date.strftime('%Y%m%d')}_to_{range_to_date.strftime('%Y%m%d')}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                    key="hq_range_download_btn_v6"
                )

        # --- HQ Tab 6: Special Duty Grid View ---
        elif hq_selected_nav == "tab6":
            st.markdown("### ⭐ मुख्यालय विशेष ड्यूटी ग्रिड व्यू")
            sp_hq_col1, sp_hq_col2 = st.columns(2)
            with sp_hq_col1:
                hq_special_view_date = st.date_input("📅 विशेष ड्यूटी तिथि चुनें", date.today(), key="hq_special_view_date")
            with sp_hq_col2:
                hq_special_view_thana = st.selectbox("🏢 थाना फ़िल्टर", ["सभी थाने"] + THANA_LIST, key="hq_special_view_thana")

            conn_hq_special_view = get_db_connection()
            if conn_hq_special_view is not None:
                try:
                    cursor_hq_special_view = conn_hq_special_view.cursor()
                    cursor_hq_special_view.execute("SET NAMES utf8mb4;")
                    q_hq_special_view = """
                        SELECT duty_date AS 'तिथि', pno_number AS 'PNO', emp_name AS 'नाम', rank_name AS 'पदनाम',
                               thana AS 'थाना', duty_details AS 'विशेष ड्यूटी'
                        FROM duty_allocations
                        WHERE duty_date = %s
                    """
                    params_hq_special = [hq_special_view_date]
                    if hq_special_view_thana != "सभी थाने":
                        q_hq_special_view += " AND thana = %s"
                        params_hq_special.append(hq_special_view_thana)
                    df_hq_special_view = pd.read_sql(q_hq_special_view, conn_hq_special_view, params=params_hq_special)
                    cursor_hq_special_view.close()
                    conn_hq_special_view.close()

                    if not df_hq_special_view.empty:
                        def is_special_duty_row_hq(text):
                            text = str(text or "")
                            return any(special_name in text for special_name in SPECIAL_DUTY_TYPES)
                        df_hq_special_view = df_hq_special_view[df_hq_special_view['विशेष ड्यूटी'].apply(is_special_duty_row_hq)].copy()
                        # ✅ FIX: अब सभी पदनामों (आरक्षी, मुख्य आरक्षी, उप निरीक्षक आदि) की
                        # विशेष ड्यूटी सभी थानों से यहाँ दिखेगी — कोई पदनाम फ़िल्टर नहीं
                        if not df_hq_special_view.empty:
                            st.success(f"✅ कुल {len(df_hq_special_view)} विशेष ड्यूटी रिकॉर्ड मिले।")
                            st.dataframe(
                                df_hq_special_view.sort_values(by=['थाना', 'नाम'], kind='stable').reset_index(drop=True),
                                use_container_width=True, hide_index=True
                            )
                        else:
                            st.info("📌 चयनित तिथि/थाने के लिए कोई विशेष ड्यूटी रिकॉर्ड नहीं मिला।")
                    else:
                        st.info("📌 चयनित तिथि/थाने के लिए कोई विशेष ड्यूटी रिकॉर्ड नहीं मिला।")
                except Exception as ex_hq_special_view:
                    st.error(f"विशेष ड्यूटी ग्रिड त्रुटि: {ex_hq_special_view}")
                    if conn_hq_special_view.is_connected():
                        conn_hq_special_view.close()
                # --- HQ Tab 7: साप्ताहिक अवकाश (जनपद स्तर, सभी थाने) ---
        elif hq_selected_nav == "tab7":
            st.markdown("### 🗓️ जनपद बलरामपुर - साप्ताहिक अवकाश (सभी थाने)")
            st.caption(
                "ℹ️ जब भी किसी कर्मी की मैनुअल/ऑटो/विशेष ड्यूटी लगती है (अवकाश/गैर हाजिर/निलम्बित को छोड़कर), "
                "उसकी ड्यूटी-तिथि से अगले 7वें दिन को यहाँ साप्ताहिक अवकाश के रूप में दिखाया जाता है।"
            )
            hq_wo_c1, hq_wo_c2 = st.columns(2)
            with hq_wo_c1:
                hq_wo_view_date = st.date_input("📅 दिनांक चुनें (डिफ़ॉल्ट: आज)", date.today(), key="hq_wo_view_date")
            with hq_wo_c2:
                hq_wo_thana_filter = st.selectbox("🏢 थाना फ़िल्टर", ["जनपद के सभी थाने"] + THANA_LIST, key="hq_wo_thana_filter")

            conn_hq_wo = get_db_connection()
            if conn_hq_wo is not None:
                try:
                    cursor_hq_wo = conn_hq_wo.cursor()
                    q_hq_wo_today = (
                        "SELECT thana_name, emp_name, pno_number, mobile_number, rank_name, duty_point, weekly_off_date "
                        "FROM weekly_off_tracking WHERE weekly_off_date = %s "
                        "AND rank_name NOT IN ('होमगार्ड', 'होमगार्ड(महिला)', 'पी0आर0डी0', 'पी0आर0डी0(महिला)')"
                    )
                    q_hq_wo_params = [hq_wo_view_date]
                    if hq_wo_thana_filter != "जनपद के सभी थाने":
                        q_hq_wo_today += " AND thana_name = %s"
                        q_hq_wo_params.append(hq_wo_thana_filter)
                    q_hq_wo_today += " ORDER BY thana_name, emp_name"
                    df_hq_wo_today = pd.read_sql(q_hq_wo_today, conn_hq_wo, params=q_hq_wo_params)
                    cursor_hq_wo.close()
                    conn_hq_wo.close()

                    st.markdown(f"""
                        <div style="background: linear-gradient(90deg, #C2186B 0%, #FF4FA3 100%); color:#fff;
                                    padding:10px 16px; border-radius:8px; font-weight:bold; font-size:16px;
                                    text-align:center; margin-bottom:10px;">
                            🗓️ दिनांक {hq_wo_view_date.strftime('%d-%m-%Y')} को साप्ताहिक अवकाश (कुल: {len(df_hq_wo_today)})
                        </div>
                    """, unsafe_allow_html=True)

                    if not df_hq_wo_today.empty:
                        df_hq_wo_display = pd.DataFrame({
                            "थाना": df_hq_wo_today['thana_name'],
                            "कर्मी का नाम": df_hq_wo_today['emp_name'],
                            "पदनाम": df_hq_wo_today['rank_name'],
                            "PNO": df_hq_wo_today['pno_number'].apply(norm_pno),
                            "मोबाइल नंबर": df_hq_wo_today['mobile_number'].fillna("N/A"),
                            "ड्यूटी प्वाइंट": df_hq_wo_today['duty_point'].apply(strip_duty_datetime_range),
                            "साप्ताहिक अवकाश दिनांक": df_hq_wo_today['weekly_off_date'].apply(lambda d: d.strftime('%d-%m-%Y'))
                        })
                        df_hq_wo_display.insert(0, 'क्रम सं.', range(1, len(df_hq_wo_display) + 1))
                        # ✅ FIX: पहले यहाँ 'क्रम सं.' कॉलम 2 बार जुड़ रहा था और
                        # st.dataframe() भी 2 बार (एक प्लेन + एक रंगीन) कॉल हो रहा था —
                        # जिससे सूची दो बार दिखती थी और नंबरिंग भी गड़बड़ हो जाती थी।
                        # अब सिर्फ नीचे वाली रंगीन (हाइलाइटेड) टेबल ही एक बार दिखेगी।
                        # ✅ नई सुविधा: "साप्ताहिक अवकाश दिनांक" कॉलम को हरे रंग में हाइलाइट
                        # करना — ताकि उस ख़ास तारीख़ पर तुरंत ध्यान जाए (थाना Tab8 जैसा ही)।
                        def _highlight_hq_wo_date_col(df_wo_style):
                            styles = pd.DataFrame('', index=df_wo_style.index, columns=df_wo_style.columns)
                            if 'साप्ताहिक अवकाश दिनांक' in df_wo_style.columns:
                                styles['साप्ताहिक अवकाश दिनांक'] = 'background-color:#A5D6A7; font-weight:bold; color:#1B5E20;'
                            return styles
                        styled_hq_wo_today = df_hq_wo_display.style.apply(_highlight_hq_wo_date_col, axis=None)
                        try:
                            styled_hq_wo_today = styled_hq_wo_today.hide(axis="index")
                        except Exception:
                            try:
                                styled_hq_wo_today = styled_hq_wo_today.hide_index()
                            except Exception:
                                pass
                        st.dataframe(styled_hq_wo_today, use_container_width=True)
                    else:
                        st.info("ℹ️ इस दिनांक को किसी भी थाने में साप्ताहिक अवकाश निर्धारित नहीं है।")
                except Exception as e_hq_wo:
                    st.error(f"साप्ताहिक अवकाश लोड त्रुटि: {e_hq_wo}")
                    if conn_hq_wo.is_connected():
                        conn_hq_wo.close()
                        # --- HQ Tab 8: यूज़र लॉगिन/पासवर्ड प्रबंधन (बलरामपुर के थानों को छोड़कर) ---
        elif hq_selected_nav == "tab8":
            st.markdown("### 🔑 यूज़र लॉगिन/पासवर्ड प्रबंधन")
            st.info(
                "ℹ️ यहाँ बलरामपुर जनपद के थानों को छोड़कर बाकी सभी (नए जनपद के थाना/सर्किल/जनपद-HQ/"
                "परिक्षेत्र/जोन) यूज़र दिखेंगे। असली पासवर्ड कहीं भी सेव नहीं होता — यहाँ से सिर्फ "
                "नया अस्थायी पासवर्ड जनरेट किया जा सकता है, जो अगली बार लॉगिन करते ही यूज़र को खुद "
                "बदलना होगा (जैसा 'पहली बार लॉगिन' पर होता है)।"
            )

            conn_pu = get_db_connection()
            df_portal_users = pd.DataFrame()
            if conn_pu is not None:
                try:
                    q_portal_users = """
                        SELECT pu.id, pu.username, pu.role, pu.must_change_password,
                               pu.last_password_change,
                               t.thana_name, dt.district_name AS thana_district,
                               c.circle_name, d.district_name AS hq_district,
                               r.range_name, z.zone_name
                        FROM portal_users pu
                        LEFT JOIN thanas t ON pu.thana_id = t.id
                        LEFT JOIN districts dt ON t.district_id = dt.id
                        LEFT JOIN circles c ON pu.circle_id = c.id
                        LEFT JOIN districts d ON pu.district_id = d.id
                        LEFT JOIN ranges r ON pu.range_id = r.id
                        LEFT JOIN zones z ON pu.zone_id = z.id
                        WHERE NOT (pu.role = 'thana' AND dt.district_name = 'बलरामपुर')
                        ORDER BY pu.role, pu.username
                    """
                    df_portal_users = pd.read_sql(q_portal_users, conn_pu)
                    conn_pu.close()
                except Exception as e_pu:
                    st.error(f"यूज़र सूची लोड त्रुटि: {e_pu}")
                    if conn_pu.is_connected():
                        conn_pu.close()

            if df_portal_users.empty:
                st.info("💡 फ़िलहाल दिखाने योग्य कोई यूज़र नहीं मिला।")
            else:
                def _scope_label(row):
                    if row['role'] == 'thana':
                        return f"थाना: {row['thana_name']} ({row['thana_district']})"
                    elif row['role'] == 'circle':
                        return f"सर्किल: {row['circle_name']}"
                    elif row['role'] == 'district_hq':
                        return f"जनपद HQ: {row['hq_district']}"
                    elif row['role'] == 'range_hq':
                        return f"परिक्षेत्र: {row['range_name']}"
                    elif row['role'] == 'zone_hq':
                        return f"जोन: {row['zone_name']}"
                    return "—"

                df_portal_users['दायरा'] = df_portal_users.apply(_scope_label, axis=1)
                df_portal_users['पासवर्ड स्थिति'] = df_portal_users['must_change_password'].apply(
                    lambda v: "⚠️ पहली बार — अभी नहीं बदला" if v else "✅ यूज़र द्वारा सेट किया गया"
                )
                df_display_pu = df_portal_users[
                    ['username', 'role', 'दायरा', 'पासवर्ड स्थिति', 'last_password_change']
                ].rename(columns={
                    'username': 'यूज़रनेम', 'role': 'भूमिका', 'last_password_change': 'अंतिम परिवर्तन समय'
                })
                df_display_pu.insert(0, 'क्रम सं.', range(1, len(df_display_pu) + 1))
                st.success(f"✅ कुल {len(df_display_pu)} यूज़र मिले।")
                st.dataframe(df_display_pu, use_container_width=True, hide_index=True)

                st.markdown("---")
                st.markdown("#### 🔄 किसी यूज़र का पासवर्ड रीसेट करें")
                pu_options_map = {
                    f"{row['username']} — {row['दायरा']}": row['id']
                    for _, row in df_portal_users.iterrows()
                }
                pu_selected_label = st.selectbox(
                    "यूज़र चुनें", ["-- चयन करें --"] + list(pu_options_map.keys()),
                    key="hq_pu_reset_select_v1"
                )
                if pu_selected_label != "-- चयन करें --":
                    if st.button("🔑 नया अस्थायी पासवर्ड जनरेट करें", type="primary", use_container_width=True, key="hq_pu_reset_btn_v1"):
                        target_user_id = pu_options_map[pu_selected_label]
                        temp_password = secrets.token_hex(4)  # 8 अंकों/अक्षरों का अस्थायी पासवर्ड
                        conn_reset = get_db_connection()
                        if conn_reset is not None:
                            try:
                                cursor_reset = conn_reset.cursor()
                                new_hash = bcrypt.hashpw(temp_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
                                cursor_reset.execute("""
                                    UPDATE portal_users
                                    SET password_hash = %s, must_change_password = TRUE, last_password_change = NOW()
                                    WHERE id = %s
                                """, (new_hash, target_user_id))
                                conn_reset.commit()
                                cursor_reset.close()
                                conn_reset.close()
                                st.success(
                                    f"🎉 '{pu_selected_label}' के लिए नया अस्थायी पासवर्ड बन गया: "
                                    f"**`{temp_password}`**"
                                )
                                st.warning(
                                    "⚠️ यह पासवर्ड अभी नोट कर लें — दोबारा नहीं दिखेगा। यूज़र इसी पासवर्ड से "
                                    "लॉगिन करके अगली बार अपना नया पासवर्ड खुद सेट कर सकेगा।"
                                )
                            except Exception as e_reset:
                                st.error(f"पासवर्ड रीसेट त्रुटि: {e_reset}")
                                if conn_reset.is_connected():
                                    conn_reset.close()

       # --- HQ Tab 5: ड्यूटी संशोधन / निरस्तीकरण / प्रतिस्थान अनुरोध प्रबन्धन ---
        elif hq_selected_nav == "tab5":
            st.markdown("### 📜 ड्यूटी संशोधन / निरस्तीकरण / प्रतिस्थापन अनुरोध इतिहास")
            st.caption(
                "ℹ️ अब सभी अनुरोधों की स्वीकृति/अस्वीकृति सम्बंधित थाना स्तर से ही होती है। "
                "यहाँ से आप सिर्फ तिथि रेंज के अनुसार अनुरोधों का इतिहास देख व डाउनलोड कर सकते हैं।"
            )

            hc1, hc2, hc3 = st.columns(3)
            with hc1:
                hist_from = st.date_input("तिथि (From)", date.today(), key="dm_hist_from_v1")
            with hc2:
                hist_to = st.date_input("तिथि (To)", date.today(), key="dm_hist_to_v1")
            with hc3:
                hist_thana = st.selectbox("थाना फ़िल्टर", ["जनपद के सभी थाने"] + THANA_LIST, key="dm_hist_thana_v1")

            hist_status = st.selectbox("स्थिति फ़िल्टर", ["सभी", "लंबित", "स्वीकृत", "अस्वीकृत"], key="dm_hist_status_v1")

            if st.button("🔍 इतिहास खोजें", type="primary", use_container_width=True, key="dm_hist_search_v1"):
                if hist_from > hist_to:
                    st.error("❌ 'From' दिनांक 'To' दिनांक से बाद की नहीं हो सकती!")
                else:
                    conn_hist = get_db_connection()
                    if conn_hist is not None:
                        try:
                            q_hist = """
                                SELECT requested_at AS 'भेजा गया समय', duty_date AS 'ड्यूटी तिथि', thana AS 'थाना',
                                       pno_number AS 'PNO', emp_name AS 'कर्मी', rank_name AS 'पदनाम',
                                       duty_source AS 'ड्यूटी स्रोत', request_type AS 'अनुरोध प्रकार',
                                       old_duty_details AS 'पूर्व ड्यूटी', new_duty_details AS 'नई ड्यूटी',
                                       replacement_name AS 'प्रतिस्थापन कर्मी', reason AS 'कारण',
                                       status AS 'स्थिति', reviewed_at AS 'समीक्षा समय',
                                       reviewed_by AS 'समीक्षक', admin_remark AS 'टिप्पणी'
                                FROM duty_modification_requests
                                WHERE duty_date BETWEEN %s AND %s
                            """
                            hist_params = [hist_from, hist_to]
                            if hist_thana != "जनपद के सभी थाने":
                                q_hist += " AND thana = %s"
                                hist_params.append(hist_thana)
                            if hist_status != "सभी":
                                q_hist += " AND status = %s"
                                hist_params.append(hist_status)
                            q_hist += " ORDER BY requested_at DESC"

                            df_hist = pd.read_sql(q_hist, conn_hist, params=hist_params)
                            conn_hist.close()

                            if df_hist.empty:
                                st.info("💡 चयनित फ़िल्टर के अनुसार कोई अनुरोध रिकॉर्ड नहीं मिला।")
                            else:
                                st.success(f"✅ कुल {len(df_hist)} अनुरोध रिकॉर्ड मिले।")
                                st.dataframe(df_hist, use_container_width=True, hide_index=True)

                                import io
                                hist_excel_buffer = io.BytesIO()
                                with pd.ExcelWriter(hist_excel_buffer, engine='openpyxl') as writer:
                                    df_hist.to_excel(writer, index=False, sheet_name='संशोधन अनुरोध इतिहास')
                                hist_excel_buffer.seek(0)

                                st.download_button(
                                    label="⬇️ Excel में डाउनलोड करें",
                                    data=hist_excel_buffer,
                                    file_name=f"duty_modification_history_{hist_from.strftime('%Y%m%d')}_to_{hist_to.strftime('%Y%m%d')}.xlsx",
                                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                    use_container_width=True,
                                    key="dm_hist_download_btn_v1"
                                )
                        except Exception as e_hist:
                            st.error(f"इतिहास खोज त्रुटि: {e_hist}")
                            if conn_hist.is_connected(): conn_hist.close()

        # =========================================================================
    # ✅ नई सुविधा: जनपद HQ / परिक्षेत्र / जोन — तीनों अब एक ही टैब-आधारित
    # व्यू-ओनली डैशबोर्ड (4 टैब: लाइव ट्रैकर, कर्मी खोज, रिपोर्ट, साप्ताहिक अवकाश)।
    # दायरा (scope) role के अनुसार अपने-आप सीमित होता है — जनपद: सिर्फ अपने
    # थाने, परिक्षेत्र: अपने जनपदों के थाने (+ वैकल्पिक जनपद-फ़िल्टर), जोन: पूरे
    # जोन के थाने (+ वैकल्पिक परिक्षेत्र/जनपद-फ़िल्टर)।
    # =========================================================================
    elif st.session_state.get("hierarchy_role") in ("district_hq", "range_hq", "zone_hq"):
        h_role = st.session_state.hierarchy_role
        h_scope_name = st.session_state.hierarchy_scope_name
        h_role_label = {
            "district_hq": "🏢 जनपद HQ (व्यू-ओनली)",
            "range_hq": "🧭 परिक्षेत्र कार्यालय (व्यू-ओनली)",
            "zone_hq": "🌐 जोन कार्यालय (व्यू-ओनली)"
        }[h_role]
        st.markdown(f"<h2 style='color:#002147; margin-top:0;'>{h_role_label} — {h_scope_name}</h2>", unsafe_allow_html=True)
        st.info("ℹ️ यह सिर्फ देखने (व्यू-ओनली) के लिए है — यहाँ से कोई ड्यूटी लगाई/बदली/डिलीट नहीं की जा सकती।")

        if h_role == "district_hq":
            scope_thana_list = get_thanas_for_district_hq(h_scope_name)
        elif h_role == "range_hq":
            scope_thana_list = get_thanas_for_range_hq(h_scope_name)
        else:
            scope_thana_list = get_thanas_for_zone_hq(h_scope_name)

        scope_thana_list_filtered = scope_thana_list
        if h_role == "zone_hq":
            zone_ranges_info = get_ranges_for_zone(h_scope_name)
            sel_range = st.selectbox(
                "🧭 परिक्षेत्र चुनें (वैकल्पिक)",
                ["समस्त परिक्षेत्र"] + [r["range_name"] for r in zone_ranges_info],
                key="hier_tab_range_sel"
            )
            if sel_range != "समस्त परिक्षेत्र":
                if not is_range_functional(sel_range):
                    st.error(f"⚠️ '{sel_range}' हेतु डेटा-स्ट्रक्चर तैयार नहीं है।")
                    scope_thana_list_filtered = []
                else:
                    sel_district_in_range = st.selectbox(
                        "🗺️ जनपद चुनें (वैकल्पिक)",
                        ["समस्त जनपद"] + get_districts_for_range(sel_range),
                        key="hier_tab_dist_in_range_sel"
                    )
                    scope_thana_list_filtered = (
                        get_thanas_for_range_hq(sel_range) if sel_district_in_range == "समस्त जनपद"
                        else get_thanas_for_district_hq(sel_district_in_range)
                    )
        elif h_role == "range_hq":
            sel_district = st.selectbox(
                "🗺️ जनपद चुनें (वैकल्पिक)",
                ["समस्त जनपद"] + get_districts_for_range(h_scope_name),
                key="hier_tab_dist_sel"
            )
            if sel_district != "समस्त जनपद":
                scope_thana_list_filtered = get_thanas_for_district_hq(sel_district)

        if not scope_thana_list_filtered:
            st.warning("⚠️ इस दायरे/चयन में अभी कोई थाना नहीं मिला।")
        else:
            st.markdown(f"""
                <div class="available-counter">
                    📊 इस चयन में कुल थाने: <span>{len(scope_thana_list_filtered)}</span>
                </div>
            """, unsafe_allow_html=True)

            hier_tab1, hier_tab2, hier_tab3, hier_tab4 = st.tabs([
                "📊 लाइव ड्यूटी ट्रैकर", "👮 कर्मी मास्टर खोज", "📅 रिपोर्ट", "🗓️ साप्ताहिक अवकाश"
            ])

                        # ---- टैब 1: लाइव ड्यूटी ट्रैकर (थाना-स्तर जैसा विस्तृत, सब-टैब सहित) ----
            with hier_tab1:
                render_hierarchy_hq_style_tracker(
                    scope_label=h_scope_name, thana_list=scope_thana_list_filtered,
                    key_prefix=f"hier_tab1_{h_role}"
                )

                        # ---- टैब 2: कर्मी मास्टर खोज (सम्पूर्ण जोन के समस्त जनपद/थानों में — दायरे से सीमित नहीं) ----
            with hier_tab2:
                st.caption("ℹ️ यह खोज जोन के सभी जनपदों/थानों में होती है — चाहे आप जनपद, परिक्षेत्र या जोन किसी भी स्तर से लॉगिन हों।")
                hs_c1, hs_c2 = st.columns(2)
                with hs_c1:
                    hs_pno = st.text_input("🔍 PNO से खोजें", "", key="hier_tab2_pno").strip()
                with hs_c2:
                    hs_name = st.text_input("🔍 नाम से खोजें", "", key="hier_tab2_name").strip()

                if st.button("🔍 खोजें", type="primary", use_container_width=True, key="hier_tab2_btn"):
                    if not hs_pno and not hs_name:
                        st.warning("⚠️ कृपया PNO या नाम में से कम से कम एक भरें।")
                    else:
                        conn_hs = get_db_connection()
                        if conn_hs is not None:
                            try:
                                q_hs = """
                                    SELECT e.pno_number AS 'PNO', e.emp_name AS 'नाम', e.designation AS 'पदनाम',
                                           e.Thana AS 'थाना', d.district_name AS 'जनपद', e.mobile_number AS 'मोबाइल नंबर'
                                    FROM employees e
                                    LEFT JOIN thanas t ON t.thana_name = e.Thana
                                    LEFT JOIN districts d ON t.district_id = d.id
                                    WHERE 1=1
                                """
                                hs_params = []
                                if hs_pno:
                                    q_hs += " AND e.pno_number LIKE %s"
                                    hs_params.append(f"%{hs_pno}%")
                                if hs_name:
                                    q_hs += " AND e.emp_name LIKE %s"
                                    hs_params.append(f"%{hs_name}%")
                                q_hs += " ORDER BY d.district_name, e.Thana, e.emp_name"
                                df_hs = pd.read_sql(q_hs, conn_hs, params=hs_params)
                                conn_hs.close()
                                if df_hs.empty:
                                    st.warning("⚠️ खोज शर्त के अनुसार कोई कर्मी नहीं मिला।")
                                else:
                                    df_hs['मोबाइल नंबर'] = df_hs['मोबाइल नंबर'].fillna("N/A")
                                    df_hs.insert(0, 'क्रम सं.', range(1, len(df_hs) + 1))
                                    st.success(f"✅ कुल {len(df_hs)} कर्मी मिले।")
                                    st.dataframe(df_hs.reset_index(drop=True), use_container_width=True, hide_index=True)
                            except Exception as e_hs:
                                st.error(f"कर्मी खोज त्रुटि: {e_hs}")
                                if conn_hs.is_connected():
                                    conn_hs.close()

            # ---- टैब 3: रिपोर्ट (दिनांक रेंज) ----
            with hier_tab3:
                hr_c1, hr_c2, hr_c3 = st.columns(3)
                with hr_c1:
                    hr_from = st.date_input("तिथि (From)", date.today(), key="hier_tab3_from")
                with hr_c2:
                    hr_to = st.date_input("तिथि (To)", date.today(), key="hier_tab3_to")
                with hr_c3:
                    hr_thana = st.selectbox(
                        "थाना फ़िल्टर", ["इस दायरे के सभी थाने"] + scope_thana_list_filtered, key="hier_tab3_thana"
                    )

                if st.button("🔍 रिपोर्ट निकालें", type="primary", use_container_width=True, key="hier_tab3_btn"):
                    if hr_from > hr_to:
                        st.error("❌ 'From' दिनांक 'To' दिनांक से बाद की नहीं हो सकती!")
                    else:
                        conn_hr = get_db_connection()
                        if conn_hr is not None:
                            try:
                                target_thanas_hr = scope_thana_list_filtered if hr_thana == "इस दायरे के सभी थाने" else [hr_thana]
                                fmt_hr = ','.join(['%s'] * len(target_thanas_hr))
                                q_hr = f"""
                                    SELECT duty_date AS 'दिनांक', pno_number AS 'PNO नंबर',
                                           emp_name AS 'कर्मी का नाम', rank_name AS 'पदनाम',
                                           thana AS 'थाना', duty_details AS 'ड्यूटी विवरण'
                                    FROM duty_allocations
                                    WHERE duty_date BETWEEN %s AND %s AND thana IN ({fmt_hr})
                                    ORDER BY duty_date ASC, thana ASC
                                """
                                df_hr = pd.read_sql(q_hr, conn_hr, params=[hr_from, hr_to] + target_thanas_hr)
                                conn_hr.close()
                                if df_hr.empty:
                                    st.info("💡 चयनित फ़िल्टर के अनुसार कोई ड्यूटी रिकॉर्ड नहीं मिला।")
                                    st.session_state.hier_report_df = None
                                else:
                                    df_hr['PNO नंबर'] = df_hr['PNO नंबर'].apply(norm_pno)
                                    df_hr.insert(0, 'क्रम सं.', range(1, len(df_hr) + 1))
                                    st.session_state.hier_report_df = df_hr
                                    st.success(f"✅ कुल {len(df_hr)} ड्यूटी रिकॉर्ड मिले।")
                            except Exception as e_hr:
                                st.error(f"रिपोर्ट त्रुटि: {e_hr}")
                                if conn_hr.is_connected():
                                    conn_hr.close()

                if st.session_state.get('hier_report_df') is not None:
                    df_hr_show = st.session_state.hier_report_df
                    st.dataframe(df_hr_show, use_container_width=True, hide_index=True)
                    import io as _io_hier_rep
                    hr_buf = _io_hier_rep.BytesIO()
                    with pd.ExcelWriter(hr_buf, engine='openpyxl') as writer:
                        df_hr_show.to_excel(writer, index=False, sheet_name='ड्यूटी रिपोर्ट')
                    hr_buf.seek(0)
                    st.download_button(
                        label="⬇️ Excel में डाउनलोड करें", data=hr_buf,
                        file_name=f"{h_scope_name}_duty_report.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        use_container_width=True, key="hier_tab3_download"
                    )

            # ---- टैब 4: साप्ताहिक अवकाश ----
            with hier_tab4:
                hw_view_date = st.date_input("📅 दिनांक चुनें (डिफ़ॉल्ट: आज)", date.today(), key="hier_tab4_date")
                conn_hw = get_db_connection()
                if conn_hw is not None:
                    try:
                        fmt_hw = ','.join(['%s'] * len(scope_thana_list_filtered))
                        q_hw = f"""
                            SELECT thana_name, emp_name, pno_number, mobile_number, rank_name, duty_point, weekly_off_date
                            FROM weekly_off_tracking
                            WHERE thana_name IN ({fmt_hw}) AND weekly_off_date = %s
                            ORDER BY thana_name, emp_name
                        """
                        df_hw = pd.read_sql(q_hw, conn_hw, params=scope_thana_list_filtered + [hw_view_date])
                        conn_hw.close()
                        if not df_hw.empty:
                            df_hw_disp = pd.DataFrame({
                                "थाना": df_hw['thana_name'],
                                "कर्मी का नाम": df_hw['emp_name'],
                                "पदनाम": df_hw['rank_name'],
                                "PNO": df_hw['pno_number'].apply(norm_pno),
                                "मोबाइल नंबर": df_hw['mobile_number'].fillna("N/A"),
                                "ड्यूटी प्वाइंट": df_hw['duty_point'].apply(strip_duty_datetime_range),
                                "साप्ताहिक अवकाश दिनांक": df_hw['weekly_off_date'].apply(lambda d: d.strftime('%d-%m-%Y'))
                            })
                            df_hw_disp.insert(0, 'क्रम सं.', range(1, len(df_hw_disp) + 1))
                            st.success(f"✅ कुल {len(df_hw_disp)} कर्मी।")
                            st.dataframe(df_hw_disp, use_container_width=True, hide_index=True)
                        else:
                            st.info("ℹ️ इस दिनांक को इस दायरे में साप्ताहिक अवकाश निर्धारित नहीं है।")
                    except Exception as e_hw:
                        st.error(f"साप्ताहिक अवकाश लोड त्रुटि: {e_hw}")
                        if conn_hw.is_connected():
                            conn_hw.close()
    # =========================================================================
    # ✅ नई सुविधा: CIRCLE (सर्किल) USER VIEW — सिर्फ अपने सर्किल के थानों का
    # लाइव ड्यूटी ट्रैकर दिखेगा (HQ Tab1 जैसा, पर सिर्फ सर्किल तक सीमित)
    # =========================================================================
    elif st.session_state.user_role in CIRCLE_MAPPING:
        assigned_circle = CIRCLE_MAPPING.get(st.session_state.user_role, "अज्ञात सर्किल")
        circle_thana_list = CIRCLE_THANA_MAP.get(assigned_circle, [])
        st.markdown(f"<h2 style='color:#002147; margin-top:0;'>🧭 सर्किल कार्यालय - {assigned_circle}</h2>", unsafe_allow_html=True)
        st.caption(f"इस सर्किल के अंतर्गत थाने: {', '.join(circle_thana_list) if circle_thana_list else 'कोई थाना मैप नहीं है'}")

        cc1, cc2, cc3 = st.columns(3)
        with cc1:
            circle_track_date = st.date_input("ऑडिट दिनांक", date.today(), key="circle_track_date_v1")
        with cc2:
            circle_track_thana = st.selectbox("थाना फ़िल्टर", ["सर्किल के सभी थाने"] + circle_thana_list, key="circle_track_thana_v1")
        with cc3:
            circle_track_duty = st.selectbox("ड्यूटी संवर्ग फ़िल्टर", ["सभी ड्यूटियाँ"] + DUTY_TYPES, key="circle_track_duty_v1")

        # ✅ नई सुविधा: सर्किल का आज का ड्यूटी सारांश — ड्यूटी में लगे कर्मी + शेष बचे कर्मी (साथ-साथ)
        # (ऊपर चुने गए थाना फ़िल्टर के अनुसार — "सर्किल के सभी थाने" या कोई एक थाना)
        circle_summary_view_date = st.date_input("📅 सारांश हेतु दिनांक चुनें (डिफ़ॉल्ट: आज)", date.today(), key="circle_summary_view_date")

        df_c_all = pd.DataFrame()
        df_c_rem_available = pd.DataFrame()
        df_c_crosstab = None
        df_c_remaining_summary = pd.DataFrame([{'क्र0सं0': 1, 'कुल शेष कर्मी': 0}])
        try:
            summary_thana_list_circle = circle_thana_list if circle_track_thana == "सर्किल के सभी थाने" else [circle_track_thana]
            if summary_thana_list_circle:
                conn_c_summary = get_db_connection()
                if conn_c_summary is not None:
                    cursor_c_summary = conn_c_summary.cursor()
                    cursor_c_summary.execute("SET NAMES utf8mb4;")
                    format_strings_cs = ','.join(['%s'] * len(summary_thana_list_circle))
                    cursor_c_summary.execute("SELECT LOWER(TRIM(point_name)) FROM thana_duty_points")
                    c_summary_custom_pts = set([r[0] for r in cursor_c_summary.fetchall()])

                    cursor_c_summary.execute(
                        f"SELECT pno_number, emp_name, designation, Thana FROM employees WHERE Thana IN ({format_strings_cs})",
                        summary_thana_list_circle
                    )
                    df_c_rem_emp = pd.DataFrame(
                        cursor_c_summary.fetchall(), columns=['pno_number', 'emp_name', 'designation', 'Thana']
                    )
                    df_c_rem_emp['pno_clean'] = df_c_rem_emp['pno_number'].apply(norm_pno)

                    # ✅ FIX: पहले सर्किल-स्तर पर अपना अलग, पुराना inline busy-check लॉजिक
                    # था (थाना/HQ से मेल न खाने वाला) — अब पूरे पोर्टल जैसे ही साझा
                    # get_busy_employee_map() फंक्शन से — हर स्तर पर बिल्कुल एक जैसा,
                    # सुसंगत (consistent) नतीजा मिलेगा।
                    c_busy_pnos_rem, c_busy_details_rem, _ = get_busy_employee_map(
                        summary_thana_list_circle, circle_summary_view_date, conn=conn_c_summary
                    )
                    conn_c_summary.close()

                    df_c_all = df_c_rem_emp[df_c_rem_emp['pno_clean'].isin(c_busy_pnos_rem)].copy()
                    df_c_all['duty_details'] = df_c_all['pno_clean'].map(c_busy_details_rem)
                    df_c_all = df_c_all.rename(columns={'designation': 'rank_name', 'Thana': 'thana'})[
                        ['emp_name', 'pno_number', 'rank_name', 'duty_details', 'thana']
                    ]

                    df_c_rem_available = df_c_rem_emp[~df_c_rem_emp['pno_clean'].isin(c_busy_pnos_rem)]
                    if not df_c_rem_available.empty:
                        c_rem_row = {'क्र0सं0': 1}
                        c_rem_row.update(df_c_rem_available['designation'].value_counts().to_dict())
                        c_rem_row['कुल शेष कर्मी'] = df_c_rem_available.shape[0]
                        df_c_remaining_summary = pd.DataFrame([c_rem_row])

                    summary_label_circle = "सर्किल के समस्त थानों का" if circle_track_thana == "सर्किल के सभी थाने" else f"{circle_track_thana} का"
                    if not df_c_all.empty:
                        c_summary_keywords = ["veer", "vinay", "chauraha", "वीर", "विनय", "चौराहा"]
                        df_c_all['श्रेणी'] = df_c_all['duty_details'].apply(
                            lambda x: categorize_duty_detail(x, c_summary_custom_pts, c_summary_keywords)
                        )
                        df_c_crosstab = pd.crosstab(
                            df_c_all['श्रेणी'], df_c_all['rank_name'],
                            margins=True, margins_name='कुल'
                        )

                    render_unified_duty_summary_table(
                        header_title=f"📊 {assigned_circle} — ड्यूटी सारांश दिनांक {circle_summary_view_date.strftime('%d-%m-%Y')}",
                        df_busy=df_c_all, rank_col_busy='rank_name',
                        df_all_emp=df_c_rem_emp, rank_col_emp='designation',
                        df_available_emp=df_c_rem_available, rank_col_avail='designation'
                    )
        except Exception:
            pass

        # ✅ नई सुविधा: पदवार नाम-सूची (ड्रॉपडाउन से) + Excel डाउनलोड
        st.markdown("#### 🔍 पदवार कर्मी-नाम विवरण")
        c_drill_col1, c_drill_col2 = st.columns(2)
        with c_drill_col1:
            st.markdown("**🔵 ड्यूटी में लगे कर्मी — पद चुनें**")
            c_busy_ranks = sorted(df_c_all['rank_name'].unique().tolist()) if not df_c_all.empty else []
            if c_busy_ranks:
                c_selected_busy_rank = st.selectbox(
                    "पद", ["-- पद चुनें --"] + c_busy_ranks, key="circle_summary_busy_rank_select"
                )
                if c_selected_busy_rank != "-- पद चुनें --":
                    df_names_busy_c = df_c_all[df_c_all['rank_name'] == c_selected_busy_rank][['emp_name', 'thana']].reset_index(drop=True)
                    df_names_busy_c.columns = ['नाम', 'थाना']
                    df_names_busy_c.insert(0, 'क्रम सं.', range(1, len(df_names_busy_c) + 1))
                    st.success(f"✅ कुल {len(df_names_busy_c)} कर्मी:")
                    st.dataframe(df_names_busy_c, hide_index=True, use_container_width=True)
            else:
                st.caption("इस दिनांक को कोई ड्यूटी दर्ज नहीं है।")
        with c_drill_col2:
            st.markdown("**🟢 शेष/उपलब्ध कर्मी — पद चुनें**")
            c_avail_ranks = sorted(df_c_rem_available['designation'].unique().tolist()) if not df_c_rem_available.empty else []
            if c_avail_ranks:
                c_selected_avail_rank = st.selectbox(
                    "पद", ["-- पद चुनें --"] + c_avail_ranks, key="circle_summary_avail_rank_select"
                )
                if c_selected_avail_rank != "-- पद चुनें --":
                    df_avail_display_c = df_c_rem_available[
                        df_c_rem_available['designation'] == c_selected_avail_rank
                    ][['emp_name', 'pno_clean']].reset_index(drop=True)
                    df_avail_display_c.columns = ['नाम', 'PNO']
                    df_avail_display_c.insert(0, 'क्रम सं.', range(1, len(df_avail_display_c) + 1))
                    st.success(f"✅ कुल {len(df_avail_display_c)} कर्मी:")
                    st.dataframe(df_avail_display_c, hide_index=True, use_container_width=True)
            else:
                st.caption("इस दिनांक को कोई कर्मी शेष नहीं है।")

        # ✅ नई सुविधा: समरी Excel डाउनलोड
        try:
            import io as _io_c_summary
            c_summary_excel_buf = _io_c_summary.BytesIO()
            with pd.ExcelWriter(c_summary_excel_buf, engine='openpyxl') as writer:
                if df_c_crosstab is not None:
                    df_c_crosstab.to_excel(writer, sheet_name='ड्यूटी में लगे (पदवार)')
                df_c_remaining_summary.to_excel(writer, sheet_name='शेष उपलब्ध (पदवार)', index=False)
            c_summary_excel_buf.seek(0)
            st.download_button(
                label="⬇️ समरी Excel में डाउनलोड करें",
                data=c_summary_excel_buf,
                file_name=f"duty_summary_{assigned_circle}_{circle_summary_view_date.strftime('%Y%m%d')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
                key="circle_summary_download_btn"
            )
        except Exception:
            pass

        st.markdown("---")
        if st.button("🔍 **लाइव ड्यूटी चेक करें**", type="primary", use_container_width=True, key="circle_refresh_btn_v1"):
            if not circle_thana_list:
                st.info("💡 इस सर्किल में कोई थाना मैप नहीं है।")
            else:
                conn_c = get_db_connection()
                if conn_c is not None:
                    try:
                        cursor_c = conn_c.cursor()
                        cursor_c.execute("SET NAMES utf8mb4;")

                        target_thana_filter_list = circle_thana_list if circle_track_thana == "सर्किल के सभी थाने" else [circle_track_thana]
                        format_strings_c = ','.join(['%s'] * len(target_thana_filter_list))

                        q_alloc_c = f"""
                            SELECT duty_date AS 'दिनांक', pno_number AS 'PNO नंबर',
                                   emp_name AS 'कर्मचारी का नाम', rank_name AS 'पदनाम',
                                   thana AS 'थाना/शाखा', duty_details AS 'आवंटित ड्यूटी विवरण',
                                   leave_from AS 'अवकाश प्रारम्भ', leave_to AS 'अवकाश समाप्ति'
                            FROM duty_allocations
                            WHERE duty_date = %s AND thana IN ({format_strings_c})
                        """
                        alloc_params_c = [circle_track_date] + target_thana_filter_list
                        if circle_track_duty != "सभी ड्यूटियाँ":
                            q_alloc_c += " AND duty_details LIKE %s"
                            alloc_params_c.append(f"%{circle_track_duty}%")

                        df_live_duty_c = pd.read_sql(q_alloc_c, conn_c, params=alloc_params_c)
                        if 'PNO नंबर' in df_live_duty_c.columns:
                            df_live_duty_c['PNO नंबर'] = df_live_duty_c['PNO नंबर'].fillna(0).astype('Int64').astype(str).replace('<NA>', '').replace('0', '')

                        thana_custom_sets_c = set()
                        try:
                            cursor_chk_c = conn_c.cursor()
                            cursor_chk_c.execute("SELECT LOWER(TRIM(point_name)) FROM thana_duty_points")
                            thana_custom_sets_c = set([row[0] for row in cursor_chk_c.fetchall()])
                            cursor_chk_c.close()
                        except Exception:
                            pass

                        common_keywords_c = ["veer", "vinay", "chauraha", "वीर", "विनय", "चौराहा"]
                        formatted_date_str_c = circle_track_date.strftime('%d-%m-%Y')
                        display_thana_name_c = "सर्किल के समस्त थानों का संयुक्त" if circle_track_thana == "सर्किल के सभी थाने" else f" {circle_track_thana}"

                        if df_live_duty_c.empty:
                            st.info("💡 चयनित फ़िल्टर और तिथि के अनुसार कोई ड्यूटी नहीं मिली।")
                        else:
                            df_live_duty_c['__श्रेणी__'] = df_live_duty_c['आवंटित ड्यूटी विवरण'].apply(
                                lambda x: categorize_duty_detail(x, thana_custom_sets_c, common_keywords_c)
                            )
                            df_manual_c = df_live_duty_c[df_live_duty_c['__श्रेणी__'] == 'मैनुअल ड्यूटी'].drop(columns='__श्रेणी__')
                            df_auto_c = df_live_duty_c[df_live_duty_c['__श्रेणी__'] == 'ऑटो-ड्यूटी'].drop(columns='__श्रेणी__')
                            df_leave_c = df_live_duty_c[df_live_duty_c['__श्रेणी__'] == 'अवकाश'].drop(columns='__श्रेणी__')
                            df_special_c = df_live_duty_c[df_live_duty_c['__श्रेणी__'] == 'विशेष ड्यूटी'].drop(columns='__श्रेणी__')

                            count_manual_c, count_auto_c, count_leave_c, count_special_c = len(df_manual_c), len(df_auto_c), len(df_leave_c), len(df_special_c)

                            st.success(
                                f"📊 **कुल ड्यूटी रिकॉर्ड ({formatted_date_str_c}):** "
                                f"मैनुअल: **{count_manual_c}** | ऑटो: **{count_auto_c}** | "
                                f"अवकाश: **{count_leave_c}** | विशेष ड्यूटी: **{count_special_c}**"
                            )
                            st.markdown("---")

                            df_c_remaining_staff = pd.DataFrame()
                            conn_c_remaining_pre = get_db_connection()
                            if conn_c_remaining_pre is not None:
                                try:
                                    cursor_c_remaining_pre = conn_c_remaining_pre.cursor()
                                    cursor_c_remaining_pre.execute("SET NAMES utf8mb4;")
                                    q_emp_c = f"SELECT pno_number, emp_name, designation, Thana, mobile_number FROM employees WHERE Thana IN ({format_strings_c}) ORDER BY Thana, designation, emp_name ASC"
                                    cursor_c_remaining_pre.execute(q_emp_c, target_thana_filter_list)
                                    df_c_remaining_all_emp = pd.DataFrame(
                                        cursor_c_remaining_pre.fetchall(),
                                        columns=['pno_number', 'emp_name', 'designation', 'Thana', 'mobile_number']
                                    )
                                    df_c_remaining_all_emp['pno_clean'] = df_c_remaining_all_emp['pno_number'].apply(norm_pno)

                                    # ✅ FIX: पहले यहाँ भी अपना अलग, पुराना inline busy-check लॉजिक
                                    # था — अब साझा get_busy_employee_map() फंक्शन से, ताकि सारांश-
                                    # बॉक्स व "शेष/उपलब्ध" टैब हमेशा एक जैसा नंबर दिखाएं।
                                    c_remaining_busy_pnos_pre, _, _ = get_busy_employee_map(
                                        target_thana_filter_list, circle_track_date, conn=conn_c_remaining_pre
                                    )
                                    conn_c_remaining_pre.close()

                                    df_c_remaining_staff = df_c_remaining_all_emp[
                                        ~df_c_remaining_all_emp['pno_clean'].isin(c_remaining_busy_pnos_pre)
                                    ].copy()
                                except Exception:
                                    if conn_c_remaining_pre.is_connected():
                                        conn_c_remaining_pre.close()

                            circle_sub1, circle_sub2, circle_sub3, circle_sub4, circle_sub5, circle_sub6 = st.tabs([
                                f"🏢 मैनुअल ({count_manual_c})",
                                f"🤖 ऑटो-ड्यूटी ({count_auto_c})",
                                f"🏖️ अवकाश ({count_leave_c})",
                                f"⭐ विशेष ड्यूटी ({count_special_c})",
                                f"📊 संयुक्त सूची ({len(df_live_duty_c)})",
                                f"🟢 शेष/उपलब्ध ({len(df_c_remaining_staff)})"
                            ])

                            with circle_sub1:
                                if count_manual_c > 0:
                                    df_mc = df_manual_c.sort_values(by='आवंटित ड्यूटी विवरण', kind='stable').reset_index(drop=True)
                                    df_mc.insert(0, 'क्रम सं.', range(1, len(df_mc) + 1))
                                    st.markdown(f"🏢 **मैनुअल ड्यूटी — {display_thana_name_c}, दिनांक: {formatted_date_str_c}**")
                                    st.dataframe(df_mc, use_container_width=True, hide_index=True)
                                else:
                                    st.info("📌 कोई मैनुअल ड्यूटी रिकॉर्ड नहीं मिला।")

                            with circle_sub2:
                                if count_auto_c > 0:
                                    df_ac = df_auto_c.sort_values(by='आवंटित ड्यूटी विवरण', kind='stable').reset_index(drop=True)
                                    df_ac.insert(0, 'क्रम सं.', range(1, len(df_ac) + 1))
                                    st.markdown(f"📋 **ऑटो-ड्यूटी — {display_thana_name_c}, दिनांक: {formatted_date_str_c}**")
                                    st.dataframe(df_ac, use_container_width=True, hide_index=True)
                                else:
                                    st.info("📌 कोई ऑटो-ड्यूटी रिकॉर्ड नहीं मिला।")

                            with circle_sub3:
                                if count_leave_c > 0:
                                    df_lc = df_leave_c.sort_values(by='कर्मचारी का नाम', kind='stable').reset_index(drop=True)
                                    df_lc.insert(0, 'क्रम सं.', range(1, len(df_lc) + 1))
                                    st.markdown(f"🏖️ **अवकाश पर गए कर्मी — {display_thana_name_c}, दिनांक: {formatted_date_str_c}**")
                                    st.dataframe(df_lc, use_container_width=True, hide_index=True)
                                else:
                                    st.info("📌 इस तिथि को कोई कर्मी अवकाश पर नहीं है।")

                            with circle_sub4:
                                if count_special_c > 0:
                                    df_sc = df_special_c.sort_values(by='कर्मचारी का नाम', kind='stable').reset_index(drop=True)
                                    df_sc.insert(0, 'क्रम सं.', range(1, len(df_sc) + 1))
                                    st.markdown(f"⭐ **विशेष ड्यूटी सूची — {display_thana_name_c}, दिनांक: {formatted_date_str_c}**")
                                    st.dataframe(df_sc, use_container_width=True, hide_index=True)
                                else:
                                    st.info("📌 इस तिथि को कोई विशेष ड्यूटी दर्ज नहीं है।")

                            with circle_sub5:
                                df_combined_c = df_live_duty_c.rename(columns={'__श्रेणी__': 'श्रेणी'})
                                cols_order_c = ['श्रेणी'] + [c for c in df_combined_c.columns if c != 'श्रेणी']
                                df_combined_c = df_combined_c[cols_order_c].sort_values(
                                    by=['श्रेणी', 'आवंटित ड्यूटी विवरण'], kind='stable'
                                ).reset_index(drop=True)
                                df_combined_c.insert(0, 'क्रम सं.', range(1, len(df_combined_c) + 1))
                                st.markdown(f"📊 **संयुक्त (सभी श्रेणी) सूची — {display_thana_name_c}, दिनांक: {formatted_date_str_c}**")
                                st.dataframe(df_combined_c, use_container_width=True, hide_index=True)

                            with circle_sub6:
                                st.markdown(f"### 🟢 शेष / उपलब्ध कर्मी सूची — {display_thana_name_c}, दिनांक: {formatted_date_str_c} (कुल: {len(df_c_remaining_staff)})")
                                if not df_c_remaining_staff.empty:
                                    df_c_remaining_display = pd.DataFrame({
                                        "नाम": df_c_remaining_staff['emp_name'],
                                        "पदनाम": df_c_remaining_staff['designation'],
                                        "थाना": df_c_remaining_staff['Thana'],
                                        "PNO": df_c_remaining_staff['pno_clean'],
                                        "मोबाइल नंबर": df_c_remaining_staff['mobile_number'].fillna("N/A")
                                    }).sort_values(by=['थाना', 'पदनाम', 'नाम'], kind='stable').reset_index(drop=True)
                                    df_c_remaining_display.insert(0, 'क्रम सं.', range(1, len(df_c_remaining_display) + 1))
                                    st.success(f"✅ इस समय {len(df_c_remaining_staff)} कर्मी किसी भी ड्यूटी/अवकाश में नहीं हैं — उपलब्ध हैं।")
                                    st.dataframe(df_c_remaining_display, use_container_width=True, hide_index=True)
                                else:
                                    st.info("ℹ️ इस समय चयनित फ़िल्टर के अनुसार सभी कर्मियों की ड्यूटी/अवकाश लग चुकी है — कोई कर्मी शेष नहीं है।")
                    except Exception as e_main_c:
                        st.error(f"डेटाबेस सिंक त्रुटि: {str(e_main_c)}")
                    finally:
                        conn_c.close()
                    # ✅ नई सुविधा: साप्ताहिक अवकाश — इस सर्किल के सभी थानों का, गुलाबी रंग में हाइलाइट
        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown("""
            <div style="background: linear-gradient(90deg, #C2186B 0%, #FF4FA3 100%); color:#fff;
                        padding:10px 16px; border-radius:8px 8px 0 0; font-weight:bold; font-size:17px;
                        text-align:center;">
                🗓️ साप्ताहिक अवकाश (इस सर्किल के सभी थाने)
            </div>
        """, unsafe_allow_html=True)
        circle_wo_view_date = st.date_input("📅 दिनांक चुनें (डिफ़ॉल्ट: आज)", date.today(), key="circle_wo_view_date")

        if circle_thana_list:
            conn_c_wo = get_db_connection()
            if conn_c_wo is not None:
                try:
                    format_strings_c_wo = ','.join(['%s'] * len(circle_thana_list))
                    q_c_wo = f"""
                        SELECT thana_name, emp_name, pno_number, mobile_number, rank_name, duty_point, weekly_off_date
                        FROM weekly_off_tracking
                        WHERE thana_name IN ({format_strings_c_wo}) AND weekly_off_date = %s
                        ORDER BY thana_name, emp_name
                    """
                    df_c_wo = pd.read_sql(q_c_wo, conn_c_wo, params=circle_thana_list + [circle_wo_view_date])
                    conn_c_wo.close()

                    if not df_c_wo.empty:
                        df_c_wo_display = pd.DataFrame({
                            "थाना": df_c_wo['thana_name'],
                            "कर्मी का नाम": df_c_wo['emp_name'],
                            "पदनाम": df_c_wo['rank_name'],
                            "PNO": df_c_wo['pno_number'].apply(norm_pno),
                            "मोबाइल नंबर": df_c_wo['mobile_number'].fillna("N/A"),
                            "ड्यूटी प्वाइंट": df_c_wo['duty_point'].apply(strip_duty_datetime_range),
                            "साप्ताहिक अवकाश दिनांक": df_c_wo['weekly_off_date'].apply(lambda d: d.strftime('%d-%m-%Y'))
                        })
                        df_c_wo_display.insert(0, 'क्रम सं.', range(1, len(df_c_wo_display) + 1))
                        st.success(f"✅ कुल {len(df_c_wo_display)} कर्मी।")
                        st.dataframe(df_c_wo_display, use_container_width=True, hide_index=True)
                    else:
                        st.info("ℹ️ इस दिनांक को इस सर्किल में साप्ताहिक अवकाश निर्धारित नहीं है।")
                except Exception as e_c_wo:
                    st.error(f"साप्ताहिक अवकाश लोड त्रुटि: {e_c_wo}")
                    if conn_c_wo.is_connected():
                        conn_c_wo.close()

    # =========================================================================
    # THANA USER VIEW
    # =========================================================================
    else:
        # ✅ FIX: पहले DB-आधारित (जनपद/सर्किल/थाना कैस्केडिंग लॉगिन) से आया थाना नाम
        # इस्तेमाल करें — यह हर जनपद के हर थाने के लिए सही काम करेगा। अगर वह मौजूद
        # नहीं है (पुराना मोबाइल-नंबर आधारित बलरामपुर लॉगिन), तभी पुरानी हार्डकोडेड
        # THANA_MAPPING डिक्शनरी में देखें — ताकि पुराने बलरामपुर यूज़र भी न टूटें।
        assigned_thana = st.session_state.get("assigned_thana_from_db") or THANA_MAPPING.get(st.session_state.user_role, "अज्ञात थाना विंग")

        thana_nav_options = [
            ("tab7", "📊 आज की ड्यूटी स्थिति (लाइव)"),
            ("tab1", "✍️ मैनुअल ड्यूटी फीडिंग / अवकाश"),
            ("tab2", "🤖 स्थानीय थाना ऑटो-ड्यूटी प्रबन्धन"),
            ("tab3", "👤 थाना स्थानीय के समस्त कर्मी विवरण / नया जोड़ें / हटायें"),
            ("tab4", "📅 रिपोर्ट"),
            ("tab5", "✏️ ड्यूटी संशोधन / निरस्तीकरण अनुरोध"),
            ("tab8", "🗓️ साप्ताहिक अवकाश"),
            ("tab9", "🔙 बाह्य ड्यूटी (वापसी रिपोर्ट)"),
            ("tab10", "🔍 कर्मी मास्टर खोज (समस्त जनपद)"),
        ]
        # ✅ नई सुविधा: थाना लॉगिन के तुरंत बाद डिफ़ॉल्ट रूप से "tab7" (आज की ड्यूटी स्थिति लाइव) खुले
        if "thana_nav_key" not in st.session_state:
            st.session_state["thana_nav_key"] = "tab7"
        thana_selected_nav = render_sidebar_nav("thana_nav_key", thana_nav_options, title=f"📂 थाना - {assigned_thana}", skip_heading_for=["tab7", "tab1", "tab2", "tab3", "tab4", "tab5", "tab8", "tab9", "tab10"])
 
        # =====================================================================
        # THANA TAB 6: Special Duty
        # =====================================================================
        if thana_selected_nav == "tab1":
            st.markdown(f"#### 📝 {assigned_thana} - मैनुअल ड्यूटी फीडिंग + अवकाश फीडिंग)")
            st.markdown("### 🎯 ड्यूटी दिनांक एवं कैटेगरी चुनें")
            fd_col1_m, fd_col2_m = st.columns(2)
            with fd_col1_m:
                form_date = st.date_input(
                    "📅 ड्यूटी की दिनांक (केवल आज की)", date.today(),
                    min_value=date.today(), max_value=date.today(),
                    key=f"th_f_date_outer_{date.today().isoformat()}"
                )
            st.markdown("")
            # ✅ नई सुविधा: कैटेगरी ड्रॉपडाउन अब दो अलग टैब में बंटा है — "🗂️ ड्यूटी" (सभी
            # प्रकार की ड्यूटी, विशेष ड्यूटी सहित) और "🌴 अवकाश" (सभी प्रकार के अवकाश)।
            # दोनों टैब आख़िर में एक ही 'form_duty_main' वैरिएबल भरते हैं, इसलिए आगे की
            # पूरी कोडिंग/वैलिडेशन/सेव-लॉजिक बिना किसी बदलाव के पहले जैसी ही काम करती है।
            MERGED_DUTY_TYPES_DROPDOWN = list(dict.fromkeys(DUTY_TYPES))
            PLACEHOLDER_DUTY = "कृपया ड्यूटी प्रकार सेलेक्ट करें"
            PLACEHOLDER_LEAVE = "कृपया अवकाश का प्रकार चुनें"
            DUTY_ONLY_LIST = [PLACEHOLDER_DUTY] + [d for d in MERGED_DUTY_TYPES_DROPDOWN if "अवकाश" not in d]
            LEAVE_ONLY_LIST = [PLACEHOLDER_LEAVE] + [d for d in MERGED_DUTY_TYPES_DROPDOWN if "अवकाश" in d]

            if "th_f_category_value" not in st.session_state:
                st.session_state["th_f_category_value"] = DUTY_ONLY_LIST[0]

            def _set_cat_from_duty_tab():
                st.session_state["th_f_category_value"] = st.session_state["th_f_main_duty_tab"]

            def _set_cat_from_leave_tab():
                st.session_state["th_f_category_value"] = st.session_state["th_f_main_leave_tab"]
            st.markdown('<div class="th-cat-tabs-marker"></div>', unsafe_allow_html=True)
            cat_tab_duty, cat_tab_leave = st.tabs(["🗂️ ***मैनुअल ड्यूटी***", "🌴 ***अवकाश फीडिंग***"])
            _cur_cat_val = st.session_state["th_f_category_value"]
            with cat_tab_duty:
                _duty_default_idx = DUTY_ONLY_LIST.index(_cur_cat_val) if _cur_cat_val in DUTY_ONLY_LIST else 0
                st.selectbox(
                    "📋 ड्यूटी की कैटेगरी", DUTY_ONLY_LIST, index=_duty_default_idx,
                    key="th_f_main_duty_tab", on_change=_set_cat_from_duty_tab
                )
            with cat_tab_leave:
                _leave_default_idx = LEAVE_ONLY_LIST.index(_cur_cat_val) if _cur_cat_val in LEAVE_ONLY_LIST else 0
                st.selectbox(
                    "📋 अवकाश की कैटेगरी", LEAVE_ONLY_LIST, index=_leave_default_idx,
                    key="th_f_main_leave_tab", on_change=_set_cat_from_leave_tab
                )

            form_duty_main = st.session_state["th_f_category_value"]
            st.caption(f"✅ चयनित कैटेगरी: **{form_duty_main}**")
            _is_special_selected = form_duty_main in SPECIAL_DUTY_TYPES
            # ✅ नई सुविधा: CSS से टैब-रंग मैच नहीं हो रहा था (Streamlit के DOM ढांचे की
            # वजह से), इसलिए वही भरोसेमंद JS-तरीका इस्तेमाल किया जो पहले से "साप्ताहिक
            # अवकाश" वाले साइडबार बटन को गुलाबी दिखाने में काम कर रहा है — टैब का असली
            # टेक्स्ट पढ़कर सीधे रंग व मोटाई (bold) लगाता है, हर 800ms पर दोबारा जांचता है।
            components.html("""
                <script>
                (function() {
                    function colorizeCategoryTabs() {
                        try {
                            var pDoc = window.parent.document;
                            var tabBtns = pDoc.querySelectorAll('button[data-baseweb="tab"]');
                            tabBtns.forEach(function(b) {
                                if (b.innerText && b.innerText.indexOf('मैनुअल ड्यूटी') !== -1) {
                                    b.style.setProperty('color', '#0B6E1E', 'important');
                                    var p1 = b.querySelector('p');
                                    if (p1) {
                                        p1.style.setProperty('color', '#0B6E1E', 'important');
                                        p1.style.setProperty('font-weight', '800', 'important');
                                        p1.style.setProperty('font-size', '1.3rem', 'important');
                                    }
                                }
                                if (b.innerText && b.innerText.indexOf('अवकाश फीडिंग') !== -1) {
                                    b.style.setProperty('color', '#D6006D', 'important');
                                    var p2 = b.querySelector('p');
                                    if (p2) {
                                        p2.style.setProperty('color', '#D6006D', 'important');
                                        p2.style.setProperty('font-weight', '800', 'important');
                                        p2.style.setProperty('font-size', '1.3rem', 'important');
                                    }
                                }
                            });
                        } catch (e) {}
                    }
                    colorizeCategoryTabs();
                    setInterval(colorizeCategoryTabs, 800);
                })();
                </script>
            """, height=0)
        if thana_selected_nav == "tab1" and _is_special_selected:
            special_date = form_date
            special_duty_main = form_duty_main

            special_is_officer = False  # ✅ दिवसाधिकारी/रात्रि अधिकारी हेड व उप-निरीक्षक वैलिडेशन हटाया गया
            is_nigrani_duty = (special_duty_main == "निगरानी ड्यूटी")
            is_sentry_duty = (special_duty_main == "संतरी ड्यूटी")
            is_female_only_special_duty = is_female_only_special_duty_type(special_duty_main)
            is_homeguard_duty = (special_duty_main == "होमगार्ड ड्यूटी")
            is_prd_duty = (special_duty_main == "पी0आर0डी0 ड्यूटी")

            # =====================================================================
            # ✅ नई सुविधा: संतरी ड्यूटी — 24 घण्टे की 3-3 घण्टे वाली रैण्डम शिफ्ट व्यवस्था
            # शाम 06:00 बजे (चयनित तिथि) से अगले दिन शाम 06:00 बजे तक, 03 आरक्षियों में
            # बंटी हुई ड्यूटी — पहले 02 आरक्षी 9-9 घण्टे तथा तीसरा आरक्षी 6 घण्टे।
            # =====================================================================
            if is_sentry_duty:
                import random as _sentry_random
                import datetime as _sentry_dt

                sentry_day1 = special_date
                sentry_day2 = special_date + _sentry_dt.timedelta(days=1)

                st.info(
                    f"📅 संतरी ड्यूटी अवधि: **{sentry_day1.strftime('%d-%m-%Y')} शाम 06:00 बजे** से "
                    f"**{sentry_day2.strftime('%d-%m-%Y')} शाम 06:00 बजे** तक "
                    f"(कुल 24 घण्टे, 3-3 घण्टे की शिफ्ट में 03 आरक्षी)"
                )

                # स्लॉट पैटर्न: (bucket_date, प्रारम्भ, समाप्ति, भूमिका क्रमांक 0/1/2)
                SENTRY_SLOTS = [
                    (sentry_day1, "18:00", "21:00", 0),
                    (sentry_day1, "21:00", "00:00", 1),
                    (sentry_day2, "00:00", "03:00", 2),
                    (sentry_day2, "03:00", "06:00", 0),
                    (sentry_day2, "06:00", "09:00", 1),
                    (sentry_day2, "09:00", "12:00", 2),
                    (sentry_day2, "12:00", "15:00", 0),
                    (sentry_day2, "15:00", "18:00", 1),
                ]

                conn_sentry = get_db_connection()
                df_sentry_pool = pd.DataFrame()
                sentry_busy_pnos = set()
                if conn_sentry is not None:
                    try:
                        cursor_sentry = conn_sentry.cursor()
                        cursor_sentry.execute("SET NAMES utf8mb4;")
                        q_sentry_emp = """
                            SELECT pno_number, emp_name, designation
                            FROM employees
                            WHERE Thana = %s AND designation = 'आरक्षी'
                            ORDER BY emp_name ASC
                        """
                        df_sentry_pool = pd.read_sql(q_sentry_emp, conn_sentry, params=[assigned_thana])

                        # चयनित तिथि (day1) एवं अगली तिथि (day2) दोनों पर व्यस्त कर्मियों की सूची
                       # चयनित तिथि (day1) एवं अगली तिथि (day2) दोनों पर व्यस्त कर्मियों की सूची
                        # ✅ FIX: अब duty_details व duty_date भी लाएँगे ताकि यह जाँचा जा सके
                        # कि ड्यूटी का निर्धारित समय बीत चुका है या नहीं — बीत चुका हो तो
                        # उस कर्मी को व्यस्त सूची में शामिल न करें (ऑटोमेटिक उपलब्ध सूची में वापसी)।
                        sentry_busy_pnos_d1, sentry_busy_details_d1, _ = get_busy_employee_map(
                            assigned_thana, sentry_day1, conn=conn_sentry
                        )
                        sentry_busy_pnos_d2, sentry_busy_details_d2, _ = get_busy_employee_map(
                            assigned_thana, sentry_day2, conn=conn_sentry
                        )
                        sentry_busy_pnos = sentry_busy_pnos_d1 | sentry_busy_pnos_d2
                        sentry_busy_details = {}
                        for pno_sd in sentry_busy_pnos:
                            parts = []
                            if pno_sd in sentry_busy_details_d1:
                                parts.append((sentry_day1, sentry_busy_details_d1[pno_sd]))
                            if pno_sd in sentry_busy_details_d2:
                                parts.append((sentry_day2, sentry_busy_details_d2[pno_sd]))
                            sentry_busy_details[pno_sd] = parts
                        cursor_sentry.close()
                        conn_sentry.close()
                        # ✅ FIX: यह सही गणना नीचे वाले "सामान्य उपलब्ध/व्यस्त" सेक्शन में
                        # पुनः इस्तेमाल होगी ताकि दोनों जगह डेटा एक जैसा रहे।
                        st.session_state['sentry_busy_pnos_cache'] = sentry_busy_pnos
                        st.session_state['sentry_busy_details_cache'] = sentry_busy_details
                    except Exception as ex_sentry_fetch:
                        st.error(f"आरक्षी सूची फैचिंग त्रुटि: {ex_sentry_fetch}")
                        if conn_sentry.is_connected():
                            conn_sentry.close()

                if not df_sentry_pool.empty:
                    df_sentry_pool['pno_clean'] = df_sentry_pool['pno_number'].apply(norm_pno)
                    df_sentry_available = df_sentry_pool[~df_sentry_pool['pno_clean'].isin(sentry_busy_pnos)].copy()
                    df_sentry_busy_show = df_sentry_pool[df_sentry_pool['pno_clean'].isin(sentry_busy_pnos)].copy()

                    st.markdown(f"""
                        <div class="available-counter">
                            👮 कुल आरक्षी: <span>{len(df_sentry_pool)}</span> &nbsp;|&nbsp;
                            ✅ उपलब्ध: <span>{len(df_sentry_available)}</span> &nbsp;|&nbsp;
                            🔴 व्यस्त: <span>{len(df_sentry_busy_show)}</span>
                        </div>
                    """, unsafe_allow_html=True)

                    # तिथि बदलने पर पुरानी रैण्डम सूची रीसेट हो जाएगी
                    # ✅ FIX: यहाँ अलग से डुप्लिकेट "व्यस्त कर्मी" तालिका नहीं दिखाई जा रही —
                    # ✅ FIX: व्यस्त आरक्षियों की तालिका — दिनांक व समय सहित, एक ही जगह
                    if not df_sentry_busy_show.empty:
                        sentry_busy_display_rows = []
                        for _, br_sentry in df_sentry_busy_show.iterrows():
                            pno_bs = br_sentry['pno_clean']
                            entries_bs = sentry_busy_details.get(pno_bs, [])
                            entries_bs_sorted = sorted(entries_bs, key=lambda x: (x[0] is None, x[0]))
                            if entries_bs_sorted:
                                detail_txt_bs = " | ".join(
                                    f"{(d.strftime('%d-%m-%Y') if d else '')}: {det}" for d, det in entries_bs_sorted
                                )
                            else:
                                detail_txt_bs = "संतरी ड्यूटी (विवरण उपलब्ध नहीं)"
                            sentry_busy_display_rows.append({
                                "नाम": br_sentry['emp_name'],
                                "पदनाम": br_sentry['designation'],
                                "PNO": pno_bs,
                                "आवंटित ड्यूटी": detail_txt_bs
                            })
                        with st.expander(f"🔴 {len(df_sentry_busy_show)} आरक्षी पहले से व्यस्त हैं", expanded=False):
                            st.dataframe(pd.DataFrame(sentry_busy_display_rows), use_container_width=True, hide_index=True)

                    # तिथि बदलने पर पुरानी रैण्डम सूची रीसेट हो जाएगी
                    sentry_state_key = f"{sentry_day1.strftime('%Y%m%d')}_{assigned_thana}"
                    if st.session_state.get('sentry_last_date') != sentry_state_key:
                        st.session_state.sentry_last_date = sentry_state_key
                        st.session_state.sentry_assignment = None

                    if len(df_sentry_available) < 3:
                        st.warning(
                            f"⚠️ संतरी ड्यूटी हेतु कम से कम 3 उपलब्ध आरक्षी चाहिए। "
                            f"वर्तमान में केवल {len(df_sentry_available)} आरक्षी उपलब्ध हैं।"
                        )
                    else:
                        bcol_r1, bcol_r2 = st.columns(2)
                        with bcol_r1:
                            btn_generate_sentry = st.button(
                                "🎲 रैण्डम 03 आरक्षी चयन करें", use_container_width=True, key="btn_gen_sentry_v1"
                            )
                        with bcol_r2:
                            btn_regenerate_sentry = st.button(
                                "🔀 पुनः रैण्डम करें", use_container_width=True, key="btn_regen_sentry_v1"
                            )

                        if btn_generate_sentry or btn_regenerate_sentry:
                            chosen_three = df_sentry_available.sample(n=3).reset_index(drop=True)
                            order_idx = list(range(3))
                            _sentry_random.shuffle(order_idx)
                            st.session_state.sentry_assignment = {
                                "pnos": chosen_three['pno_clean'].tolist(),
                                "names": chosen_three['emp_name'].tolist(),
                                "designations": chosen_three['designation'].tolist(),
                                "order": order_idx
                            }
                            st.rerun()

                        if st.session_state.get('sentry_assignment'):
                            sa = st.session_state.sentry_assignment
                            order = sa['order']

                            # भूमिका क्रमांक (0/1/2) -> रैण्डम रूप से चुना गया वास्तविक व्यक्ति
                            person_of_role = {role: order[role] for role in range(3)}

                            # प्रत्येक व्यक्ति की तिथि-वार शिफ्ट सूची तैयार करना
                            person_day_shifts = {p_idx: {} for p_idx in range(3)}
                            for bucket_date, s_start, s_end, role in SENTRY_SLOTS:
                                p_idx = person_of_role[role]
                                person_day_shifts[p_idx].setdefault(bucket_date, []).append(f"{s_start}-{s_end}")

                            preview_rows = []
                            for p_idx in range(3):
                                p_pno = sa['pnos'][p_idx]
                                p_name = sa['names'][p_idx]
                                p_desig = sa['designations'][p_idx]
                                total_hours = sum(len(v) * 3 for v in person_day_shifts[p_idx].values())
                                # ✅ FIX: एक कर्मी की सभी दिनांकों की शिफ्ट एक ही रो में मिलाकर दिखाएँ
                                # (पहले हर दिनांक की अलग-अलग रो बनती थी, जिससे एक ही कर्मी 2 बार दिखता था)
                                sorted_dates = sorted(person_day_shifts[p_idx].keys())
                                date_labels = " व ".join(d.strftime('%d-%m-%Y') for d in sorted_dates)
                                timing_parts = []
                                for bucket_date in sorted_dates:
                                    shifts = person_day_shifts[p_idx][bucket_date]
                                    timing_parts.append(f"{bucket_date.strftime('%d-%m-%Y')}: {', '.join(shifts)}")
                                combined_timing = " | ".join(timing_parts)
                                preview_rows.append({
                                    "नाम": p_name, "PNO": p_pno, "पदनाम": p_desig,
                                    "तिथि": date_labels,
                                    "समय-सीमा": combined_timing,
                                    "कुल ड्यूटी घण्टे": f"{total_hours} घण्टे"
                                })

                            st.markdown("#### 📋 संतरी ड्यूटी शिफ्ट पूर्वावलोकन (रैण्डम)")
                            st.dataframe(pd.DataFrame(preview_rows), use_container_width=True, hide_index=True)

                            special_duty_desc_sentry = st.text_input(
                                "अतिरिक्त विवरण (वैकल्पिक)", "",
                                placeholder="उदा.: थाना मुख्यालय पर तैनाती",
                                key="special_duty_desc_sentry"
                            ).strip()

                            if st.button("💾 संतरी ड्यूटी लॉक करें", use_container_width=True, type="primary", key="btn_lock_sentry_v1"):
                                conn_save_sentry = get_db_connection()
                                if conn_save_sentry is not None:
                                    try:
                                        cursor_save_sentry = conn_save_sentry.cursor()
                                        cursor_save_sentry.execute("SET NAMES utf8mb4;")

                                        # ✅ FIX: अब हर आरक्षी की पूरी 24-घण्टे की शिफ्ट जानकारी
                                        # दोनों तारीखों (आज व कल) पर एक जैसी सेव होगी — ताकि
                                        # "विशेष ड्यूटी" टैब में चाहे आज देखें या कल, तीनों आरक्षी
                                        # हमेशा दिखें (पहले जिस आरक्षी की पहली शिफ्ट रात 12 बजे के
                                        # बाद शुरू होती थी, वह "आज" की तारीख़ में गायब हो जाता था)।
                                        combined_timing_map_sentry = {}
                                        for p_idx in range(3):
                                            sorted_dates_p = sorted(person_day_shifts[p_idx].keys())
                                            timing_parts_p = []
                                            for bucket_date_p in sorted_dates_p:
                                                shifts_p = person_day_shifts[p_idx][bucket_date_p]
                                                timing_parts_p.append(f"{bucket_date_p.strftime('%d-%m-%Y')}: {', '.join(shifts_p)}")
                                            combined_timing_map_sentry[p_idx] = " | ".join(timing_parts_p)

                                        conflict_sentry = False
                                        _sentry_recheck_busy_d1, _, _ = get_busy_employee_map(assigned_thana, sentry_day1, conn=conn_save_sentry)
                                        _sentry_recheck_busy_d2, _, _ = get_busy_employee_map(assigned_thana, sentry_day2, conn=conn_save_sentry)
                                        _sentry_recheck_busy = _sentry_recheck_busy_d1 | _sentry_recheck_busy_d2
                                        for p_idx in range(3):
                                            p_pno = sa['pnos'][p_idx]
                                            if norm_pno(p_pno) in _sentry_recheck_busy:
                                                st.error(
                                                    f"❌ कर्मी (PNO: {p_pno}) की इस अवधि में ड्यूटी पहले से लगी है!"
                                                )
                                                conflict_sentry = True

                                        if not conflict_sentry:
                                            inserted_sentry_count = 0
                                            for p_idx in range(3):
                                                p_pno = sa['pnos'][p_idx]
                                                p_name = sa['names'][p_idx]
                                                p_desig = sa['designations'][p_idx]
                                                full_duty_str = (
                                                    f"संतरी ड्यूटी | पारी: {combined_timing_map_sentry[p_idx]} | "
                                                    f"{sentry_day1.strftime('%d-%m-%Y')} 18:00 से "
                                                    f"{sentry_day2.strftime('%d-%m-%Y')} 18:00"
                                                )
                                                if special_duty_desc_sentry:
                                                    full_duty_str += f" - {special_duty_desc_sentry}"
                                                # ✅ नई सुविधा: साप्ताहिक अवकाश चक्र अपडेट — प्रति कर्मी
                                                # सिर्फ एक बार (sentry_day1 को चक्र-आधार मानकर), भले ही
                                                # नीचे के लूप में उसकी 2 तारीख़ों की row सेव हो रही हों।
                                                update_weekly_off_cycle(
                                                    assigned_thana, p_pno, p_name, p_desig, sentry_day1, full_duty_str
                                                )
                                                for bucket_date in [sentry_day1, sentry_day2]:
                                                    q_ins_sentry = """
                                                        INSERT INTO duty_allocations
                                                        (duty_date, pno_number, emp_name, rank_name, thana, duty_details, leave_from, leave_to)
                                                        VALUES (%s, %s, %s, %s, %s, %s, NULL, NULL)
                                                        ON DUPLICATE KEY UPDATE
                                                        duty_details=%s, thana=%s, emp_name=%s, rank_name=%s
                                                    """
                                                    cursor_save_sentry.execute(q_ins_sentry, [
                                                        bucket_date, p_pno, p_name, p_desig, assigned_thana, full_duty_str,
                                                        full_duty_str, assigned_thana, p_name, p_desig
                                                    ])
                                                    inserted_sentry_count += 1

                                            conn_save_sentry.commit()
                                            cursor_save_sentry.close()
                                            conn_save_sentry.close()

                                            st.success(
                                                f"🎉 सफलता: 03 आरक्षियों की संतरी ड्यूटी "
                                                f"{sentry_day1.strftime('%d-%m-%Y')} शाम 06:00 से "
                                                f"{sentry_day2.strftime('%d-%m-%Y')} शाम 06:00 तक सफलतापूर्वक लॉक हो गई "
                                                f"({inserted_sentry_count} रिकॉर्ड सेव हुए)।"
                                            )
                                            st.session_state.sentry_assignment = None
                                            time.sleep(1.5)
                                            st.rerun()
                                        else:
                                            if conn_save_sentry.is_connected():
                                                conn_save_sentry.close()
                                    except Error as ex_save_sentry:
                                        st.error(f"डेटाबेस राइटिंग विफलता: {ex_save_sentry}")
                                        if conn_save_sentry.is_connected():
                                            conn_save_sentry.close()
                else:
                    st.warning(f"⚠️ {assigned_thana} में 'आरक्षी' पदनाम का कोई कर्मी पंजीकृत नहीं है।")

            # ✅ नई सुविधा: डाक ड्यूटी / थाना प्रभारी हमराह ड्यूटी / जनशिकायत हेल्पडेस्क ड्यूटी /
            # सी0सी0यू0 टीम / सी0पी0यू0 टीम — इनमें भी दो अलग-अलग दिनांक+समय (प्रारम्भ व समाप्ति) फील्ड आएँगे
            is_dual_datetime_duty = special_duty_main in {
                "डाक ड्यूटी", "थाना प्रभारी/थानाध्यक्ष हमराह ड्यूटी", "जनशिकायत हेल्पडेस्क ड्यूटी",
                "सी0सी0यू0 टीम", "सी0पी0यू0 टीम (कम्युनिटी पुलिसिंग यूनिट)", "मेडिकल ड्यूटी (पुरुष)", "साइबर हेल्पडेस्क ड्यूटी"
            }
            if special_is_officer or is_female_only_special_duty or is_homeguard_duty or is_prd_duty or is_dual_datetime_duty:
                st.markdown("#### ⏰ ड्यूटी समय-सीमा")
            if is_nigrani_duty:
                st.markdown("#### ⏰ निगरानी ड्यूटी — समय चुनें (फिक्स 6 घण्टे)")
                _now_dt_nigrani = datetime.now()
                if special_date == date.today():
                    _base_dt_nigrani = _now_dt_nigrani
                else:
                    _base_dt_nigrani = datetime.combine(special_date, dt_module.time(0, 0))
                _minute_rem_nigrani = _base_dt_nigrani.minute % 15
                if _minute_rem_nigrani != 0 or _base_dt_nigrani.second > 0:
                    _base_dt_nigrani = (_base_dt_nigrani + dt_module.timedelta(minutes=(15 - _minute_rem_nigrani))).replace(second=0, microsecond=0)
                else:
                    _base_dt_nigrani = _base_dt_nigrani.replace(second=0, microsecond=0)

                nigrani_time_options = []
                _slot_cursor_nigrani = _base_dt_nigrani
                _day_end_cap_nigrani = datetime.combine(special_date, dt_module.time(23, 45))
                while _slot_cursor_nigrani <= _day_end_cap_nigrani:
                    nigrani_time_options.append(_slot_cursor_nigrani.time())
                    _slot_cursor_nigrani += dt_module.timedelta(minutes=15)

                if not nigrani_time_options:
                    st.warning("⚠️ चयनित दिनांक हेतु अब कोई समय-स्लॉट उपलब्ध नहीं है (दिन समाप्त होने वाला है)। कृपया 'ड्यूटी की दिनांक' में अगली तारीख़ चुनें।")
                    special_start_date = special_end_date = special_date
                    special_start_time = special_end_time = None
                else:
                    nigrani_start_time = st.selectbox(
                        "प्रारम्भ समय चुनें (15-15 मिनट के अंतराल पर)", nigrani_time_options,
                        format_func=lambda t: t.strftime('%H:%M'), key="nigrani_start_time_v1"
                    )
                    nigrani_start_dt = datetime.combine(special_date, nigrani_start_time)
                    nigrani_end_dt = nigrani_start_dt + dt_module.timedelta(hours=6)
                    st.text_input(
                        "समाप्ति समय (स्वतः — प्रारम्भ + ठीक 6 घण्टे)",
                        value=nigrani_end_dt.strftime('%d-%m-%Y %H:%M'), disabled=True, key="nigrani_end_display_v1"
                    )
                    special_start_date = nigrani_start_dt.date()
                    special_start_time = nigrani_start_dt.time()
                    special_end_date = nigrani_end_dt.date()
                    special_end_time = nigrani_end_dt.time()
            elif special_is_officer or is_female_only_special_duty or is_homeguard_duty or is_prd_duty or is_dual_datetime_duty:
                st.markdown("#### ⏰ ड्यूटी समय-सीमा")   
                if is_female_only_special_duty:
                    st.info("📌 यह ड्यूटी केवल महिला कर्मियों के लिए है, इसलिए समय-सीमा भी दर्ज की जाएगी ताकि ड्यूटी समाप्त होने पर फिर से उपलब्ध दिखाया जा सके।")
                elif is_homeguard_duty:
                    st.info("📌 होमगार्ड ड्यूटी हेतु केवल थाने में उपलब्ध होमगार्ड कर्मी दिखाए जा रहे हैं। कृपया समय-सीमा दर्ज करें।")
                elif is_prd_duty:
                    st.info("📌 पी0आर0डी0 ड्यूटी हेतु केवल थाने में उपलब्ध पी0आर0डी0 कर्मी दिखाए जा रहे हैं। कृपया समय-सीमा दर्ज करें।")
                elif is_dual_datetime_duty:
                    st.info("📌 कृपया बताएं कि यह ड्यूटी किस दिनांक को कितने बजे से शुरू होकर किस दिनांक को कितने बजे तक रहेगी।")
                sp_dt1, sp_dt2 = st.columns(2)
                with sp_dt1:
                    special_start_date = st.date_input(
                        "प्रारम्भ तिथि (केवल आज की)", date.today(),
                        min_value=date.today(), max_value=date.today(),
                        key=f"special_start_date_{date.today().isoformat()}"
                    )
                    special_start_time = st.time_input("प्रारम्भ समय", value=dt_module.time(8, 0), key="special_start_time")
                with sp_dt2:
                    special_end_date = st.date_input(
                        "समाप्ति तिथि (आज या उसके बाद की)", date.today(),
                        min_value=date.today(),
                        key=f"special_end_date_{date.today().isoformat()}"
                    )
                    special_end_time = st.time_input("समाप्ति समय", value=dt_module.time(20, 0), key="special_end_time")
            else:
                special_start_date = special_date
                special_end_date = special_date
                special_start_time = None
                special_end_time = None

            # ✅ नई सुविधा: होमगार्ड/पी0आर0डी0 हेतु "पारी" (दिन/रात्रि) चुनें — सिर्फ उन्हीं
            # कर्मियों में से रैंडमली चयन होगा जिन्हें कर्मी जोड़ते समय यही पारी नामित की गई थी।
            hg_prd_shift_choice = None
            if is_homeguard_duty or is_prd_duty:
                st.markdown("#### ⏰ ड्यूटी प्रकार (पारी) चुनें")
                hg_prd_shift_choice = st.selectbox(
                    "पारी चुनें — इसी पारी में नामित कर्मियों में से रैंडमली चयन होगा",
                    ["-- चयन करें --", "दिन की ड्यूटी", "रात्रि की ड्यूटी"],
                    key="hg_prd_shift_choice_v1"
                )

            # ✅ नई सुविधा: विवेचना कार्य / खेलकूद ड्यूटी / सम्बद्धता ड्यूटी / अन्य जगह
            # ड्यूटी — जाने का दिनांक/समय स्पष्ट, आने का अक्सर नहीं। वापसी अनिश्चित हो
            # तो कर्मी तब तक व्यस्त रहेगा जब तक "🔙 वापसी दर्ज करें" टैब से वापसी दर्ज न हो।
            # ✅ नई सुविधा: मुल्जिम ड्यूटी भी इसी समूह में — प्रस्थान/वापसी वाली UI,
            # "वापसी दर्ज करें" टैब, व साप्ताहिक-अवकाश चक्र — सब अपने-आप वैसे ही काम
            # करेंगे जैसे "अन्य जगह ड्यूटी" में करते हैं (कोई और बदलाव ज़रूरी नहीं)।
            OPEN_ENDED_DUTY_TYPES = {"विवेचना कार्य", "खेलकूद ड्यूटी", "सम्बद्धता ड्यूटी", "अन्य जगह ड्यूटी", "मुल्जिम ड्यूटी"}
            is_open_ended_duty = (special_duty_main in OPEN_ENDED_DUTY_TYPES)
            open_ended_departure_dt = None
            open_ended_return_known = None
            open_ended_return_dt = None
            if is_open_ended_duty:
                st.markdown("#### 📅 प्रस्थान एवं वापसी विवरण")
                oe_c1, oe_c2 = st.columns(2)
                with oe_c1:
                    oe_dep_date = st.date_input(
                        "प्रस्थान दिनांक (केवल आज की)", date.today(),
                        min_value=date.today(), max_value=date.today(),
                        key="oe_dep_date_v2"
                    )
                    oe_dep_time = st.time_input("प्रस्थान समय", value=dt_module.time(9, 0), key="oe_dep_time")
                    open_ended_departure_dt = datetime.combine(oe_dep_date, oe_dep_time)
                with oe_c2:
                    open_ended_return_known = st.radio(
                        "क्या वापसी की दिनांक/समय अभी निश्चित है?",
                        ["नहीं (अभी अनिश्चित है)", "हाँ (दिनांक/समय पता है)"],
                        key="oe_return_known"
                    )
                    if open_ended_return_known == "हाँ (दिनांक/समय पता है)":
                        oe_ret_date = st.date_input("वापसी दिनांक (आज या उसके बाद की)", oe_dep_date, min_value=oe_dep_date, key=f"oe_ret_date_{date.today().isoformat()}")
                        oe_ret_time = st.time_input("वापसी समय", value=dt_module.time(18, 0), key="oe_ret_time")
                        open_ended_return_dt = datetime.combine(oe_ret_date, oe_ret_time)
                if open_ended_return_known == "नहीं (अभी अनिश्चित है)":
                    st.info("ℹ️ वापसी बाद में '🔙 वापसी दर्ज करें' टैब से दर्ज करें — तभी यह कर्मी दोबारा उपलब्ध सूची में आएगा।")

            conn_special = get_db_connection()
            df_special_employees = pd.DataFrame()
            if conn_special is not None:
                try:
                    cursor_special = conn_special.cursor()
                    cursor_special.execute("SET NAMES utf8mb4;")
                    q_special_emp = "SELECT pno_number, emp_name, designation, shift_type FROM employees WHERE Thana = %s ORDER BY emp_name ASC"
                    df_special_employees = pd.read_sql(q_special_emp, conn_special, params=[assigned_thana])
                    conn_special.close()
                except Error as ex_special_e:
                    st.error(f"थाना स्टाफ फैचिंग त्रुटि: {ex_special_e}")
                    if conn_special.is_connected():
                        conn_special.close()

            if not df_special_employees.empty:
                if special_is_officer:
                    df_special_employees = df_special_employees[
                        df_special_employees['designation'].astype(str).str.contains("उप निरीक्षक", case=False, na=False)
                    ].copy()
                    st.info("📌 यह विकल्प केवल उपलब्ध उप-निरीक्षक कर्मियों के लिए दिखाया जा रहा है।")
                elif is_female_only_special_duty:
                    df_special_employees = df_special_employees[
                        df_special_employees['designation'].astype(str).apply(lambda value: is_female_designation(value))
                    ].copy()
                    st.info("📌 यह विकल्प केवल महिला आरक्षी/महिला मुख्य आरक्षी/महिला उप निरीक्षक/महिला निरीक्षक कर्मियों के लिए दिखाया जा रहा है।")
                elif is_homeguard_duty:
                    df_special_employees = df_special_employees[
                        df_special_employees['designation'].astype(str).str.strip().isin({"होमगार्ड", "होमगार्ड(महिला)"})
                    ].copy()
                    # ✅ नई सुविधा: अब सिर्फ चयनित पारी (दिन/रात्रि) वाले होमगार्ड ही दिखेंगे
                    if hg_prd_shift_choice and hg_prd_shift_choice != "-- चयन करें --":
                        df_special_employees = df_special_employees[
                            df_special_employees['shift_type'].astype(str).str.strip() == hg_prd_shift_choice.strip()
                        ].copy()
                        st.info(f"📌 यह विकल्प केवल '{hg_prd_shift_choice}' हेतु नामित 'होमगार्ड' कर्मियों के लिए दिखाया जा रहा है।")
                    else:
                        st.warning("⚠️ कृपया ऊपर 'ड्यूटी प्रकार (पारी)' चुनें, तभी सूची दिखेगी।")
                        df_special_employees = df_special_employees.iloc[0:0]
                elif is_prd_duty:
                    df_special_employees = df_special_employees[
                        df_special_employees['designation'].astype(str).str.strip().isin({"पी0आर0डी0", "पी0आर0डी0(महिला)"})
                    ].copy()
                    # ✅ नई सुविधा: अब सिर्फ चयनित पारी (दिन/रात्रि) वाले पी0आर0डी0 ही दिखेंगे
                    if hg_prd_shift_choice and hg_prd_shift_choice != "-- चयन करें --":
                        df_special_employees = df_special_employees[
                            df_special_employees['shift_type'].astype(str).str.strip() == hg_prd_shift_choice.strip()
                        ].copy()
                        st.info(f"📌 यह विकल्प केवल '{hg_prd_shift_choice}' हेतु नामित 'पी0आर0डी0' कर्मियों के लिए दिखाया जा रहा है।")
                    else:
                        st.warning("⚠️ कृपया ऊपर 'ड्यूटी प्रकार (पारी)' चुनें, तभी सूची दिखेगी।")
                        df_special_employees = df_special_employees.iloc[0:0]
                df_special_employees['pno_clean'] = df_special_employees['pno_number'].apply(norm_pno)

                conn_filter_special = get_db_connection()
                busy_pnos_special = set()
                busy_duty_map_special = {}

                # ✅ FIX: संतरी ड्यूटी के लिए ऊपर संतरी सेक्शन में पहले से सही गणना हो चुकी है
                # (24 घण्टे, दो दिन के रिकॉर्ड सहित) — उसी को यहाँ पुनः इस्तेमाल करें ताकि
                # ऊपर का काउंटर और नीचे की तालिका दोनों एक जैसा सही डेटा दिखाएँ।
                if is_sentry_duty:
                    busy_pnos_special = set(st.session_state.get('sentry_busy_pnos_cache', set()))
                    sentry_details_for_map = st.session_state.get('sentry_busy_details_cache', {})
                    for pno_sd, entries_sd in sentry_details_for_map.items():
                        entries_sd_sorted = sorted(entries_sd, key=lambda x: (x[0] is None, x[0]))
                        unique_dates_sd = sorted(set(d for d, _ in entries_sd_sorted if d is not None))
                        if len(unique_dates_sd) == 1:
                            date_label_sd = unique_dates_sd[0].strftime('%d-%m-%Y')
                        elif len(unique_dates_sd) > 1:
                            date_label_sd = " व ".join(d.strftime('%d-%m-%Y') for d in unique_dates_sd)
                        else:
                            date_label_sd = special_date.strftime('%d-%m-%Y')
                        detail_parts_sd = [
                            f"{(d.strftime('%d-%m-%Y') if d else special_date.strftime('%d-%m-%Y'))}: {det}"
                            for d, det in entries_sd_sorted
                        ]
                        busy_duty_map_special[pno_sd] = (
                            f"दिनांक {date_label_sd} — " + " | ".join(detail_parts_sd)
                        )
                    if conn_filter_special is not None:
                        conn_filter_special.close()
                elif conn_filter_special is not None:
                    try:
                        busy_pnos_special, busy_duty_map_special, _ = get_busy_employee_map(
                            assigned_thana, special_date, conn=conn_filter_special
                        )
                        conn_filter_special.close()
                    except Exception:
                        pass

                df_available_special = df_special_employees[~df_special_employees['pno_clean'].isin(busy_pnos_special)].copy()
                df_busy_special_today = df_special_employees[df_special_employees['pno_clean'].isin(busy_pnos_special)].copy()

                total_employees_special = len(df_special_employees)
                available_count_special = len(df_available_special)
                busy_count_special = len(df_busy_special_today)

                st.markdown(f"""
                    <div class="available-counter">
                        👮 कुल पंजीकृत कर्मी: <span>{total_employees_special}</span> &nbsp;|&nbsp;
                        ✅ उपलब्ध: <span>{available_count_special}</span> &nbsp;|&nbsp;
                        🔴 पहले से व्यस्त: <span>{busy_count_special}</span>
                        &nbsp; (दिनांक: {special_date.strftime('%d-%m-%Y')})
                    </div>
                """, unsafe_allow_html=True)

                if not df_busy_special_today.empty:
                    with st.expander(f"🔴 {busy_count_special} कर्मी पहले से व्यस्त हैं", expanded=False):
                        busy_display_rows_special = []
                        for _, br in df_busy_special_today.iterrows():
                            pno_k_special = br['pno_clean']
                            busy_display_rows_special.append({
                                "नाम": br['emp_name'],
                                "पदनाम": br['designation'],
                                "PNO": pno_k_special,
                                "आवंटित ड्यूटी": busy_duty_map_special.get(pno_k_special, "अवकाश / अन्य ड्यूटी")
                            })
                        st.dataframe(pd.DataFrame(busy_display_rows_special), use_container_width=True, hide_index=True)

                df_special_employees['label_ui'] = (
                    df_special_employees['emp_name'].astype(str) + " (" +
                    df_special_employees['designation'].astype(str) + " | PNO: " +
                    df_special_employees['pno_clean'].astype(str) + ")"
                )
                df_available_special['label_ui'] = (
                    df_available_special['emp_name'].astype(str) + " (" +
                    df_available_special['designation'].astype(str) + " | PNO: " +
                    df_available_special['pno_clean'].astype(str) + ")"
                )

                ui_to_pno_map_special = dict(zip(df_special_employees['label_ui'], df_special_employees['pno_clean']))
                ui_to_pno_map_avail_special = dict(zip(df_available_special['label_ui'], df_available_special['pno_clean']))
                pno_to_data_map_special = df_special_employees.set_index('pno_clean').to_dict('index')

                with st.form("special_duty_form_v1"):
                    if available_count_special == 0:
                        if is_homeguard_duty:
                            st.warning(f"⚠️ दिनांक {special_date.strftime('%d-%m-%Y')} को इस थाने पर कोई भी होमगार्ड ड्यूटी हेतु उपलब्ध नहीं है।")
                        elif is_prd_duty:
                            st.warning(f"⚠️ दिनांक {special_date.strftime('%d-%m-%Y')} को इस थाने पर कोई भी पी0आर0डी0 ड्यूटी हेतु उपलब्ध नहीं है।")
                        else:
                            st.warning(f"⚠️ {special_date.strftime('%d-%m-%Y')} को इस थाने के सभी कर्मियों की ड्यूटी पहले से लग चुकी है।")
                    else:
                        st.info(f"📅 तिथि: **{special_date.strftime('%d-%m-%Y')}** | प्रकार: **{special_duty_main}** | ✅ **{available_count_special} कर्मी उपलब्ध हैं**")

                    if is_homeguard_duty or is_prd_duty:
                        # ✅ नई सुविधा: मैनुअल चयन के बजाय सिर्फ संख्या दर्ज करें — बाकी
                        # चयनित पारी के उपलब्ध कर्मियों में से खुद-ब-खुद रैंडमली उठ जाएगा
                        required_count_special = st.number_input(
                            f"आवश्यक संख्या ({hg_prd_shift_choice or '—'} हेतु) — रैंडमली चयन होगा",
                            min_value=1,
                            max_value=max(available_count_special, 1),
                            value=1,
                            key="special_hg_prd_count_v1"
                        )
                        selected_ui_labels_special = []
                    else:
                        selected_ui_labels_special = st.multiselect(
                            f"विशेष ड्यूटी हेतु कर्मी चुनें — उपलब्ध: {available_count_special} कर्मी",
                            df_available_special['label_ui'].tolist(),
                            key=f"special_staff_{st.session_state.multiselect_key_counter}",
                            placeholder="यहाँ क्लिक करें और कर्मी खोजें..."
                        )

                    special_duty_desc_label = (
                        "अतिरिक्त विवरण * (अनिवार्य)" if (is_homeguard_duty or is_prd_duty) else "अतिरिक्त विवरण"
                    )
                    special_duty_desc = st.text_input(
                        special_duty_desc_label,
                        "",
                        placeholder="उदा.: थाना मुख्यालय पर तैनाती",
                        key="special_duty_desc"
                    ).strip()

                    bcol_sp1, bcol_sp2 = st.columns([1.5, 1.5])
                    with bcol_sp1:
                        btn_save_special = st.form_submit_button("💾 विशेष ड्यूटी लॉक करें", use_container_width=True)
                    with bcol_sp2:
                        btn_reset_special = st.form_submit_button("🔄 रीसेट करें", use_container_width=True)

                    if btn_reset_special:
                        st.session_state.multiselect_key_counter += 1
                        st.info("✅ फॉर्म रीसेट हो गया!")
                        st.rerun()

                    if btn_save_special:
                        if not selected_ui_labels_special:
                            st.error("❌ कृपया कर्मचारियों का चयन करें।")
                        elif (is_homeguard_duty or is_prd_duty) and not special_duty_desc:
                            st.error("❌ कृपया अतिरिक्त विवरण अवश्य दर्ज करें — होमगार्ड/पी0आर0डी0 ड्यूटी हेतु यह अनिवार्य है।")
                        elif (is_nigrani_duty or special_is_officer or is_female_only_special_duty or is_homeguard_duty or is_prd_duty or is_dual_datetime_duty) and special_start_date and special_end_date and (
                            special_start_date < date.today()
                            or dt_module.datetime.combine(special_end_date, special_end_time or dt_module.time(20, 0))
                            <= dt_module.datetime.combine(special_start_date, special_start_time or dt_module.time(8, 0))
                        ):
                            st.error("❌ प्रारम्भ तिथि आज से पहले की नहीं हो सकती, और समाप्ति दिनांक/समय प्रारम्भ के बाद का होना चाहिए।")
                        elif is_open_ended_duty and open_ended_return_known == "हाँ (दिनांक/समय पता है)" and open_ended_return_dt and open_ended_departure_dt and open_ended_return_dt <= open_ended_departure_dt:
                            st.error("❌ वापसी दिनांक/समय, प्रस्थान दिनांक/समय के बाद का होना चाहिए।")
                        else:
                            conn_save_special = get_db_connection()
                            if conn_save_special is not None:
                                try:
                                    cursor_save_special = conn_save_special.cursor()
                                    cursor_save_special.execute("SET NAMES utf8mb4;")
                                    full_duty_string = special_duty_main
                                    if (is_nigrani_duty or special_is_officer or is_female_only_special_duty or is_homeguard_duty or is_prd_duty or is_dual_datetime_duty) and special_start_date and special_end_date:
                                        start_dt = dt_module.datetime.combine(special_start_date, special_start_time or dt_module.time(8, 0))
                                        end_dt = dt_module.datetime.combine(special_end_date, special_end_time or dt_module.time(20, 0))
                                        full_duty_string += f" | {start_dt.strftime('%d-%m-%Y %H:%M')} से {end_dt.strftime('%d-%m-%Y %H:%M')}"
                                    elif is_open_ended_duty and open_ended_departure_dt:
                                        # ✅ dot-प्रारूप जान-बूझकर: dash-प्रारूप वाला busy-check regex
                                        # इसे "समाप्ति समय" न समझे, इसलिए dot इस्तेमाल किया गया है।
                                        full_duty_string += f" | प्रस्थान: {open_ended_departure_dt.strftime('%d.%m.%Y %H:%M')}"
                                        if open_ended_return_known == "हाँ (दिनांक/समय पता है)" and open_ended_return_dt:
                                            full_duty_string += f" | वापसी: {open_ended_return_dt.strftime('%d-%m-%Y %H:%M')}"
                                        else:
                                            full_duty_string += " | (वापसी दर्ज होना शेष)"
                                    # ✅ नई सुविधा: होमगार्ड/पी0आर0डी0 ड्यूटी विवरण में चयनित पारी भी जोड़ें
                                    if (is_homeguard_duty or is_prd_duty) and hg_prd_shift_choice and hg_prd_shift_choice != "-- चयन करें --":
                                        full_duty_string += f" | पारी: {hg_prd_shift_choice}"
                                    if special_duty_desc:
                                        full_duty_string += f" - {special_duty_desc}"

                                    leave_from_val_special = None
                                    leave_to_val_special = None
                                    if is_open_ended_duty and open_ended_departure_dt:
                                        leave_from_val_special = open_ended_departure_dt.date()
                                        if open_ended_return_known == "हाँ (दिनांक/समय पता है)" and open_ended_return_dt:
                                            leave_to_val_special = open_ended_return_dt.date()
                                        else:
                                            leave_to_val_special = date(2099, 12, 31)

                                    inserted_counter_special = 0
                                    for ui_item in selected_ui_labels_special:
                                        t_pno_special = ui_to_pno_map_special.get(ui_item) or ui_to_pno_map_avail_special.get(ui_item)
                                        if not t_pno_special:
                                            continue
                                        t_meta_special = pno_to_data_map_special[t_pno_special]

                                        q_insert_special = """
                                            INSERT INTO duty_allocations
                                            (duty_date, pno_number, emp_name, rank_name, thana, duty_details, leave_from, leave_to)
                                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                                            ON DUPLICATE KEY UPDATE
                                            duty_details=%s, thana=%s, emp_name=%s, rank_name=%s, leave_from=%s, leave_to=%s
                                        """
                                        cursor_save_special.execute(q_insert_special, [
                                            special_date, t_pno_special, t_meta_special['emp_name'],
                                            t_meta_special['designation'], assigned_thana, full_duty_string,
                                            leave_from_val_special, leave_to_val_special,
                                            full_duty_string, assigned_thana,
                                            t_meta_special['emp_name'], t_meta_special['designation'],
                                            leave_from_val_special, leave_to_val_special
                                        ])
                                        # ✅ FIX: पहले यहाँ खुली (open-ended) ड्यूटी — विवेचना/खेलकूद/
                                        # सम्बद्धता/अन्य जगह — में भी 6-दिन का चक्र "प्रस्थान" वाली
                                        # तारीख़ से गिनना शुरू हो जाता था, जबकि कर्मी थाने में मौजूद
                                        # ही नहीं होता। अब: (क) यदि यह खुली ड्यूटी है और वापसी अभी
                                        # अनिश्चित है, तो चक्र बिल्कुल शुरू नहीं होगा — यह "🔙 वापसी
                                        # दर्ज करें" टैब में वापसी दर्ज होने पर ही शुरू होगा।
                                        # (ख) यदि वापसी की तारीख़ अभी से पता है, तो चक्र उसी वापसी-
                                        # तारीख़ से गिना जाएगा, प्रस्थान-तारीख़ से नहीं। बाकी सभी
                                        # (गैर-open-ended) विशेष ड्यूटी पर पहले जैसा ही व्यवहार रहेगा।
                                        if is_open_ended_duty:
                                            if open_ended_return_known == "हाँ (दिनांक/समय पता है)" and open_ended_return_dt:
                                                update_weekly_off_cycle(
                                                    assigned_thana, t_pno_special, t_meta_special['emp_name'],
                                                    t_meta_special['designation'], open_ended_return_dt.date(), full_duty_string
                                                )
                                            # ✅ वापसी अभी अनिश्चित — चक्र यहाँ शुरू नहीं होगा (आगे tab9 में होगा)
                                        else:
                                            update_weekly_off_cycle(
                                                assigned_thana, t_pno_special, t_meta_special['emp_name'],
                                                t_meta_special['designation'], special_date, full_duty_string
                                            )
                                        inserted_counter_special += 1

                                    conn_save_special.commit()
                                    cursor_save_special.close()
                                    conn_save_special.close()

                                    st.success(f"🎉 सफलता: {inserted_counter_special} जवानों की विशेष ड्यूटी {special_date.strftime('%d-%m-%Y')} के लिए लॉक हो गई।")

                                    special_grid_conn = get_db_connection()
                                    if special_grid_conn is not None:
                                        try:
                                            cursor_grid = special_grid_conn.cursor()
                                            cursor_grid.execute("SET NAMES utf8mb4;")
                                            q_special_grid = """
                                                SELECT pno_number AS 'PNO', emp_name AS 'नाम', rank_name AS 'पदनाम',
                                                       thana AS 'थाना', duty_details AS 'विशेष ड्यूटी'
                                                FROM duty_allocations
                                                WHERE duty_date = %s AND thana = %s
                                            """
                                            df_special_grid = pd.read_sql(q_special_grid, special_grid_conn, params=[special_date, assigned_thana])
                                            cursor_grid.close()
                                            special_grid_conn.close()
                                            if not df_special_grid.empty:
                                                def is_special_duty_row(text):
                                                    text = str(text or "")
                                                    return any(special_name in text for special_name in SPECIAL_DUTY_TYPES)
                                                df_special_grid = df_special_grid[df_special_grid['विशेष ड्यूटी'].apply(is_special_duty_row)].copy()
                                                if special_is_officer:
                                                    df_special_grid = df_special_grid[
                                                        df_special_grid['पदनाम'].astype(str).str.contains("उप निरीक्षक", case=False, na=False)
                                                    ].copy()
                                                if not df_special_grid.empty:
                                                    st.markdown("#### 📋 इस तिथि की विशेष ड्यूटी ग्रिड")
                                                    st.dataframe(df_special_grid.sort_values(by='नाम', kind='stable').reset_index(drop=True), use_container_width=True, hide_index=True)
                                                else:
                                                    st.info("📌 इस तिथि/थाने के लिए अभी कोई उप-निरीक्षक विशेष ड्यूटी रिकॉर्ड नहीं मिला।")
                                            else:
                                                st.info("📌 इस तिथि/थाने के लिए अभी कोई उप-निरीक्षक विशेष ड्यूटी रिकॉर्ड नहीं मिला।")
                                        except Exception as ex_grid:
                                            st.warning(f"विशेष ड्यूटी ग्रिड लोड नहीं हो सकी: {ex_grid}")
                                            if special_grid_conn.is_connected():
                                                special_grid_conn.close()

                                    st.markdown("#### 📋 विशेष ड्यूटी लाइव ग्रिड")
                                    special_live_conn = get_db_connection()
                                    if special_live_conn is not None:
                                        try:
                                            cursor_live = special_live_conn.cursor()
                                            cursor_live.execute("SET NAMES utf8mb4;")
                                            q_special_live = """
                                                SELECT duty_date AS 'तिथि', pno_number AS 'PNO', emp_name AS 'नाम', rank_name AS 'पदनाम',
                                                       thana AS 'थाना', duty_details AS 'विशेष ड्यूटी'
                                                FROM duty_allocations
                                                WHERE thana = %s
                                            """
                                            df_special_live = pd.read_sql(q_special_live, special_live_conn, params=[assigned_thana])
                                            cursor_live.close()
                                            special_live_conn.close()
                                            if not df_special_live.empty:
                                                df_special_live = df_special_live[df_special_live['विशेष ड्यूटी'].apply(lambda text: any(special_name in str(text or "") for special_name in SPECIAL_DUTY_TYPES))].copy()
                                                if special_is_officer:
                                                    df_special_live = df_special_live[
                                                        df_special_live['पदनाम'].astype(str).str.contains("उप निरीक्षक", case=False, na=False)
                                                    ].copy()
                                                if not df_special_live.empty:
                                                    st.dataframe(df_special_live.sort_values(by='तिथि', kind='stable').reset_index(drop=True), use_container_width=True, hide_index=True)
                                                else:
                                                    st.info("📌 इस थाने के लिए अभी कोई उप-निरीक्षक विशेष ड्यूटी रिकॉर्ड नहीं मिला।")
                                            else:
                                                st.info("📌 इस थाने के लिए अभी कोई उप-निरीक्षक विशेष ड्यूटी रिकॉर्ड नहीं मिला।")
                                        except Exception as ex_live:
                                            st.warning(f"लाइव विशेष ड्यूटी ग्रिड लोड नहीं हो सकी: {ex_live}")
                                            if special_live_conn.is_connected():
                                                special_live_conn.close()

                                    st.session_state.multiselect_key_counter += 1
                                    time.sleep(0.3)
                                    st.rerun()
                                except Error as ex_save_special:
                                    st.error(f"डेटाबेस राइटिंग विफलता: {ex_save_special}")
                                    if conn_save_special.is_connected():
                                        conn_save_special.close()

        if thana_selected_nav == "tab1" and not _is_special_selected:
 
            # ✅ FIX: date बदले तो multiselect key reset — dropdown auto-fresh
            if st.session_state.tab1_last_date != str(form_date):
                st.session_state.tab1_last_date = str(form_date)
                st.session_state.multiselect_key_counter += 1
 
            is_leave_selected = "अवकाश" in form_duty_main
            leave_start, leave_end = form_date, form_date
            leave_start_time, leave_end_time = dt_module.time(0, 0), dt_module.time(23, 59)
            leave_time_valid = True
            if is_leave_selected:
                st.error("⚠️ **अवकाश नियम:** आप एक बार में केवल 1 ही कर्मी का चयन कर सकते हैं।")
                st.markdown("##### 📅 पहले अवकाश अवधि चुनें — उपलब्ध सूची इसी अवधि के अनुसार बनेगी")
                lc_pre1, lc_pre2 = st.columns(2)
                with lc_pre1:
                    leave_start = st.date_input(
                        "अवकाश कब से", value=date.today(), min_value=date.today(), key="l_start_v1"
                    )
                    leave_start_time = st.time_input(
                        "⏰ अवकाश प्रारम्भ समय", value=dt_module.time(0, 0), key="l_start_time_v1"
                    )
                with lc_pre2:
                    leave_end = st.date_input(
                        "अवकाश कब तक", value=date.today(), min_value=date.today(), key="l_end_v1"
                    )
                    leave_end_time = st.time_input(
                        "⏰ अवकाश समाप्ति समय", value=dt_module.time(23, 59), key="l_end_time_v1"
                    )
                if leave_start == date.today() and datetime.combine(leave_start, leave_start_time) < datetime.now():
                    st.error("❌ प्रारम्भ समय वर्तमान (लाइव) समय से पहले का नहीं हो सकता। कृपया सही समय चुनें।")
                    leave_time_valid = False
                st.session_state['leave_start'] = leave_start
                st.session_state['leave_end'] = leave_end
                st.session_state['leave_start_time'] = leave_start_time
                st.session_state['leave_end_time'] = leave_end_time
                st.session_state['leave_time_valid'] = leave_time_valid
 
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
                # ✅ FIX 4: norm_pno से "231091828.0" → "231091828"
                df_th_employees['pno_clean'] = df_th_employees['pno_number'].apply(norm_pno)
 
                # ✅ FIX 5: busy_pnos — अब साझा फंक्शन से, हमेशा fresh व सही
                conn_filter = get_db_connection()
                busy_pnos = set()
                busy_duty_map = {}
                if conn_filter is not None:
                    try:
                        if is_leave_selected:
                            _lv_cursor_date = leave_start
                            while _lv_cursor_date <= leave_end:
                                _bp, _bd, _ = get_busy_employee_map(assigned_thana, _lv_cursor_date, conn=conn_filter)
                                busy_pnos |= _bp
                                busy_duty_map.update(_bd)
                                _lv_cursor_date += dt_module.timedelta(days=1)
                        else:
                            busy_pnos, busy_duty_map, _ = get_busy_employee_map(assigned_thana, form_date, conn=conn_filter)
                        conn_filter.close()
                    except Exception:
                        pass
                df_available = df_th_employees[~df_th_employees['pno_clean'].isin(busy_pnos)].copy()
                df_busy_today = df_th_employees[df_th_employees['pno_clean'].isin(busy_pnos)].copy()
 
                total_employees = len(df_th_employees)
                available_count = len(df_available)
                busy_count = len(df_busy_today)
 
                # ✅ FIX 7: Live counter — multiselect के ऊपर
                st.markdown(f"""
                    <div class="available-counter">
                        👮 कुल पंजीकृत कर्मी: <span>{total_employees}</span> &nbsp;|&nbsp;
                        ✅ ड्यूटी हेतु उपलब्ध: <span>{available_count}</span> &nbsp;|&nbsp;
                        🔴 पहले से व्यस्त / अवकाश पर: <span>{busy_count}</span>
                        &nbsp; (दिनांक: {form_date.strftime('%d-%m-%Y')})
                    </div>
                """, unsafe_allow_html=True)
 
                # Busy कर्मी — सिर्फ सूचना संदेश (विवरण अब यहाँ नहीं, "आज की ड्यूटी स्थिति (लाइव)" टैब में देखें)
                if not df_busy_today.empty:
                    st.info(
                        f"🔴 **{busy_count} कर्मी** {form_date.strftime('%d-%m-%Y')} को पहले से व्यस्त हैं "
                        f"(विवरण देखने के लिए हेडिंग **'📊 आज की ड्यूटी स्थिति (लाइव)'** टैब में देखें)।"
                    )
 
                # Label maps — सिर्फ available के लिए
                df_th_employees['label_ui'] = (
                    df_th_employees['emp_name'] + " (" +
                    df_th_employees['designation'] + " | PNO: " +
                    df_th_employees['pno_clean'] + ")"
                )
                df_available['label_ui'] = (
                    df_available['emp_name'] + " (" +
                    df_available['designation'] + " | PNO: " +
                    df_available['pno_clean'] + ")"
                )

                # ✅ FIX: t_pno lookup के लिए जरूरी maps — इनके बिना आगे 'ui_to_pno_map' NameError देता है
                ui_to_pno_map = dict(zip(df_th_employees['label_ui'], df_th_employees['pno_clean']))
                ui_to_pno_map_avail = dict(zip(df_available['label_ui'], df_available['pno_clean']))
                pno_to_data_map = df_th_employees.set_index('pno_clean').to_dict('index')
 
                # ✅ FIX 8: multiselect key — counter से, save पर ++
                ms_key = f"th_f_staff_{st.session_state.multiselect_key_counter}"
                # ✅ नई सुविधा: अवकाश व घंटे-आधारित (कार्यालय/संतरी/अन्य ड्यूटी समूह) को छोड़कर
                # बाकी सभी सामान्य ड्यूटी प्रकार में अब 'प्रस्थान + वापसी निश्चित/अनिश्चित' सुविधा —
                # बिल्कुल वैसी ही जैसी विशेष ड्यूटी के विवेचना/खेलकूद/सम्बद्धता/अन्य जगह ड्यूटी में है।
                # जान-बूझकर st.form() के बाहर रखा गया, ताकि रेडियो बटन तुरंत (बिना सबमिट) असर दिखाए।
                FIXED_TIME_MANUAL_DUTY_TYPES = {
                    "कार्यालय ड्यूटी", "संतरी ड्यूटी", "अन्य ड्यूटी", "रात्रि गश्त", "पिकेट/गश्त", "आकस्मिक ड्यूटी"
                }
                is_new_departure_return_duty = (
                    not is_leave_selected and form_duty_main not in FIXED_TIME_MANUAL_DUTY_TYPES
                )
                manual_departure_dt = None
                manual_return_known = None
                manual_return_dt = None
                if is_new_departure_return_duty:
                    st.markdown("#### 📅 प्रस्थान एवं वापसी विवरण")
                    mdep_c1, mdep_c2 = st.columns(2)
                    with mdep_c1:
                        mdep_date = st.date_input(
                            "प्रस्थान दिनांक (केवल आज की)", date.today(),
                            min_value=date.today(), max_value=date.today(),
                            key="manual_dep_date_v2"
                        )
                        mdep_time = st.time_input("प्रस्थान समय", value=dt_module.time(9, 0), key="manual_dep_time_v1")
                        manual_departure_dt = datetime.combine(mdep_date, mdep_time)
                    with mdep_c2:
                        manual_return_known = st.radio(
                            "क्या वापसी की दिनांक/समय अभी निश्चित है?",
                            ["नहीं (अभी अनिश्चित है)", "हाँ (दिनांक/समय पता है)"],
                            key="manual_return_known_v1"
                        )
                        if manual_return_known == "हाँ (दिनांक/समय पता है)":
                            mret_date = st.date_input("वापसी दिनांक (आज या उसके बाद की)", mdep_date, min_value=mdep_date, key=f"manual_ret_date_v1_{date.today().isoformat()}")
                            mret_time = st.time_input("वापसी समय", value=dt_module.time(18, 0), key="manual_ret_time_v1")
                            manual_return_dt = datetime.combine(mret_date, mret_time)
                    if manual_return_known == "नहीं (अभी अनिश्चित है)":
                        st.info("ℹ️ वापसी बाद में '🔙 वापसी दर्ज करें' टैब से दर्ज करें — तभी यह कर्मी दोबारा उपलब्ध सूची में आएगा।")
                with st.form("th_manual_form_v6"):
                    if available_count == 0:
                        st.warning(f"⚠️ {form_date.strftime('%d-%m-%Y')} को इस थाने के सभी कर्मियों की ड्यूटी / अवकाश पहले से लग चुका है।")
                    if is_leave_selected:
                        st.info(
                            f"📅 चयनित अवकाश अवधि: **{leave_start.strftime('%d-%m-%Y')} {leave_start_time.strftime('%H:%M')}** से "
                            f"**{leave_end.strftime('%d-%m-%Y')} {leave_end_time.strftime('%H:%M')}** तक "
                            f"(बदलने के लिए ऊपर 'ड्यूटी की दिनांक' सेक्शन देखें)"
                        )

                    # ✅ FIX: multiselect अब हर ड्यूटी टाइप में दिखेगा (पहले सिर्फ 'अवकाश' चुनने पर दिखता था)
                    # ✅ अवकाश में सिर्फ 1 कर्मी चुना जा सकता है, बाकी ड्यूटियों में जितने चाहें उतने
                    selected_ui_labels = st.multiselect(
                        f"ड्यूटी हेतु कर्मी चुनें — उपलब्ध: {available_count} कर्मी",
                        df_available['label_ui'].tolist(),
                        key=ms_key,
                        max_selections=(1 if is_leave_selected else None),
                        placeholder="यहाँ क्लिक करें और कर्मी खोजें..."
                    )

                    fc1, fc2 = st.columns(2)
 
                    fc1, fc2 = st.columns(2)
                    with fc1:
                        form_duty_desc = st.text_input(
                            "अतिरिक्त विवरण", "",
                            placeholder="उदा.: कोर्ट ड्यूटी",
                            key="th_f_desc_dt"
                        ).strip()
                    with fc2:
                        st.write("")
 
                    if form_duty_main in ["कार्यालय ड्यूटी"]:
                        st.markdown("#### ⏰ ड्यूटी अवधि (6-12 घंटे)")
                        # ✅ नई सुविधा: प्रारम्भ/समाप्ति के साथ अब दिनांक भी चुनें — ताकि रात की
                        # शिफ्ट जैसी ड्यूटी अगले दिन तक फैल सके, न कि सिर्फ आज तक सीमित रहे।
                        dtc1, dtc2 = st.columns(2)
                        with dtc1:
                            duty_start_date = st.date_input("प्रारम्भ दिनांक", value=form_date, min_value=date.today(), max_value=date.today(), key=f"th_duty_start_date_{date.today().isoformat()}")
                            duty_hours_start = st.time_input("प्रारम्भ समय", value=dt_module.time(9, 0), key="th_duty_start")
                        with dtc2:
                            duty_end_date = st.date_input("समाप्ति दिनांक", value=form_date, min_value=duty_start_date, key="th_duty_end_date")
                            duty_hours_end = st.time_input("समाप्ति समय", value=dt_module.time(17, 0), key="th_duty_end")
                        duty_start_dt_full = datetime.combine(duty_start_date, duty_hours_start)
                        duty_end_dt_full = datetime.combine(duty_end_date, duty_hours_end)
                        # ✅ नई सुविधा: यदि प्रारम्भ दिनांक आज की है, तो प्रारम्भ समय वर्तमान (लाइव)
                        # समय से पहले का नहीं होना चाहिए — तुरंत चेतावनी दिखाएँ।
                        if duty_start_date == date.today() and duty_start_dt_full < datetime.now():
                            st.error(
                                f"❌ प्रारम्भ समय वर्तमान समय ({datetime.now().strftime('%H:%M')}) से पहले का नहीं हो सकता। "
                                f"कृपया सही समय चुनें।"
                            )
                        form_duty_desc = (
                            f"{form_duty_desc} | {duty_start_dt_full.strftime('%d-%m-%Y %H:%M')} से {duty_end_dt_full.strftime('%d-%m-%Y %H:%M')}"
                            if form_duty_desc else
                            f"{duty_start_dt_full.strftime('%d-%m-%Y %H:%M')} से {duty_end_dt_full.strftime('%d-%m-%Y %H:%M')}"
                        )
                    elif form_duty_main == "संतरी ड्यूटी":
                        st.markdown("#### ⏰ ड्यूटी अवधि (3-6 घंटे)")
                        # ✅ नई सुविधा: प्रारम्भ/समाप्ति के साथ अब दिनांक भी चुनें
                        stc1, stc2 = st.columns(2)
                        with stc1:
                            sentry_start_date = st.date_input("प्रारम्भ दिनांक", value=form_date, min_value=date.today(), max_value=date.today(), key=f"th_sentry_start_date_{date.today().isoformat()}")
                            sentry_hours_start = st.time_input("प्रारम्भ समय", value=dt_module.time(6, 0), key="th_sentry_start")
                        with stc2:
                            sentry_end_date = st.date_input("समाप्ति दिनांक", value=form_date, min_value=sentry_start_date, key="th_sentry_end_date")
                            sentry_hours_end = st.time_input("समाप्ति समय", value=dt_module.time(12, 0), key="th_sentry_end")
                        sentry_start_dt_full = datetime.combine(sentry_start_date, sentry_hours_start)
                        sentry_end_dt_full = datetime.combine(sentry_end_date, sentry_hours_end)
                        # ✅ नई सुविधा: यदि प्रारम्भ दिनांक आज की है, तो प्रारम्भ समय वर्तमान (लाइव)
                        # समय से पहले का नहीं होना चाहिए — तुरंत चेतावनी दिखाएँ।
                        if sentry_start_date == date.today() and sentry_start_dt_full < datetime.now():
                            st.error(
                                f"❌ प्रारम्भ समय वर्तमान समय ({datetime.now().strftime('%H:%M')}) से पहले का नहीं हो सकता। "
                                f"कृपया सही समय चुनें।"
                            )
                        form_duty_desc = (
                            f"{form_duty_desc} | {sentry_start_dt_full.strftime('%d-%m-%Y %H:%M')} से {sentry_end_dt_full.strftime('%d-%m-%Y %H:%M')}"
                            if form_duty_desc else
                            f"{sentry_start_dt_full.strftime('%d-%m-%Y %H:%M')} से {sentry_end_dt_full.strftime('%d-%m-%Y %H:%M')}"
                        )
                    elif form_duty_main in {"अन्य ड्यूटी", "रात्रि गश्त", "पिकेट/गश्त", "आकस्मिक ड्यूटी"}:
                        st.markdown("#### ⏰ ड्यूटी अवधि")
                        # ✅ नई सुविधा: "अन्य ड्यूटी" के साथ अब "रात्रि गश्त", "पिकेट/गश्त" व
                        # "आकस्मिक ड्यूटी" के लिए भी प्रारम्भ/समाप्ति दिनांक व समय — ताकि समाप्ति
                        # समय बीतते ही कर्मी अपने-आप उपलब्ध सूची में वापस आ जाए।
                        atc1, atc2 = st.columns(2)
                        with atc1:
                            any_duty_start_date = st.date_input("प्रारम्भ दिनांक", value=form_date, min_value=date.today(), max_value=date.today(), key=f"th_any_duty_start_date_{date.today().isoformat()}")
                            any_duty_start_time = st.time_input("प्रारम्भ समय", value=dt_module.time(9, 0), key="th_any_duty_start_time")
                        with atc2:
                            any_duty_end_date = st.date_input("समाप्ति दिनांक", value=form_date, min_value=any_duty_start_date, key="th_any_duty_end_date")
                            any_duty_end_time = st.time_input("समाप्ति समय", value=dt_module.time(17, 0), key="th_any_duty_end_time")
                        any_duty_start_dt_full = datetime.combine(any_duty_start_date, any_duty_start_time)
                        any_duty_end_dt_full = datetime.combine(any_duty_end_date, any_duty_end_time)
                        # ✅ नई सुविधा: यदि प्रारम्भ दिनांक आज की है, तो प्रारम्भ समय वर्तमान (लाइव)
                        # समय से पहले का नहीं होना चाहिए — तुरंत चेतावनी दिखाएँ।
                        if any_duty_start_date == date.today() and any_duty_start_dt_full < datetime.now():
                            st.error(
                                f"❌ प्रारम्भ समय वर्तमान समय ({datetime.now().strftime('%H:%M')}) से पहले का नहीं हो सकता। "
                                f"कृपया सही समय चुनें।"
                            )
                        form_duty_desc = (
                            f"{form_duty_desc} | {any_duty_start_dt_full.strftime('%d-%m-%Y %H:%M')} से {any_duty_end_dt_full.strftime('%d-%m-%Y %H:%M')}"
                            if form_duty_desc else
                            f"{any_duty_start_dt_full.strftime('%d-%m-%Y %H:%M')} से {any_duty_end_dt_full.strftime('%d-%m-%Y %H:%M')}"
                        )
 
                    st.markdown("<br>", unsafe_allow_html=True)
                    bcol1, bcol2, bcol3 = st.columns([1.5, 1.5, 1])
                    with bcol1:
                        btn_save_manual = st.form_submit_button("💾 ड्यूटी लॉक करें", use_container_width=True)
                    with bcol2:
                        btn_reset = st.form_submit_button("🔄 रीसेट करें", use_container_width=True)
 
                    if btn_reset:
                        st.session_state.multiselect_key_counter += 1
                        st.info("✅ फॉर्म रीसेट हो गया!")
                        st.rerun()
 
                    if btn_save_manual:
                        if not selected_ui_labels:
                            st.error("❌ कृपया कर्मचारियों का चयन करें।")
                        else:
                            validation_passed = True
                            if "अवकाश" in form_duty_main and not st.session_state.get('leave_time_valid', True):
                                st.error("❌ कृपया ऊपर दिखाई गई अवकाश समय की त्रुटि पहले ठीक करें।")
                                validation_passed = False
                                validation_passed = True
                            if "अवकाश" in form_duty_main and not st.session_state.get('leave_time_valid', True):
                                st.error("❌ कृपया ऊपर दिखाई गई अवकाश समय की त्रुटि पहले ठीक करें।")
                                validation_passed = False
                            if is_leave_selected and len(selected_ui_labels) > 1:
                                st.error("❌ अवकाश हेतु एक बार में केवल 1 ही कर्मी चुना जा सकता है।")
                                validation_passed = False
                            if form_duty_main in {"अन्य ड्यूटी", "रात्रि गश्त", "पिकेट/गश्त", "आकस्मिक ड्यूटी"}:
                                if any_duty_end_dt_full <= any_duty_start_dt_full:
                                    st.error("❌ समाप्ति दिनांक/समय, प्रारम्भ दिनांक/समय के बाद का होना चाहिए।")
                                    validation_passed = False
                                if any_duty_start_date < date.today():
                                    st.error("❌ प्रारम्भ दिनांक आज से पहले की नहीं हो सकती।")
                                    validation_passed = False
                                elif any_duty_start_date == date.today() and any_duty_start_dt_full < datetime.now():
                                    st.error(f"❌ प्रारम्भ समय वर्तमान समय ({datetime.now().strftime('%H:%M')}) से पहले का नहीं हो सकता।")
                                    validation_passed = False
                            if is_new_departure_return_duty and manual_return_known == "हाँ (दिनांक/समय पता है)" and manual_return_dt and manual_departure_dt and manual_return_dt <= manual_departure_dt:
                                st.error("❌ वापसी दिनांक/समय, प्रस्थान दिनांक/समय के बाद का होना चाहिए।")
                                validation_passed = False
                            if form_duty_main in ["कार्यालय ड्यूटी"]:
                                # ✅ FIX: अब घण्टे-गणना पूरी दिनांक+समय (duty_start_dt_full/duty_end_dt_full)
                                # के आधार पर होगी, ताकि अगले दिन तक फैली ड्यूटी की सही गणना हो
                                duty_duration = (duty_end_dt_full - duty_start_dt_full).total_seconds() / 3600
                                if duty_duration < 6 or duty_duration > 12:
                                    st.error(f"❌ {form_duty_main} के लिए 6-12 घंटे होने चाहिए। आपने {duty_duration:.1f} घंटे चुने।")
                                    validation_passed = False
                                # ✅ नई सुविधा: बैकडेट/बैक-टाइम रोकना (फॉर्म सबमिट के समय भी जाँच)
                                if duty_start_date < date.today():
                                    st.error("❌ प्रारम्भ दिनांक आज से पहले की नहीं हो सकती।")
                                    validation_passed = False
                                elif duty_start_date == date.today() and duty_start_dt_full < datetime.now():
                                    st.error(f"❌ प्रारम्भ समय वर्तमान समय ({datetime.now().strftime('%H:%M')}) से पहले का नहीं हो सकता।")
                                    validation_passed = False
                            elif form_duty_main == "संतरी ड्यूटी":
                                # ✅ FIX: अब घण्टे-गणना पूरी दिनांक+समय के आधार पर होगी
                                sentry_duration = (sentry_end_dt_full - sentry_start_dt_full).total_seconds() / 3600
                                if sentry_duration < 3 or sentry_duration > 6:
                                    st.error(f"❌ संतरी ड्यूटी के लिए 3-6 घंटे होने चाहिए। आपने {sentry_duration:.1f} घंटे चुने।")
                                    validation_passed = False
                                # ✅ नई सुविधा: बैकडेट/बैक-टाइम रोकना (फॉर्म सबमिट के समय भी जाँच)
                                if sentry_start_date < date.today():
                                    st.error("❌ प्रारम्भ दिनांक आज से पहले की नहीं हो सकती।")
                                    validation_passed = False
                                elif sentry_start_date == date.today() and sentry_start_dt_full < datetime.now():
                                    st.error(f"❌ प्रारम्भ समय वर्तमान समय ({datetime.now().strftime('%H:%M')}) से पहले का नहीं हो सकता।")
                                    validation_passed = False
 
                            if validation_passed:
                                conn = get_db_connection()
                                if conn is not None:
                                    try:
                                        cursor = conn.cursor()
                                        cursor.execute("SET NAMES utf8mb4;")
                                        full_duty_string = form_duty_main
                                        if form_duty_desc:
                                            full_duty_string += f" - {form_duty_desc}"
 
                                        if "अवकाश" in form_duty_main:
                                            l_start = st.session_state.get('leave_start', form_date)
                                            l_end = st.session_state.get('leave_end', form_date)
                                            l_start_time = st.session_state.get('leave_start_time', dt_module.time(0, 0))
                                            l_end_time = st.session_state.get('leave_end_time', dt_module.time(23, 59))
                                            full_duty_string += (
                                                f" | {datetime.combine(l_start, l_start_time).strftime('%d-%m-%Y %H:%M')} से "
                                                f"{datetime.combine(l_end, l_end_time).strftime('%d-%m-%Y %H:%M')}"
                                            )
                                        elif is_new_departure_return_duty and manual_departure_dt:
                                            # ✅ FIX: प्रस्थान/वापसी की जानकारी अब असल में सेव होगी —
                                            # पहले यह जानकारी सिर्फ स्क्रीन पर दिखती थी, सेव होते वक़्त
                                            # पूरी तरह छूट जाती थी (इसीलिए न तारीख़ सेव होती थी, न
                                            # 'वापसी दर्ज करें' टैब में दिखता था, न सही समय पर खाली होता था)।
                                            full_duty_string += f" | प्रस्थान: {manual_departure_dt.strftime('%d.%m.%Y %H:%M')}"
                                            if manual_return_known == "हाँ (दिनांक/समय पता है)" and manual_return_dt:
                                                full_duty_string += f" | वापसी: {manual_return_dt.strftime('%d-%m-%Y %H:%M')}"
                                                l_start = manual_departure_dt.date()
                                                l_end = manual_return_dt.date()
                                            else:
                                                full_duty_string += " | (वापसी दर्ज होना शेष)"
                                                l_start = manual_departure_dt.date()
                                                l_end = date(2099, 12, 31)
                                        else:
                                            l_start = l_end = form_date
 
                                        conflict_found = False
                                        _mn_busy_all = set()
                                        if l_end == date(2099, 12, 31):
                                            # ✅ FIX: अनिश्चित-वापसी (2099 sentinel) में सिर्फ प्रस्थान
                                            # वाली तारीख़ जांचें — l_start से l_end तक लूप चलाना यहाँ
                                            # व्यावहारिक रूप से अनन्त समय लेगा।
                                            _mn_bp, _mn_bd, _ = get_busy_employee_map(assigned_thana, l_start, conn=conn)
                                            _mn_busy_all |= _mn_bp
                                        else:
                                            _mn_cursor_date = l_start
                                            while _mn_cursor_date <= l_end:
                                                _mn_bp, _mn_bd, _ = get_busy_employee_map(assigned_thana, _mn_cursor_date, conn=conn)
                                                _mn_busy_all |= _mn_bp
                                                _mn_cursor_date += dt_module.timedelta(days=1)
                                        for ui_item in selected_ui_labels:
                                            t_pno = ui_to_pno_map.get(ui_item) or ui_to_pno_map_avail.get(ui_item)
                                            if not t_pno:
                                                continue
                                            if norm_pno(t_pno) in _mn_busy_all:
                                                st.error(f"❌ कर्मी (PNO: {t_pno}) इस अवधि में पहले से ड्यूटी पर है!")
                                                conflict_found = True
                                                break
 
                                        if not conflict_found:
                                            inserted_counter = 0
                                            lf = l_start if ("अवकाश" in form_duty_main or is_new_departure_return_duty) else None
                                            lt = l_end if ("अवकाश" in form_duty_main or is_new_departure_return_duty) else None
 
                                            for ui_item in selected_ui_labels:
                                                t_pno = ui_to_pno_map.get(ui_item) or ui_to_pno_map_avail.get(ui_item)
                                                if not t_pno:
                                                    continue
                                                t_meta = pno_to_data_map[t_pno]

                                                # ✅ नई सुविधा: यदि यह कर्मी अवकाश (किसी भी प्रकार) पर जा रहा
                                                # है और उसका पहले से कोई साप्ताहिक अवकाश अवकाश-शुरुआत की
                                                # तारीख़ पर या उसके बाद तय था, तो वह पुराना चक्र रद्द हो जाएगा।
                                                if lf and lt:
                                                    cancel_upcoming_weekly_off_if_needed(assigned_thana, t_pno, lf)
 
                                                if lf and lt and lt != date(2099, 12, 31):
                                                    # ✅ मौजूदा व्यवहार (अवकाश व वापसी-निश्चित प्रस्थान ड्यूटी) —
                                                    # पूरी अवधि की हर तारीख़ पर एक-एक रिकॉर्ड सेव होगा
                                                    current_d = lf
                                                    while current_d <= lt:
                                                        q_insert_m = """
                                                            INSERT INTO duty_allocations
                                                            (duty_date, pno_number, emp_name, rank_name, thana, duty_details, leave_from, leave_to)
                                                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                                                            ON DUPLICATE KEY UPDATE
                                                            duty_details=%s, leave_from=%s, leave_to=%s,
                                                            thana=%s, emp_name=%s, rank_name=%s
                                                        """
                                                        cursor.execute(q_insert_m, [
                                                            current_d, t_pno, t_meta['emp_name'],
                                                            t_meta['designation'], assigned_thana,
                                                            full_duty_string, lf, lt,
                                                            full_duty_string, lf, lt,
                                                            assigned_thana, t_meta['emp_name'], t_meta['designation']
                                                        ])
                                                        import datetime as _dt
                                                        current_d += _dt.timedelta(days=1)
                                                    if is_new_departure_return_duty:
                                                        update_weekly_off_cycle(
                                                            assigned_thana, t_pno, t_meta['emp_name'],
                                                            t_meta['designation'], lt, full_duty_string
                                                        )
                                                else:
                                                    # ✅ नई सुविधा: वापसी-अनिश्चित प्रस्थान ड्यूटी (2099 sentinel) —
                                                    # सिर्फ एक ही रिकॉर्ड, प्रस्थान-तारीख़ पर, leave_from/leave_to
                                                    # सहित — वापसी दर्ज करने तक हमेशा 'व्यस्त' दिखेगा।
                                                    _ins_duty_date = lf if lf is not None else form_date
                                                    q_insert_m = """
                                                        INSERT INTO duty_allocations
                                                        (duty_date, pno_number, emp_name, rank_name, thana, duty_details, leave_from, leave_to)
                                                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                                                        ON DUPLICATE KEY UPDATE
                                                        duty_details=%s, leave_from=%s, leave_to=%s,
                                                        thana=%s, emp_name=%s, rank_name=%s
                                                    """
                                                    cursor.execute(q_insert_m, [
                                                        _ins_duty_date, t_pno, t_meta['emp_name'],
                                                        t_meta['designation'], assigned_thana, full_duty_string,
                                                        lf, lt,
                                                        full_duty_string, lf, lt,
                                                        assigned_thana, t_meta['emp_name'], t_meta['designation']
                                                    ])
                                                    if is_new_departure_return_duty:
                                                        pass  # वापसी अनिश्चित — चक्र यहाँ शुरू नहीं होगा, Tab9 में होगा
                                                    elif "अवकाश" not in form_duty_main and form_duty_main not in ["गैर हाजिर", "निलम्बित"]:
                                                        update_weekly_off_cycle(
                                                            assigned_thana, t_pno, t_meta['emp_name'],
                                                            t_meta['designation'], form_date, full_duty_string
                                                        )
                                                    elif form_duty_main in ["गैर हाजिर", "निलम्बित"]:
                                                        cancel_upcoming_weekly_off_if_needed(assigned_thana, t_pno, form_date)
                                                inserted_counter += 1
 
                                            conn.commit()
                                            cursor.close()
                                            conn.close()
 
                                            st.success(
                                                f"🎉 सफलता: {inserted_counter} जवानों का ड्यूटी रिकॉर्ड "
                                                f"{form_date.strftime('%d-%m-%Y')} के लिए लॉक हो गया।"
                                            )
 
                                            if "अवकाश" in form_duty_main:
                                                st.info("📢 अवकाश लॉक हो गया। अगले कर्मी का अवकाश जोड़ें।")
                                                st.session_state['leave_start'] = None
                                                st.session_state['leave_end'] = None
 
                                            # ✅ FIX 9: counter++ → multiselect fresh, busy list reload
                                            st.session_state.multiselect_key_counter += 1
                                            time.sleep(0.3)
                                            st.rerun()
                                    except Error as ex_m_db:
                                        st.error(f"डेटाबेस राइटिंग विफलता: {ex_m_db}")
                                        if conn.is_connected(): conn.close()
 
            else:
                st.warning("⚠️ इस थाने का कोई स्टाफ उपलब्ध नहीं है।")
 
        # =====================================================================
        # THANA TAB 2: Auto Duty
        # =====================================================================
        elif thana_selected_nav == "tab2":
            st.markdown(f"#### 🤖 {assigned_thana} - ऑटो-ड्यूटी आवंटन")
            local_auto_date = st.date_input(
                "आवंटन तिथि का चयन करें (केवल आज की)",
                date.today(),
                min_value=date.today(),
                max_value=date.today(),
                key=f"th_auto_date_v6_{date.today().isoformat()}"
            )
 
            st.markdown("---")
            
 
            # Excel Upload
            st.markdown("---")
            st.markdown("##### 📊 Excel से ड्यूटी पॉइंट अपलोड करें")
 
            with st.expander("📥 Excel फाइल अपलोड करें", expanded=False):
                st.markdown("""
                <div style='background:#e8f4f8; padding:10px; border-radius:6px; color:#000;'>
                <b>📋 Excel Format (कुल 10 कॉलम, सभी अनिवार्य):</b><br>
                Col 1: क्रम_सं | Col 2: ड्यूटी_का स्थान (थाना स्थानीय के समस्त कर्मी विवरण टैब के कॉलम 5 में उपलब्ध नामित ड्यूटी का स्थान से सटीक मिलान अनिवार्य) | Col 3: ड्यूटी_प्वाइंट | Col 4: ड्यूटी_विवरण<br>
                Col 5: पदनाम | Col 6: कर्मी_संख्या | Col 7: दिनांक_से (DD-MM-YYYY) | Col 8: समय_से (HH:MM)<br>
                Col 9: दिनांक_तक (DD-MM-YYYY) | Col 10: समय_तक (HH:MM)<br><br>
                ⭐ <b>होमगार्ड / पी0आर0डी0 हेतु विशेष नियम:</b> यदि Col 5 (पदनाम) में 'होमगार्ड' या
                'पी0आर0डी0' लिखा है, तो Col 2 (ड्यूटी_प्रकार) में 'दिन' या 'रात्रि' शब्द अवश्य लिखें
                (जैसे: 'होमगार्ड दिन ड्यूटी' या 'पी0आर0डी0 रात्रि ड्यूटी') — तभी उसी पारी में नामित
                कर्मियों में से रैंडमली चयन होगा।
                </div>
                """, unsafe_allow_html=True)

                uploaded_excel = st.file_uploader("Excel (.xlsx/.xlsm) फाइल चुनें", type=["xlsx", "xlsm"], key="excel_duty_upload")

                if uploaded_excel is not None:
                    try:
                        df_excel_raw = pd.read_excel(uploaded_excel)
                        if df_excel_raw.shape[1] < 10:
                            st.error("❌ Excel फाइल में कुल 10 कॉलम होने अनिवार्य हैं। कृपया निर्धारित प्रारूप में फाइल दोबारा तैयार करें।")
                        else:
                            df_excel_raw = df_excel_raw.iloc[:, :10].copy()
                            df_excel_raw.columns = [
                                'क्रम_सं', 'ड्यूटी_प्रकार', 'ड्यूटी_प्वाइंट', 'ड्यूटी_विवरण',
                                'पदनाम', 'कर्मी_संख्या', 'दिनांक_से', 'समय_से', 'दिनांक_तक', 'समय_तक'
                            ]

                            # ✅ FIX: टेक्स्ट कॉलम में आगे-पीछे लगे गलती से आए स्पेस को अपने-आप हटाना
                            for _strip_col in ['ड्यूटी_प्रकार', 'ड्यूटी_प्वाइंट', 'ड्यूटी_विवरण', 'पदनाम']:
                                df_excel_raw[_strip_col] = df_excel_raw[_strip_col].apply(
                                    lambda v: str(v).strip() if not pd.isna(v) else v
                                )

                            existing_designated_types_check = get_designated_duty_type_options(assigned_thana)

                            def _parse_excel_date_only(val):
                                if pd.isna(val):
                                    return None
                                if isinstance(val, (pd.Timestamp, datetime)):
                                    return (val.to_pydatetime() if isinstance(val, pd.Timestamp) else val).date()
                                if isinstance(val, date) and not isinstance(val, datetime):
                                    return val
                                val_str = str(val).strip()
                                if not val_str:
                                    return None
                                try:
                                    return datetime.strptime(val_str, "%d-%m-%Y").date()
                                except Exception:
                                    return None

                            def _parse_excel_time_only(val):
                                if pd.isna(val):
                                    return None
                                if isinstance(val, dt_module.time):
                                    return val
                                if isinstance(val, (pd.Timestamp, datetime)):
                                    return (val.to_pydatetime() if isinstance(val, pd.Timestamp) else val).time()
                                val_str = str(val).strip()
                                if not val_str:
                                    return None
                                for fmt_try in ("%H:%M", "%H:%M:%S"):
                                    try:
                                        return datetime.strptime(val_str, fmt_try).time()
                                    except Exception:
                                        continue
                                return None

                            def _combine_excel_dt(date_val, time_val):
                                d_part = _parse_excel_date_only(date_val)
                                t_part = _parse_excel_time_only(time_val)
                                if d_part is None or t_part is None:
                                    return None
                                return datetime.combine(d_part, t_part)

                            row_errors = []
                            for ex_idx, ex_row in df_excel_raw.iterrows():
                                crm_val = ex_row['क्रम_सं']
                                crm_label = str(crm_val).strip() if not pd.isna(crm_val) else f"पंक्ति {ex_idx + 2}"

                                if pd.isna(crm_val) or str(crm_val).strip() == "":
                                    row_errors.append(f"पंक्ति {ex_idx + 2} पर 'क्रम_सं' खाली है — कृपया क्रम संख्या भरें।")
                                    continue
                                if pd.isna(ex_row['ड्यूटी_प्रकार']) or str(ex_row['ड्यूटी_प्रकार']).strip() == "":
                                    row_errors.append(f"क्रम संख्या {crm_label} पर 'ड्यूटी_प्रकार' खाली है — कृपया सही प्रारूप में भरें।")
                                else:
                                    _ex_duty_type_val_check = str(ex_row['ड्यूटी_प्रकार']).strip()
                                    _ex_designation_check = str(ex_row['पदनाम']).strip() if not pd.isna(ex_row['पदनाम']) else ""
                                    _is_hg_prd_row_check = _ex_designation_check in {"होमगार्ड", "पी0आर0डी0", "होमगार्ड(महिला)", "पी0आर0डी0(महिला)"}
                                    if not _is_hg_prd_row_check and _ex_duty_type_val_check not in existing_designated_types_check:
                                        row_errors.append(
                                            f"क्रम संख्या {crm_label} पर चुना गया ड्यूटी प्रकार '{_ex_duty_type_val_check}' "
                                            f"'थाना स्थानीय के समस्त कर्मी विवरण' टैब के 'ड्यूटी का स्थान' सूची में मौजूद नहीं है — "
                                            f"कृपया वहां से सही नाम चुनकर भरें, या वहीं से पहले नया प्रकार जोड़ें।"
                                        )
                                if pd.isna(ex_row['ड्यूटी_प्वाइंट']) or str(ex_row['ड्यूटी_प्वाइंट']).strip() == "":
                                    row_errors.append(f"क्रम संख्या {crm_label} पर 'ड्यूटी_प्वाइंट' खाली है — कृपया सही प्रारूप में भरें।")
                                if pd.isna(ex_row['ड्यूटी_विवरण']) or str(ex_row['ड्यूटी_विवरण']).strip() == "":
                                    row_errors.append(f"क्रम संख्या {crm_label} पर 'ड्यूटी_विवरण' खाली है — कृपया सही प्रारूप में भरें।")

                                VALID_DESIGNATION_LIST_FOR_EXCEL = [
                                   "प्रभारी निरीक्षक", "थाना प्रभारी/थानाध्यक्ष","निरीक्षक","निरीक्षक अपराध","अतिरिक्त निरीक्षक", "वरिष्ठ उप निरीक्षक", "उप निरीक्षक", "महिला उप निरीक्षक",
                          "मुख्य आरक्षी","महिला मुख्य आरक्षी", "आरक्षी", "महिला आरक्षी","रिक्रूट आरक्षी","रिक्रूट महिला आरक्षी",
                          "आरक्षी चालक", "मुख्य आरक्षी चालक", "कांस्टेबल मुंशी", "हेड मोहर्रिर","एच0सी0पी0",
                         "कम्प्यूटर ऑपरेटर ग्रेड-ए", "कम्प्यूटर ऑपरेटर ग्रेड-बी","पैरोकार","कोर्ट पैरोकार",
                         "पी0आर0डी0","पी0आर0डी0(महिला)", "होमगार्ड","होमगार्ड(महिला)",  "चौकीदार"
                                ]

                                if pd.isna(ex_row['पदनाम']) or str(ex_row['पदनाम']).strip() == "":
                                    row_errors.append(f"क्रम संख्या {crm_label} पर 'पदनाम' खाली है — कृपया सही प्रारूप में भरें।")
                                elif str(ex_row['पदनाम']).strip() not in VALID_DESIGNATION_LIST_FOR_EXCEL:
                                    row_errors.append(
                                        f"क्रम संख्या {crm_label} पर 'पदनाम' — '{str(ex_row['पदनाम']).strip()}' मान्य पदनाम-सूची में "
                                        f"नहीं है। मान्य पदनाम: {', '.join(VALID_DESIGNATION_LIST_FOR_EXCEL)}"
                                    )
                                else:
                                    ex_designation_val = str(ex_row['पदनाम']).strip()
                                    ex_duty_type_check = str(ex_row['ड्यूटी_प्रकार']).strip() if not pd.isna(ex_row['ड्यूटी_प्रकार']) else ""
                                    if ex_designation_val in {"होमगार्ड", "पी0आर0डी0", "होमगार्ड(महिला)", "पी0आर0डी0(महिला)"}:
                                        if not (("दिन" in ex_duty_type_check) or ("रात्रि" in ex_duty_type_check) or ("रात" in ex_duty_type_check)):
                                            row_errors.append(
                                                f"क्रम संख्या {crm_label} पर पदनाम '{ex_designation_val}' है, इसलिए "
                                                f"'ड्यूटी_प्रकार' कॉलम में 'दिन' या 'रात्रि' शब्द लिखना अनिवार्य है "
                                                f"(जैसे 'होमगार्ड दिन ड्यूटी')।"
                                            )

                                cnt_val = ex_row['कर्मी_संख्या']
                                if pd.isna(cnt_val) or str(cnt_val).strip() == "":
                                    row_errors.append(f"क्रम संख्या {crm_label} पर 'कर्मी_संख्या' खाली है — कृपया संख्या भरें।")
                                else:
                                    try:
                                        if int(float(str(cnt_val).strip())) <= 0:
                                            row_errors.append(f"क्रम संख्या {crm_label} पर 'कर्मी_संख्या' 1 या उससे अधिक होनी चाहिए।")
                                    except Exception:
                                        row_errors.append(f"क्रम संख्या {crm_label} पर 'कर्मी_संख्या' सही प्रारूप (संख्या) में नहीं है।")

                                dt_start = _combine_excel_dt(ex_row['दिनांक_से'], ex_row['समय_से'])
                                dt_end = _combine_excel_dt(ex_row['दिनांक_तक'], ex_row['समय_तक'])
                                if dt_start is None:
                                    row_errors.append(f"क्रम संख्या {crm_label} पर 'दिनांक_से'/'समय_से' खाली/गलत प्रारूप में है — कृपया दिनांक DD-MM-YYYY व समय HH:MM प्रारूप में भरें।")
                                if dt_end is None:
                                    row_errors.append(f"क्रम संख्या {crm_label} पर 'दिनांक_तक'/'समय_तक' खाली/गलत प्रारूप में है — कृपया दिनांक DD-MM-YYYY व समय HH:MM प्रारूप में भरें।")
                                if dt_start is not None and dt_end is not None and dt_end <= dt_start:
                                    row_errors.append(f"क्रम संख्या {crm_label} पर 'दिनांक_तक/समय_तक', 'दिनांक_से/समय_से' के बाद का होना चाहिए।")
                                # ✅ नई सुविधा: Excel का 'दिनांक_से' हमेशा ऊपर चुनी गई "आवंटन तिथि"
                                # (local_auto_date) से मेल खाना चाहिए — वरना duty_date कॉलम में
                                # गलत तारीख़ सेव होकर busy-check/उपलब्धता की गणना गड़बड़ा सकती है
                                # (खासकर advance में कई दिनों की ड्यूटी एक साथ प्लान करते समय)।
                                if dt_start is not None and dt_start.date() != local_auto_date:
                                    row_errors.append(
                                        f"क्रम संख्या {crm_label} पर 'दिनांक_से' ({dt_start.strftime('%d-%m-%Y')}) "
                                        f"ऊपर चुनी गई 'आवंटन तिथि' ({local_auto_date.strftime('%d-%m-%Y')}) से मेल नहीं खाता — "
                                        f"कृपया या तो Excel में यह तारीख़ ठीक करें, या ऊपर सही 'आवंटन तिथि' चुनें।"
                                    )

                            if row_errors:
                                st.error("❌ Excel फाइल अपलोड नहीं हो सकी — कृपया निम्न त्रुटियाँ सुधारकर पुनः अपलोड करें:")
                                for err_msg in row_errors:
                                    st.warning(f"⚠️ {err_msg}")
                            else:
                                df_excel = df_excel_raw.copy()
                                df_excel['कर्मी_संख्या'] = df_excel['कर्मी_संख्या'].apply(lambda v: int(float(str(v).strip())))
                                # ✅ नई सुविधा: ग्रिड में जोड़ने से पहले डिमांड बनाम सप्लाई जांच —
                                # ताकि कोई भी ड्यूटी बिना बताए चुपचाप न छूटे।
                                HG_PRD_SET_CHK = {"होमगार्ड", "पी0आर0डी0"}
                                conn_dvs = get_db_connection()
                                df_emp_dvs = pd.DataFrame(columns=['designation', 'designated_duty_type', 'shift_type'])
                                if conn_dvs is not None:
                                    try:
                                        cursor_dvs = conn_dvs.cursor()
                                        cursor_dvs.execute("SET NAMES utf8mb4;")
                                        cursor_dvs.execute(
                                            "SELECT designation, designated_duty_type, shift_type FROM employees WHERE Thana = %s",
                                            [assigned_thana]
                                        )
                                        df_emp_dvs = pd.DataFrame(
                                            cursor_dvs.fetchall(),
                                            columns=['designation', 'designated_duty_type', 'shift_type']
                                        )
                                        cursor_dvs.close()
                                    except Exception:
                                        pass
                                    finally:
                                        conn_dvs.close()

                                # ✅ पूरे थाने में उस रैंक के कुल कर्मी (नामित समूह से बाहर के भी) —
                                # ताकि अलर्ट में बताया जा सके कि fallback से पूरा हो सकता है या नहीं
                                df_emp_rank_totals_dvs = df_emp_dvs.groupby('designation').size().to_dict()

                                dvs_rows = []
                                for _, dvs_r in df_excel.iterrows():
                                    dvs_rk = str(dvs_r['पदनाम']).strip()
                                    dvs_dt = str(dvs_r['ड्यूटी_प्रकार']).strip()
                                    dvs_need = int(dvs_r['कर्मी_संख्या'])
                                    if dvs_rk in HG_PRD_SET_CHK:
                                        if "रात्रि" in dvs_dt or "रात" in dvs_dt:
                                            dvs_group_label = f"{dvs_rk} | पारी: रात्रि की ड्यूटी"
                                            dvs_avail = int(((df_emp_dvs['designation'] == dvs_rk) & (df_emp_dvs['shift_type'] == "रात्रि की ड्यूटी")).sum())
                                        elif "दिन" in dvs_dt:
                                            dvs_group_label = f"{dvs_rk} | पारी: दिन की ड्यूटी"
                                            dvs_avail = int(((df_emp_dvs['designation'] == dvs_rk) & (df_emp_dvs['shift_type'] == "दिन की ड्यूटी")).sum())
                                        else:
                                            dvs_group_label = f"{dvs_rk} | पारी अस्पष्ट"
                                            dvs_avail = 0
                                    else:
                                        dvs_group_label = f"{dvs_rk} | नामित ड्यूटी प्रकार: {dvs_dt}"
                                        dvs_avail = int(((df_emp_dvs['designation'] == dvs_rk) & (df_emp_dvs['designated_duty_type'] == dvs_dt)).sum())
                                    dvs_rows.append({
                                        "समूह": dvs_group_label, "मांग": dvs_need, "उपलब्ध": dvs_avail,
                                        "थाने में कुल इस पद के कर्मी": int(df_emp_rank_totals_dvs.get(dvs_rk, 0))
                                    })

                                df_dvs = pd.DataFrame(dvs_rows).groupby(
                                    ["समूह", "थाने में कुल इस पद के कर्मी"], as_index=False
                                ).agg({"मांग": "sum", "उपलब्ध": "max"})
                                df_dvs["कमी"] = df_dvs["मांग"] - df_dvs["उपलब्ध"]
                                df_dvs_short = df_dvs[df_dvs["कमी"] > 0].reset_index(drop=True)

                                _demand_ok_key = f"excel_demand_ok_{uploaded_excel.file_id}"
                                render_grid_button = True

                                if not df_dvs_short.empty and not st.session_state.get(_demand_ok_key, False):
                                    render_grid_button = False
                                    st.error("⚠️ कुछ ड्यूटी स्थानों पर मांगी गई संख्या, उपलब्ध नामित/पारी कर्मियों से अधिक है:")
                                    df_dvs_short_display = df_dvs_short.rename(columns={
                                        "समूह": "पद | ड्यूटी प्रकार / पारी", "मांग": "कुल मांग", "उपलब्ध": "नामित/पारी में उपलब्ध"
                                    })
                                    st.dataframe(df_dvs_short_display, use_container_width=True, hide_index=True)
                                    st.warning(
                                        "यहाँ मांगी गई संख्या, इस विशेष 'नामित प्रकार/पारी' में उपलब्ध कर्मियों से ज़्यादा है। "
                                        "**यदि आप 'आगे बढ़ें' दबाते हैं** — तो कमी वाले पद, थाने के **किसी अन्य हेड/सामान्य ड्यूटी हेड** "
                                        "के फ्री कर्मियों से पूरे किए जाएंगे (बशर्ते वे उस दिन कहीं और ड्यूटी पर न हों) — यानी अगर "
                                        "थाने में इस पद के कर्मी कहीं और भी उपलब्ध हों तो ड्यूटी पूरी लगेगी। **अगर उस पद का कोई भी "
                                        "कर्मी थाने में कहीं भी खाली नहीं बचा**, तभी जितने उपलब्ध होंगे उतनी ही ड्यूटी लगेगी।"
                                    )
                                    dvs_btn_col1, dvs_btn_col2 = st.columns(2)
                                    with dvs_btn_col1:
                                        if st.button("🔧 सही करें (एक्सेल हटाएं)", key=f"btn_dvs_fix_{uploaded_excel.file_id}", use_container_width=True):
                                            st.session_state.pop('excel_duty_upload', None)
                                            st.session_state.pop(_demand_ok_key, None)
                                            st.info("ℹ️ कृपया एक्सेल फाइल मानक के अनुसार लगाकर पुनः अपलोड करें।")
                                            time.sleep(1.5)
                                            st.rerun()
                                    with dvs_btn_col2:
                                        if st.button("➡️ आगे बढ़ें (अन्य फ्री कर्मियों से भी भरा जाएगा)", key=f"btn_dvs_proceed_{uploaded_excel.file_id}", type="primary", use_container_width=True):
                                            st.session_state[_demand_ok_key] = True
                                            st.rerun()

                                if render_grid_button:
                                    _grid_btn_key = f"btn_excel_to_grid_{uploaded_excel.file_id}"
                                    if st.button("📋 ग्रिड में जोड़ें", key=_grid_btn_key, use_container_width=True):
                                        RESTRICTED_PATROL_DUTY_TYPES = {"रात्रि गश्त", "पिकेट/गश्त"}
                                        EXCLUDED_DESIGNATIONS_FOR_PATROL = {
                                            "महिला आरक्षी", "महिला मुख्य आरक्षी",
                                            "महिला उप निरीक्षक", "महिला निरीक्षक",
                                            "आरक्षी (चालक)", "मुख्य आरक्षी (चालक)"
                                        }
                                        _allow_fallback_batch = st.session_state.get(_demand_ok_key, False)
                                        skipped_excel_rows = 0
                                        added_excel_rows = 0
                                        for _, ex_row in df_excel.iterrows():
                                            ex_duty_type_val = str(ex_row['ड्यूटी_प्रकार']).strip()
                                            ex_rank_val = str(ex_row['पदनाम']).strip()
                                            if ex_duty_type_val in RESTRICTED_PATROL_DUTY_TYPES and ex_rank_val in EXCLUDED_DESIGNATIONS_FOR_PATROL:
                                                skipped_excel_rows += 1
                                                continue
                                            st.session_state.thana_points_list.append({
                                                "name": str(ex_row['ड्यूटी_प्वाइंट']).strip(),
                                                "rank": ex_rank_val,
                                                "count": int(ex_row['कर्मी_संख्या']),
                                                "duty_type": ex_duty_type_val,
                                                "desc": str(ex_row['ड्यूटी_विवरण']).strip(),
                                                "start_dt": _combine_excel_dt(ex_row['दिनांक_से'], ex_row['समय_से']),
                                                "end_dt": _combine_excel_dt(ex_row['दिनांक_तक'], ex_row['समय_तक']),
                                                "allow_fallback": _allow_fallback_batch
                                            })
                                            added_excel_rows += 1
                                        if skipped_excel_rows > 0:
                                            st.warning(
                                                f"⚠️ {skipped_excel_rows} पंक्तियाँ छोड़ी गईं — 'रात्रि गश्त'/'पिकेट-गश्त' हेतु "
                                                f"महिला/चालक पदनाम की ऑटो-ड्यूटी मान्य नहीं है।"
                                            )
                                        st.success(f"✅ {added_excel_rows} ड्यूटी पॉइंट ग्रिड में जोड़ दिए गए!")
                                        st.session_state.excel_grid_btn_counter += 1
                                        st.session_state.pop('excel_duty_upload', None)
                                        st.session_state.pop(_demand_ok_key, None)
                                        st.rerun()
                    except Exception as e_xl:
                        st.error(f"❌ Excel त्रुटि: {e_xl}")
 
            # नफरी इंडिकेटर
            st.markdown("---")
            conn_nafri = get_db_connection()
            if conn_nafri is not None:
                try:
                    cursor_nafri = conn_nafri.cursor()
                    cursor_nafri.execute("SET NAMES utf8mb4;")
                    df_l_all = pd.read_sql(
                        "SELECT pno_number, emp_name, designation, designated_duty_type, shift_type FROM employees WHERE Thana = %s ORDER BY emp_name ASC",
                        conn_nafri, params=[assigned_thana]
                    )
                    # ✅ FIX: पदनाम में कोई छिपा स्पेस हो (पुराना डेटा) तो भी मैच हो जाए
                    if not df_l_all.empty:
                        df_l_all['designation'] = df_l_all['designation'].astype(str).str.strip()
                    df_l_busy = pd.DataFrame()
                    conn_nafri.close()
                    l_busy_pnos_nafri, l_busy_details_nafri, l_leave_span_nafri = get_busy_employee_map(
                        assigned_thana, local_auto_date
                    )
                    l_busy_map = {}
                    l_just_freed_pnos = set()
                    for pk in l_busy_pnos_nafri:
                        lf_lt = l_leave_span_nafri.get(pk, (None, None))
                        l_busy_map[pk] = {
                            'duty': l_busy_details_nafri.get(pk, ''),
                            'leave_from': lf_lt[0],
                            'leave_to': lf_lt[1]
                        }
 
                    if not df_l_all.empty:
                        df_l_all['PNO_Clean'] = df_l_all['pno_number'].apply(norm_pno)
                        l_free_pool = []
                        l_reserved_pool = []
                        l_leave_pool = []
 
                        for _, r_loc in df_l_all.iterrows():
                            p_k = r_loc['PNO_Clean']
                            bdata = l_busy_map.get(p_k)
                            if bdata:
                                duty_str = str(bdata['duty'])
                                lf = bdata['leave_from']
                                lt = bdata['leave_to']
                                if "अवकाश" in duty_str:
                                    lf_str = lf.strftime('%d-%m-%Y') if lf and str(lf) not in ['None', 'NaT'] else "—"
                                    lt_str = lt.strftime('%d-%m-%Y') if lt and str(lt) not in ['None', 'NaT'] else "—"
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
 
                        st.markdown(
                            f"📊 **नफरी:** कुल: **{len(df_l_all)}** | ड्यूटी पर: **{len(l_reserved_pool)}** | "
                            f"अवकाश पर: **{len(l_leave_pool)}** | उपलब्ध: **{len(l_free_pool)}**"
                        )
 
                        if l_leave_pool:
                            st.markdown("<p style='color:#cc6600; font-weight:bold;'>🏖️ अवकाश पर कर्मी:</p>", unsafe_allow_html=True)
                            st.dataframe(pd.DataFrame(l_leave_pool).reset_index(drop=True), use_container_width=True)
 
                        if l_reserved_pool:
                            st.markdown("<p style='color:#ffc107; font-weight:bold;'>⚠️ अन्य ड्यूटी पर कर्मी:</p>", unsafe_allow_html=True)
                            st.dataframe(pd.DataFrame(l_reserved_pool).reset_index(drop=True), use_container_width=True)
 
                        th_final_selected_pnos = []
                        if l_free_pool:
                            st.markdown("#### ✅ उपलब्ध बल (पदवार सूची)")
 
                            if 'select_all_state' not in st.session_state:
                                st.session_state.select_all_state = True
                            st.checkbox(
                                "✅ सभी पदों के कर्मियों का चयन करें (All Select/Deselect)",
                                key="master_select_all",
                                on_change=toggle_all_selection
                            )
 
                            df_free = pd.DataFrame(l_free_pool)
                            # ✅ FIX: "अभी-अभी टाइम-ओवर से फ्री हुए" कर्मियों को हर पद-समूह
                            # में सबसे नीचे रखें — मैनुअल ड्यूटी में तो सब दिखेंगे ही, पर
                            # ऑटो-ड्यूटी में इनकी बारी सबसे आखिर में आएगी (नीचे जगह 3 देखें)।
                            df_free['just_freed_flag'] = df_free['PNO_Clean'].apply(
                                lambda p: p in l_just_freed_pnos
                            )
                            df_free = df_free.sort_values(by='just_freed_flag', kind='stable').reset_index(drop=True)
                            grouped_free = df_free.groupby('designation', sort=False)
 
                            designation_tab_labels = ["👉 पद चुनें"] + [
                                f"👮 {designation} ({len(group)})" for designation, group in grouped_free
                            ]
                            designation_tabs = st.tabs(designation_tab_labels)

                            with designation_tabs[0]:
                                st.info("ℹ️ ऊपर किसी पद के टैब पर क्लिक करें, उसी पद के कर्मियों की सूची यहाँ दिखेगी।")

                            for tab_item, (designation, group) in zip(designation_tabs[1:], grouped_free):
                                with tab_item:
                                    cols = st.columns(2)
                                    for idx, row in group.reset_index().iterrows():
                                        p_code_l = str(row['PNO_Clean'])
                                        with cols[idx % 2]:
                                            is_checked = st.checkbox(
                                                f"{row['emp_name']} [PNO: {p_code_l}]",
                                                value=st.session_state.get(f"th_chk_pno_{p_code_l}", True),
                                                key=f"th_chk_pno_{p_code_l}"
                                            )
                                            if is_checked:
                                                th_final_selected_pnos.append(p_code_l)

                            if st.session_state.thana_points_list:
                                st.markdown("<hr>", unsafe_allow_html=True)
                                st.markdown("#### 📋 चयनित ड्यूटी पॉइंट सूची (Excel से जोड़े गए)")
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
                                    df_avail = pd.DataFrame(l_free_pool)
                                    avail_summary = df_avail.groupby('designation').size().reset_index(name='उपलब्ध संख्या')
                                    avail_summary.columns = ['पदनाम', 'उपलब्ध संख्या']
                                    alert_lines = " | ".join([f"{row['पदनाम']}: **{row['उपलब्ध संख्या']}**" for _, row in avail_summary.iterrows()])
                                    st.info(f"📢 **{assigned_thana} — वर्तमान उपलब्ध बल:** {alert_lines}")
                                    st.session_state['show_duty_confirm'] = True
                                    st.rerun()
 
                            if st.session_state.get('show_duty_confirm', False):
                                st.warning("⚠️ ऊपर दी गई उपलब्ध नफरी के अनुसार ड्यूटी आवंटन होगा। आगे बढ़ें?")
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
                                        # ✅ FIX: पहले सामान्य रैंडम शफल, फिर "अभी-अभी टाइम-ओवर से
                                        # फ्री हुए" कर्मियों को नीचे धकेलें — ताकि ऑटो-ड्यूटी में पहले
                                        # वही कर्मी चुने जाएँ जो कब से खाली हैं, और यह कर्मी सिर्फ
                                        # तभी चुना जाए जब उस पद के बाकी सब कर्मी कम पड़ जाएँ।
                                        df_l_pool['just_freed_flag'] = df_l_pool['PNO_Clean'].apply(
                                            lambda p: p in l_just_freed_pnos
                                        )
                                        df_l_shuffled = (
                                            df_l_pool.sample(frac=1)
                                            .sort_values(by='just_freed_flag', kind='stable')
                                            .reset_index(drop=True)
                                        )
 
                                        l_success_counter = 0
                                        # ✅ FIX: अब थाना-विशिष्ट कस्टम नामित ड्यूटी प्रकार भी शामिल
                                        DESIGNATED_RESTRICTED_TYPES_SET = set(get_designated_duty_type_options(assigned_thana))
                                        # ✅ नई सुविधा: होमगार्ड/पी0आर0डी0 पदनाम हेतु पारी (दिन/रात्रि) आधारित चयन
                                        HOMEGUARD_PRD_DESIGNATIONS = {"होमगार्ड", "पी0आर0डी0", "होमगार्ड(महिला)", "पी0आर0डी0(महिला)"}

                                        for t_pt in st.session_state.thana_points_list:
                                            req_rk = t_pt["rank"]
                                            req_ct = t_pt["count"]
                                            req_nm = t_pt["name"]
                                            req_duty_type_val = str(t_pt.get('duty_type', '')).strip()
                                            allow_fallback_pt = bool(t_pt.get("allow_fallback", False))

                                            if t_pt.get("start_dt") and t_pt.get("end_dt"):
                                                req_nm = (
                                                    "\u200b"
                                                    f"{t_pt.get('duty_type', '')} | {req_nm}"
                                                    f"{(' - ' + t_pt['desc']) if t_pt.get('desc') else ''} | "
                                                    f"{t_pt['start_dt'].strftime('%d-%m-%Y %H:%M')} से "
                                                    f"{t_pt['end_dt'].strftime('%d-%m-%Y %H:%M')}"
                                                )

                                            # ✅ पहले उसी रैंक का पूरा फ्री पूल निकालें (fallback के लिए ज़रूरी)
                                            df_l_rank_pool = df_l_shuffled[df_l_shuffled['designation'] == req_rk]
                                            df_l_matched = df_l_rank_pool.copy()
                                            is_restricted_group = False
                                            restriction_label = ""

                                            if req_rk in HOMEGUARD_PRD_DESIGNATIONS:
                                                if "रात्रि" in req_duty_type_val or "रात" in req_duty_type_val:
                                                    required_shift_val = "रात्रि की ड्यूटी"
                                                elif "दिन" in req_duty_type_val:
                                                    required_shift_val = "दिन की ड्यूटी"
                                                else:
                                                    required_shift_val = None

                                                if required_shift_val is None:
                                                    st.error(
                                                        f"❌ '{req_nm}' पॉइंट हेतु '{req_rk}' पदनाम के लिए Excel के "
                                                        f"'ड्यूटी_प्रकार' कॉलम में 'दिन' या 'रात्रि' शब्द होना अनिवार्य है — "
                                                        f"जैसे 'होमगार्ड दिन ड्यूटी' या 'पी0आर0डी0 रात्रि ड्यूटी'।"
                                                    )
                                                    continue
                                                is_restricted_group = True
                                                restriction_label = f"'{required_shift_val}' हेतु नामित '{req_rk}'"
                                                df_l_matched = df_l_matched[df_l_matched['shift_type'] == required_shift_val]

                                            elif req_duty_type_val in DESIGNATED_RESTRICTED_TYPES_SET:
                                                is_restricted_group = True
                                                restriction_label = f"'{req_duty_type_val}' में नामित '{req_rk}'"
                                                df_l_matched = df_l_matched[df_l_matched['designated_duty_type'] == req_duty_type_val]

                                                # राउण्ड-रॉबिन रोटेशन (सिर्फ नामित समूह पर लागू)
                                                rotation_last_used_map = {}
                                                conn_rot = get_db_connection()
                                                if conn_rot is not None:
                                                    try:
                                                        cursor_rot = conn_rot.cursor()
                                                        cursor_rot.execute("SET NAMES utf8mb4;")
                                                        cursor_rot.execute("""
                                                            SELECT pno_number, last_used_date
                                                            FROM designated_duty_rotation
                                                            WHERE thana_name = %s AND duty_type_name = %s
                                                        """, [assigned_thana, req_duty_type_val])
                                                        for r_pno_rot, r_date_rot in cursor_rot.fetchall():
                                                            rotation_last_used_map[norm_pno(r_pno_rot)] = r_date_rot
                                                        cursor_rot.close()
                                                    except Exception:
                                                        pass
                                                    finally:
                                                        conn_rot.close()

                                                def _rotation_sort_key(pno_val):
                                                    last_used = rotation_last_used_map.get(pno_val)
                                                    return (last_used is not None, last_used or date.min)

                                                df_l_matched = df_l_matched.copy()
                                                df_l_matched['__rotation_sort__'] = df_l_matched['PNO_Clean'].apply(_rotation_sort_key)
                                                df_l_matched = df_l_matched.sort_values(by='__rotation_sort__', kind='stable').drop(columns='__rotation_sort__')

                                            # ✅ नई सुविधा: कमी होने पर fallback — allow_fallback_pt=True होने पर
                                            # नामित/पारी-समूह में कमी होते ही उसी रैंक के बाकी फ्री कर्मियों
                                            # (सामान्य/अन्य हेड) से बचे हुए पद पूरे किए जाएंगे।
                                            narrow_pnos_used = []

                                            if is_restricted_group and len(df_l_matched) < req_ct:
                                                if allow_fallback_pt:
                                                    narrow_selected = df_l_matched.head(len(df_l_matched))
                                                    narrow_pnos_used = narrow_selected['PNO_Clean'].tolist()
                                                    remaining_needed = req_ct - len(narrow_pnos_used)
                                                    df_l_general_remaining = df_l_rank_pool[~df_l_rank_pool['PNO_Clean'].isin(narrow_pnos_used)]
                                                    fallback_selected = df_l_general_remaining.head(remaining_needed)
                                                    df_l_final_selected = pd.concat([narrow_selected, fallback_selected])
                                                    if not fallback_selected.empty:
                                                        st.info(
                                                            f"ℹ️ ड्यूटी स्थान '{t_pt['name']}' हेतु {restriction_label} पद के केवल "
                                                            f"{len(narrow_pnos_used)} कर्मी उपलब्ध थे — बाकी {len(fallback_selected)} पद "
                                                            f"थाने के अन्य फ्री {req_rk} कर्मियों (सामान्य/अन्य हेड) से पूरे किए गए।"
                                                        )
                                                    if len(df_l_final_selected) < req_ct:
                                                        st.warning(
                                                            f"⚠️ ड्यूटी स्थान '{t_pt['name']}' हेतु {req_rk} पद का कोई भी कर्मी थाने में "
                                                            f"कहीं भी खाली नहीं बचा — इसलिए केवल {len(df_l_final_selected)} कर्मी ही लग सके "
                                                            f"({req_ct} मांगे गए थे)।"
                                                        )
                                                else:
                                                    st.warning(
                                                        f"⚠️ ड्यूटी स्थान **'{t_pt['name']}'** हेतु {restriction_label} पद के आपने "
                                                        f"**{req_ct}** कर्मी मांगे हैं, परन्तु इस समय केवल **{len(df_l_matched)}** कर्मी "
                                                        f"ही उपलब्ध हैं। कृपया संख्या दोबारा जांचकर सही करें।"
                                                    )
                                                    df_l_final_selected = df_l_matched.head(req_ct)
                                                    narrow_pnos_used = df_l_final_selected['PNO_Clean'].tolist()
                                            else:
                                                df_l_final_selected = df_l_matched.head(req_ct)
                                                narrow_pnos_used = df_l_final_selected['PNO_Clean'].tolist()
                                                if len(df_l_final_selected) < req_ct:
                                                    st.warning(
                                                        f"⚠️ ड्यूटी स्थान **'{t_pt['name']}'** हेतु आपने **{req_ct} {req_rk}** कर्मी दिए हैं, "
                                                        f"परन्तु इस समय आपके पास इस पद ({req_rk}) के केवल **{len(df_l_final_selected)}** कर्मी "
                                                        f"ही उपलब्ध हैं। कृपया संख्या दोबारा जांचकर सही करें और पुनः प्रयास करें।"
                                                    )

                                            if df_l_final_selected.empty:
                                                continue

                                            for _, l_row in df_l_final_selected.iterrows():
                                                cursor_auto.execute("""
                                                    INSERT INTO duty_allocations
                                                    (duty_date, pno_number, emp_name, rank_name, thana, duty_details)
                                                    VALUES (%s, %s, %s, %s, %s, %s)
                                                    ON DUPLICATE KEY UPDATE
                                                    duty_details=%s, thana=%s, emp_name=%s, rank_name=%s
                                                """, [
                                                    local_auto_date, l_row['PNO_Clean'], l_row['emp_name'],
                                                    req_rk, assigned_thana, req_nm,
                                                    req_nm, assigned_thana, l_row['emp_name'], req_rk
                                                ])
                                                l_success_counter += 1
                                                # ✅ नई सुविधा: साप्ताहिक अवकाश चक्र अपडेट — ऑटो-ड्यूटी पर भी
                                                update_weekly_off_cycle(
                                                    assigned_thana, l_row['PNO_Clean'], l_row['emp_name'],
                                                    req_rk, local_auto_date, strip_duty_datetime_range(req_nm)
                                                )

                                                # ✅ रोटेशन सिर्फ उन्हीं के लिए अपडेट करें जो असल में नामित समूह से आए हैं
                                                if req_duty_type_val in DESIGNATED_RESTRICTED_TYPES_SET and l_row['PNO_Clean'] in narrow_pnos_used:
                                                    cursor_auto.execute("""
                                                        INSERT INTO designated_duty_rotation
                                                        (thana_name, pno_number, duty_type_name, last_used_date)
                                                        VALUES (%s, %s, %s, %s)
                                                        ON DUPLICATE KEY UPDATE last_used_date = %s
                                                    """, [
                                                        assigned_thana, l_row['PNO_Clean'], req_duty_type_val,
                                                        local_auto_date, local_auto_date
                                                    ])

                                            df_l_shuffled = df_l_shuffled[~df_l_shuffled['PNO_Clean'].isin(df_l_final_selected['PNO_Clean'].tolist())]
 
                                        conn_auto.commit()
                                        cursor_auto.close()
                                        st.success(f"🎉 {l_success_counter} कर्मियों की ऑटो-ड्यूटी जनरेट।")
                                        st.markdown("---")
 
                                        try:
                                            cursor_auto_display = conn_auto.cursor()
                                            cursor_auto_display.execute("SET NAMES utf8mb4;")
                                            q_auto_display = """
                                                SELECT emp_name AS 'कर्मी का नाम', rank_name AS 'पदनाम',
                                                       duty_details AS 'ड्यूटी पॉइंट'
                                                FROM duty_allocations
                                                WHERE duty_date = %s AND thana = %s
                                                ORDER BY rank_name, emp_name
                                            """
                                            df_auto_display = pd.read_sql(q_auto_display, conn_auto, params=[local_auto_date, assigned_thana])
                                            if not df_auto_display.empty:
                                                df_auto_display = df_auto_display.sort_values(
                                                    by='ड्यूटी पॉइंट', kind='stable'
                                                ).reset_index(drop=True)
                                                df_auto_display.insert(0, 'क्रम सं.', range(1, len(df_auto_display) + 1))
                                                st.markdown("### 🤖 ऑटो-ड्यूटी - आज का विवरण")
                                                st.info(f"📊 कुल: {len(df_auto_display)} कर्मी")
                                                st.dataframe(df_auto_display, use_container_width=True, hide_index=True)
                                            cursor_auto_display.close()
                                        except Exception:
                                            pass
 
                                        conn_auto.close()
                                        st.session_state.thana_points_list = []
                                        time.sleep(0.5)
                                        st.rerun()
                                    except Exception as ex_l_engine:
                                        st.error(f"त्रुटि: {ex_l_engine}")
                        else:
                            st.warning("⚠️ कोई कर्मी फ्री पूल में उपलब्ध नहीं।")
                except Exception as e_th_a:
                    st.error(f"सिस्टम एरर: {e_th_a}")
            else:
                st.error("डेटाबेस कनेक्शन विफल!")
 
        # =====================================================================
        # THANA TAB 3: Staff Management
        # =====================================================================
        elif thana_selected_nav == "tab3":
            st.markdown(f"#### 👤 {assigned_thana} - नया कर्मी जोड़ें / कर्मी विवरण")

            # ✅ नई सुविधा: थाना-विशिष्ट कस्टम नामित ड्यूटी प्रकार भी ड्रॉपडाउन में शामिल करें
            dynamic_designated_options = get_designated_duty_type_options(assigned_thana)
            dynamic_designated_full_options = ["-- लागू नहीं (सामान्य ड्यूटी हेतु) --"] + dynamic_designated_options
 
            DESIGNATION_LIST = [
                "प्रभारी निरीक्षक", "थाना प्रभारी/थानाध्यक्ष","निरीक्षक","निरीक्षक अपराध","अतिरिक्त निरीक्षक", "वरिष्ठ उप निरीक्षक", "उप निरीक्षक", "महिला उप निरीक्षक",
                                          "मुख्य आरक्षी","महिला मुख्य आरक्षी", "आरक्षी", "महिला आरक्षी","रिक्रूट आरक्षी","रिक्रूट महिला आरक्षी",
                                          "आरक्षी चालक", "मुख्य आरक्षी चालक", "कांस्टेबल मुंशी", "हेड मोहर्रिर","एच0सी0पी0",
                                         "कम्प्यूटर ऑपरेटर ग्रेड-ए", "कम्प्यूटर ऑपरेटर ग्रेड-बी","पैरोकार","कोर्ट पैरोकार",
                                         "पी0आर0डी0","पी0आर0डी0(महिला)", "होमगार्ड","होमगार्ड(महिला)",  "चौकीदार"
            ]
 
            st.markdown("---")
            st.markdown("##### ➕ नया कर्मी जोड़ें")

            # ✅ FIX: अब st.form का प्रयोग नहीं — क्योंकि होमगार्ड/पी0आर0डी0 पदनाम चुनते ही
            # तुरंत बगल में "ड्यूटी प्रकार (पारी)" ड्रॉपडाउन दिखाना है, जो st.form के अन्दर
            # सम्भव नहीं है (form के अन्दर बदलाव सिर्फ सेव बटन दबाने पर ही दिखते हैं)।
            ec1, ec2, ec3 = st.columns(3)
            with ec1:
                new_pno = st.text_input("🔢 पी०एन०ओ० नंबर (PNO)", placeholder="उदा० 12345678", key="new_emp_pno").strip()
                new_mobile = st.text_input("📱 मोबाइल नम्बर", placeholder="10 अंकों का मोबाइल नंबर", key="new_emp_mobile", max_chars=10).strip()
            with ec2:
                new_name = st.text_input("👤 कर्मी का नाम", placeholder="पूरा नाम दर्ज करें", key="new_emp_name").strip()
                new_designation = st.selectbox("🎖️ पदनाम (Designation)", DESIGNATION_LIST, key="new_emp_designation")
            with ec3:
                # ✅ नई सुविधा: होमगार्ड / पी0आर0डी0 पदनाम चुनते ही तुरंत "ड्यूटी प्रकार (पारी)"
                # ड्रॉपडाउन बगल में दिखेगा — सिर्फ 2 विकल्प: दिन की ड्यूटी / रात्रि की ड्यूटी
                new_shift_type = None
                if new_designation in {"होमगार्ड", "पी0आर0डी0", "होमगार्ड(महिला)", "पी0आर0डी0(महिला)"}:
                    new_shift_type = st.selectbox(
                        "⏰ ड्यूटी प्रकार (पारी) *",
                        ["-- चयन करें --", "दिन की ड्यूटी", "रात्रि की ड्यूटी"],
                        key="new_emp_shift_type",
                        help="यह कर्मी हमेशा दिन में ड्यूटी करेगा या रात्रि में — यहाँ चुनें। 'विशेष ड्यूटी' टैब में होमगार्ड/पी0आर0डी0 ड्यूटी लगाते समय इसी पारी के अनुसार कर्मी रैंडमली चुने जाएँगे।"
                    )
                new_designated_duty = st.selectbox(
                    "📋 ड्यूटी का स्थान",
                    dynamic_designated_full_options,
                    key="new_emp_designated_duty",
                    help="यदि यह कर्मी हमेशा किसी निश्चित ड्यूटी (जैसे कार्यालय ड्यूटी) के लिए ही नामित है, तो यहाँ चुनें। ऑटो-ड्यूटी (Excel) में उसी ड्यूटी प्रकार के लिए सिर्फ नामित कर्मी ही चुने जाएँगे।"
                )

            st.markdown("<br>", unsafe_allow_html=True)
            btn_add_emp = st.button("💾 कर्मी जोड़ें / सेव करें", use_container_width=True, key="btn_add_emp_thana_v1")

            if btn_add_emp:
                if not new_pno:
                    st.error("❌ कृपया PNO नंबर दर्ज करें!")
                elif not new_name:
                    st.error("❌ कृपया कर्मी का नाम दर्ज करें!")
                elif new_mobile and (not new_mobile.isdigit() or len(new_mobile) != 10):
                    st.error("❌ मोबाइल नंबर 10 अंकों का होना चाहिए!")
                elif new_designation in {"होमगार्ड", "पी0आर0डी0", "होमगार्ड(महिला)", "पी0आर0डी0(महिला)"} and new_shift_type == "-- चयन करें --":
                    st.error("❌ होमगार्ड/पी0आर0डी0 हेतु कृपया 'ड्यूटी प्रकार (पारी)' — दिन/रात्रि — अवश्य चुनें!")
                else:
                    conn_add = get_db_connection()
                    if conn_add is not None:
                        try:
                            cursor_add = conn_add.cursor()
                            cursor_add.execute("SET NAMES utf8mb4;")
                            cursor_add.execute(
                                "SELECT pno_number, emp_name, Thana FROM employees WHERE pno_number = %s",
                                [new_pno]
                            )
                            existing = cursor_add.fetchone()
                            if existing:
                                st.warning(f"⚠️ यह PNO ({new_pno}) पहले से दर्ज है! नाम: {existing[1]}, थाना: {existing[2]}")
                            else:
                                designated_duty_val = (
                                    new_designated_duty
                                    if new_designated_duty in dynamic_designated_options
                                    else None
                                )
                                shift_type_val = (
                                    new_shift_type
                                    if new_designation in {"होमगार्ड", "पी0आर0डी0", "होमगार्ड(महिला)", "पी0आर0डी0(महिला)"} and new_shift_type in {"दिन की ड्यूटी", "रात्रि की ड्यूटी"}
                                    else None
                                )
                                cursor_add.execute(
                                    "INSERT INTO employees (pno_number, emp_name, designation, Thana, mobile_number, designated_duty_type, shift_type) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                                    [new_pno, new_name, new_designation, assigned_thana, new_mobile if new_mobile else None, designated_duty_val, shift_type_val]
                                )
                                conn_add.commit()
                                st.success(f"🎉 कर्मी **{new_name}** (PNO: {new_pno}) को **{assigned_thana}** में सफलतापूर्वक जोड़ दिया गया!")
                                # ✅ FIX: सेव सफल होने पर सभी इनपुट अपने डिफ़ॉल्ट/खाली रूप में आ जाएँ
                                for _clr_key in ["new_emp_pno", "new_emp_name", "new_emp_mobile",
                                                 "new_emp_designated_duty", "new_emp_shift_type"]:
                                    if _clr_key in st.session_state:
                                        del st.session_state[_clr_key]
                                time.sleep(1)
                                st.rerun()
                        except Exception as e_add:
                            st.error(f"डेटाबेस सेव त्रुटि: {e_add}")
                        finally:
                            if conn_add.is_connected():
                                cursor_add.close()
                                conn_add.close()

            # ✅ नई सुविधा: ऊपर वाले "नामित ड्यूटी प्रकार" ड्रॉपडाउन में नया कस्टम प्रकार जोड़ें
            st.markdown("---")
            st.markdown("##### ➕ नई नामित ड्यूटी  स्थान जोड़ें (ऊपर वाले ड्रॉपडाउन में जुड़ेगी)")
            st.caption("यहाँ जो नाम जोड़ेंगे, वह ऊपर 'नामित ड्यूटी स्थान' ड्रॉपडाउन में आ जाएगा। फिर उस प्रकार में जितने कर्मी चाहें, कर्मी जोड़ते/एडिट करते समय असाइन कर दें।")

            # ✅ FIX: सिर्फ session_state.pop() से Streamlit में हमेशा भरोसे से टेक्स्ट-बॉक्स
            # खाली नहीं होता — इसलिए बाकी फॉर्म्स (multiselect_key_counter) जैसा ही
            # counter-आधारित dynamic-key तरीका अपनाया, जो पक्का काम करता है।
            if 'ddt_input_key_counter' not in st.session_state:
                st.session_state.ddt_input_key_counter = 0

            ddt_col_input, ddt_col_btn = st.columns([3, 1])
            with ddt_col_input:
                new_designated_type_name = st.text_input(
                    "नए नामित ड्यूटी स्थान का नाम", placeholder="उदा०: गश्त ड्यूटी, कोर्ट ड्यूटी",
                    key=f"txt_new_designated_type_{st.session_state.ddt_input_key_counter}"
                )
            with ddt_col_btn:
                st.write("")
                st.write("")
                if st.button("💾 सुरक्षित करें", type="secondary", use_container_width=True, key="btn_new_designated_type_v1"):
                    if new_designated_type_name.strip() == "":
                        st.error("⚠️ कृपया ड्यूटी प्रकार का नाम खाली न छोड़ें!")
                    elif new_designated_type_name.strip() in DESIGNATED_DUTY_TYPES:
                        st.warning("⚠️ यह प्रकार पहले से मौजूद है (स्थायी सूची में)।")
                    else:
                        conn_ddt_add = get_db_connection()
                        if conn_ddt_add is not None:
                            try:
                                cursor_ddt_add = conn_ddt_add.cursor()
                                cursor_ddt_add.execute("SET NAMES utf8mb4;")
                                cursor_ddt_add.execute(
                                    "INSERT IGNORE INTO thana_designated_duty_types (thana_name, duty_type_name) VALUES (%s, %s)",
                                    [assigned_thana, new_designated_type_name.strip()]
                                )
                                conn_ddt_add.commit()
                                if cursor_ddt_add.rowcount > 0:
                                    st.success(f"🎉 '{new_designated_type_name.strip()}' सफलतापूर्वक जोड़ा गया! अब यह ऊपर के ड्रॉपडाउन में उपलब्ध है।")
                                    # ✅ FIX: counter बढ़ाने से अगली बार टेक्स्ट-बॉक्स की key बदल
                                    # जाती है, जिससे वह हमेशा खाली दिखती है (pop() से ज़्यादा भरोसेमंद)
                                    st.session_state.ddt_input_key_counter += 1
                                    time.sleep(1.5)
                                    st.rerun()
                                else:
                                    st.warning("⚠️ यह प्रकार पहले से इस थाने में मौजूद है।")
                            except Exception as e_ddt_add:
                                st.error(f"त्रुटि: {e_ddt_add}")
                            finally:
                                cursor_ddt_add.close()
                                conn_ddt_add.close()

            # =====================================================================
            # ✅ नई सुविधा: ग़लत/अनावश्यक नामित ड्यूटी प्रकार हटाने का विकल्प —
            # सिर्फ इस थाने के कस्टम प्रकार हटाए जा सकते हैं (स्थायी 2 — "कार्यालय
            # ड्यूटी"/"अन्य ड्यूटी" — कभी नहीं हटाई जा सकतीं, वे हार्डकोडेड हैं)।
            # =====================================================================
            with st.expander("🗑️ ग़लत/अनावश्यक नामित ड्यूटी प्रकार हटाएं", expanded=False):
                conn_ddt_list = get_db_connection()
                thana_custom_ddt_list = []
                if conn_ddt_list is not None:
                    try:
                        cursor_ddt_list = conn_ddt_list.cursor()
                        cursor_ddt_list.execute("SET NAMES utf8mb4;")
                        cursor_ddt_list.execute(
                            "SELECT duty_type_name FROM thana_designated_duty_types WHERE thana_name = %s ORDER BY duty_type_name ASC",
                            [assigned_thana]
                        )
                        thana_custom_ddt_list = [row[0] for row in cursor_ddt_list.fetchall()]
                        cursor_ddt_list.close()
                        conn_ddt_list.close()
                    except Exception as e_ddt_list:
                        st.error(f"सूची लोड त्रुटि: {e_ddt_list}")
                        if conn_ddt_list.is_connected():
                            conn_ddt_list.close()

                if not thana_custom_ddt_list:
                    st.info("ℹ️ इस थाने का कोई कस्टम नामित ड्यूटी प्रकार अभी तक जोड़ा नहीं गया है (सिर्फ स्थायी 'कार्यालय ड्यूटी'/'अन्य ड्यूटी' उपलब्ध हैं, जो हटाई नहीं जा सकतीं)।")
                else:
                    st.caption("नीचे जिन प्रकारों को हटाना है, उन्हें टिक करें — ध्यान रहे, जिन कर्मियों को यह प्रकार पहले से नामित है, उनका 'ड्यूटी का स्थान' अपने-आप खाली (लागू नहीं) हो जाएगा।")
                    ddt_to_delete = st.multiselect(
                        "हटाने हेतु नामित ड्यूटी प्रकार चुनें",
                        thana_custom_ddt_list,
                        key="ddt_delete_multiselect_v1"
                    )
                    if ddt_to_delete:
                        st.warning(f"⚠️ चयनित {len(ddt_to_delete)} प्रकार स्थायी रूप से हटेंगे: {', '.join(ddt_to_delete)}")
                        confirm_ddt_delete = st.checkbox(
                            "✅ मैं पुष्टि करता/करती हूँ कि उपरोक्त प्रकार हटाने हैं, तथा जिन कर्मियों को यह नामित थे उनका नामांकन हट जाएगा।",
                            key="ddt_delete_confirm_v1"
                        )
                        if confirm_ddt_delete:
                            if st.button("🗑️ चयनित नामित ड्यूटी प्रकार हटाएं", type="primary", use_container_width=True, key="btn_ddt_delete_v1"):
                                conn_ddt_del = get_db_connection()
                                if conn_ddt_del is not None:
                                    try:
                                        cursor_ddt_del = conn_ddt_del.cursor()
                                        cursor_ddt_del.execute("SET NAMES utf8mb4;")
                                        format_strings_ddt = ','.join(['%s'] * len(ddt_to_delete))

                                        # ✅ पहले उन प्रकारों को नामित सभी कर्मियों का designated_duty_type खाली करें
                                        cursor_ddt_del.execute(
                                            f"UPDATE employees SET designated_duty_type = NULL WHERE Thana = %s AND designated_duty_type IN ({format_strings_ddt})",
                                            [assigned_thana] + ddt_to_delete
                                        )
                                        affected_emp_count = cursor_ddt_del.rowcount

                                        cursor_ddt_del.execute(
                                            f"DELETE FROM thana_designated_duty_types WHERE thana_name = %s AND duty_type_name IN ({format_strings_ddt})",
                                            [assigned_thana] + ddt_to_delete
                                        )
                                        deleted_ddt_count = cursor_ddt_del.rowcount

                                        conn_ddt_del.commit()
                                        cursor_ddt_del.close()
                                        conn_ddt_del.close()

                                        st.success(
                                            f"🎉 {deleted_ddt_count} नामित ड्यूटी प्रकार हटा दिए गए। "
                                            f"({affected_emp_count} कर्मियों का नामांकन खाली किया गया।)"
                                        )
                                        time.sleep(1.5)
                                        st.rerun()
                                    except Exception as e_ddt_del:
                                        st.error(f"हटाने में त्रुटि: {e_ddt_del}")
                                        if conn_ddt_del.is_connected():
                                            conn_ddt_del.close()

            # ✅ नई सुविधा: थाना स्तर से एक साथ (Excel) कई कर्मियों का विवरण अपलोड करें
            st.markdown("---")
            st.markdown("##### 📊 Excel से कर्मियों का विवरण बल्क अपलोड करें")
            with st.expander("📥 कर्मी Excel फाइल अपलोड करें", expanded=False):
                st.markdown("""
                <div style='background:#e8f4f8; padding:10px; border-radius:6px; color:#000;'>
                <b>📋 Excel Format (कुल 6 कॉलम):</b><br>
                Col 1: PNO_नंबर (अनिवार्य) | Col 2: कर्मी_का_नाम (अनिवार्य) |
                Col 3: मोबाइल_नंबर (वैकल्पिक) | Col 4: पदनाम (अनिवार्य — सूची में से सही नाम लिखें)<br>
                Col 5: नामित_ड्यूटी_का स्थान (अनिवार्य) |
                Col 6: ड्यूटी_प्रकार_पारी (केवल होमगार्ड/पी0आर0डी0 हेतु अनिवार्य — 'दिन  की ड्यूटी' या 'रात्रि की ड्यूटी' लिखें)
                </div>
                """, unsafe_allow_html=True)
                st.caption("✅ मान्य पदनाम: " + ", ".join(DESIGNATION_LIST))

                uploaded_emp_excel = st.file_uploader(
                    "Excel (.xlsx/.xlsm) फाइल चुनें", type=["xlsx", "xlsm"], key="emp_bulk_excel_upload"
                )

                if uploaded_emp_excel is not None:
                    try:
                        df_emp_raw = pd.read_excel(uploaded_emp_excel)
                        if df_emp_raw.shape[1] < 6:
                            st.error("❌ Excel फाइल में कुल 6 कॉलम होने अनिवार्य हैं। कृपया निर्धारित प्रारूप में फाइल दोबारा तैयार करें।")
                        else:
                            df_emp_raw = df_emp_raw.iloc[:, :6].copy()
                            df_emp_raw.columns = [
                                'PNO_नंबर', 'कर्मी_का_नाम', 'मोबाइल_नंबर',
                                'पदनाम', 'नामित_ड्यूटी_प्रकार', 'ड्यूटी_प्रकार_पारी'
                            ]

                            emp_row_errors = []
                            conn_emp_chk = get_db_connection()
                            existing_pnos_set = set()
                            if conn_emp_chk is not None:
                                try:
                                    cursor_emp_chk = conn_emp_chk.cursor()
                                    cursor_emp_chk.execute("SELECT pno_number FROM employees")
                                    existing_pnos_set = set(norm_pno(r[0]) for r in cursor_emp_chk.fetchall())
                                    cursor_emp_chk.close()
                                except Exception:
                                    pass
                                finally:
                                    conn_emp_chk.close()

                            valid_rows_emp = []
                            designation_list_trimmed = {d.strip(): d for d in DESIGNATION_LIST}   # ← नई लाइन जोड़ें
                            for ex_idx, ex_row in df_emp_raw.iterrows():
                                row_label = f"पंक्ति {ex_idx + 2}"
                                _errs_before = len(emp_row_errors)
                                pno_val = str(ex_row['PNO_नंबर']).strip() if not pd.isna(ex_row['PNO_नंबर']) else ""
                                name_val = str(ex_row['कर्मी_का_नाम']).strip() if not pd.isna(ex_row['कर्मी_का_नाम']) else ""
                                # ✅ FIX: PNO की तरह मोबाइल नंबर पर भी norm_pno() लगाया — वरना
                                # Excel में कोई एक भी मोबाइल-सेल खाली होने पर पूरा कॉलम "9876543210.0"
                                # जैसा बन जाता है (pandas float dtype), जिससे सही नंबर भी
                                # "10 अंकों का होना चाहिए" वाली एरर दे देता था।
                                mobile_val = norm_pno(ex_row['मोबाइल_नंबर']) if not pd.isna(ex_row['मोबाइल_नंबर']) else ""
                                desig_val = str(ex_row['पदनाम']).strip() if not pd.isna(ex_row['पदनाम']) else ""
                                ddt_val = str(ex_row['नामित_ड्यूटी_प्रकार']).strip() if not pd.isna(ex_row['नामित_ड्यूटी_प्रकार']) else ""
                                shift_raw_val = str(ex_row['ड्यूटी_प्रकार_पारी']).strip() if not pd.isna(ex_row['ड्यूटी_प्रकार_पारी']) else ""

                                if not pno_val:
                                    emp_row_errors.append(f"{row_label}: PNO_नंबर खाली है।")
                                    continue
                                pno_val_clean = norm_pno(pno_val)
                                if not name_val:
                                    emp_row_errors.append(f"{row_label} (PNO: {pno_val_clean}): कर्मी_का_नाम खाली है।")
                                    continue
                                if desig_val not in designation_list_trimmed:
                                    emp_row_errors.append(
                                        f"{row_label} (PNO: {pno_val_clean}): पदनाम '{desig_val}' ड्रॉपडाउन सूची से हूबहू मेल नहीं खाता — यह कर्मी जोड़ा नहीं जाएगा।"
                                    )
                                    continue
                                if mobile_val and (not mobile_val.isdigit() or len(mobile_val) != 10):
                                    emp_row_errors.append(f"{row_label} (PNO: {pno_val_clean}): मोबाइल नंबर 10 अंकों का होना चाहिए।")

                                ddt_final = None
                                if ddt_val and ddt_val not in {"लागू नहीं", "-- लागू नहीं (सामान्य ड्यूटी हेतु) --"}:
                                    if ddt_val in dynamic_designated_options:
                                        ddt_final = ddt_val
                                    else:
                                        emp_row_errors.append(
                                            f"{row_label} (PNO: {pno_val_clean}): नामित_ड्यूटी_प्रकार '{ddt_val}' मान्य सूची में नहीं है। "
                                            f"पहले इसे ऊपर 'नई नामित ड्यूटी प्रकार जोड़ें' से जोड़ें।"
                                        )

                                shift_final = None
                                if desig_val in {"होमगार्ड", "पी0आर0डी0", "होमगार्ड(महिला)", "पी0आर0डी0(महिला)"}:
                                    if "रात्रि" in shift_raw_val or "रात" in shift_raw_val:
                                        shift_final = "रात्रि की ड्यूटी"
                                    elif "दिन" in shift_raw_val:
                                        shift_final = "दिन की ड्यूटी"
                                    else:
                                        emp_row_errors.append(
                                            f"{row_label} (PNO: {pno_val_clean}): पदनाम '{desig_val}' हेतु ड्यूटी_प्रकार_पारी "
                                            f"में 'दिन' या 'रात्रि' लिखना अनिवार्य है।"
                                        )

                                if pno_val_clean in existing_pnos_set:
                                    emp_row_errors.append(f"{row_label} (PNO: {pno_val_clean}): यह PNO पहले से किसी थाने में दर्ज है — छोड़ दिया जाएगा।")
                                    continue

                                # ✅ किसी भी जाँच में गलती मिली तो यह पंक्ति सेव नहीं होगी   # <-- यहाँ से
                                if len(emp_row_errors) > _errs_before:                        # <--
                                    continue                                                  # <-- ये 3 लाइनें नई हैं

                                # ✅ FIX: DB में हमेशा DESIGNATION_LIST का असली (सिस्टम-मान्य)
                                 # नाम सेव होगा, भले ही Excel में स्पेस अलग हो — इससे आगे फ़िल्टर/
                                # ड्रॉपडाउन में यह कर्मी सही तरीके से मैच होगा।
                                final_designation_val = designation_list_trimmed.get(desig_val.strip(), desig_val)
                                valid_rows_emp.append({
                                    "pno": pno_val_clean, "name": name_val, "mobile": mobile_val if mobile_val else None,
                                    "designation": final_designation_val, "designated_duty_type": ddt_final, "shift_type": shift_final
                                })

                            if emp_row_errors:
                                st.warning("⚠️ निम्न पंक्तियों में समस्या मिली:")
                                for err_msg in emp_row_errors:
                                    st.error(f"❌ {err_msg}")

                            if valid_rows_emp:
                                st.success(f"✅ {len(valid_rows_emp)} कर्मी अपलोड हेतु तैयार हैं (सही पाए गए)।")
                                st.dataframe(pd.DataFrame(valid_rows_emp), use_container_width=True, hide_index=True)

                                if st.button(f"💾 {len(valid_rows_emp)} कर्मी थाने में सेव करें", type="primary", use_container_width=True, key="btn_emp_bulk_save_v1"):
                                    conn_emp_bulk = get_db_connection()
                                    if conn_emp_bulk is not None:
                                        try:
                                            cursor_emp_bulk = conn_emp_bulk.cursor()
                                            cursor_emp_bulk.execute("SET NAMES utf8mb4;")
                                            bulk_inserted = 0
                                            for row_emp in valid_rows_emp:
                                                cursor_emp_bulk.execute(
                                                    "INSERT IGNORE INTO employees (pno_number, emp_name, designation, Thana, mobile_number, designated_duty_type, shift_type) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                                                    [row_emp['pno'], row_emp['name'], row_emp['designation'], assigned_thana,
                                                     row_emp['mobile'], row_emp['designated_duty_type'], row_emp['shift_type']]
                                                )
                                                if cursor_emp_bulk.rowcount > 0:
                                                    bulk_inserted += 1
                                            conn_emp_bulk.commit()
                                            cursor_emp_bulk.close()
                                            conn_emp_bulk.close()
                                            st.success(f"🎉 {bulk_inserted} कर्मी सफलतापूर्वक {assigned_thana} में जोड़ दिए गए!")
                                            st.session_state.pop('emp_bulk_excel_upload', None)
                                            time.sleep(1.5)
                                            st.rerun()
                                        except Exception as e_emp_bulk:
                                            st.error(f"डेटाबेस सेव त्रुटि: {e_emp_bulk}")
                                            if conn_emp_bulk.is_connected():
                                                conn_emp_bulk.close()
                            else:
                                st.info("ℹ️ कोई वैध पंक्ति नहीं मिली सेव करने हेतु।")
                    except Exception as e_emp_xl:
                        st.error(f"❌ Excel त्रुटि: {e_emp_xl}")

            st.markdown("---")
            st.markdown(f"##### 📋 {assigned_thana} - वर्तमान समस्त कर्मी सूची")

            # ✅ नई सुविधा: PNO/नाम से कर्मी खोजें
            th_staff_search_col1, th_staff_search_col2 = st.columns(2)
            with th_staff_search_col1:
                th_staff_search_pno = st.text_input("🔍 PNO से खोजें", "", key="th_staff_search_pno_v1").strip()
            with th_staff_search_col2:
                th_staff_search_name = st.text_input("🔍 नाम से खोजें", "", key="th_staff_search_name_v1").strip()
 
            conn_view = get_db_connection()
            if conn_view is not None:
                try:
                    # ✅ FIX: अब "नामित ड्यूटी प्रकार" (कार्यालय/कम्प्यूटर/कस्टम) एवं "पारी"
                    # (दिन/रात्रि — होमगार्ड/पी0आर0डी0 हेतु) भी सूची में दिखेंगे ताकि साफ पता
                    # चले कि किस कर्मी को क्या नामित किया गया है।
                    df_thana_staff = pd.read_sql("""
                        SELECT pno_number AS 'PNO नंबर', emp_name AS 'नाम',
                               designation AS 'पदनाम', mobile_number AS 'मोबाइल नंबर',
                               designated_duty_type AS 'नामित ड्यूटी प्रकार', shift_type AS 'पारी (दिन/रात्रि)'
                        FROM employees
                        WHERE Thana = %s
                        ORDER BY designation, emp_name ASC
                    """, conn_view, params=[assigned_thana])
                    conn_view.close()

                    if th_staff_search_pno:
                        df_thana_staff = df_thana_staff[
                            df_thana_staff['PNO नंबर'].astype(str).str.contains(th_staff_search_pno, case=False, na=False)
                        ]
                    if th_staff_search_name:
                        df_thana_staff = df_thana_staff[
                            df_thana_staff['नाम'].astype(str).str.contains(th_staff_search_name, case=False, na=False)
                        ]

                    if not df_thana_staff.empty:
                        df_thana_staff['नामित ड्यूटी प्रकार'] = df_thana_staff['नामित ड्यूटी प्रकार'].fillna("—")
                        df_thana_staff['पारी (दिन/रात्रि)'] = df_thana_staff['पारी (दिन/रात्रि)'].fillna("—")
                        st.info(f"📊 **{assigned_thana}** में कुल **{len(df_thana_staff)}** कर्मी मिले।")
                        st.dataframe(df_thana_staff.reset_index(drop=True), use_container_width=True)
                    else:
                        st.warning(f"⚠️ {assigned_thana} में खोज शर्त के अनुसार कोई कर्मी नहीं मिला।")
                except Exception as e_view:
                    st.error(f"कर्मी सूची लोड त्रुटि: {e_view}")
                    if conn_view.is_connected():
                        conn_view.close()

            # ✅ नई सुविधा: कर्मी विवरण अपडेट (Edit) — PNO से खोजकर नाम/मोबाइल/पदनाम/
            # नामित ड्यूटी प्रकार/पारी में से जो भी फ़ील्ड बदलनी हो, बदल सकते हैं।
            # PNO खुद अपडेट नहीं होगा (वह primary identifier है) — बाकी सभी फ़ील्ड बदल सकते हैं।
            st.markdown("---")
            st.markdown("##### ✏️ कर्मी विवरण अपडेट करें")
            st.info("ℹ️ PNO से कर्मी खोजें, फिर नाम/मोबाइल/पदनाम/नामित ड्यूटी प्रकार/पारी में से जो भी बदलना है, बदलकर सेव करें।")

            UPDATE_SEARCH_KEY = "update_emp_pno_search_v1"
            if st.session_state.get('_update_search_pending_clear', False):
                st.session_state[UPDATE_SEARCH_KEY] = ""
                st.session_state['_update_search_pending_clear'] = False

            upd_col1, upd_col2 = st.columns([3, 1])
            with upd_col1:
                search_pno_update = st.text_input(
                    "🔍 PNO नंबर से कर्मी खोजें (अपडेट हेतु)",
                    placeholder="PNO दर्ज करें और खोजें बटन दबाएं",
                    key=UPDATE_SEARCH_KEY
                ).strip()
            with upd_col2:
                st.write("")
                st.write("")
                btn_search_update = st.button("🔍 खोजें", key="btn_search_update_emp", use_container_width=True)

            if btn_search_update:
                if not search_pno_update:
                    st.warning("⚠️ कृपया PNO नंबर दर्ज करें!")
                else:
                    conn_srch_upd = get_db_connection()
                    if conn_srch_upd is not None:
                        try:
                            cursor_srch_upd = conn_srch_upd.cursor()
                            search_pno_clean_upd = norm_pno(search_pno_update)
                            cursor_srch_upd.execute(
                                "SELECT pno_number, emp_name, designation, Thana, mobile_number, designated_duty_type, shift_type "
                                "FROM employees WHERE (pno_number = %s OR pno_number = %s) AND Thana = %s",
                                [search_pno_clean_upd, search_pno_clean_upd + '.0', assigned_thana]
                            )
                            found_emp_upd = cursor_srch_upd.fetchone()
                            cursor_srch_upd.close()

                            if found_emp_upd:
                                st.session_state['update_emp_data'] = {
                                    'pno': found_emp_upd[0], 'name': found_emp_upd[1],
                                    'designation': found_emp_upd[2], 'thana': found_emp_upd[3],
                                    'mobile': found_emp_upd[4] if found_emp_upd[4] else "",
                                    'designated_duty_type': found_emp_upd[5],
                                    'shift_type': found_emp_upd[6]
                                }
                            else:
                                st.error(f"❌ PNO '{search_pno_update}' इस थाने में नहीं मिला!")
                                st.session_state.pop('update_emp_data', None)
                        except Exception as e_srch_upd:
                            st.error(f"खोज त्रुटि: {e_srch_upd}")
                        finally:
                            if conn_srch_upd.is_connected():
                                conn_srch_upd.close()

            if st.session_state.get('update_emp_data'):
                emp_upd = st.session_state['update_emp_data']
                st.markdown(f"""
                <div style='background-color:#E3F2FD; border:2px solid #002147; border-radius:8px; padding:12px 15px; margin:10px 0;'>
                    <b>👮 चयनित कर्मी:</b> {emp_upd['name']} | <b>PNO:</b> {emp_upd['pno']} (यह अपडेट नहीं होगा) | <b>थाना:</b> {emp_upd['thana']}
                </div>
                """, unsafe_allow_html=True)

                dyn_ddt_options_upd = get_designated_duty_type_options(assigned_thana)
                dyn_ddt_full_options_upd = ["-- लागू नहीं (सामान्य ड्यूटी हेतु) --"] + dyn_ddt_options_upd

                UPDATE_DESIGNATION_LIST = [
                    "प्रभारी निरीक्षक", "थाना प्रभारी/थानाध्यक्ष","निरीक्षक","निरीक्षक अपराध","अतिरिक्त निरीक्षक", "वरिष्ठ उप निरीक्षक", "उप निरीक्षक", "महिला उप निरीक्षक",
                                              "मुख्य आरक्षी","महिला मुख्य आरक्षी", "आरक्षी", "महिला आरक्षी","रिक्रूट आरक्षी","रिक्रूट महिला आरक्षी",
                                              "आरक्षी चालक", "मुख्य आरक्षी चालक", "कांस्टेबल मुंशी", "हेड मोहर्रिर","एच0सी0पी0",
                                             "कम्प्यूटर ऑपरेटर ग्रेड-ए", "कम्प्यूटर ऑपरेटर ग्रेड-बी","पैरोकार","कोर्ट पैरोकार",
                                             "पी0आर0डी0","पी0आर0डी0(महिला)", "होमगार्ड","होमगार्ड(महिला)",  "चौकीदार"
                ]
                # ✅ मौजूदा पदनाम सूची में न हो तो भी टूटे नहीं — सूची में जोड़ दें
                if emp_upd['designation'] not in UPDATE_DESIGNATION_LIST:
                    UPDATE_DESIGNATION_LIST = [emp_upd['designation']] + UPDATE_DESIGNATION_LIST

                uec1, uec2 = st.columns(2)
                with uec1:
                    upd_name = st.text_input("👤 कर्मी का नाम", value=emp_upd['name'], key="upd_emp_name_v1")
                    upd_mobile = st.text_input("📱 मोबाइल नम्बर", value=emp_upd['mobile'], max_chars=10, key="upd_emp_mobile_v1")
                with uec2:
                    upd_designation = st.selectbox(
                        "🎖️ पदनाम", UPDATE_DESIGNATION_LIST,
                        index=UPDATE_DESIGNATION_LIST.index(emp_upd['designation']),
                        key="upd_emp_designation_v1"
                    )
                    upd_shift = None
                    if upd_designation in {"होमगार्ड", "पी0आर0डी0", "होमगार्ड(महिला)", "पी0आर0डी0(महिला)"}:
                        shift_options_upd = ["-- चयन करें --", "दिन की ड्यूटी", "रात्रि की ड्यूटी"]
                        current_shift_idx = (
                            shift_options_upd.index(emp_upd['shift_type'])
                            if emp_upd['shift_type'] in shift_options_upd else 0
                        )
                        upd_shift = st.selectbox(
                            "⏰ ड्यूटी प्रकार (पारी) *", shift_options_upd,
                            index=current_shift_idx, key="upd_emp_shift_v1"
                        )

                current_ddt_idx = (
                    dyn_ddt_full_options_upd.index(emp_upd['designated_duty_type'])
                    if emp_upd['designated_duty_type'] in dyn_ddt_full_options_upd else 0
                )
                upd_designated_duty = st.selectbox(
                    "📋 ड्यूटी का स्थान (नामित ड्यूटी प्रकार)",
                    dyn_ddt_full_options_upd, index=current_ddt_idx, key="upd_emp_ddt_v1"
                )

                upd_btn_col1, upd_btn_col2 = st.columns(2)
                with upd_btn_col1:
                    btn_save_update = st.button("💾 अपडेट सेव करें", type="primary", use_container_width=True, key="btn_save_emp_update_v1")
                with upd_btn_col2:
                    if st.button("✖ बंद करें (कुछ भी बदलें बिना)", key="btn_close_update_card", use_container_width=True):
                        st.session_state.pop('update_emp_data', None)
                        st.session_state['_update_search_pending_clear'] = True
                        st.rerun()

                if btn_save_update:
                    if not upd_name.strip():
                        st.error("❌ कृपया कर्मी का नाम खाली न छोड़ें!")
                    elif upd_mobile.strip() and (not upd_mobile.strip().isdigit() or len(upd_mobile.strip()) != 10):
                        st.error("❌ मोबाइल नंबर 10 अंकों का होना चाहिए!")
                    elif upd_designation in {"होमगार्ड", "पी0आर0डी0", "होमगार्ड(महिला)", "पी0आर0डी0(महिला)"} and upd_shift == "-- चयन करें --":
                        st.error("❌ होमगार्ड/पी0आर0डी0 हेतु कृपया 'ड्यूटी प्रकार (पारी)' — दिन/रात्रि — अवश्य चुनें!")
                    else:
                        conn_upd = get_db_connection()
                        if conn_upd is not None:
                            try:
                                cursor_upd = conn_upd.cursor()
                                cursor_upd.execute("SET NAMES utf8mb4;")
                                final_ddt_val = (
                                    upd_designated_duty if upd_designated_duty in dyn_ddt_options_upd else None
                                )
                                final_shift_val = (
                                    upd_shift if upd_designation in {"होमगार्ड", "पी0आर0डी0", "होमगार्ड(महिला)", "पी0आर0डी0(महिला)"} and upd_shift in {"दिन की ड्यूटी", "रात्रि की ड्यूटी"}
                                    else None
                                )
                                cursor_upd.execute("""
                                    UPDATE employees
                                    SET emp_name = %s, mobile_number = %s, designation = %s,
                                        designated_duty_type = %s, shift_type = %s
                                    WHERE pno_number = %s AND Thana = %s
                                """, [
                                    upd_name.strip(), upd_mobile.strip() or None, upd_designation,
                                    final_ddt_val, final_shift_val, emp_upd['pno'], assigned_thana
                                ])
                                conn_upd.commit()
                                cursor_upd.close()
                                conn_upd.close()
                                st.success(f"🎉 कर्मी **{upd_name.strip()}** (PNO: {emp_upd['pno']}) का विवरण सफलतापूर्वक अपडेट हो गया!")
                                st.session_state.pop('update_emp_data', None)
                                st.session_state['_update_search_pending_clear'] = True
                                time.sleep(1.2)
                                st.rerun()
                            except Exception as e_upd:
                                st.error(f"डेटाबेस अपडेट त्रुटि: {e_upd}")
                                if conn_upd.is_connected():
                                    conn_upd.close()

            st.markdown("---")
            st.markdown("##### 🔴 स्थानान्तरित / हटाए जाने वाले कर्मी")
            st.markdown("<p style='color:#cc0000;'>⚠️ <b>सावधान:</b> यह विकल्प केवल स्थानान्तरित या सेवामुक्त कर्मियों के लिए है।</p>", unsafe_allow_html=True)
 
            # ✅ असली FIX (क्रैश/लॉगआउट की जड़): टेक्स्ट-बॉक्स बन जाने के बाद उसी run
            # में उसकी session_state key को del/pop करना Streamlit में मना है —
            # StreamlitAPIException फेंकता है, जिससे पूरा ऐप क्रैश होकर सेशन रीसेट हो
            # जाता है (जो "लॉगआउट" जैसा दिखता है)। अब सही तरीका: बटन सिर्फ एक फ्लैग
            # सेट करता है, और यहाँ — widget बनने से ठीक पहले — असली सफाई होती है।
            REMOVE_SEARCH_KEY = "remove_emp_pno_search_v2"
            if st.session_state.get('_remove_search_pending_clear', False):
                st.session_state[REMOVE_SEARCH_KEY] = ""
                st.session_state['_remove_search_pending_clear'] = False

            rem_col1, rem_col2 = st.columns([3, 1])
            with rem_col1:
                search_pno_remove = st.text_input(
                    "🔍 PNO नंबर से कर्मी खोजें",
                    placeholder="PNO दर्ज करें और खोजें बटन दबाएं",
                    key=REMOVE_SEARCH_KEY
                ).strip()
            with rem_col2:
                st.write("")
                st.write("")
                btn_search_remove = st.button("🔍 खोजें", key="btn_search_remove_emp", use_container_width=True)
 
            if btn_search_remove:
                if not search_pno_remove:
                    st.warning("⚠️ कृपया PNO नंबर दर्ज करें!")
                else:
                    conn_srch = get_db_connection()
                    if conn_srch is not None:
                        try:
                            cursor_srch = conn_srch.cursor()
                            search_pno_clean = norm_pno(search_pno_remove)
                            cursor_srch.execute(
                                "SELECT pno_number, emp_name, designation, Thana, mobile_number FROM employees WHERE (pno_number = %s OR pno_number = %s) AND Thana = %s",
                                [search_pno_clean, search_pno_clean + '.0', assigned_thana]
                            )
                            found_emp = cursor_srch.fetchone()
                            cursor_srch.close()

                            if found_emp:
                                st.session_state['remove_emp_data'] = {
                                    'pno': found_emp[0], 'name': found_emp[1],
                                    'designation': found_emp[2], 'thana': found_emp[3],
                                    'mobile': found_emp[4] if found_emp[4] else "उपलब्ध नहीं"
                                }
                            else:
                                st.error(f"❌ PNO '{search_pno_remove}' इस थाने में नहीं मिला!")
                                st.session_state.pop('remove_emp_data', None)
                        except Exception as e_srch:
                            st.error(f"खोज त्रुटि: {e_srch}")
                        finally:
                            # ✅ FIX: सिर्फ एक बार बंद — पहले यहाँ 2 बार close() लिखा था
                            if conn_srch.is_connected():
                                conn_srch.close()
 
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

                # ✅ नई सुविधा: सिर्फ देखने आए थे, हटाना नहीं है — तो यह बटन दबाकर
                # कार्ड व सर्च-बॉक्स दोनों तुरंत साफ़ हो जाएँगे (कर्मी सुरक्षित रहेगा)।
                # FIX: अब widget-key सीधे नहीं छेड़ी — सिर्फ फ्लैग सेट किया है।
                if st.button("✖ बंद करें (कार्ड हटाएं, कर्मी सुरक्षित रहेगा)", key="btn_close_remove_card", use_container_width=True):
                    st.session_state.pop('remove_emp_data', None)
                    st.session_state['_remove_search_pending_clear'] = True
                    st.rerun()
 
                confirm_remove = st.checkbox(
                    f"✅ मैं पुष्टि करता/करती हूँ कि **{emp['name']}** (PNO: {emp['pno']}) को हटाना है।",
                    key="confirm_remove_checkbox"
                )
 
                if confirm_remove:
                    st.warning("⚠️ **अंतिम चेतावनी:** एक बार हटाने के बाद रिकॉर्ड इस थाने से हट जाएगा!")
                    if st.button(f"🗑️ {emp['name']} को सूची से हटाएं (स्थायी)", type="primary", key="btn_final_remove_emp", use_container_width=True):
                        conn_del = get_db_connection()
                        if conn_del is not None:
                            try:
                                cursor_del = conn_del.cursor()
                                cursor_del.execute("SET NAMES utf8mb4;")
                                # ✅ FIX: पहले इस कर्मी के सभी duty_allocations रिकॉर्ड हटाएं
                                # (Foreign Key constraint की वजह से employee सीधे नहीं हट सकता
                                # जब तक उससे जुड़े ड्यूटी रिकॉर्ड मौजूद हैं)
                                pno_clean_del = norm_pno(emp['pno'])
                                cursor_del.execute(
                                    "DELETE FROM duty_allocations WHERE (pno_number = %s OR pno_number = %s) AND thana = %s",
                                    [pno_clean_del, pno_clean_del + '.0', assigned_thana]
                                )
                                cursor_del.execute(
                                    "DELETE FROM employees WHERE pno_number = %s AND Thana = %s",
                                    [emp['pno'], assigned_thana]
                                )
                                deleted_rows = cursor_del.rowcount
                                conn_del.commit()
                                cursor_del.close()
                                conn_del.close()
 
                                if deleted_rows > 0:
                                    st.success(f"✅ कर्मी **{emp['name']}** को **{assigned_thana}** से सफलतापूर्वक हटाया गया।")
                                    # FIX: यहाँ भी सीधे widget-key नहीं छेड़ी — सिर्फ फ्लैग सेट
                                    # किया, असली सफाई अगले run में widget बनने से पहले होगी।
                                    st.session_state.pop('remove_emp_data', None)
                                    st.session_state['_remove_search_pending_clear'] = True
                                    time.sleep(1.5)
                                    st.rerun()
                                else:
                                    st.error("❌ हटाने में असफलता!")
                            except Exception as e_del:
                                st.error(f"डेटाबेस से हटाने में त्रुटि: {e_del}")
                            finally:
                                if conn_del.is_connected(): conn_del.close()
                else:
                    st.info("ℹ️ हटाने के लिए ऊपर पुष्टि चेकबॉक्स पर टिक करें।")
                   # =====================================================================
        # THANA TAB 4: रिपोर्ट — दिनांक अनुसार + कर्मी नाम अनुसार (Excel सहित)
        # =====================================================================
        elif thana_selected_nav == "tab4":
            st.markdown(f"### 📅 {assigned_thana} - रिपोर्ट")

            th_rep_tab_date, th_rep_tab_name, th_rep_tab_weekly = st.tabs([
                "📅 **दिनांक अनुसार ड्यूटी रिपोर्ट**", "👤 **कर्मी नाम अनुसार ड्यूटी रिपोर्ट**", "🗓️ **साप्ताहिक ड्यूटी रिपोर्ट**"
            ])
            

            # ✅ नई सुविधा: सिर्फ इन दोनों रिपोर्ट-सब-टैब का फॉन्ट-साइज़ बड़ा — भरोसेमंद
            # JS-तरीका (जैसा 'मैनुअल ड्यूटी / अवकाश फीडिंग' टैब में इस्तेमाल हुआ), टेक्स्ट
            # पढ़कर सीधे साइज़ लगाता है, बाकी पोर्टल के किसी टैब पर कोई असर नहीं।
            components.html("""
                <script>
                (function() {
                    function enlargeReportTabs() {
                        try {
                            var pDoc = window.parent.document;
                            var tabBtns = pDoc.querySelectorAll('button[data-baseweb="tab"]');
                            tabBtns.forEach(function(b) {
                                if (b.innerText && (
                                    b.innerText.indexOf('दिनांक अनुसार रिपोर्ट') !== -1 ||
                                    b.innerText.indexOf('कर्मी नाम अनुसार रिपोर्ट') !== -1
                                )) {
                                    var p = b.querySelector('p');
                                    if (p) {
                                        p.style.setProperty('font-size', '1.3rem', 'important');
                                    }
                                }
                            });
                        } catch (e) {}
                    }
                    enlargeReportTabs();
                    setInterval(enlargeReportTabs, 800);
                })();
                </script>
            """, height=0)
            # =========================================================================
            # सब-टैब 1: दिनांक अनुसार — पूरे थाने की चयनित अवधि की समस्त ड्यूटी
            # =========================================================================
            with th_rep_tab_date:
                trc1, trc2 = st.columns(2)
                with trc1:
                    th_range_from = st.date_input("📅 तिथि (From)", date.today(), key="th_range_from_v6")
                with trc2:
                    th_range_to = st.date_input("📅 तिथि (To)", date.today(), key="th_range_to_v6")

                trc3, trc4 = st.columns(2)
                with trc3:
                    th_range_rank = st.selectbox(
                        "पदनाम फ़िल्टर",
                        ["प्रभारी निरीक्षक", "थाना प्रभारी/थानाध्यक्ष","निरीक्षक","निरीक्षक अपराध","अतिरिक्त निरीक्षक", "वरिष्ठ उप निरीक्षक", "उप निरीक्षक", "महिला उप निरीक्षक",
                                                  "मुख्य आरक्षी","महिला मुख्य आरक्षी", "आरक्षी", "महिला आरक्षी","रिक्रूट आरक्षी","रिक्रूट महिला आरक्षी",
                                                  "आरक्षी चालक", "मुख्य आरक्षी चालक", "कांस्टेबल मुंशी", "हेड मोहर्रिर","एच0सी0पी0",
                                                 "कम्प्यूटर ऑपरेटर ग्रेड-ए", "कम्प्यूटर ऑपरेटर ग्रेड-बी","पैरोकार","कोर्ट पैरोकार",
                                                 "पी0आर0डी0","पी0आर0डी0(महिला)", "होमगार्ड","होमगार्ड(महिला)",  "चौकीदार"],
                        key="th_range_rank_v6"
                    )
                with trc4:
                    th_range_duty = st.selectbox("ड्यूटी संवर्ग फ़िल्टर", ["सभी ड्यूटियाँ"] + DUTY_TYPES, key="th_range_duty_v6")

                if st.button("🔍 रेंज रिपोर्ट निकालें", type="primary", use_container_width=True, key="th_range_search_btn_v6"):
                    if th_range_from > th_range_to:
                        st.error("❌ 'From' दिनांक 'To' दिनांक से बाद की नहीं हो सकती!")
                    else:
                        conn_th_range = get_db_connection()
                        if conn_th_range is not None:
                            try:
                                q_th_range = """
                                    SELECT duty_date AS 'दिनांक', pno_number AS 'PNO नंबर',
                                           emp_name AS 'कर्मी का नाम', rank_name AS 'पदनाम',
                                           duty_details AS 'ड्यूटी विवरण',
                                           leave_from AS 'अवकाश प्रारम्भ', leave_to AS 'अवकाश समाप्ति'
                                    FROM duty_allocations
                                    WHERE duty_date BETWEEN %s AND %s AND thana = %s
                                """
                                th_range_params = [th_range_from, th_range_to, assigned_thana]
                                if th_range_rank != "सभी पदनाम":
                                    q_th_range += " AND rank_name = %s"
                                    th_range_params.append(th_range_rank)
                                if th_range_duty != "सभी ड्यूटियाँ":
                                    q_th_range += " AND duty_details LIKE %s"
                                    th_range_params.append(f"%{th_range_duty}%")
                                q_th_range += " ORDER BY duty_date ASC, duty_details ASC"

                                df_th_range_report = pd.read_sql(q_th_range, conn_th_range, params=th_range_params)
                                conn_th_range.close()

                                if df_th_range_report.empty:
                                    st.info("💡 चयनित तिथि रेंज व फ़िल्टर के अनुसार कोई ड्यूटी रिकॉर्ड नहीं मिला।")
                                    st.session_state.thana_range_report_df = None
                                else:
                                    if 'PNO नंबर' in df_th_range_report.columns:
                                        df_th_range_report['PNO नंबर'] = df_th_range_report['PNO नंबर'].apply(norm_pno)
                                    df_th_range_report.insert(0, 'क्रम सं.', range(1, len(df_th_range_report) + 1))
                                    st.session_state.thana_range_report_df = df_th_range_report
                                    st.success(f"✅ कुल {len(df_th_range_report)} ड्यूटी रिकॉर्ड मिले (तिथि: {th_range_from.strftime('%d-%m-%Y')} से {th_range_to.strftime('%d-%m-%Y')})")
                            except Exception as e_th_range:
                                st.error(f"रिपोर्ट त्रुटि: {e_th_range}")
                                if conn_th_range.is_connected(): conn_th_range.close()

                if st.session_state.get('thana_range_report_df') is not None:
                    df_th_show_range = st.session_state.thana_range_report_df
                    st.dataframe(df_th_show_range, use_container_width=True, hide_index=True)

                    import io
                    th_excel_buffer = io.BytesIO()
                    with pd.ExcelWriter(th_excel_buffer, engine='openpyxl') as writer:
                        df_th_show_range.to_excel(writer, index=False, sheet_name='ड्यूटी रिपोर्ट')
                    th_excel_buffer.seek(0)

                    st.download_button(
                        label="⬇️ Excel में डाउनलोड करें",
                        data=th_excel_buffer,
                        file_name=f"{assigned_thana}_duty_report_{th_range_from.strftime('%Y%m%d')}_to_{th_range_to.strftime('%Y%m%d')}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        use_container_width=True,
                        key="th_range_download_btn_v6"
                    )

            # =========================================================================
            # सब-टैब 2: कर्मी नाम अनुसार — नाम खोजें, फिर चयनित अवधि की उसकी पूरी ड्यूटी रेंज
            # =========================================================================
            with th_rep_tab_name:
                st.caption("ℹ️ कर्मी का नाम (या उसका हिस्सा) लिखें, दिनांक-सीमा चुनें, और खोजें — उस कर्मी की उस अवधि की समस्त ड्यूटी/अवकाश एक साथ दिखेगी।")
                nrc1, nrc2 = st.columns(2)
                with nrc1:
                    th_name_range_from = st.date_input("📅 तिथि (From)", date.today(), key="th_name_range_from_v1")
                with nrc2:
                    th_name_range_to = st.date_input("📅 तिथि (To)", date.today(), key="th_name_range_to_v1")

                th_search_emp_name = st.text_input(
                    "👤 कर्मी का नाम खोजें", "", placeholder="नाम या नाम का हिस्सा लिखें...", key="th_name_report_search_v1"
                ).strip()

                if st.button("🔍 कर्मी की ड्यूटी रेंज निकालें", type="primary", use_container_width=True, key="th_name_report_btn_v1"):
                    if th_name_range_from > th_name_range_to:
                        st.error("❌ 'From' दिनांक 'To' दिनांक से बाद की नहीं हो सकती!")
                    elif not th_search_emp_name:
                        st.error("❌ कृपया कर्मी का नाम दर्ज करें।")
                    else:
                        conn_th_name_rep = get_db_connection()
                        if conn_th_name_rep is not None:
                            try:
                                q_th_name_rep = """
                                    SELECT duty_date AS 'दिनांक', pno_number AS 'PNO नंबर',
                                           emp_name AS 'कर्मी का नाम', rank_name AS 'पदनाम',
                                           duty_details AS 'ड्यूटी विवरण',
                                           leave_from AS 'अवकाश प्रारम्भ', leave_to AS 'अवकाश समाप्ति'
                                    FROM duty_allocations
                                    WHERE duty_date BETWEEN %s AND %s AND thana = %s AND emp_name LIKE %s
                                    ORDER BY duty_date ASC, duty_details ASC
                                """
                                df_th_name_rep = pd.read_sql(
                                    q_th_name_rep, conn_th_name_rep,
                                    params=[th_name_range_from, th_name_range_to, assigned_thana, f"%{th_search_emp_name}%"]
                                )
                                conn_th_name_rep.close()

                                if df_th_name_rep.empty:
                                    st.info("💡 चयनित नाम/तिथि-सीमा के अनुसार कोई ड्यूटी रिकॉर्ड नहीं मिला।")
                                    st.session_state.thana_name_report_df = None
                                else:
                                    if 'PNO नंबर' in df_th_name_rep.columns:
                                        df_th_name_rep['PNO नंबर'] = df_th_name_rep['PNO नंबर'].apply(norm_pno)
                                    df_th_name_rep.insert(0, 'क्रम सं.', range(1, len(df_th_name_rep) + 1))
                                    st.session_state.thana_name_report_df = df_th_name_rep
                                    st.success(
                                        f"✅ '{th_search_emp_name}' से मिलान वाले कुल {len(df_th_name_rep)} ड्यूटी रिकॉर्ड मिले "
                                        f"(तिथि: {th_name_range_from.strftime('%d-%m-%Y')} से {th_name_range_to.strftime('%d-%m-%Y')})"
                                    )
                            except Exception as e_th_name_rep:
                                st.error(f"रिपोर्ट त्रुटि: {e_th_name_rep}")
                                if conn_th_name_rep.is_connected(): conn_th_name_rep.close()

                if st.session_state.get('thana_name_report_df') is not None:
                    df_th_show_name = st.session_state.thana_name_report_df
                    st.dataframe(df_th_show_name, use_container_width=True, hide_index=True)

                    import io as _io_name_rep
                    th_name_excel_buffer = _io_name_rep.BytesIO()
                    with pd.ExcelWriter(th_name_excel_buffer, engine='openpyxl') as writer:
                        df_th_show_name.to_excel(writer, index=False, sheet_name='कर्मी ड्यूटी रिपोर्ट')
                    th_name_excel_buffer.seek(0)

                    st.download_button(
                        label="⬇️ Excel में डाउनलोड करें",
                        data=th_name_excel_buffer,
                        file_name=f"{assigned_thana}_{th_search_emp_name or 'employee'}_duty_report.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        use_container_width=True,
                        key="th_name_range_download_btn_v1"
                    )
            with th_rep_tab_weekly:
                st.caption(
                    "ℹ️ एक दिनांक चुनें — उसी दिनांक तक के पिछले 7 दिन (उसी दिनांक सहित) की "
                    "सभी कर्मियों की दैनिक ड्यूटी-घण्टे रिपोर्ट बनेगी। जो कर्मी सम्बद्धता/विवेचना/"
                    "अन्य जगह जैसी बाह्य ड्यूटी पर गए हैं (चाहे अभी वापस न आए हों, या आ चुके हों) "
                    "उनके सभी सम्बंधित दिन भी इसमें दिखेंगे।"
                )
                week_end_date = st.date_input(
                    "📅 रिपोर्ट तिथि (सप्ताह की अंतिम तिथि)", date.today(),
                    max_value=date.today(), key="th_weekly_rep_end_date_v1"
                )
                week_start_date = week_end_date - dt_module.timedelta(days=6)
                st.info(
                    f"🗓️ सप्ताह अवधि: **{week_start_date.strftime('%d-%m-%Y')}** से "
                    f"**{week_end_date.strftime('%d-%m-%Y')}** (कुल 7 दिन)"
                )

                if st.button("🔍 साप्ताहिक रिपोर्ट निकालें", type="primary", use_container_width=True, key="th_weekly_rep_btn_v1"):
                    conn_th_weekly = get_db_connection()
                    if conn_th_weekly is not None:
                        try:
                            cursor_th_weekly = conn_th_weekly.cursor()
                            cursor_th_weekly.execute("SET NAMES utf8mb4;")
                            cursor_th_weekly.execute(
                                "SELECT pno_number, emp_name, designation FROM employees WHERE Thana = %s ORDER BY designation, emp_name ASC",
                                [assigned_thana]
                            )
                            df_th_weekly_emp = pd.DataFrame(
                                cursor_th_weekly.fetchall(), columns=['pno_number', 'emp_name', 'designation']
                            )
                            df_th_weekly_emp['pno_clean'] = df_th_weekly_emp['pno_number'].apply(norm_pno)

                            # ✅ FIX: पहले सिर्फ 'duty_date BETWEEN' वाली पंक्तियाँ आती थीं — इसलिए
                            # सम्बद्धता/विवेचना/समन तामीला जैसी बाह्य ड्यूटी (जो सिर्फ एक ही पंक्ति,
                            # leave_from/leave_to सीमा सहित, सेव होती है) के बीच के/बाद के दिन कभी
                            # नहीं दिखते थे — चाहे कर्मी अभी वापस न आया हो, या आ चुका हो। अब leave_from-
                            # leave_to सीमा से भी मैच होगा। allocated_at भी लाएँगे ताकि बिना-समय वाली
                            # ड्यूटी के असली सेव-समय से घण्टे निकाले जा सकें।
                            cursor_th_weekly.execute("""
                                SELECT pno_number, duty_date, duty_details, leave_from, leave_to, allocated_at
                                FROM duty_allocations
                                WHERE thana = %s AND (
                                    duty_date BETWEEN %s AND %s
                                    OR (leave_from IS NOT NULL AND leave_to IS NOT NULL AND leave_from <= %s AND leave_to >= %s)
                                )
                            """, [assigned_thana, week_start_date, week_end_date, week_end_date, week_start_date])
                            weekly_rows = cursor_th_weekly.fetchall()
                            cursor_th_weekly.close()
                            conn_th_weekly.close()

                            import re as _re_weekly_hrs

                            def _compute_day_cell(rows_for_day, day_d):
                                if not rows_for_day:
                                    return ""
                                total_hours = 0.0
                                found_hours = False
                                is_leave_day = False
                                leave_label = ""
                                is_span_duty = False
                                generic_duty = False
                                for txt_raw, r_lf, r_lt, r_alloc, matched_exact, matched_span in rows_for_day:
                                    txt = str(txt_raw or "")
                                    if any(m in txt for m in ["अवकाश", "गैर हाजिर", "निलम्बित"]):
                                        is_leave_day = True
                                        for lbl in ["चाइल्डकेयर अवकाश", "पितृत्व अवकाश", "मातृत्व अवकाश",
                                                    "आकस्मिक अवकाश", "प्रसूति अवकाश", "उपार्जित अवकाश",
                                                    "सामान्य अवकाश", "मेडिकल अवकाश", "गैर हाजिर", "निलम्बित"]:
                                            if lbl in txt:
                                                leave_label = lbl
                                                break
                                        continue
                                    # ✅ नई सुविधा: बाह्य ड्यूटी स्पैन का ऐसा दिन जो असली प्रविष्टि-तारीख़
                                    # नहीं है (सिर्फ leave_from-leave_to सीमा में आता है) — पूरे दिन का
                                    # लेबल दिखाएँ, घंटे न गढ़ें (चाहे अभी वापस न आया हो या आ चुका हो)।
                                    if matched_span and not matched_exact:
                                        is_span_duty = True
                                        continue
                                    full_m = _re_weekly_hrs.search(
                                        r'(\d{2}-\d{2}-\d{4}\s+\d{1,2}:\d{2})\s+से\s+(\d{2}-\d{2}-\d{4}\s+\d{1,2}:\d{2})', txt
                                    )
                                    if full_m:
                                        try:
                                            s_dt = datetime.strptime(full_m.group(1), "%d-%m-%Y %H:%M")
                                            e_dt = datetime.strptime(full_m.group(2), "%d-%m-%Y %H:%M")
                                            diff_h = (e_dt - s_dt).total_seconds() / 3600
                                            if diff_h > 0:
                                                total_hours += diff_h
                                                found_hours = True
                                                continue
                                        except Exception:
                                            pass
                                    bare_m = _re_weekly_hrs.search(
                                        r'(?<!\d)(\d{1,2}):(\d{2})\s*से\s*(\d{1,2}):(\d{2})(?!\d)', txt
                                    )
                                    if bare_m:
                                        sh, sm, eh, em = map(int, bare_m.groups())
                                        diff_h = (eh * 60 + em - (sh * 60 + sm)) / 60
                                        if diff_h <= 0:
                                            diff_h += 24
                                        total_hours += diff_h
                                        found_hours = True
                                        continue
                                    # ✅ नई सुविधा: कोई समय-पैटर्न नहीं मिला (जैसे बिना समय वाली ड्यूटी) —
                                    # असली सेव-समय (allocated_at) से लेकर उसी दिन आधी रात तक गिनें।
                                    if r_alloc:
                                        try:
                                            day_start_dt = datetime.combine(day_d, dt_module.time(0, 0))
                                            day_next_dt = datetime.combine(day_d + dt_module.timedelta(days=1), dt_module.time(0, 0))
                                            eff_start = max(r_alloc, day_start_dt)
                                            eff_start = min(eff_start, day_next_dt)
                                            diff_h2 = (day_next_dt - eff_start).total_seconds() / 3600
                                            if diff_h2 > 0:
                                                total_hours += diff_h2
                                                found_hours = True
                                                continue
                                        except Exception:
                                            pass
                                    generic_duty = True

                                if is_leave_day and not found_hours:
                                    return leave_label or "अवकाश"
                                if found_hours:
                                    return f"{round(total_hours, 1)} घण्टे"
                                if is_span_duty:
                                    return "ड्यूटी (बाह्य)"
                                if generic_duty:
                                    return "ड्यूटी"
                                return ""

                            week_dates = [week_start_date + dt_module.timedelta(days=i) for i in range(7)]
                            date_cols = [d.strftime('%d-%m-%Y') for d in week_dates]

                            report_rows = []
                            for _, emp_r in df_th_weekly_emp.iterrows():
                                row_dict = {'कर्मी का नाम': emp_r['emp_name'], 'पदनाम': emp_r['designation']}
                                total_week_hours = 0.0
                                for d, col_name in zip(week_dates, date_cols):
                                    rows_for_day = []
                                    for wr in weekly_rows:
                                        if norm_pno(wr[0]) != emp_r['pno_clean']:
                                            continue
                                        wr_duty_date, wr_details, wr_lf, wr_lt, wr_alloc = wr[1], wr[2], wr[3], wr[4], wr[5]
                                        matched_exact = (wr_duty_date == d)
                                        matched_span = (wr_lf is not None and wr_lt is not None and wr_lf <= d <= wr_lt)
                                        if matched_exact or matched_span:
                                            rows_for_day.append((wr_details, wr_lf, wr_lt, wr_alloc, matched_exact, matched_span))
                                    cell_val = _compute_day_cell(rows_for_day, d)
                                    row_dict[col_name] = cell_val
                                    if "घण्टे" in cell_val:
                                        try:
                                            total_week_hours += float(cell_val.replace(" घण्टे", ""))
                                        except Exception:
                                            pass
                                row_dict['कुल घण्टे (अनुमानित)'] = round(total_week_hours, 1)
                                report_rows.append(row_dict)

                            df_th_weekly_report = pd.DataFrame(report_rows)
                            df_th_weekly_report.insert(0, 'क्रम सं.', range(1, len(df_th_weekly_report) + 1))
                            st.session_state.thana_weekly_report_df = df_th_weekly_report
                            st.success(
                                f"✅ {week_start_date.strftime('%d-%m-%Y')} से {week_end_date.strftime('%d-%m-%Y')} "
                                f"तक की साप्ताहिक रिपोर्ट तैयार है।"
                            )
                        except Exception as e_th_weekly:
                            st.error(f"साप्ताहिक रिपोर्ट त्रुटि: {e_th_weekly}")
                            if conn_th_weekly.is_connected():
                                conn_th_weekly.close()

                if st.session_state.get('thana_weekly_report_df') is not None:
                    df_th_show_weekly = st.session_state.thana_weekly_report_df
                    st.caption(
                        "💡 'X घण्टे' = स्पष्ट समय-सीमा या असली सेव-समय से गणना; 'ड्यूटी' = ड्यूटी लगी "
                        "थी पर समय दर्ज नहीं था; 'ड्यूटी (बाह्य)' = सम्बद्धता/विवेचना जैसी बहु-दिवसीय "
                        "बाह्य ड्यूटी का हिस्सा (चाहे अभी वापस न आया हो या आ चुका हो); खाली = उस दिन "
                        "कोई रिकॉर्ड नहीं मिला।"
                    )
                    st.dataframe(df_th_show_weekly, use_container_width=True, hide_index=True)

                    import io as _io_weekly_rep
                    th_weekly_excel_buffer = _io_weekly_rep.BytesIO()
                    with pd.ExcelWriter(th_weekly_excel_buffer, engine='openpyxl') as writer:
                        df_th_show_weekly.to_excel(writer, index=False, sheet_name='साप्ताहिक रिपोर्ट')
                    th_weekly_excel_buffer.seek(0)

                    st.download_button(
                        label="⬇️ Excel में डाउनलोड करें",
                        data=th_weekly_excel_buffer,
                        file_name=f"{assigned_thana}_weekly_report_{week_start_date.strftime('%Y%m%d')}_to_{week_end_date.strftime('%Y%m%d')}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        use_container_width=True,
                        key="th_weekly_range_download_btn_v1"
                    )
        # =====================================================================
        # THANA TAB 5: ड्यूटी संशोधन / निरस्तीकरण / प्रतिस्थापन अनुरोध
        # =====================================================================
        elif thana_selected_nav == "tab5":
            st.markdown(f"#### ✏️ {assigned_thana} - ड्यूटी संशोधन / निरस्तीकरण / प्रतिस्थापन अनुरोध")
            st.info(
                "ℹ️ आकस्मिक परिस्थिति में पूर्व-निर्धारित ड्यूटी में परिवर्तन हेतु यहाँ से अनुरोध बनाएँ। "
                "अब इस अनुरोध को स्वयं थाना स्तर से ही 'लंबित अनुरोध' टैब में स्वीकृत/अस्वीकृत किया जा सकता है — "
                "स्वीकृति होते ही सम्बंधित कर्मी तुरंत उस ड्यूटी से मुक्त होकर रिजर्व/उपलब्ध सूची में आ जाएगा।"
            )

            dm_tab_new, dm_tab_pending, dm_tab_history = st.tabs([
                "📤 नया अनुरोध बनाएँ", "⏳ लंबित अनुरोध (स्वीकृत/अस्वीकृत करें)", "📜 अनुरोध इतिहास"
            ])

            # =========================================================================
            # टैब 1: नया अनुरोध बनाएँ
            # =========================================================================
            with dm_tab_new:
                dm_c1, dm_c2 = st.columns(2)
                with dm_c1:
                    dm_target_date = st.date_input("📅 ड्यूटी की दिनांक चुनें", date.today(), key="dm_target_date_v1")
                with dm_c2:
                    dm_duty_source = st.selectbox(
                        "ड्यूटी स्रोत चुनें",
                        ["-- चयन करें --", "✋ मैनुअल ड्यूटी", "🤖 ऑटो ड्यूटी", "⭐ विशेष ड्यूटी", "🏖️ अवकाश"],
                        key="dm_duty_source_v1"
                    )

                if dm_duty_source != "-- चयन करें --":
                    conn_dm = get_db_connection()
                    if conn_dm is not None:
                        try:
                            cursor_dm = conn_dm.cursor()
                            cursor_dm.execute("SET NAMES utf8mb4;")
                            cursor_dm.execute(
                                "SELECT LOWER(TRIM(point_name)) FROM thana_duty_points WHERE LOWER(TRIM(thana_name)) = LOWER(TRIM(%s))",
                                [assigned_thana]
                            )
                            thana_custom_pts_dm = set([r[0] for r in cursor_dm.fetchall()])
                            cursor_dm.close()

                            q_dm_duties = """
                                SELECT id, pno_number, emp_name, rank_name, duty_details, leave_from, leave_to
                                FROM duty_allocations
                                WHERE duty_date = %s AND thana = %s
                                ORDER BY rank_name, emp_name
                            """
                            df_dm_duties = pd.read_sql(q_dm_duties, conn_dm, params=[dm_target_date, assigned_thana])
                            conn_dm.close()
                            _dm_busy_pnos, _dm_busy_details, _ = get_busy_employee_map(assigned_thana, dm_target_date)
                            if not df_dm_duties.empty:
                                df_dm_duties['__pno_clean__'] = df_dm_duties['pno_number'].apply(norm_pno)
                                df_dm_duties = df_dm_duties[df_dm_duties['__pno_clean__'].isin(_dm_busy_pnos)].drop(columns='__pno_clean__').reset_index(drop=True)
                            if df_dm_duties.empty:
                                st.warning(f"⚠️ दिनांक {dm_target_date.strftime('%d-%m-%Y')} को {assigned_thana} में कोई ड्यूटी दर्ज नहीं है।")
                            else:
                                # ✅ FIX: अब सभी 4 श्रेणी (मैनुअल/ऑटो/विशेष/अवकाश) categorize_duty_detail()
                                # से पहचानी जाती हैं — यानी जो भी ड्यूटी/अवकाश उस दिन लगी हो, उस पर
                                # संशोधन-अनुरोध बन सकेगा, कोई श्रेणी बाहर नहीं छूटेगी।
                                dm_common_keywords = ["veer", "vinay", "chauraha", "वीर", "विनय", "चौराहा"]
                                manual_dm_rows = []
                                auto_dm_rows = []
                                special_dm_rows = []
                                leave_dm_rows = []
                                for _, row in df_dm_duties.iterrows():
                                    d_category = categorize_duty_detail(
                                        row['duty_details'], thana_custom_pts_dm, dm_common_keywords
                                    )
                                    if d_category == "ऑटो-ड्यूटी":
                                        auto_dm_rows.append(row)
                                    elif d_category == "विशेष ड्यूटी":
                                        special_dm_rows.append(row)
                                    elif d_category == "अवकाश":
                                        leave_dm_rows.append(row)
                                    else:
                                        manual_dm_rows.append(row)

                                target_rows = (
                                    manual_dm_rows if dm_duty_source == "✋ मैनुअल ड्यूटी"
                                    else auto_dm_rows if dm_duty_source == "🤖 ऑटो ड्यूटी"
                                    else special_dm_rows if dm_duty_source == "⭐ विशेष ड्यूटी"
                                    else leave_dm_rows
                                )

                                if not target_rows:
                                    _dm_src_label_msg = (
                                        'मैनुअल' if dm_duty_source == '✋ मैनुअल ड्यूटी'
                                        else 'ऑटो' if dm_duty_source == '🤖 ऑटो ड्यूटी'
                                        else 'विशेष' if dm_duty_source == '⭐ विशेष ड्यूटी'
                                        else 'अवकाश'
                                    )
                                    st.info(
                                        f"ℹ️ चयनित तिथि को {_dm_src_label_msg} "
                                        f"ड्यूटी में इस थाने का कोई कर्मी नहीं है।"
                                    )
                                else:
                                    st.markdown(
                                        f"##### 📋 {dm_duty_source} सूची - दिनांक {dm_target_date.strftime('%d-%m-%Y')} "
                                        f"(कुल: {len(target_rows)} कर्मी)"
                                    )

                                    st.markdown("**नीचे उन कर्मियों को चेक करें जिनकी ड्यूटी में परिवर्तन करना है:**")
                                    selected_dm_rows = []
                                    for r_dm in target_rows:
                                        pno_c = norm_pno(r_dm['pno_number'])
                                        chk_label = (
                                            f"{r_dm['emp_name']} | {r_dm['rank_name']} | PNO: {pno_c} | "
                                            f"वर्तमान ड्यूटी: {r_dm['duty_details']}"
                                        )
                                        if st.checkbox(chk_label, key=f"dm_chk_{r_dm['id']}"):
                                            selected_dm_rows.append(r_dm)

                                    st.markdown("---")
                                    dm_action_type = st.selectbox(
                                        "🔧 क्या परिवर्तन करना है?",
                                        [
                                            "-- चयन करें --",
                                            "✏️ ड्यूटी प्रकार संशोधन (Edit)",
                                            "🚫 ड्यूटी निरस्तीकरण (Cancel/Break)",
                                            "🔄 कर्मी प्रतिस्थापन (Replace)"
                                        ],
                                        key="dm_action_type_v1"
                                    )

                                    dm_new_duty_point = None
                                    dm_new_duty_point_custom = None
                                    dm_replacement_choice = None

                                    if dm_action_type == "✏️ ड्यूटी प्रकार संशोधन (Edit)":
                                        dm_thana_points_edit = []
                                        conn_pts_dm = get_db_connection()
                                        if conn_pts_dm is not None:
                                            try:
                                                cursor_pts_dm = conn_pts_dm.cursor()
                                                cursor_pts_dm.execute("SET NAMES utf8mb4;")
                                                cursor_pts_dm.execute(
                                                    "SELECT point_name FROM thana_duty_points WHERE LOWER(TRIM(thana_name)) = LOWER(TRIM(%s)) ORDER BY point_name ASC",
                                                    [assigned_thana]
                                                )
                                                dm_thana_points_edit = [row[0] for row in cursor_pts_dm.fetchall()]
                                                cursor_pts_dm.close()
                                            except Exception:
                                                pass
                                            finally:
                                                conn_pts_dm.close()

                                        dm_new_duty_point = st.selectbox(
                                            "📍 नया ड्यूटी स्थान (प्वाइंट) चुनें",
                                            ["-- चयन करें --"] + dm_thana_points_edit + ["✏️ अन्य (स्वयं नाम लिखें)"],
                                            key="dm_new_duty_point_v1"
                                        )
                                        if dm_new_duty_point == "✏️ अन्य (स्वयं नाम लिखें)":
                                            dm_new_duty_point_custom = st.text_input(
                                                "नए ड्यूटी स्थान का नाम लिखें", key="dm_new_duty_point_custom_v1"
                                            ).strip()

                                    elif dm_action_type == "🔄 कर्मी प्रतिस्थापन (Replace)":
                                        st.caption("ℹ️ प्रतिस्थापन हेतु कृपया ऊपर केवल 1 ही कर्मी चेक करें।")
                                        if len(selected_dm_rows) != 1:
                                            st.info("ℹ️ ऊपर से ठीक 1 कर्मी चेक करते ही यहाँ समकक्ष पद के उपलब्ध कर्मियों की सूची दिखेगी।")
                                        else:
                                            target_rank_dm = selected_dm_rows[0]['rank_name']
                                            target_pno_dm = norm_pno(selected_dm_rows[0]['pno_number'])
                                            conn_rep_dm = get_db_connection()
                                            dm_replacement_options = []
                                            if conn_rep_dm is not None:
                                                try:
                                                    cursor_rep_dm = conn_rep_dm.cursor()
                                                    cursor_rep_dm.execute("SET NAMES utf8mb4;")
                                                    cursor_rep_dm.execute(
                                                        "SELECT pno_number, emp_name FROM employees WHERE Thana = %s AND designation = %s",
                                                        [assigned_thana, target_rank_dm]
                                                    )
                                                    all_rank_emp_dm = cursor_rep_dm.fetchall()
                                                    cursor_rep_dm.execute(
                                                        "SELECT DISTINCT pno_number FROM duty_allocations WHERE thana = %s AND duty_date = %s",
                                                        [assigned_thana, dm_target_date]
                                                    )
                                                    busy_pnos_dm = set(norm_pno(r[0]) for r in cursor_rep_dm.fetchall())
                                                    cursor_rep_dm.close()
                                                except Exception:
                                                    all_rank_emp_dm = []
                                                    busy_pnos_dm = set()
                                                finally:
                                                    conn_rep_dm.close()

                                                for pno_r_dm, name_r_dm in all_rank_emp_dm:
                                                    pno_r_dm_clean = norm_pno(pno_r_dm)
                                                    if pno_r_dm_clean != target_pno_dm and pno_r_dm_clean not in busy_pnos_dm:
                                                        dm_replacement_options.append(f"{name_r_dm} (PNO: {pno_r_dm_clean})")

                                            if not dm_replacement_options:
                                                st.warning(f"⚠️ दिनांक {dm_target_date.strftime('%d-%m-%Y')} को '{target_rank_dm}' पद का कोई उपलब्ध (फ्री) कर्मी नहीं मिला।")
                                            else:
                                                dm_replacement_choice = st.selectbox(
                                                    f"🔁 प्रतिस्थापन हेतु उपलब्ध '{target_rank_dm}' कर्मी चुनें",
                                                    ["-- चयन करें --"] + dm_replacement_options,
                                                    key="dm_replacement_choice_v1"
                                                )

                                    dm_reason = st.text_area(
                                        "📝 कारण दर्ज करें (अधिकतम 50 शब्द)",
                                        key="dm_reason_v1",
                                        placeholder="कारण संक्षेप में लिखें...",
                                        height=100
                                    ).strip()

                                    btn_dm_submit = st.button("📤 अनुरोध सबमिट करें", use_container_width=True, key="dm_submit_btn_v1")

                                    if btn_dm_submit:
                                        dm_word_count = len(dm_reason.split()) if dm_reason else 0
                                        dm_final_new_point = (
                                            dm_new_duty_point_custom if dm_new_duty_point == "✏️ अन्य (स्वयं नाम लिखें)"
                                            else dm_new_duty_point
                                        )
                                        import re as _re_dm_replace
                                        dm_replacement_pno_extracted = None
                                        if dm_replacement_choice and dm_replacement_choice != "-- चयन करें --":
                                            _rep_match = _re_dm_replace.search(r'PNO:\s*(\S+)\)', dm_replacement_choice)
                                            if _rep_match:
                                                dm_replacement_pno_extracted = _rep_match.group(1)

                                        if not selected_dm_rows:
                                            st.error("❌ कृपया कम से कम एक कर्मी चेक करें।")
                                        elif dm_action_type == "-- चयन करें --":
                                            st.error("❌ कृपया परिवर्तन का प्रकार चुनें।")
                                        elif not dm_reason:
                                            st.error("❌ कृपया कारण दर्ज करें।")
                                        elif dm_word_count > 50:
                                            st.error(f"❌ कारण अधिकतम 50 शब्दों में लिखें। (वर्तमान: {dm_word_count} शब्द)")
                                        elif dm_action_type == "✏️ ड्यूटी प्रकार संशोधन (Edit)" and (not dm_final_new_point or dm_final_new_point == "-- चयन करें --"):
                                            st.error("❌ कृपया नया ड्यूटी स्थान (प्वाइंट) चुनें।")
                                        elif dm_action_type == "🔄 कर्मी प्रतिस्थापन (Replace)" and len(selected_dm_rows) > 1:
                                            st.error("❌ प्रतिस्थापन हेतु केवल 1 कर्मी चेक करें।")
                                        elif dm_action_type == "🔄 कर्मी प्रतिस्थापन (Replace)" and not dm_replacement_pno_extracted:
                                            st.error("❌ प्रतिस्थापन हेतु उपलब्ध कर्मियों की सूची में से किसी एक को चुनें।")
                                        else:
                                            conn_sub = get_db_connection()
                                            if conn_sub is not None:
                                                try:
                                                    cursor_sub = conn_sub.cursor()
                                                    cursor_sub.execute("SET NAMES utf8mb4;")

                                                    req_type_map = {
                                                        "✏️ ड्यूटी प्रकार संशोधन (Edit)": "संशोधन",
                                                        "🚫 ड्यूटी निरस्तीकरण (Cancel/Break)": "निरस्तीकरण",
                                                        "🔄 कर्मी प्रतिस्थापन (Replace)": "प्रतिस्थापन"
                                                    }
                                                    req_type_val = req_type_map[dm_action_type]

                                                    replacement_name_val = None
                                                    replacement_pno_clean = None
                                                    submit_blocked = False

                                                    if req_type_val == "प्रतिस्थापन":
                                                        replacement_pno_clean = norm_pno(dm_replacement_pno_extracted)
                                                        cursor_sub.execute(
                                                            "SELECT emp_name FROM employees WHERE pno_number = %s AND Thana = %s",
                                                            [replacement_pno_clean, assigned_thana]
                                                        )
                                                        rep_row = cursor_sub.fetchone()
                                                        if not rep_row:
                                                            st.error(f"❌ PNO ({replacement_pno_clean}) इस थाने में पंजीकृत नहीं मिला।")
                                                            submit_blocked = True
                                                        else:
                                                            replacement_name_val = rep_row[0]

                                                    if not submit_blocked:
                                                        insert_count = 0
                                                        for sel_row in selected_dm_rows:
                                                            pno_c_ins = norm_pno(sel_row['pno_number'])
                                                            q_ins_req = """
                                                                INSERT INTO duty_modification_requests
                                                                (request_type, duty_source, duty_date, pno_number, emp_name, rank_name, thana,
                                                                 old_duty_details, new_duty_details, replacement_pno, replacement_name, reason, status)
                                                                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'लंबित')
                                                            """
                                                            cursor_sub.execute(q_ins_req, [
                                                                req_type_val,
                                                                "manual" if dm_duty_source == "✋ मैनुअल ड्यूटी" else ("auto" if dm_duty_source == "🤖 ऑटो ड्यूटी" else ("special" if dm_duty_source == "⭐ विशेष ड्यूटी" else "leave")),
                                                                dm_target_date, pno_c_ins, sel_row['emp_name'], sel_row['rank_name'], assigned_thana,
                                                                sel_row['duty_details'],
                                                                dm_final_new_point if req_type_val == "संशोधन" else None,
                                                                replacement_pno_clean if req_type_val == "प्रतिस्थापन" else None,
                                                                replacement_name_val,
                                                                dm_reason
                                                            ])
                                                            insert_count += 1

                                                        conn_sub.commit()
                                                        cursor_sub.close()
                                                        conn_sub.close()
                                                        st.success(
                                                            f"✅ {insert_count} कर्मी हेतु अनुरोध सफलतापूर्वक सबमिट हो गया। "
                                                            f"अब आप '⏳ लंबित अनुरोध' टैब में जाकर इसे स्वीकृत/अस्वीकृत कर सकते हैं।"
                                                        )
                                                        time.sleep(1.2)
                                                        st.rerun()
                                                    else:
                                                        if conn_sub.is_connected():
                                                            conn_sub.close()
                                                except Exception as e_dm_sub:
                                                    st.error(f"अनुरोध सबमिट त्रुटि: {e_dm_sub}")
                                                    if conn_sub.is_connected(): conn_sub.close()
                        except Exception as e_dm_load:
                            st.error(f"ड्यूटी सूची लोड त्रुटि: {e_dm_load}")
                            if conn_dm.is_connected(): conn_dm.close()

            # =========================================================================
            # टैब 2: लंबित अनुरोध — स्वीकृत/अस्वीकृत यहीं से
            # =========================================================================
            with dm_tab_pending:
                st.markdown(f"#### ⏳ {assigned_thana} — लंबित ड्यूटी संशोधन अनुरोध")
                st.caption("नीचे दिए अनुरोधों को स्वीकृत या अस्वीकृत करें। स्वीकृति होते ही सम्बंधित कर्मी तुरंत उस ड्यूटी से हटकर रिजर्व/उपलब्ध सूची में आ जाएगा।")

                conn_pend_th = get_db_connection()
                if conn_pend_th is not None:
                    try:
                        cursor_pend_th = conn_pend_th.cursor()
                        cursor_pend_th.execute("SET NAMES utf8mb4;")
                        df_pending_req_th = pd.read_sql("""
                            SELECT id, requested_at, duty_date, pno_number, emp_name, rank_name, thana,
                                   duty_source, request_type, old_duty_details, new_duty_details,
                                   replacement_pno, replacement_name, reason
                            FROM duty_modification_requests
                            WHERE status = 'लंबित' AND thana = %s
                            ORDER BY requested_at ASC
                        """, conn_pend_th, params=[assigned_thana])
                        conn_pend_th.close()

                        if df_pending_req_th.empty:
                            st.info("✅ फ़िलहाल इस थाने का कोई लंबित अनुरोध नहीं है।")
                        else:
                            st.warning(f"⚠️ कुल {len(df_pending_req_th)} अनुरोध समीक्षा हेतु लंबित हैं।")
                            for _, req in df_pending_req_th.iterrows():
                                duty_src_label = (
                                    "✋ मैनुअल ड्यूटी" if req['duty_source'] == 'manual'
                                    else "🤖 ऑटो ड्यूटी" if req['duty_source'] == 'auto'
                                    else "⭐ विशेष ड्यूटी" if req['duty_source'] == 'special'
                                    else "🏖️ अवकाश"
                                )
                                exp_title = (
                                    f"📌 {req['emp_name']} (PNO: {req['pno_number']}) — "
                                    f"{req['request_type']} — दिनांक: {req['duty_date'].strftime('%d-%m-%Y')}"
                                )
                                with st.expander(exp_title):
                                    rc1, rc2 = st.columns(2)
                                    with rc1:
                                        st.markdown(f"**कर्मी का नाम:** {req['emp_name']}")
                                        st.markdown(f"**पदनाम:** {req['rank_name']}")
                                        st.markdown(f"**PNO:** {req['pno_number']}")
                                        st.markdown(f"**ड्यूटी स्रोत:** {duty_src_label}")
                                        st.markdown(f"**ड्यूटी तिथि:** {req['duty_date'].strftime('%d-%m-%Y')}")
                                    with rc2:
                                        st.markdown(f"**अनुरोध प्रकार:** {req['request_type']}")
                                        st.markdown(f"**वर्तमान ड्यूटी विवरण:** {req['old_duty_details']}")
                                        if req['request_type'] == "संशोधन":
                                            st.markdown(f"**प्रस्तावित नई ड्यूटी:** {req['new_duty_details']}")
                                        elif req['request_type'] == "प्रतिस्थापन":
                                            st.markdown(f"**प्रतिस्थापन कर्मी:** {req['replacement_name']} (PNO: {req['replacement_pno']})")
                                        st.markdown(f"**अनुरोध भेजा गया समय:** {req['requested_at']}")

                                    st.markdown(f"**📝 कारण:** {req['reason']}")
                                    admin_remark_val_th = st.text_input(
                                        "टिप्पणी (वैकल्पिक)", key=f"dm_th_remark_{req['id']}"
                                    )

                                    bcol_ap_th, bcol_rj_th = st.columns(2)
                                    with bcol_ap_th:
                                        approve_btn_th = st.button(
                                            "✅ स्वीकृत करें", key=f"dm_th_approve_{req['id']}",
                                            use_container_width=True, type="primary"
                                        )
                                    with bcol_rj_th:
                                        reject_btn_th = st.button(
                                            "❌ अस्वीकृत करें", key=f"dm_th_reject_{req['id']}",
                                            use_container_width=True
                                        )

                                    if approve_btn_th:
                                        conn_act_th = get_db_connection()
                                        if conn_act_th is not None:
                                            try:
                                                cursor_act_th = conn_act_th.cursor()
                                                cursor_act_th.execute("SET NAMES utf8mb4;")

                                                if req['request_type'] == "निरस्तीकरण":
                                                    cursor_act_th.execute(
                                                        "DELETE FROM duty_allocations WHERE duty_date = %s AND thana = %s AND (pno_number = %s OR pno_number = %s)",
                                                        [req['duty_date'], req['thana'], req['pno_number'], req['pno_number'] + '.0']
                                                    )
                                                elif req['request_type'] == "संशोधन":
                                                    cursor_act_th.execute(
                                                        "UPDATE duty_allocations SET duty_details = %s WHERE duty_date = %s AND thana = %s AND (pno_number = %s OR pno_number = %s)",
                                                        [req['new_duty_details'], req['duty_date'], req['thana'], req['pno_number'], req['pno_number'] + '.0']
                                                    )
                                                elif req['request_type'] == "प्रतिस्थापन":
                                                    cursor_act_th.execute(
                                                        "DELETE FROM duty_allocations WHERE duty_date = %s AND thana = %s AND (pno_number = %s OR pno_number = %s)",
                                                        [req['duty_date'], req['thana'], req['pno_number'], req['pno_number'] + '.0']
                                                    )
                                                    rep_pno_clean_th = norm_pno(req['replacement_pno'])
                                                    cursor_act_th.execute(
                                                        "SELECT designation, emp_name FROM employees WHERE pno_number = %s",
                                                        [rep_pno_clean_th]
                                                    )
                                                    rep_row_th = cursor_act_th.fetchone()
                                                    rep_desig_th = rep_row_th[0] if rep_row_th else req['rank_name']
                                                    rep_name_th = rep_row_th[1] if rep_row_th else req['replacement_name']
                                                    cursor_act_th.execute("""
                                                        INSERT INTO duty_allocations (duty_date, pno_number, emp_name, rank_name, thana, duty_details)
                                                        VALUES (%s, %s, %s, %s, %s, %s)
                                                        ON DUPLICATE KEY UPDATE duty_details=%s, thana=%s, emp_name=%s, rank_name=%s
                                                    """, [
                                                        req['duty_date'], rep_pno_clean_th, rep_name_th,
                                                        rep_desig_th, req['thana'], req['old_duty_details'],
                                                        req['old_duty_details'], req['thana'], rep_name_th, rep_desig_th
                                                    ])

                                                cursor_act_th.execute("""
                                                    UPDATE duty_modification_requests
                                                    SET status = 'स्वीकृत', reviewed_at = NOW(), reviewed_by = %s, admin_remark = %s
                                                    WHERE id = %s
                                                """, [st.session_state.user_role, admin_remark_val_th, int(req['id'])])

                                                conn_act_th.commit()
                                                cursor_act_th.close()
                                                conn_act_th.close()
                                                st.success(f"✅ अनुरोध स्वीकृत — {req['emp_name']} अब सम्बंधित ड्यूटी से मुक्त होकर उपलब्ध/रिजर्व सूची में है।")
                                                time.sleep(1.2)
                                                st.rerun()
                                            except Exception as e_act_th:
                                                st.error(f"स्वीकृति प्रक्रिया में त्रुटि: {e_act_th}")
                                                if conn_act_th.is_connected(): conn_act_th.close()

                                    if reject_btn_th:
                                        conn_rej_th = get_db_connection()
                                        if conn_rej_th is not None:
                                            try:
                                                cursor_rej_th = conn_rej_th.cursor()
                                                cursor_rej_th.execute("SET NAMES utf8mb4;")
                                                cursor_rej_th.execute("""
                                                    UPDATE duty_modification_requests
                                                    SET status = 'अस्वीकृत', reviewed_at = NOW(), reviewed_by = %s, admin_remark = %s
                                                    WHERE id = %s
                                                """, [st.session_state.user_role, admin_remark_val_th, int(req['id'])])
                                                conn_rej_th.commit()
                                                cursor_rej_th.close()
                                                conn_rej_th.close()
                                                st.info("❌ अनुरोध अस्वीकृत कर दिया गया।")
                                                time.sleep(1)
                                                st.rerun()
                                            except Exception as e_rej_th:
                                                st.error(f"अस्वीकृति प्रक्रिया में त्रुटि: {e_rej_th}")
                                                if conn_rej_th.is_connected(): conn_rej_th.close()
                    except Exception as e_pend_th:
                        st.error(f"लंबित अनुरोध लोड त्रुटि: {e_pend_th}")
                        if conn_pend_th.is_connected(): conn_pend_th.close()

            # =========================================================================
            # टैब 3: सिर्फ इतिहास (डेट रेंज खोज सहित)
            # =========================================================================
            with dm_tab_history:
                st.markdown(f"#### 📜 {assigned_thana} — अनुरोध इतिहास")

                ih1, ih2, ih3 = st.columns(3)
                with ih1:
                    ih_from = st.date_input("तिथि (From)", date.today(), key="th_dm_hist_from_v1")
                with ih2:
                    ih_to = st.date_input("तिथि (To)", date.today(), key="th_dm_hist_to_v1")
                with ih3:
                    ih_status = st.selectbox("स्थिति फ़िल्टर", ["सभी", "लंबित", "स्वीकृत", "अस्वीकृत"], key="th_dm_hist_status_v1")

                if st.button("🔍 इतिहास खोजें", type="primary", use_container_width=True, key="th_dm_hist_search_v1"):
                    if ih_from > ih_to:
                        st.error("❌ 'From' दिनांक 'To' दिनांक से बाद की नहीं हो सकती!")
                    else:
                        conn_my_req = get_db_connection()
                        if conn_my_req is not None:
                            try:
                                q_my_req = """
                                    SELECT requested_at AS 'भेजा गया समय', duty_date AS 'ड्यूटी तिथि', emp_name AS 'कर्मी',
                                           pno_number AS 'PNO', request_type AS 'अनुरोध प्रकार', reason AS 'कारण',
                                           status AS 'स्थिति', reviewed_at AS 'समीक्षा समय',
                                           reviewed_by AS 'समीक्षक', admin_remark AS 'टिप्पणी'
                                    FROM duty_modification_requests
                                    WHERE thana = %s AND duty_date BETWEEN %s AND %s
                                """
                                my_req_params = [assigned_thana, ih_from, ih_to]
                                if ih_status != "सभी":
                                    q_my_req += " AND status = %s"
                                    my_req_params.append(ih_status)
                                q_my_req += " ORDER BY requested_at DESC"

                                df_my_req = pd.read_sql(q_my_req, conn_my_req, params=my_req_params)
                                conn_my_req.close()

                                if df_my_req.empty:
                                    st.info("ℹ️ चयनित फ़िल्टर के अनुसार कोई अनुरोध नहीं मिला।")
                                else:
                                    st.success(f"✅ कुल {len(df_my_req)} अनुरोध रिकॉर्ड मिले।")
                                    st.dataframe(df_my_req, use_container_width=True, hide_index=True)
                            except Exception as e_my_req:
                                st.warning(f"अनुरोध इतिहास लोड त्रुटि: {e_my_req}")
                                if conn_my_req.is_connected(): conn_my_req.close()
                    # =====================================================================
        # =====================================================================
        # THANA TAB 7: आज की ड्यूटी स्थिति (लाइव)
        # =====================================================================
        elif thana_selected_nav == "tab7":
            st.markdown(f"### 📊 {assigned_thana} - आज की लाइव ड्यूटी स्थिति")

            # ✅ असली FIX (देरी वाली शिकायत की जड़): Streamlit में st.date_input() को दिया
            # गया डिफ़ॉल्ट (date.today()) सिर्फ पहली बार widget बनते समय काम करता है —
            # उसके बाद तारीख़ session में जमी रह जाती है, चाहे असली तारीख़ आगे बढ़ जाए।
            # इसलिए जो टैब घंटों/दिन तक खुला रहता, वहाँ "आज" का काउंटर पुरानी तारीख़ पर
            # अटका रह जाता था — जिससे सुबह ड्यूटी खत्म हुए कर्मी busy ही दिखते रहते थे।
            # अब widget की key में आज की तारीख़ जोड़ी गई है — जैसे ही calendar-day बदलता
            # है, Streamlit इसे "नया" widget समझकर अपने-आप date.today() पर रीसेट कर देता
            # है — logout/दोबारा-लॉगिन की ज़रूरत नहीं, चाहे session कितने भी दिन खुला रहे।
            th_view_date = st.date_input(
                "📅 दिनांक चुनें (डिफ़ॉल्ट: आज)", date.today(),
                key=f"th_summary_view_date_{date.today().isoformat()}"
            )

            # ✅ नई सुविधा: थाने का चुनी गई तारीख़ का ड्यूटी सारांश — ड्यूटी में लगे कर्मी + शेष बचे कर्मी
            df_th_all = pd.DataFrame()
            df_th_rem_available = pd.DataFrame()
            df_th_crosstab = None
            df_th_remaining_summary = pd.DataFrame([{'क्र0सं0': 1, 'कुल शेष कर्मी': 0}])
            try:
                conn_th_summary = get_db_connection()
                if conn_th_summary is not None:
                    cursor_th_summary = conn_th_summary.cursor()
                    cursor_th_summary.execute("SET NAMES utf8mb4;")
                    cursor_th_summary.execute(
                        "SELECT LOWER(TRIM(point_name)) FROM thana_duty_points WHERE LOWER(TRIM(thana_name)) = LOWER(TRIM(%s))",
                        [assigned_thana]
                    )
                    th_summary_custom_pts = set([r[0] for r in cursor_th_summary.fetchall()])

                    cursor_th_summary.execute(
                        "SELECT pno_number, emp_name, designation FROM employees WHERE Thana = %s",
                        [assigned_thana]
                    )
                    df_th_rem_emp = pd.DataFrame(
                        cursor_th_summary.fetchall(), columns=['pno_number', 'emp_name', 'designation']
                    )
                    df_th_rem_emp['pno_clean'] = df_th_rem_emp['pno_number'].apply(norm_pno)

                    # ✅ FIX: पहले 'df_th_all' सिर्फ duty_date = चयनित-तारीख़ वाली पंक्तियाँ लाता था —
                    # इसलिए जिन कर्मियों की विशेष ड्यूटी (सम्बद्धता/विवेचना/खेलकूद/अन्य जगह ड्यूटी) कई
                    # दिन पहले शुरू हुई थी और अभी भी चालू है (leave_from/leave_to सीमा में), वे यहाँ
                    # "ड्यूटी में लगे" सूची में कभी नहीं दिखते थे — न व्यस्त, न उपलब्ध। अब पूरे पोर्टल
                    # जैसे ही साझा फंक्शन से — सही व हर जगह सुसंगत नतीजा मिलेगा।
                    th_busy_pnos_rem, th_busy_details_rem, _ = get_busy_employee_map(
                        assigned_thana, th_view_date, conn=conn_th_summary
                    )
                    conn_th_summary.close()

                    df_th_all = df_th_rem_emp[df_th_rem_emp['pno_clean'].isin(th_busy_pnos_rem)].copy()
                    df_th_all['duty_details'] = df_th_all['pno_clean'].map(th_busy_details_rem)
                    df_th_all = df_th_all.rename(columns={'designation': 'rank_name'})[
                        ['emp_name', 'pno_number', 'rank_name', 'duty_details']
                    ]

                    df_th_rem_available = df_th_rem_emp[~df_th_rem_emp['pno_clean'].isin(th_busy_pnos_rem)]
                    if not df_th_rem_available.empty:
                        th_rem_row = {'क्र0सं0': 1}
                        th_rem_row.update(df_th_rem_available['designation'].value_counts().to_dict())
                        th_rem_row['कुल शेष कर्मी'] = df_th_rem_available.shape[0]
                        df_th_remaining_summary = pd.DataFrame([th_rem_row])

                    if not df_th_all.empty:
                        th_summary_keywords = ["veer", "vinay", "chauraha", "वीर", "विनय", "चौराहा"]
                        df_th_all['श्रेणी'] = df_th_all['duty_details'].apply(
                            lambda x: categorize_duty_detail(x, th_summary_custom_pts, th_summary_keywords)
                        )
                        df_th_crosstab = pd.crosstab(
                            df_th_all['श्रेणी'], df_th_all['rank_name'],
                            margins=True, margins_name='कुल'
                        )

                    render_unified_duty_summary_table(
                        header_title=f"📊 {assigned_thana} — ड्यूटी सारांश दिनांक {th_view_date.strftime('%d-%m-%Y')}",
                        df_busy=df_th_all, rank_col_busy='rank_name',
                        df_all_emp=df_th_rem_emp, rank_col_emp='designation',
                        df_available_emp=df_th_rem_available, rank_col_avail='designation'
                    )
            except Exception:
                pass

            # ✅ नई सुविधा: पदवार नाम-सूची (क्लिक की जगह ड्रॉपडाउन से चुनकर) + Excel डाउनलोड
            st.markdown("#### 🔍 पदवार कर्मी-नाम विवरण")
            drill_col1, drill_col2 = st.columns(2)
            with drill_col1:
                st.markdown("**🔵 ड्यूटी में लगे कर्मी — पद चुनें**")
                busy_ranks = sorted(df_th_all['rank_name'].unique().tolist()) if not df_th_all.empty else []
                if busy_ranks:
                    selected_busy_rank = st.selectbox(
                        "पद", ["-- पद चुनें --"] + busy_ranks, key="th_summary_busy_rank_select"
                    )
                    if selected_busy_rank != "-- पद चुनें --":
                        df_busy_display = df_th_all[df_th_all['rank_name'] == selected_busy_rank][
                            ['emp_name', 'pno_number']
                        ].reset_index(drop=True)
                        df_busy_display.columns = ['नाम', 'PNO']
                        df_busy_display['PNO'] = df_busy_display['PNO'].apply(norm_pno)
                        df_busy_display.insert(0, 'क्रम सं.', range(1, len(df_busy_display) + 1))
                        st.success(f"✅ कुल {len(df_busy_display)} कर्मी:")
                        st.dataframe(df_busy_display, hide_index=True, use_container_width=True)
                else:
                    st.caption("इस दिनांक को कोई ड्यूटी दर्ज नहीं है।")
            with drill_col2:
                st.markdown("**🟢 शेष/उपलब्ध कर्मी — पद चुनें**")
                avail_ranks = sorted(df_th_rem_available['designation'].unique().tolist()) if not df_th_rem_available.empty else []
                if avail_ranks:
                    selected_avail_rank = st.selectbox(
                        "पद", ["-- पद चुनें --"] + avail_ranks, key="th_summary_avail_rank_select"
                    )
                    if selected_avail_rank != "-- पद चुनें --":
                        df_avail_display = df_th_rem_available[
                            df_th_rem_available['designation'] == selected_avail_rank
                        ][['emp_name', 'pno_clean']].reset_index(drop=True)
                        df_avail_display.columns = ['नाम', 'PNO']
                        df_avail_display.insert(0, 'क्रम सं.', range(1, len(df_avail_display) + 1))
                        st.success(f"✅ कुल {len(df_avail_display)} कर्मी:")
                        st.dataframe(df_avail_display, hide_index=True, use_container_width=True)
                else:
                    st.caption("इस दिनांक को कोई कर्मी शेष नहीं है।")

            # ✅ नई सुविधा: समरी Excel में डाउनलोड करना
            # ✅ नई सुविधा: समरी Excel में डाउनलोड करना
            st.markdown("---")
            try:
                import io as _io_th_summary
                summary_excel_buf = _io_th_summary.BytesIO()
                with pd.ExcelWriter(summary_excel_buf, engine='openpyxl') as writer:
                    if df_th_crosstab is not None:
                        df_th_crosstab.to_excel(writer, sheet_name='ड्यूटी में लगे (पदवार)')
                    df_th_remaining_summary.to_excel(writer, sheet_name='शेष उपलब्ध (पदवार)', index=False)
                summary_excel_buf.seek(0)
                st.download_button(
                    label="⬇️ समरी Excel में डाउनलोड करें",
                    data=summary_excel_buf,
                    file_name=f"duty_summary_{assigned_thana}_{th_view_date.strftime('%Y%m%d')}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    use_container_width=True,
                    key="th_summary_download_btn"
                )
            except Exception:
                pass

            try:
                conn_top = get_db_connection()
                if conn_top is not None:
                    thana_custom_pts = set()
                    try:
                        cursor_top = conn_top.cursor()
                        cursor_top.execute("SET NAMES utf8mb4;")
                        cursor_top.execute(
                            "SELECT LOWER(TRIM(point_name)) FROM thana_duty_points WHERE LOWER(TRIM(thana_name)) = LOWER(TRIM(%s))",
                            [assigned_thana]
                        )
                        thana_custom_pts = set([r[0] for r in cursor_top.fetchall()])
                        cursor_top.close()
                    except Exception:
                        pass

                    # ✅ FIX: सिर्फ "आज" की दिनांक नहीं, "कल" की दिनांक वाले रिकॉर्ड भी लाएँ —
                    # क्योंकि रात 12 बजे के बाद तक चलने वाली ड्यूटी (जैसे संतरी, रात्रि अधिकारी
                    # आदि) का duty_date कॉलम अक्सर "कल" की दिनांक पर सेव होता है, भले ही उसका
                    # समय आज सुबह तक हो। असली फ़ैसला नीचे समय-आधारित फ़िल्टर से होगा।
                    # ✅ FIX: Tab1 (मैनुअल फीडिंग) की तरह यहाँ भी leave_from/leave_to स्पैन
                    # वाले रिकॉर्ड शामिल करें — भले ही उस रो का duty_date कॉलम आज/कल का न हो।
                    # इसके बिना ऐसे कर्मी Tab1 में "व्यस्त" गिनते थे पर यहाँ कहीं नहीं दिखते थे।
                    # ✅ FIX 2: multi-day अवकाश की हर दिनांक के लिए अलग row DB में सेव होती है
                    # (सभी की leave_from/leave_to सेम होती है) — इसलिए GROUP BY लगाकर
                    # एक कर्मी की एक ही अवकाश-अवधि को सिर्फ 1 बार दिखाएँ (डुप्लीकेट रोकने हेतु)।
                    q_today_all = """
                        SELECT MIN(duty_date) AS '__duty_date__', pno_number AS 'PNO_temp',
                               emp_name AS 'कर्मी का नाम', rank_name AS 'पदनाम',
                               duty_details AS 'ड्यूटी विवरण',
                               leave_from AS 'अवकाश से', leave_to AS 'अवकाश तक'
                        FROM duty_allocations
                        WHERE thana = %s
                        AND (
                            duty_date IN (%s, %s)
                            OR (
                                leave_from IS NOT NULL AND leave_to IS NOT NULL
                                AND leave_from <= %s AND leave_to >= %s
                            )
                        )
                        GROUP BY pno_number, emp_name, rank_name, duty_details, leave_from, leave_to
                        ORDER BY rank_name, emp_name
                    """
                    yesterday_date_live_th = date.today() - dt_module.timedelta(days=1)
                    df_today_all = pd.read_sql(
                        q_today_all, conn_top,
                        params=[assigned_thana, date.today(), yesterday_date_live_th, date.today(), date.today()]
                    )
                    conn_top.close()

                    if df_today_all.empty:
                        st.info("ℹ️ आज थाना स्तर से कोई ड्यूटी नहीं लगी है।")
                    else:
                        common_keywords_th = ["veer", "vinay", "chauraha", "वीर", "विनय", "चौराहा"]
                        df_today_all['__श्रेणी__'] = df_today_all['ड्यूटी विवरण'].apply(
                            lambda x: categorize_duty_detail(x, thana_custom_pts, common_keywords_th)
                        )

                        # ✅ FIX: पहले यहाँ अपनी अलग (डुप्लिकेट) समय-जांच लॉजिक थी, जो बाकी
                        # पोर्टल से अलग व्यवहार करती थी — इसी वजह से कभी-कभी समय बीत जाने के
                       # ✅ FIX: पहले सिर्फ PNO मिलाकर फ़िल्टर होता था — इससे एक ही कर्मी की
                        # पुरानी (समय बीत चुकी) व नई (अभी चालू) — दोनों पंक्तियाँ एक साथ रह
                        # जाती थीं (जैसे कल 08-16 वाली शिफ्ट + आज 16-22 वाली शिफ्ट दोनों दिखना)।
                        # अब हर पंक्ति को अलग-अलग, उसके अपने समय के आधार पर जांचा जाता है —
                        # सिर्फ वही पंक्ति रहेगी जो अभी सच में सक्रिय (active) है।
                        _today_th = date.today()
                        df_today_all['__is_active__'] = df_today_all.apply(
                            lambda r: is_duty_row_currently_active(
                                r['ड्यूटी विवरण'], r['__duty_date__'], r['अवकाश से'], r['अवकाश तक'], _today_th
                            ),
                            axis=1
                        )
                        df_today_all = df_today_all[df_today_all['__is_active__']].reset_index(drop=True)
                        df_today_all = df_today_all.drop(columns=['__duty_date__', 'PNO_temp', '__is_active__'])

                        if df_today_all.empty:
                            st.info(
                                "ℹ️ आज की सभी ड्यूटी का समय पूरा हो चुका है — सभी कर्मी अब उपलब्ध "
                                "सूची में हैं। पुराना रिकॉर्ड 'डेट रेंज रिपोर्ट' टैब में देखें।"
                            )
                        else:
                            # ✅ नई सुविधा: गैर-अवकाश ड्यूटी में "दिनांक और समय से/तक" कॉलम
                            def _extract_start_end_th(row):
                                start_str, end_str = extract_duty_start_end(row['ड्यूटी विवरण'])
                                if "पारी:" in str(row['ड्यूटी विवरण'] or ""):
                                    return pd.Series(["", ""])
                                if not start_str and row['__श्रेणी__'] == 'अवकाश':
                                    lf = row['अवकाश से']
                                    lt = row['अवकाश तक']
                                    start_str = lf.strftime('%d-%m-%Y') if lf and str(lf) not in ['None', 'NaT'] else ""
                                    end_str = lt.strftime('%d-%m-%Y') if lt and str(lt) not in ['None', 'NaT'] else ""
                                return pd.Series([start_str, end_str])

                            df_today_all[['दिनांक और समय से', 'दिनांक और समय तक']] = df_today_all.apply(_extract_start_end_th, axis=1)
                            df_today_all['ड्यूटी विवरण'] = df_today_all['ड्यूटी विवरण'].apply(strip_duty_datetime_range)
                            # ✅ नई सुविधा: मैनुअल व विशेष ड्यूटी अब एक ही सूची में मिला दी गई
                            # हैं (आपकी माँग अनुसार) — अलग-अलग टैब में भ्रम नहीं रहेगा।
                            df_th_manual_special = df_today_all[
                                df_today_all['__श्रेणी__'].isin(['मैनुअल ड्यूटी', 'विशेष ड्यूटी'])
                            ].drop(columns=['__श्रेणी__', 'अवकाश से', 'अवकाश तक'])
                            df_th_auto = df_today_all[df_today_all['__श्रेणी__'] == 'ऑटो-ड्यूटी'].drop(columns=['__श्रेणी__', 'अवकाश से', 'अवकाश तक'])
                            df_th_leave = df_today_all[df_today_all['__श्रेणी__'] == 'अवकाश'].drop(columns=['__श्रेणी__', 'दिनांक और समय से', 'दिनांक और समय तक'])

                            # ✅ नई सुविधा: "विशेष ड्यूटी" नाम की जगह अब — बाह्य ड्यूटी (विवेचना/
                            # खेलकूद/सम्बद्धता/अन्य जगह/मुल्जिम ड्यूटी) जिनकी वापसी अभी दर्ज नहीं
                            # हुई। यह "आज" की सीमा से बाहर, स्वतंत्र क्वेरी है — क्योंकि प्रस्थान
                            # हफ़्तों/महीनों पहले भी हो सकता है, duty_date "आज/कल" तक सीमित नहीं।
                            df_th_pending_return = pd.DataFrame()
                            conn_th_pending_ret = get_db_connection()
                            if conn_th_pending_ret is not None:
                                try:
                                    cursor_th_pending_ret = conn_th_pending_ret.cursor()
                                    cursor_th_pending_ret.execute("SET NAMES utf8mb4;")
                                    cursor_th_pending_ret.execute("""
                                        SELECT pno_number, emp_name, rank_name, duty_details
                                        FROM duty_allocations
                                        WHERE thana = %s AND duty_details LIKE '%%(वापसी दर्ज होना शेष)%%'
                                        ORDER BY emp_name ASC
                                    """, [assigned_thana])
                                    _pending_ret_rows = cursor_th_pending_ret.fetchall()
                                    cursor_th_pending_ret.close()
                                    conn_th_pending_ret.close()
                                    import re as _re_pending_ret
                                    _pending_ret_list = []
                                    for _pr_pno, _pr_name, _pr_rank, _pr_details in _pending_ret_rows:
                                        _dep_m = _re_pending_ret.search(
                                            r'प्रस्थान:\s*(\d{2}\.\d{2}\.\d{4}\s+\d{1,2}:\d{2})', _pr_details or ""
                                        )
                                        _dep_txt = _dep_m.group(1) if _dep_m else "—"
                                        _pending_ret_list.append({
                                            "कर्मी का नाम": _pr_name, "पदनाम": _pr_rank,
                                            "PNO": norm_pno(_pr_pno),
                                            "ड्यूटी विवरण": strip_duty_datetime_range(_pr_details or ""),
                                            "प्रस्थान समय": _dep_txt
                                        })
                                    df_th_pending_return = pd.DataFrame(_pending_ret_list)
                                except Exception:
                                    if conn_th_pending_ret.is_connected():
                                        conn_th_pending_ret.close()

                            st.markdown(
                                f"📊 **कुल आज: {len(df_today_all)}** | ✋⭐ मैनुअल/विशेष: **{len(df_th_manual_special)}** | "
                                f"🤖 ऑटो: **{len(df_th_auto)}** | 🏖️ अवकाश: **{len(df_th_leave)}** | "
                                f"🧭 बाह्य (वापसी लंबित): **{len(df_th_pending_return)}**"
                            )
                            st.markdown("---")

                          # ✅ शेष/उपलब्ध कर्मी गणना — टैब लेबल में संख्या दिखाने हेतु पहले ही निकाल लें
                            df_th_remaining_staff = pd.DataFrame()
                            conn_th_remaining_pre = get_db_connection()
                            if conn_th_remaining_pre is not None:
                                try:
                                    cursor_th_remaining_pre = conn_th_remaining_pre.cursor()
                                    cursor_th_remaining_pre.execute("SET NAMES utf8mb4;")
                                    q_th_remaining_emp = "SELECT pno_number, emp_name, designation, mobile_number FROM employees WHERE Thana = %s ORDER BY designation, emp_name ASC"
                                    df_th_remaining_all_emp = pd.read_sql(q_th_remaining_emp, conn_th_remaining_pre, params=[assigned_thana])
                                    df_th_remaining_all_emp['pno_clean'] = df_th_remaining_all_emp['pno_number'].apply(norm_pno)

                                    # ✅ FIX: पहले यहाँ भी अपना अलग, पुराना inline busy-check लॉजिक
                                    # था — अब साझा get_busy_employee_map() फंक्शन से, ताकि सारांश-
                                    # बॉक्स व "शेष/उपलब्ध" टैब हमेशा एक जैसा नंबर दिखाएं।
                                    th_remaining_busy_pnos, _, _ = get_busy_employee_map(
                                        assigned_thana, date.today(), conn=conn_th_remaining_pre
                                    )
                                    conn_th_remaining_pre.close()

                                    df_th_remaining_staff = df_th_remaining_all_emp[
                                        ~df_th_remaining_all_emp['pno_clean'].isin(th_remaining_busy_pnos)
                                    ].copy()
                                except Exception:
                                    if conn_th_remaining_pre.is_connected():
                                        conn_th_remaining_pre.close()

                            # ✅ नई सुविधा: टैब-लेबल बोल्ड (**...**) किए गए ताकि ज़्यादा
                            # अट्रैक्टिव व साफ़-सुथरे दिखें — Streamlit के tabs markdown
                            # bold सपोर्ट करते हैं (जैसे इसी फ़ाइल में "मैनुअल ड्यूटी"/
                            # "अवकाश फीडिंग" टैब में पहले से इस्तेमाल हो रहा है)।
                            th_live_t1, th_live_t2, th_live_t3, th_live_t4, th_live_t5, th_live_t6 = st.tabs([
                                f"✋⭐ **मैनुअल / विशेष ड्यूटी ({len(df_th_manual_special)})**",
                                f"🤖 **ऑटो-ड्यूटी ({len(df_th_auto)})**",
                                f"🏖️ **अवकाश ({len(df_th_leave)})**",
                                f"⭐ **बाह्य ड्यूटी (वापसी लंबित) ({len(df_th_pending_return)})**",
                                f"📊 **संयुक्त सूची ({len(df_today_all)})**",
                                f"🟢 **शेष/उपलब्ध ({len(df_th_remaining_staff)})**"
                            ])

                            with th_live_t1:
                                if not df_th_manual_special.empty:
                                    df_m2 = df_th_manual_special.sort_values(by='ड्यूटी विवरण', kind='stable').reset_index(drop=True)
                                    df_m2.insert(0, 'क्रम सं.', range(1, len(df_m2) + 1))
                                    st.dataframe(df_m2, use_container_width=True, hide_index=True)
                                else:
                                    st.info("✋⭐ आज कोई मैनुअल/विशेष ड्यूटी नहीं लगी है।")

                            with th_live_t2:
                                if not df_th_auto.empty:
                                    df_a2 = df_th_auto.sort_values(by='ड्यूटी विवरण', kind='stable').reset_index(drop=True)
                                    df_a2.insert(0, 'क्रम सं.', range(1, len(df_a2) + 1))
                                    st.dataframe(df_a2, use_container_width=True, hide_index=True)
                                else:
                                    st.info("🤖 आज कोई ऑटो-ड्यूटी नहीं लगी है।")

                            with th_live_t3:
                                if not df_th_leave.empty:
                                    df_l2 = df_th_leave.sort_values(by='कर्मी का नाम', kind='stable').reset_index(drop=True)
                                    df_l2.insert(0, 'क्रम सं.', range(1, len(df_l2) + 1))
                                    st.dataframe(df_l2, use_container_width=True, hide_index=True)
                                else:
                                    st.info("🏖️ आज कोई कर्मी अवकाश पर नहीं है।")

                            with th_live_t4:
                                st.caption("ℹ️ यह सूची उन कर्मियों की है जिनकी विवेचना/खेलकूद/सम्बद्धता/अन्य जगह/मुल्जिम ड्यूटी लगाते समय वापसी निश्चित नहीं बताई गई थी — चाहे प्रस्थान आज हुआ हो या पहले किसी भी दिन। वापसी दर्ज करने के लिए '🔙 वापसी दर्ज करें' टैब में जाएं।")
                                if not df_th_pending_return.empty:
                                    df_pr2 = df_th_pending_return.sort_values(by='कर्मी का नाम', kind='stable').reset_index(drop=True)
                                    df_pr2.insert(0, 'क्रम सं.', range(1, len(df_pr2) + 1))
                                    st.dataframe(df_pr2, use_container_width=True, hide_index=True)
                                else:
                                    st.info("✅ फ़िलहाल कोई कर्मी 'वापसी दर्ज होना शेष' स्थिति में नहीं है।")

                            with th_live_t5:
                                df_th_combined = df_today_all.rename(columns={'__श्रेणी__': 'श्रेणी'}).drop(columns=['अवकाश से', 'अवकाश तक'])
                                cols_order_th = ['श्रेणी'] + [c for c in df_th_combined.columns if c != 'श्रेणी']
                                df_th_combined = df_th_combined[cols_order_th].sort_values(
                                    by=['श्रेणी', 'ड्यूटी विवरण'], kind='stable'
                                ).reset_index(drop=True)
                                df_th_combined.insert(0, 'क्रम सं.', range(1, len(df_th_combined) + 1))
                                st.markdown(f"📊 **संयुक्त (सभी श्रेणी) सूची — {assigned_thana}, आज तक**")
                                st.dataframe(df_th_combined, use_container_width=True, hide_index=True)
                            with th_live_t6:
                                st.markdown(f"### 🟢 शेष / उपलब्ध कर्मी सूची — {assigned_thana} (कुल: {len(df_th_remaining_staff)})")
                                if not df_th_remaining_staff.empty:
                                    df_th_remaining_display = pd.DataFrame({
                                        "नाम": df_th_remaining_staff['emp_name'],
                                        "पदनाम": df_th_remaining_staff['designation'],
                                        "PNO": df_th_remaining_staff['pno_clean'],
                                        "मोबाइल नंबर": df_th_remaining_staff['mobile_number'].fillna("N/A")
                                    }).sort_values(by=['पदनाम', 'नाम'], kind='stable').reset_index(drop=True)
                                    df_th_remaining_display.insert(0, 'क्रम सं.', range(1, len(df_th_remaining_display) + 1))
                                    st.success(f"✅ इस समय {len(df_th_remaining_staff)} कर्मी किसी भी ड्यूटी/अवकाश में नहीं हैं — उपलब्ध हैं।")
                                    st.dataframe(df_th_remaining_display, use_container_width=True, hide_index=True)
                                else:
                                    st.info("ℹ️ इस समय थाने के सभी कर्मियों की ड्यूटी/अवकाश लग चुकी है — कोई कर्मी शेष नहीं है।")
            except Exception as e_top:
                st.warning(f"⚠️ ड्यूटी स्थिति लोड में त्रुटि: {e_top}")
                # =====================================================================
        # THANA TAB 8: साप्ताहिक अवकाश
        # =====================================================================
        elif thana_selected_nav == "tab8":
            st.markdown(f"### 🗓️ {assigned_thana} - साप्ताहिक अवकाश (Weekly Off)")
            st.caption(
                "ℹ️ जब भी किसी कर्मी की मैनुअल या ऑटो ड्यूटी लगती है (अवकाश/गैर हाजिर/निलम्बित को छोड़कर), "
                "तो उसकी ड्यूटी-तिथि से अगले 7वें दिन को यहाँ स्वतः साप्ताहिक अवकाश के रूप में दिखा दिया जाता है।"
            )

            wo_view_date = st.date_input("📅 दिनांक चुनें (डिफ़ॉल्ट: आज)", date.today(), key="th_wo_view_date")

            conn_wo_view = get_db_connection()
            if conn_wo_view is not None:
                try:
                    cursor_wo_view = conn_wo_view.cursor()
                    cursor_wo_view.execute("SET NAMES utf8mb4;")
                    q_wo_today = """
                        SELECT emp_name, pno_number, mobile_number, duty_point, weekly_off_date
                        FROM weekly_off_tracking
                        WHERE thana_name = %s AND weekly_off_date = %s
                        AND rank_name NOT IN ('होमगार्ड', 'होमगार्ड(महिला)', 'पी0आर0डी0', 'पी0आर0डी0(महिला)')
                        ORDER BY emp_name ASC
                    """
                    df_wo_today = pd.read_sql(q_wo_today, conn_wo_view, params=[assigned_thana, wo_view_date])

                    q_wo_upcoming = """
                        SELECT emp_name, pno_number, mobile_number, rank_name, duty_point, weekly_off_date
                        FROM weekly_off_tracking
                        WHERE thana_name = %s AND weekly_off_date >= %s
                        AND rank_name NOT IN ('होमगार्ड', 'होमगार्ड(महिला)', 'पी0आर0डी0', 'पी0आर0डी0(महिला)')
                        ORDER BY weekly_off_date ASC, emp_name ASC
                    """
                    df_wo_upcoming = pd.read_sql(q_wo_upcoming, conn_wo_view, params=[assigned_thana, date.today()])
                    cursor_wo_view.close()
                    conn_wo_view.close()

                    # ✅ FIX: यह फ़ंक्शन अब यहाँ, दोनों if-block से बाहर, define हो रहा है
                    def _highlight_wo_date_col(df_wo_style):
                        styles = pd.DataFrame('', index=df_wo_style.index, columns=df_wo_style.columns)
                        if 'साप्ताहिक अवकाश दिनांक' in df_wo_style.columns:
                            styles['साप्ताहिक अवकाश दिनांक'] = 'background-color:#A5D6A7; font-weight:bold; color:#1B5E20;'
                        return styles

                    st.markdown(f"#### 🟡 दिनांक {wo_view_date.strftime('%d-%m-%Y')} को साप्ताहिक अवकाश (कुल: {len(df_wo_today)})")
                    if not df_wo_today.empty:
                        df_wo_today_display = pd.DataFrame({
                            "कर्मी का नाम": df_wo_today['emp_name'],
                            "PNO": df_wo_today['pno_number'].apply(norm_pno),
                            "मोबाइल नंबर": df_wo_today['mobile_number'].fillna("N/A"),
                            "ड्यूटी प्वाइंट": df_wo_today['duty_point'].apply(strip_duty_datetime_range),
                            "साप्ताहिक अवकाश दिनांक": df_wo_today['weekly_off_date'].apply(lambda d: d.strftime('%d-%m-%Y'))
                        })
                        df_wo_today_display.insert(0, 'क्रम सं.', range(1, len(df_wo_today_display) + 1))
                        # ✅ FIX: पहले यहाँ 2 बार st.dataframe() (एक प्लेन + एक रंगीन)
                        # कॉल हो रहा था — जिससे साप्ताहिक अवकाश सूची दो बार दिखती थी।
                        # अब सिर्फ नीचे वाली रंगीन (हाइलाइटेड) टेबल ही दिखेगी।
                        # ✅ नई सुविधा: "साप्ताहिक अवकाश दिनांक" कॉलम को हरे रंग में हाइलाइट
                        # करना — ताकि उस ख़ास तारीख़ पर तुरंत ध्यान जाए।
                        def _highlight_wo_date_col(df_wo_style):
                            styles = pd.DataFrame('', index=df_wo_style.index, columns=df_wo_style.columns)
                            if 'साप्ताहिक अवकाश दिनांक' in df_wo_style.columns:
                                styles['साप्ताहिक अवकाश दिनांक'] = 'background-color:#A5D6A7; font-weight:bold; color:#1B5E20;'
                            return styles
                        styled_wo_today = df_wo_today_display.style.apply(_highlight_wo_date_col, axis=None)
                        try:
                            styled_wo_today = styled_wo_today.hide(axis="index")
                        except Exception:
                            try:
                                styled_wo_today = styled_wo_today.hide_index()
                            except Exception:
                                pass
                        st.dataframe(styled_wo_today, use_container_width=True)
                    else:
                        st.info("ℹ️ इस दिनांक को किसी भी कर्मी का साप्ताहिक अवकाश निर्धारित नहीं है।")

                    st.markdown("---")
                    st.markdown(f"#### 📋 आगामी सभी साप्ताहिक अवकाश सूची (कुल: {len(df_wo_upcoming)})")
                    if not df_wo_upcoming.empty:
                        df_wo_upcoming_display = pd.DataFrame({
                            "कर्मी का नाम": df_wo_upcoming['emp_name'],
                            "पदनाम": df_wo_upcoming['rank_name'],
                            "PNO": df_wo_upcoming['pno_number'].apply(norm_pno),
                            "मोबाइल नंबर": df_wo_upcoming['mobile_number'].fillna("N/A"),
                            "ड्यूटी प्वाइंट": df_wo_upcoming['duty_point'].apply(strip_duty_datetime_range),
                            "साप्ताहिक अवकाश दिनांक": df_wo_upcoming['weekly_off_date'].apply(lambda d: d.strftime('%d-%m-%Y'))
                        })
                        df_wo_upcoming_display.insert(0, 'क्रम सं.', range(1, len(df_wo_upcoming_display) + 1))
                        # ✅ FIX: यहाँ भी पहले 2 बार dataframe दिख रहा था — अब सिर्फ
                        # नीचे वाली रंगीन (हाइलाइटेड) टेबल ही दिखेगी।
                        # ✅ नई सुविधा: यहाँ भी "साप्ताहिक अवकाश दिनांक" कॉलम हरे रंग में
                        styled_wo_upcoming = df_wo_upcoming_display.style.apply(_highlight_wo_date_col, axis=None)
                        try:
                            styled_wo_upcoming = styled_wo_upcoming.hide(axis="index")
                        except Exception:
                            try:
                                styled_wo_upcoming = styled_wo_upcoming.hide_index()
                            except Exception:
                                pass
                        st.dataframe(styled_wo_upcoming, use_container_width=True)
                    else:
                        st.info("ℹ️ फ़िलहाल कोई आगामी साप्ताहिक अवकाश दर्ज नहीं है।")
                except Exception as e_wo_view:
                    st.error(f"साप्ताहिक अवकाश लोड त्रुटि: {e_wo_view}")
                    if conn_wo_view.is_connected():
                        conn_wo_view.close()
                        # =====================================================================
        # THANA TAB 9: वापसी दर्ज करें (विवेचना/खेलकूद/सम्बद्धता/अन्य जगह ड्यूटी)
        # =====================================================================
        elif thana_selected_nav == "tab9":
            st.markdown(f"### 🔙 {assigned_thana} - बाह्य ड्यूटी(वापसी रिपोर्ट)")
            st.caption(
                "ℹ️ यहाँ वे कर्मी दिखेंगे जिनकी विवेचना कार्य / खेलकूद ड्यूटी / सम्बद्धता ड्यूटी / "
                "अन्य जगह ड्यूटी लगाते समय वापसी की दिनांक निश्चित नहीं बताई गई थी। जैसे ही यहाँ से "
                "वापसी दर्ज करेंगे, वह कर्मी तुरंत दोबारा उपलब्ध सूची में आ जाएगा।"
            )

            conn_ret_view = get_db_connection()
            df_open_returns = pd.DataFrame()
            if conn_ret_view is not None:
                try:
                    cursor_ret_view = conn_ret_view.cursor()
                    cursor_ret_view.execute("SET NAMES utf8mb4;")
                    cursor_ret_view.execute("""
                        SELECT id, pno_number, emp_name, rank_name, duty_details, duty_date
                        FROM duty_allocations
                        WHERE thana = %s AND duty_details LIKE '%%(वापसी दर्ज होना शेष)%%'
                        ORDER BY emp_name ASC
                    """, [assigned_thana])
                    df_open_returns = pd.DataFrame(
                        cursor_ret_view.fetchall(),
                        columns=['id', 'pno_number', 'emp_name', 'rank_name', 'duty_details', 'duty_date']
                    )
                    cursor_ret_view.close()
                    conn_ret_view.close()
                except Exception as e_ret_view:
                    st.error(f"सूची लोड त्रुटि: {e_ret_view}")
                    if conn_ret_view.is_connected():
                        conn_ret_view.close()

            if df_open_returns.empty:
                st.info("✅ फ़िलहाल कोई कर्मी 'वापसी दर्ज होना शेष' स्थिति में नहीं है।")
            else:
                st.warning(f"⚠️ कुल {len(df_open_returns)} कर्मी अभी बाहर गए हुए हैं (वापसी दर्ज करनी बाकी है)।")
                for _, ret_row in df_open_returns.iterrows():
                    pno_ret_clean = norm_pno(ret_row['pno_number'])
                    exp_title_ret = f"👮 {ret_row['emp_name']} (PNO: {pno_ret_clean}) — {ret_row['rank_name']}"
                    with st.expander(exp_title_ret):
                        st.markdown(f"**वर्तमान विवरण:** {ret_row['duty_details']}")
                        ret_c1, ret_c2 = st.columns(2)
                        with ret_c1:
                            # ✅ वापसी की तारीख़: प्रस्थान की तारीख़ से पहले की नहीं, और आज के बाद की भी नहीं
                            _ret_min_date = date.today()
                            try:
                                _ret_min_date = pd.to_datetime(ret_row['duty_date']).date()
                            except Exception:
                                pass
                            if _ret_min_date > date.today():
                                _ret_min_date = date.today()
                            ret_date_input = st.date_input(
                                "वापसी दिनांक", date.today(),
                                min_value=_ret_min_date, max_value=date.today(),
                                key=f"ret_date_{ret_row['id']}_{date.today().isoformat()}"
                            )
                        with ret_c2:
                            ret_time_input = st.time_input(
                                "वापसी समय", value=datetime.now().time(), key=f"ret_time_{ret_row['id']}"
                            )
                        if st.button("✅ वापसी दर्ज करें (OK)", key=f"ret_confirm_{ret_row['id']}", type="primary", use_container_width=True):
                            ret_dt_final = datetime.combine(ret_date_input, ret_time_input)
                            if ret_dt_final > datetime.now():
                                st.error("❌ वापसी का समय वर्तमान समय के बाद का नहीं हो सकता।")
                                conn_ret_save = None
                            else:
                                conn_ret_save = get_db_connection()
                            if conn_ret_save is not None:
                                try:
                                    cursor_ret_save = conn_ret_save.cursor()
                                    cursor_ret_save.execute("SET NAMES utf8mb4;")
                                    new_details_ret = ret_row['duty_details'].replace(
                                        " | (वापसी दर्ज होना शेष)",
                                        f" | वापसी: {ret_dt_final.strftime('%d-%m-%Y %H:%M')}"
                                    )
                                    cursor_ret_save.execute("""
                                        UPDATE duty_allocations
                                        SET duty_details = %s, leave_to = %s
                                        WHERE id = %s
                                    """, [new_details_ret, ret_dt_final.date(), int(ret_row['id'])])
                                    conn_ret_save.commit()
                                    cursor_ret_save.close()
                                    conn_ret_save.close()
                                    # ✅ नई सुविधा: वापसी दर्ज होते ही, साप्ताहिक अवकाश का 6-दिन का
                                    # चक्र अब "वापसी की तारीख़" से गिना जाएगा (प्रस्थान की तारीख़ से नहीं)।
                                    update_weekly_off_cycle(
                                        assigned_thana, ret_row['pno_number'], ret_row['emp_name'],
                                        ret_row['rank_name'], ret_dt_final.date(), new_details_ret
                                    )
                                    st.success(f"🎉 {ret_row['emp_name']} की वापसी दर्ज हो गई — अब यह कर्मी उपलब्ध सूची में है।")
                                    time.sleep(1.2)
                                    st.rerun()
                                except Exception as e_ret_save:
                                    st.error(f"वापसी दर्ज करने में त्रुटि: {e_ret_save}")
                                    if conn_ret_save.is_connected():
                                        conn_ret_save.close()
                                # =====================================================================
        # THANA TAB 10: कर्मी मास्टर खोज (समस्त जनपद)
        # =====================================================================
        elif thana_selected_nav == "tab10":
            st.markdown("### 🔍 कर्मी मास्टर खोज (समस्त जनपद)")
            st.caption("ℹ️ यह पूरे जनपद (सभी थानों) में PNO या नाम से कर्मी खोजता है — सिर्फ़ देखने हेतु।")

            mst_c1, mst_c2 = st.columns(2)
            with mst_c1:
                mst_search_pno = st.text_input("🔢 PNO से खोजें", "", key="th_mst_search_pno").strip()
            with mst_c2:
                mst_search_name = st.text_input("👤 नाम से खोजें", "", key="th_mst_search_name").strip()

            if st.button("🔍 खोजें", type="primary", use_container_width=True, key="th_mst_search_btn"):
                if not mst_search_pno and not mst_search_name:
                    st.warning("⚠️ कृपया PNO या नाम में से कम से कम एक भरें।")
                else:
                    conn_mst = get_db_connection()
                    if conn_mst is not None:
                        try:
                            q_mst = """
                                SELECT e.pno_number AS 'PNO', e.emp_name AS 'नाम', e.designation AS 'पदनाम',
                                       e.Thana AS 'थाना', d.district_name AS 'जनपद', e.mobile_number AS 'मोबाइल नंबर'
                                FROM employees e
                                LEFT JOIN thanas t ON t.thana_name = e.Thana
                                LEFT JOIN districts d ON t.district_id = d.id
                                WHERE 1=1
                            """
                            mst_params = []
                            if mst_search_pno:
                                q_mst += " AND e.pno_number LIKE %s"
                                mst_params.append(f"%{mst_search_pno}%")
                            if mst_search_name:
                                q_mst += " AND e.emp_name LIKE %s"
                                mst_params.append(f"%{mst_search_name}%")
                            q_mst += " ORDER BY d.district_name, e.Thana, e.emp_name"

                            df_mst = pd.read_sql(q_mst, conn_mst, params=mst_params)
                            conn_mst.close()

                            if df_mst.empty:
                                st.warning("⚠️ खोज शर्त के अनुसार कोई कर्मी नहीं मिला।")
                            else:
                                df_mst['मोबाइल नंबर'] = df_mst['मोबाइल नंबर'].fillna("N/A")
                                df_mst.insert(0, 'क्रम सं.', range(1, len(df_mst) + 1))
                                st.success(f"✅ कुल {len(df_mst)} कर्मी मिले।")
                                st.dataframe(df_mst, use_container_width=True, hide_index=True)
                        except Exception as e_mst:
                            st.error(f"खोज त्रुटि: {e_mst}")
                            if conn_mst.is_connected():
                                conn_mst.close()
# Done