import unittest

from scanovhweb.criteria import (
    cpu_frequency_bounds,
    cpu_frequency_matches,
    parse_description_criteria,
)
from scanovhweb.models import Filters


class CriteriaTests(unittest.TestCase):
    def test_cpu_frequency_bounds_and_range_matching(self):
        self.assertEqual(cpu_frequency_bounds("3,2-4,6"), (3.2, 4.6))
        self.assertTrue(cpu_frequency_matches("3,2-4,6", 4.0, None))
        self.assertFalse(cpu_frequency_matches("3,2-4,6", 5.0, None))
        self.assertFalse(cpu_frequency_matches("3,2-4,6", None, 3.0))
        self.assertFalse(cpu_frequency_matches("", 4.0, None))

    def test_description_parser_reads_extended_criteria(self):
        criteria = parse_description_criteria(
            "France, RAM ≥ 64 Go, CPU ≥ 4 GHz, "
            "installation ≤ 100 €, loyer récurrent ≤ 80 €"
        )
        self.assertEqual(criteria["countries"], ["FR"])
        self.assertEqual(criteria["min_ram_gb"], 64.0)
        self.assertEqual(criteria["min_cpu_frequency_ghz"], 4.0)
        self.assertEqual(criteria["max_installation_ttc"], 100.0)
        self.assertEqual(criteria["max_recurring_price_ttc"], 80.0)

    def test_description_parser_does_not_confuse_disk_size_with_ram(self):
        criteria = parse_description_criteria(
            "2 × 512 Go SSD, RAM 64 Go, CPU 3,2-4,6 GHz"
        )
        self.assertEqual(criteria["disk_types"], ["SSD"])
        self.assertEqual(criteria["min_ram_gb"], 64.0)
        self.assertEqual(criteria["min_cpu_frequency_ghz"], 3.2)
        self.assertEqual(criteria["max_cpu_frequency_ghz"], 4.6)

    def test_description_parser_accepts_decimal_commas(self):
        criteria = parse_description_criteria(
            "RAM 64,5 Go, CPU 3,2-4,6 GHz, installation 100 €, loyer 80 €"
        )
        self.assertEqual(criteria["min_ram_gb"], 64.5)
        self.assertEqual(criteria["min_cpu_frequency_ghz"], 3.2)
        self.assertEqual(criteria["max_cpu_frequency_ghz"], 4.6)
        self.assertEqual(criteria["max_installation_ttc"], 100.0)
        self.assertEqual(criteria["max_recurring_price_ttc"], 80.0)

    def test_filter_rejects_invalid_ranges_and_negative_values(self):
        with self.assertRaises(ValueError):
            Filters(min_ram_gb=64, max_ram_gb=32)
        with self.assertRaises(ValueError):
            Filters(min_cpu_frequency_ghz=-1)


if __name__ == "__main__":
    unittest.main()
