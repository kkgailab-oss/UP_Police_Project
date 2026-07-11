import re
from datetime import datetime


FEMALE_ONLY_SPECIAL_DUTY_TYPES = {
    "महिला हेल्पडेस्क ड्यूटी",
    "मेडिकल ड्यूटी (महिला)",
    "मिशन शक्ति टीम ड्यूटी",
}

FEMALE_DESIGNATIONS = {
    "महिला आरक्षी",
    "महिला मुख्य आरक्षी",
    "महिला उप निरीक्षक",
    "महिला निरीक्षक",
}


def is_female_only_special_duty_type(duty_type: str) -> bool:
    return bool(duty_type) and duty_type.strip() in FEMALE_ONLY_SPECIAL_DUTY_TYPES


def is_female_designation(designation: str) -> bool:
    return bool(designation) and designation.strip() in FEMALE_DESIGNATIONS


def parse_duty_time_range(text: str):
    match = re.search(r"(\d{2}-\d{2}-\d{4})\s+(\d{2}:\d{2})\s+से\s+(\d{2}-\d{2}-\d{4})\s+(\d{2}:\d{2})", text or "")
    if not match:
        return None
    start_dt = datetime.strptime(f"{match.group(1)} {match.group(2)}", "%d-%m-%Y %H:%M")
    end_dt = datetime.strptime(f"{match.group(3)} {match.group(4)}", "%d-%m-%Y %H:%M")
    return start_dt, end_dt


def duty_ranges_overlap(start1, end1, start2, end2):
    return start1 < end2 and start2 < end1
