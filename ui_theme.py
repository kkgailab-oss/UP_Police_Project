"""
ui_theme.py
World-Class Executive Design System for UP Police Duty Portal (Jhansi Range).
Provides Light (UP Police Executive) & Dark (Command Center) themes,
KPI cards, semantic badges, section headers, and fixed live-clock footer.
"""

import html
import streamlit as st
import streamlit.components.v1 as components


def get_theme_tokens(dark_mode: bool = False) -> dict:
    """Return design tokens for Light (Executive) or Dark (Command) mode."""
    if dark_mode:
        return {
            "app_bg": "#0A1120",
            "surface": "#111C33",
            "surface_alt": "#162440",
            "border": "#263554",
            "navy": "#0B1F3A",
            "navy_light": "#16355E",
            "gold": "#D4AF37",
            "gold_soft": "rgba(212, 175, 55, 0.16)",
            "text_primary": "#F1F5F9",
            "text_secondary": "#94A3B8",
            "input_bg": "#182744",
            "input_border": "#334155",
            "sidebar_bg": "#0D172B",
            "sidebar_text": "#E2E8F0",
            "shadow": "0 4px 18px rgba(0, 0, 0, 0.35)",
            "table_head_bg": "#16355E",
            "table_head_text": "#F8FAFC",
        }
    return {
        "app_bg": "#EEF2F7",
        "surface": "#FFFFFF",
        "surface_alt": "#F8FAFC",
        "border": "#CBD5E1",
        "navy": "#0B1F3A",
        "navy_light": "#16355E",
        "gold": "#C59B27",
        "gold_soft": "rgba(197, 155, 39, 0.14)",
        "text_primary": "#0F172A",
        "text_secondary": "#475569",
        "input_bg": "#F8FAFC",
        "input_border": "#CBD5E1",
        "sidebar_bg": "#0B1F3A",
        "sidebar_text": "#F1F5F9",
        "shadow": "0 4px 20px rgba(11, 31, 58, 0.08)",
        "table_head_bg": "#0B1F3A",
        "table_head_text": "#FFFFFF",
    }


SEMANTIC_COLORS = {
    "navy": ("#0B1F3A", "#EFF6FF"),
    "teal": ("#0D9488", "#ECFDF5"),
    "blue": ("#1D4ED8", "#EFF6FF"),
    "amber": ("#D97706", "#FFFBEB"),
    "purple": ("#7C3AED", "#F5F3FF"),
    "crimson": ("#DC2626", "#FEF2F2"),
    "gold": ("#B48A18", "#FEFCE8"),
}


def render_theme_toggle() -> bool:
    """Render a sleek Light/Dark Command toggle in the sidebar."""
    if "ui_dark_mode" not in st.session_state:
        st.session_state["ui_dark_mode"] = False
    dark = st.sidebar.toggle(
        "🌙 कमांड डार्क मोड",
        value=st.session_state["ui_dark_mode"],
        key="ui_dark_mode_toggle",
        help="पोर्टल को डार्क या लाइट एग्जीक्यूटिव थीम में बदलें",
    )
    st.session_state["ui_dark_mode"] = bool(dark)
    return bool(dark)


