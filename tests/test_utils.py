import unittest

from crispresso_batchs.utils import (
    human_duration,
    is_wsl,
    normalize_guide_string,
    platform_info,
    reverse_complement,
    safe_dir_name,
    split_guides,
)


class TestSplitGuides(unittest.TestCase):
    def test_none_and_blank(self):
        self.assertEqual(split_guides(None), [])
        self.assertEqual(split_guides("   "), [])
        self.assertEqual(split_guides("NA"), [])

    def test_single_guide(self):
        self.assertEqual(split_guides("GCTAGCTAGG"), ["GCTAGCTAGG"])

    def test_all_separators(self):
        self.assertEqual(
            split_guides("AAA,TTT;CCC，GGG、NNN GGG"),
            ["AAA", "TTT", "CCC", "GGG", "NNN"],
        )

    def test_duplicates_dropped_case_insensitively(self):
        self.assertEqual(split_guides("acgt,ACGT,TGCA"), ["acgt", "TGCA"])

    def test_normalize_guide_string(self):
        self.assertEqual(normalize_guide_string("AAA; TTT"), "AAA,TTT")
        self.assertIsNone(normalize_guide_string(None))


class TestSequenceHelpers(unittest.TestCase):
    def test_reverse_complement(self):
        self.assertEqual(reverse_complement("ACGT"), "ACGT")
        self.assertEqual(reverse_complement("AACGT"), "ACGTT")
        self.assertEqual(reverse_complement("acgu"), "ACGT")
        self.assertEqual(reverse_complement("AC-GT"), "AC-GT")

    def test_safe_dir_name(self):
        self.assertEqual(safe_dir_name("ABCA4 (2)"), "ABCA42")
        self.assertEqual(safe_dir_name("名称（1）#2"), "名称12")

    def test_human_duration(self):
        self.assertEqual(human_duration(4.24), "4.2s")
        self.assertEqual(human_duration(63), "1m03s")
        self.assertEqual(human_duration(3723), "1h02m03s")


class TestPlatform(unittest.TestCase):
    def test_platform_info_keys(self):
        info = platform_info()
        self.assertEqual(
            set(info), {"system", "release", "machine", "python", "wsl"}
        )

    def test_is_wsl_is_bool(self):
        self.assertIsInstance(is_wsl(), bool)


if __name__ == "__main__":
    unittest.main()