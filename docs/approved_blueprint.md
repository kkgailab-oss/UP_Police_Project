# Approved Blueprint: Jhansi Range (`झांसी परिक्षेत्र`) Conversion

**Project:** `UP_Police_Project` (`F:\Agentic AI Build New\projects\UP_Police_Project`)
**Approved On:** 2026-12-19

## 1. Scope & Requirements
- **Target Hierarchy:**
  - Zone: `कानपुर जोन` (`zone_kanpur`, role=`zone_hq`)
  - Range: `झांसी परिक्षेत्र` (`range_jhansi`, role=`range_hq`)
  - Districts: `झांसी` (`district_jhansi`), `जालौन` (`district_jalaun`), `ललितपुर` (`district_lalitpur`)
- **Database Strategy:** Remove/clean old non-Jhansi districts, ranges, zones, and their portal users so ONLY Jhansi Range and its 3 districts are active, while preserving `hq_master`.
- **Templates & Automation:** Provide empty Excel input templates (`thana_input_jhansi.xlsx`, `thana_input_jalaun.xlsx`, `thana_input_lalitpur.xlsx`) with columns `सर्किल`, `थाना`, `CUG_मोबाइल`, plus automated Python scripts to ingest them and generate credentials.
- **Branding:** Replace hardcoded `"बलरामपुर पुलिस"` / `"बलरामपुर"` references in `App.py` with `"झांसी पुलिस, उत्तर प्रदेश"` / `"झांसी"`.

## 2. Deliverables
1. `App.py` — Updated branding, dynamic/clean login placeholders, and removal of legacy Balrampur hardcoded mappings.
2. `13_setup_jhansi_range_only.sql` — SQL migration to seed `कानपुर जोन` & `झांसी परिक्षेत्र` and clean old districts/ranges/zones.
3. `14_bulk_add_jhansi_range_districts.py` — Bulk loader for `झांसी`, `जालौन`, `ललितपुर`.
4. `15_create_jhansi_range_kanpur_zone_logins.py` — Creates `range_jhansi` & `zone_kanpur` logins.
5. `thana_input_jhansi.xlsx`, `thana_input_jalaun.xlsx`, `thana_input_lalitpur.xlsx` — Empty Excel templates.
6. `JHANSI_RANGE_SETUP_GUIDE.md` — Step-by-step Hindi setup guide.


---

# Approved Blueprint: World-Class UI/UX & Multi-Role Redesign

**Approved On:** 2026-12-19
**Architecture:** Extract cohesive design tokens, Light/Dark Command theme switcher, KPI strip, status badges, and live footer into `ui_theme.py` imported by `App.py`, preserving 100% of existing `session_state` keys, SQL queries, `auth_helpers.py`, and `special_duty_utils.py` logic.

## 1. Design System (`ui_theme.py`)
- **UP Police Executive Light (Default):** Command Navy `#0B1F3A`, Khaki Gold `#C59B27`, Canvas `#F4F6F9`, Card `#FFFFFF`, Border `#E2E8F0`, Text `#0F172A`.
- **Command Dark Mode (Sidebar Toggle):** Canvas `#0A1120`, Card `#111C33`, Border `#1E293B`, Text `#F8FAFC`, Gold `#D4AF37`.
- **Semantic Badges:** Available `#0D9488`, On Duty `#1D4ED8`, Weekly Off/Special `#7C3AED`, Leave `#D97706`, Conflict `#DC2626`.
- **Footer:** Fixed sleek Navy-Gold live-clock status bar replacing `<marquee>`.

## 2. Role-by-Role Scope
1. **Auth & Password Change:** Executive Auth Card + guided password onboarding.
2. **HQ Master (`hq_master`):** 8 sidebar pages + 4-card District KPI Strip + clean badges/headers.
3. **Hierarchy HQ (`district_hq`, `range_hq`, `zone_hq`):** Unified sidebar navigation (`h_tab1`–`h_tab4`) + Scope KPI Strip + persistent filter bar.
4. **Circle Office (`circle`):** Upgraded to 4 sidebar pages: Live Audit (`c_tab1`), Circle Personnel Search (`c_tab2`), Circle Reports (`c_tab3`), Circle Weekly Off (`c_tab4`) + Circle KPI Strip.
5. **Thana (`thana`):** 9 sidebar pages + Thana KPI Strip + unified table/form polish + deduplication of `fix_pno_float_format` and `_highlight_wo_date_col`.
