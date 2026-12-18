import tempfile
import unittest
from pathlib import Path

from crispresso_batchs.table import (
    load_batch_amp_records,
    missing_guides,
    normalize_window_coordinates,
    read_table,
)
from crispresso_batchs.types import BatchAmpRecord

AMPLICON = "ACGTACGTACGTGCTAGCTAGGTGACCTGATCGTAGCTAGCATCGATCGTAGCTAGCTGATCGATCG"
GUIDE = "GCTAGCTAGG"


class TestReadTable(unittest.TestCase):
    def _write(self, directory: Path, name: str, text: str) -> Path:
        path = directory / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_tsv_with_whitespace_in_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(
                Path(tmp),
                "amp.tsv",
                f" name \tamplicon_seq\tsgRNA\nT1\t{AMPLICON}\t{GUIDE}\n",
            )
            df = read_table(path)
            self.assertEqual(list(df.columns), ["name", "amplicon_seq", "sgRNA"])

    def test_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            read_table("/nonexistent/batch_amp.xlsx")


class TestLoadRecords(unittest.TestCase):
    def _load(self, text: str):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "amp.csv"
            path.write_text(text, encoding="utf-8")
            return load_batch_amp_records(path)

    def test_single_guide(self):
        records = self._load(f"name,amplicon_seq,sgRNA\nT1,{AMPLICON},{GUIDE}\n")
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].guides, (GUIDE,))
        self.assertFalse(records[0].is_multi_guide)

    def test_multi_guide_and_cjk_separator(self):
        records = self._load(
            f"name,amplicon_seq,sgRNA\nT1,{AMPLICON},\"{GUIDE}，GTGACCTGAT\"\n"
        )
        self.assertEqual(len(records[0].guides), 2)
        self.assertTrue(records[0].is_multi_guide)

    def test_guide_seq_alias(self):
        records = self._load(f"name,amplicon_seq,guide_seq\nT1,{AMPLICON},{GUIDE}\n")
        self.assertEqual(records[0].guides, (GUIDE,))

    def test_blank_name_skipped(self):
        records = self._load(
            f"name,amplicon_seq,sgRNA\nnan,{AMPLICON},{GUIDE}\nT1,{AMPLICON},{GUIDE}\n"
        )
        self.assertEqual([record.name for record in records], ["T1"])

    def test_missing_required_column(self):
        with self.assertRaises(ValueError):
            self._load("name,seq\nT1,ACGT\n")

    def test_no_usable_rows(self):
        with self.assertRaises(ValueError):
            self._load("name,amplicon_seq,sgRNA\nnan,nan,nan\n")


class TestWindowCoordinates(unittest.TestCase):
    def test_explicit_coordinates(self):
        import pandas as pd

        row = pd.Series({"quantification_window_coordinates": "10-30"})
        self.assertEqual(normalize_window_coordinates(row), "10-30")

    def test_start_end_columns(self):
        import pandas as pd

        row = pd.Series({"window_start": 5.0, "window_end": 25})
        self.assertEqual(normalize_window_coordinates(row), "5-25")

    def test_absent(self):
        import pandas as pd

        self.assertIsNone(normalize_window_coordinates(pd.Series({"name": "T1"})))


class TestMissingGuides(unittest.TestCase):
    def test_forward_and_reverse_complement_are_found(self):
        from crispresso_batchs.utils import reverse_complement

        record = BatchAmpRecord(
            name="T1",
            amplicon_seq=AMPLICON,
            sgRNA=f"{GUIDE},{reverse_complement(GUIDE)}",
        )
        self.assertEqual(missing_guides(record), [])

    def test_absent_guide_reported(self):
        record = BatchAmpRecord(name="T1", amplicon_seq=AMPLICON, sgRNA="TTTTTTTTTT")
        self.assertEqual(missing_guides(record), ["TTTTTTTTTT"])

    def test_no_guide_is_not_missing(self):
        record = BatchAmpRecord(name="T1", amplicon_seq=AMPLICON)
        self.assertEqual(missing_guides(record), [])


if __name__ == "__main__":
    unittest.main()