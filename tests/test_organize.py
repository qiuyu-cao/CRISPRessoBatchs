import tempfile
import unittest
from pathlib import Path

from crispresso_batchs.organize import (
    build_batch_file,
    find_r2_for_r1,
    strip_fastq_suffix,
)
from crispresso_batchs.types import FastqMode


def _write_fastq(path: Path, payload: str = "@r1\nACGT\n+\nIIII\n") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload)


class TestNaming(unittest.TestCase):
    def test_strip_fastq_suffix(self):
        self.assertEqual(strip_fastq_suffix("S1.R1.fq.gz"), "S1.R1")
        self.assertEqual(strip_fastq_suffix("S1.fastq"), "S1")
        self.assertEqual(strip_fastq_suffix("S1.txt"), "S1")

    def test_find_r2(self):
        with tempfile.TemporaryDirectory() as tmp:
            r1 = Path(tmp) / "S1.R1.fq.gz"
            r2 = Path(tmp) / "S1.R2.fq.gz"
            _write_fastq(r1)
            _write_fastq(r2)
            self.assertEqual(find_r2_for_r1(r1), r2)
            self.assertIsNone(find_r2_for_r1(Path(tmp) / "S9.R1.fq.gz"))


class TestPairedMode(unittest.TestCase):
    def test_batch_file_and_sample_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fq_dir = root / "rawdata"
            _write_fastq(fq_dir / "S1.R1.fq.gz")
            _write_fastq(fq_dir / "S1.R2.fq.gz")
            _write_fastq(fq_dir / "sub" / "S2.R1.fq.gz")
            _write_fastq(fq_dir / "sub" / "S2.R2.fq.gz")

            out_dir = root / "out"
            batch_file, staged = build_batch_file(
                fq_dir, out_dir, FastqMode.PAIRED, copy_files=True
            )

            lines = batch_file.read_text().splitlines()
            self.assertEqual(lines[0], "name\tr1\tr2")
            self.assertEqual(len(lines), 3)
            self.assertTrue(lines[1].startswith("S1\trawdata/S1.R1.fq.gz\trawdata/S1.R2.fq.gz"))
            # nested sample keeps the directory in the name, as the legacy script did
            self.assertTrue(lines[2].startswith("sub-S2\trawdata/sub/S2.R1.fq.gz"))
            self.assertTrue((staged / "S1.R1.fq.gz").exists())

    def test_use_original_paths_records_absolute_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fq_dir = root / "rawdata"
            _write_fastq(fq_dir / "S1.R1.fq.gz")
            _write_fastq(fq_dir / "S1.R2.fq.gz")

            batch_file, _ = build_batch_file(
                fq_dir, root / "out", FastqMode.PAIRED, use_original_paths=True
            )
            fields = batch_file.read_text().splitlines()[1].split("\t")
            self.assertEqual(fields[0], "S1")
            self.assertTrue(Path(fields[1]).is_absolute())
            self.assertTrue(Path(fields[2]).is_absolute())

    def test_missing_mate_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fq_dir = root / "rawdata"
            _write_fastq(fq_dir / "S1.R1.fq.gz")

            batch_file, _ = build_batch_file(
                fq_dir, root / "out", FastqMode.PAIRED, copy_files=True
            )
            self.assertEqual(len(batch_file.read_text().splitlines()), 1)


class TestSingleMode(unittest.TestCase):
    def test_single_end_batch_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fq_dir = root / "rawdata"
            _write_fastq(fq_dir / "clone1.fastq.gz")
            _write_fastq(fq_dir / "clone2.fq.gz")

            batch_file, _ = build_batch_file(
                fq_dir, root / "out", FastqMode.SINGLE, copy_files=True
            )
            lines = batch_file.read_text().splitlines()
            self.assertEqual(lines[0], "name\tfastq_r1")
            self.assertEqual([line.split("\t")[0] for line in lines[1:]], ["clone1", "clone2"])


class TestConcatMode(unittest.TestCase):
    def test_merge_writes_single_fastq(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fq_dir = root / "rawdata"
            _write_fastq(fq_dir / "S1.R1.fq.gz", "@r1\nAAAA\n+\nIIII\n")
            _write_fastq(fq_dir / "S1.R2.fq.gz", "@r2\nCCCC\n+\nIIII\n")

            batch_file, staged = build_batch_file(fq_dir, root / "out", FastqMode.CONCAT)
            merged = staged / "S1.fq.gz"
            self.assertTrue(merged.exists())
            self.assertEqual(merged.read_text().count("@"), 2)
            self.assertEqual(batch_file.read_text().splitlines()[1].split("\t")[0], "S1")


if __name__ == "__main__":
    unittest.main()