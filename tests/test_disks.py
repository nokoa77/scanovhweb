import unittest

from scanovhweb.disks import (
    disk_types_from_description,
    disk_types_from_fqn,
    disk_types_match,
    normalize_disk_types,
)


class DiskTests(unittest.TestCase):
    def test_description_distinguishes_included_and_excluded_types(self):
        included, excluded = disk_types_from_description(
            "les serveurs 8c/16t en France avec des disques SSD ou NVME (mais pas SATA)"
        )
        self.assertEqual(included, ["SSD", "NVME"])
        self.assertEqual(excluded, ["SATA"])

    def test_fqn_disk_types(self):
        self.assertEqual(
            disk_types_from_fqn("server.2x6000sa-2x512nvme"), {"SATA", "NVME"}
        )
        self.assertEqual(disk_types_from_fqn("server.1x480ssd"), {"SSD"})

    def test_disk_filter_requires_allowed_type_and_no_excluded_type(self):
        included = ["SSD", "NVME"]
        excluded = ["SATA"]
        self.assertTrue(disk_types_match({"SSD"}, included, excluded))
        self.assertTrue(disk_types_match({"NVME"}, included, excluded))
        self.assertFalse(disk_types_match({"SATA"}, included, excluded))
        self.assertFalse(disk_types_match({"SATA", "NVME"}, included, excluded))
        self.assertFalse(disk_types_match(set(), included, excluded))

    def test_normalize_disk_type_lists(self):
        self.assertEqual(normalize_disk_types("SSD ou NVMe"), ["SSD", "NVME"])
        self.assertEqual(normalize_disk_types(["sa"]), ["SATA"])


if __name__ == "__main__":
    unittest.main()
