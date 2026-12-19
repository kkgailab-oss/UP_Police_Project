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