def inject_global_theme(dark_mode: bool = False, is_logged_in: bool = True) -> None:
    """Inject the unified UP Police Executive CSS and fixed live-clock footer."""
    t = get_theme_tokens(dark_mode)
    container_max_w = "99%" if is_logged_in else "780px"
    container_bg = t["surface"] if is_logged_in else "transparent"
    container_border = f"1px solid {t['border']}" if is_logged_in else "none"
    container_top_border = f"4px solid {t['gold']}" if is_logged_in else "none"
    container_shadow = t["shadow"] if is_logged_in else "none"
    container_pad = "1.1rem 1.5rem 3.8rem 1.5rem" if is_logged_in else "0.5rem 1rem 3.8rem 1rem"

    st.markdown(
        f"""
        <style>
        /* === Base Canvas & Typography === */
        .stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {{
            background-color: {t["app_bg"]} !important;
            color: {t["text_primary"]} !important;
            font-family: 'Noto Sans Devanagari', 'Noto Sans', 'Mangal', 'Segoe UI', Tahoma, sans-serif !important;
        }}
        [data-testid="stMain"] p,
        [data-testid="stMain"] label,
        [data-testid="stMain"] li,
        [data-testid="stMain"] span:not([style*="color"]) {{
            color: {t["text_primary"]} !important;
        }}
        h1, h2:not([style*="color"]), h3:not([style*="color"]), h4, h5, h6 {{
            color: {t["text_primary"]} !important;
            font-weight: 700 !important;
            letter-spacing: -0.01em;
        }}
        #MainMenu, footer {{
            visibility: hidden !important;
            display: none !important;
        }}
        [data-testid="stHeader"], .stAppHeader {{
            background: transparent !important;
            height: 2.6rem !important;
            min-height: 2.6rem !important;
        }}

        /* === Main Container Card === */
        .block-container {{
            padding: {container_pad} !important;
            max-width: {container_max_w} !important;
            margin-top: 2.2rem !important;
            margin-bottom: 42px !important;
            border: {container_border} !important;
            border-top: {container_top_border} !important;
            border-radius: 14px !important;
            background-color: {container_bg} !important;
            box-shadow: {container_shadow} !important;
        }}

        /* === Auth Card (Login Screen) === */
        .auth-card-wrapper {{
            background-color: {t["surface"]};
            border: 1px solid {t["border"]};
            border-top: 4px solid {t["gold"]};
            border-radius: 16px;
            padding: 22px 26px;
            box-shadow: {t["shadow"]};
        }}

        /* === Sidebar Navigation & Theme Toggle === */
        section[data-testid="stSidebar"] {{
            background-color: {t["sidebar_bg"]} !important;
            border-right: 2px solid {t["gold"]} !important;
            padding-bottom: 44px !important;
        }}
        section[data-testid="stSidebar"] > div {{
            background-color: {t["sidebar_bg"]} !important;
        }}
        section[data-testid="stSidebar"][aria-expanded="false"] {{
            min-width: 0 !important;
            width: 0 !important;
            border-right: none !important;
        }}
        [data-testid="stMain"] > div {{
            width: 100% !important;
        }}
        section[data-testid="stSidebar"] * {{
            color: {t["sidebar_text"]} !important;
        }}
        section[data-testid="stSidebar"] [data-testid="stWidgetLabel"],
        section[data-testid="stSidebar"] [data-testid="stCheckbox"] label,
        section[data-testid="stSidebar"] [data-testid="stCheckbox"] div {{
            background-color: transparent !important;
            color: {t["sidebar_text"]} !important;
        }}
        section[data-testid="stSidebar"] button[kind="secondary"] {{
            background-color: rgba(255, 255, 255, 0.08) !important;
            color: #F1F5F9 !important;
            border: 1px solid rgba(255, 255, 255, 0.16) !important;
            border-radius: 8px !important;
            text-align: left !important;
            font-weight: 500 !important;
            transition: all 0.18s ease !important;
        }}
        section[data-testid="stSidebar"] button[kind="secondary"]:hover {{
            background-color: rgba(197, 155, 39, 0.22) !important;
            border-color: {t["gold"]} !important;
            color: #FFFFFF !important;
        }}
        section[data-testid="stSidebar"] button[kind="primary"] {{
            background: linear-gradient(90deg, {t["gold"]} 0%, #DFB943 100%) !important;
            color: #0B1F3A !important;
            border: 1px solid {t["gold"]} !important;
            border-radius: 8px !important;
            font-weight: 800 !important;
            box-shadow: 0 2px 8px rgba(197, 155, 39, 0.32) !important;
        }}
        section[data-testid="stSidebar"] button[kind="primary"] p,
        section[data-testid="stSidebar"] button[kind="primary"] span {{
            color: #0B1F3A !important;
            font-weight: 800 !important;
        }}

        /* === Primary & Secondary Buttons (Main Area) === */
        [data-testid="stMain"] .stButton > button[kind="primary"],
        [data-testid="stMain"] .stFormSubmitButton > button {{
            background-color: {t["navy"]} !important;
            color: #FFFFFF !important;
            border: 1px solid {t["navy_light"]} !important;
            border-radius: 8px !important;
            font-weight: 700 !important;
            padding: 0.45rem 1.1rem !important;
            font-size: 15px !important;
            transition: all 0.15s ease !important;
        }}
        [data-testid="stMain"] .stButton > button[kind="primary"] p,
        [data-testid="stMain"] .stButton > button[kind="primary"] span,
        [data-testid="stMain"] .stFormSubmitButton > button p,
        [data-testid="stMain"] .stFormSubmitButton > button span {{
            color: #FFFFFF !important;
        }}
        [data-testid="stMain"] .stButton > button[kind="primary"]:hover,
        [data-testid="stMain"] .stFormSubmitButton > button:hover {{
            background-color: {t["navy_light"]} !important;
            border-color: {t["gold"]} !important;
            transform: translateY(-1px);
        }}
        [data-testid="stMain"] .stButton > button[kind="secondary"] {{
            background-color: {t["navy"]} !important;
            color: #FFFFFF !important;
            border: 1px solid {t["gold"]} !important;
            border-radius: 8px !important;
            font-weight: 600 !important;
            padding: 0.45rem 1.1rem !important;
            font-size: 15px !important;
            transition: all 0.15s ease !important;
        }}
        [data-testid="stMain"] .stButton > button[kind="secondary"] p,
        [data-testid="stMain"] .stButton > button[kind="secondary"] span {{
            color: #FFFFFF !important;
        }}
        [data-testid="stMain"] .stButton > button[kind="secondary"]:hover {{
            background-color: {t["navy_light"]} !important;
            border-color: #FDE68A !important;
            transform: translateY(-1px);
        }}
        [data-testid="stMain"] .stDownloadButton > button {{
            background-color: #0D9488 !important;
            color: #FFFFFF !important;
            border: 1px solid #0F766E !important;
            border-radius: 8px !important;
            font-weight: 600 !important;
        }}
        [data-testid="stMain"] .stDownloadButton > button p,
        [data-testid="stMain"] .stDownloadButton > button span {{
            color: #FFFFFF !important;
        }}

        /* === Inputs, Selects & Forms === */
        .stTextInput input, .stNumberInput input, .stTextArea textarea,
        .stDateInput input, .stTimeInput input {{
            border: 1px solid {t["input_border"]} !important;
            background-color: {t["input_bg"]} !important;
            color: {t["text_primary"]} !important;
            border-radius: 8px !important;
        }}
        .stSelectbox > div > div, .stMultiSelect > div > div,
        [data-baseweb="select"] > div {{
            border: 1px solid {t["input_border"]} !important;
            background-color: {t["input_bg"]} !important;
            color: {t["text_primary"]} !important;
            border-radius: 8px !important;
        }}
        [data-baseweb="select"] span,
        [data-baseweb="select"] input,
        [data-baseweb="select"] div {{
            color: {t["text_primary"]} !important;
        }}
        [data-baseweb="select"] svg {{
            fill: {t["text_primary"]} !important;
            color: {t["text_primary"]} !important;
        }}
        div[data-baseweb="popover"],
        div[data-baseweb="popover"] ul[role="listbox"],
        ul[data-baseweb="menu"] {{
            background-color: {t["surface"]} !important;
            border: 1px solid {t["border"]} !important;
            color: {t["text_primary"]} !important;
            border-radius: 8px !important;
        }}
        div[data-baseweb="popover"] li[role="option"],
        div[data-baseweb="popover"] li[role="option"] *,
        ul[data-baseweb="menu"] li,
        ul[data-baseweb="menu"] li * {{
            background-color: {t["surface"]} !important;
            color: {t["text_primary"]} !important;
        }}
        div[data-baseweb="popover"] li[role="option"]:hover,
        div[data-baseweb="popover"] li[role="option"]:hover *,
        div[data-baseweb="popover"] li[aria-selected="true"],
        div[data-baseweb="popover"] li[aria-selected="true"] *,
        ul[data-baseweb="menu"] li:hover,
        ul[data-baseweb="menu"] li:hover * {{
            background-color: {t["gold_soft"]} !important;
            color: {t["text_primary"]} !important;
            font-weight: 600 !important;
        }}
        [data-testid="stForm"] {{
            background-color: {t["surface_alt"]} !important;
            border: 1px solid {t["border"]} !important;
            border-radius: 12px !important;
            padding: 1rem !important;
        }}

        /* === DataFrames & Tables === */
        [data-testid="stDataFrame"], [data-testid="stTable"], .stDataFrame {{
            background-color: {t["surface"]} !important;
            border: 1px solid {t["border"]} !important;
            border-radius: 10px !important;
            overflow: hidden !important;
        }}

        /* === Tabs === */
        .stTabs [data-baseweb="tab-list"] {{
            background-color: {t["surface_alt"]} !important;
            border-bottom: 2px solid {t["border"]} !important;
            border-radius: 10px 10px 0 0 !important;
            padding: 4px 8px 0 8px !important;
            gap: 6px !important;
        }}
        .stTabs [data-baseweb="tab-list"] button {{
            color: {t["text_secondary"]} !important;
            font-size: 14.5px !important;
            font-weight: 600 !important;
            padding: 8px 14px !important;
            border-radius: 8px 8px 0 0 !important;
        }}
        .stTabs [data-baseweb="tab-list"] button[aria-selected="true"] {{
            color: {t["navy"]} !important;
            background-color: {t["surface"]} !important;
            border-bottom: 3px solid {t["gold"]} !important;
            font-weight: 700 !important;
        }}

        /* === Custom Executive Components === */
        .portal-header-banner {{
            background: linear-gradient(135deg, #0B1F3A 0%, #16355E 100%);
            border-radius: 12px;
            padding: 12px 18px;
            border-left: 6px solid #C59B27;
            display: flex;
            align-items: center;
            justify-content: space-between;
            flex-wrap: wrap;
            gap: 10px;
            box-shadow: 0 3px 12px rgba(11, 31, 58, 0.16);
            margin-bottom: 4px;
            min-height: 62px;
        }}
        .portal-header-title {{
            color: #FFFFFF !important;
            font-size: 19px;
            font-weight: 800;
            margin: 0;
            line-height: 1.25;
        }}
        .portal-header-sub {{
            color: #E2E8F0 !important;
            font-size: 12.5px;
            margin-top: 2px;
        }}
        .portal-role-badge {{
            background-color: rgba(197, 155, 39, 0.22);
            color: #FDE68A !important;
            border: 1px solid #C59B27;
            padding: 4px 12px;
            border-radius: 999px;
            font-size: 11.5px;
            font-weight: 700;
            letter-spacing: 0.04em;
            white-space: nowrap;
        }}

        .kpi-card {{
            background-color: {t["surface"]};
            border: 1px solid {t["border"]};
            border-radius: 12px;
            padding: 14px 16px;
            box-shadow: 0 2px 8px rgba(11, 31, 58, 0.05);
            margin-bottom: 8px;
        }}
        .kpi-label {{
            font-size: 13px;
            font-weight: 600;
            color: {t["text_secondary"]} !important;
            margin-bottom: 4px;
        }}
        .kpi-value {{
            font-size: 26px;
            font-weight: 800;
            color: {t["text_primary"]} !important;
            line-height: 1.15;
        }}
        .kpi-sub {{
            font-size: 12px;
            color: {t["text_secondary"]} !important;
            margin-top: 4px;
        }}

        .metric-card {{
            background-color: {t["surface"]} !important;
            border: 1px solid {t["border"]} !important;
            border-left: 5px solid {t["navy"]} !important;
            border-radius: 10px;
            padding: 14px;
            text-align: center;
            margin-bottom: 10px;
        }}

        .available-counter {{
            background: linear-gradient(135deg, #0B1F3A 0%, #16355E 100%);
            color: #FFFFFF !important;
            border-radius: 10px;
            padding: 12px 18px;
            margin: 8px 0 12px 0;
            font-size: 16px;
            font-weight: 700;
            text-align: center;
            border: 1px solid #C59B27;
            box-shadow: 0 2px 10px rgba(11, 31, 58, 0.14);
        }}
        .available-counter span {{
            color: #FDE047 !important;
            font-size: 21px;
            font-weight: 800;
        }}

        .section-title-bar {{
            border-left: 5px solid {t["gold"]};
            padding: 4px 0 4px 12px;
            margin: 4px 0 10px 0;
        }}
        .section-title-bar h3 {{
            margin: 0 !important;
            font-size: 19px !important;
            color: {t["text_primary"]} !important;
        }}
        .section-title-bar p {{
            margin: 2px 0 0 0 !important;
            font-size: 13px !important;
            color: {t["text_secondary"]} !important;
        }}

        /* === Compact Vertical Rhythm === */
        div[data-testid="stVerticalBlock"] > div[data-testid="stElementContainer"] {{
            margin-bottom: 0.3rem !important;
        }}
        div[data-testid="stVerticalBlockBorderWrapper"] {{
            gap: 0.35rem !important;
        }}
        hr {{
            margin: 0.55rem 0 !important;
            border-color: {t["border"]} !important;
        }}
        div[data-testid="stMarkdownContainer"] p {{
            margin-bottom: 0.28rem !important;
        }}
        div[data-testid="stVerticalBlock"] {{
            gap: 0.45rem !important;
        }}

        /* === Manual Duty vs Leave Feeding Tab Accents === */
        div[data-testid="stElementContainer"]:has(> div.th-cat-tabs-marker) + div[data-testid="stElementContainer"]
            div[data-baseweb="tab-list"] button:nth-child(1) *,
        div[data-testid="stVerticalBlockBorderWrapper"]:has(div.th-cat-tabs-marker) + div
            div[data-baseweb="tab-list"] button:nth-child(1) * {{
            color: #0D9488 !important;
            font-weight: 800 !important;
            font-size: 1.02rem !important;
        }}
        div[data-testid="stElementContainer"]:has(> div.th-cat-tabs-marker) + div[data-testid="stElementContainer"]
            div[data-baseweb="tab-list"] button:nth-child(2) *,
        div[data-testid="stVerticalBlockBorderWrapper"]:has(div.th-cat-tabs-marker) + div
            div[data-baseweb="tab-list"] button:nth-child(2) * {{
            color: #D97706 !important;
            font-weight: 800 !important;
            font-size: 1.02rem !important;
        }}

        /* === Fixed Live Scrolling Ticker Footer === */
        .up-police-footer {{
            position: fixed;
            bottom: 0;
            left: 0;
            right: 0;
            width: 100%;
            height: 36px;
            background: linear-gradient(90deg, #0B1F3A 0%, #16355E 50%, #0B1F3A 100%) !important;
            border-top: 2px solid #C59B27 !important;
            z-index: 1000001 !important;
            display: flex;
            align-items: center;
            overflow: hidden;
            box-sizing: border-box;
            box-shadow: 0 -2px 10px rgba(0, 0, 0, 0.28);
        }}
        [data-testid="stMain"] .up-police-footer,
        [data-testid="stMain"] .up-police-footer *,
        .up-police-footer,
        .up-police-footer * {{
            color: #FFFFFF !important;
        }}
        [data-testid="stMain"] .up-police-footer .footer-gold,
        .up-police-footer .footer-gold {{
            color: #FDE047 !important;
            font-weight: 800 !important;
        }}
        .up-police-marquee-track {{
            display: inline-block;
            white-space: nowrap;
            padding-left: 100%;
            font-size: 14px;
            font-weight: 700;
            animation: up-police-scroll 22s linear infinite;
        }}
        .up-police-footer:hover .up-police-marquee-track {{
            animation-play-state: paused;
        }}
        @keyframes up-police-scroll {{
            0% {{ transform: translateX(0%); }}
            100% {{ transform: translateX(-100%); }}
        }}
        </style>
        <div class="up-police-footer">
            <div class="up-police-marquee-track">
                📅 <span id="live-clock-date" class="footer-gold">...</span>
                &nbsp;&nbsp;|&nbsp;&nbsp;
                ⏰ <span id="live-clock-time" class="footer-gold">00:00:00</span>
                &nbsp;&nbsp;&nbsp;&nbsp;•&nbsp;&nbsp;&nbsp;&nbsp;
                🚓 <span class="footer-gold">झांसी पुलिस, उत्तर प्रदेश</span> &nbsp;|&nbsp; दैनिक ड्यूटी आवंटन एवं मॉनिटरिंग वेब पोर्टल
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    components.html(
        """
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
        """,
        height=0,
    )


def render_portal_header(title_text: str, role_badge: str, scope_subtitle: str = "") -> None:
    """Render the top Navy-Gold command banner."""
    safe_title = html.escape(title_text)
    safe_badge = html.escape(role_badge)
    sub_html = (
        f"<div class='portal-header-sub'>{html.escape(scope_subtitle)}</div>"
        if scope_subtitle
        else ""
    )
    st.markdown(
        f"""
        <div class="portal-header-banner">
            <div>
                <div class="portal-header-title">{safe_title}</div>
                {sub_html}
            </div>
            <div class="portal-role-badge">{safe_badge}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_strip(cards: list[dict]) -> None:
    """
    Render a responsive row of executive KPI cards.
    Each card dict: {label, value, sub (optional), accent (navy|teal|blue|amber|purple|crimson|gold)}.
    """
    if not cards:
        return
    cols = st.columns(len(cards))
    for col, card in zip(cols, cards):
        accent_key = card.get("accent", "navy")
        accent_hex, _ = SEMANTIC_COLORS.get(accent_key, SEMANTIC_COLORS["navy"])
        label = html.escape(str(card.get("label", "")))
        value = html.escape(str(card.get("value", "0")))
        sub = html.escape(str(card.get("sub", "")))
        sub_html = f"<div class='kpi-sub'>{sub}</div>" if sub else ""
        with col:
            st.markdown(
                f"""
                <div class="kpi-card" style="border-left: 5px solid {accent_hex};">
                    <div class="kpi-label">{label}</div>
                    <div class="kpi-value" style="color: {accent_hex} !important;">{value}</div>
                    {sub_html}
                </div>
                """,
                unsafe_allow_html=True,
            )


def render_section_header(title: str, subtitle: str = "") -> None:
    """Render a consistent section header with gold left accent."""
    sub_html = f"<p>{html.escape(subtitle)}</p>" if subtitle else ""
    st.markdown(
        f"""
        <div class="section-title-bar">
            <h3>{html.escape(title)}</h3>
            {sub_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_status_pill(text: str, variant: str = "blue") -> str:
    """Return HTML for a compact semantic status badge."""
    fg, bg = SEMANTIC_COLORS.get(variant, SEMANTIC_COLORS["blue"])
    return (
        f"<span style='display:inline-block; background:{bg}; color:{fg}; "
        f"border:1px solid {fg}; border-radius:999px; padding:2px 10px; "
        f"font-size:12px; font-weight:700;'>{html.escape(text)}</span>"
    )
