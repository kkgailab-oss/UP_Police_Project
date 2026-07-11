import unittest
from datetime import datetime

from special_duty_utils import (
    is_female_only_special_duty_type,
    is_female_designation,
    parse_duty_time_range,
    duty_ranges_overlap,
)


class SpecialDutyUtilsTests(unittest.TestCase):
    def test_female_only_special_duty_types(self):
        self.assertTrue(is_female_only_special_duty_type("महिला हेल्पडेस्क ड्यूटी"))
        self.assertTrue(is_female_only_special_duty_type("मेडिकल ड्यूटी (महिला)"))
        self.assertTrue(is_female_only_special_duty_type("मिशन शक्ति टीम ड्यूटी"))
        self.assertFalse(is_female_only_special_duty_type("संतरी ड्यूटी"))

    def test_female_designation_detection(self):
        self.assertTrue(is_female_designation("महिला आरक्षी"))
        self.assertTrue(is_female_designation("महिला मुख्य आरक्षी"))
        self.assertTrue(is_female_designation("महिला उप निरीक्षक"))
        self.assertTrue(is_female_designation("महिला निरीक्षक"))
        self.assertFalse(is_female_designation("आरक्षी"))

    def test_parse_duty_time_range(self):
        parsed = parse_duty_time_range("विशेष ड्यूटी | 12-07-2026 08:00 से 12-07-2026 20:00")
        self.assertEqual(parsed, (
            datetime(2026, 7, 12, 8, 0),
            datetime(2026, 7, 12, 20, 0),
        ))

    def test_duty_ranges_overlap(self):
        self.assertTrue(duty_ranges_overlap(
            datetime(2026, 7, 12, 8, 0),
            datetime(2026, 7, 12, 20, 0),
            datetime(2026, 7, 12, 12, 0),
            datetime(2026, 7, 12, 13, 0),
        ))
        self.assertFalse(duty_ranges_overlap(
            datetime(2026, 7, 12, 8, 0),
            datetime(2026, 7, 12, 10, 0),
            datetime(2026, 7, 12, 10, 1),
            datetime(2026, 7, 12, 12, 0),
        ))


if __name__ == "__main__":
    unittest.main()
