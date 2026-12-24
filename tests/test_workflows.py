import json
import tempfile
import unittest
from pathlib import Path

from crispresso_batchs.types import CrispressoRunOptions, FastqMode
from crispresso_batchs.workflows import (
    MANIFEST_NAME,
    SUMMARY_NAME,
    TargetResult,
    _count_samples,
    _is_batch_completed,
    run_batch_workflow,
    write_run_manifest,
    write_summary_table,
)


class TestCompletionDetection(unittest.TestCase):
    def _write_status(self, root: Path, percent) -> Path:
        status_dir = root / "CRISPRessoBatch_on_batch"
        status_dir.mkdir(parents=True)
        (status_dir / "CRISPRessoBatch_status.json").write_text(
            json.dumps({"message": "x", "percent_complete": percent})
        )
        return root

    def test_complete(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_status(Path(tmp), 100.0)
            self.assertTrue(_is_batch_completed(root))

    def test_partial_is_not_complete(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = self._write_status(Path(tmp), 50.0)
            self.assertFalse(_is_batch_completed(root))

    def test_missing_status_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(_is_batch_completed(Path(tmp)))

    def test_real_world_status_file_with_invalid_escapes(self):
        """CRISPResso2 writes ASCII art with ``\\_``; strict JSON parsing fails."""
        with tempfile.TemporaryDirectory() as tmp:
            status_dir = Path(tmp) / "CRISPRessoBatch_on_batch"
            status_dir.mkdir(parents=True)
            (status_dir / "CRISPRessoBatch_status.json").write_text(
                r'{"message": "C)|     \_   \\_/", "percent_complete": 100.0}'
            )
            self.assertTrue(_is_batch_completed(Path(tmp)))

    def test_partial_status_with_invalid_escapes(self):
        with tempfile.TemporaryDirectory() as tmp:
            status_dir = Path(tmp) / "CRISPRessoBatch_on_batch"
            status_dir.mkdir(parents=True)
            (status_dir / "CRISPRessoBatch_status.json").write_text(
                r'{"message": "\_", "percent_complete": 7.0}'
            )
            self.assertFalse(_is_batch_completed(Path(tmp)))


class TestSampleCount(unittest.TestCase):
    def test_header_only_is_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "batch.txt"
            path.write_text("name\tr1\tr2\n")
            self.assertEqual(_count_samples(path), 0)

    def test_rows_counted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "batch.txt"
            path.write_text("name\tr1\tr2\na\tb\tc\nd\te\tf\n")
            self.assertEqual(_count_samples(path), 2)


class TestDryRun(unittest.TestCase):
    def test_dry_run_prints_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fq_dir = root / "rawdata"
            target_dir = fq_dir / "DEMO"
            target_dir.mkdir(parents=True)
            (target_dir / "S1.R1.fq.gz").write_text("@r\nACGT\n+\nIIII\n")
            (target_dir / "S1.R2.fq.gz").write_text("@r\nACGT\n+\nIIII\n")

            amp = root / "batch_amp.csv"
            amp.write_text("name,amplicon_seq,sgRNA\nDEMO,ACGTACGTACGT,ACGT\n")

            out_dir = root / "out"
            import contextlib
            import io

            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                succeeded, failed = run_batch_workflow(
                    fq_dir=fq_dir,
                    batch_amp=amp,
                    out_dir=out_dir,
                    mode=FastqMode.PAIRED,
                    options=CrispressoRunOptions(),
                    dry_run=True,
                )

            printed = buffer.getvalue()
            self.assertEqual(succeeded, ["DEMO"])
            self.assertEqual(failed, [])
            self.assertIn("CRISPRessoBatch", printed)
            self.assertNotIn("--suppress_plots", printed)
            self.assertNotIn("--suppress_batch_summary_plots", printed)
            self.assertFalse(out_dir.exists())

    def test_missing_target_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fq_dir = root / "rawdata"
            fq_dir.mkdir()
            amp = root / "batch_amp.csv"
            amp.write_text("name,amplicon_seq,sgRNA\nGHOST,ACGTACGTACGT,ACGT\n")

            succeeded, failed = run_batch_workflow(
                fq_dir=fq_dir,
                batch_amp=amp,
                out_dir=root / "out",
                mode=FastqMode.PAIRED,
                options=CrispressoRunOptions(),
                dry_run=True,
            )
            self.assertEqual(succeeded, [])
            self.assertEqual(failed, ["GHOST"])


class TestArtifacts(unittest.TestCase):
    def test_summary_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            results = [
                TargetResult("T1", "succeeded", 0, 1.5, "/x/T1", "2 sample(s)"),
                TargetResult("T2", "failed", 1, 0.5, "/x/T2", "boom"),
            ]
            summary = write_summary_table(out_dir, results)
            self.assertTrue(summary.name == SUMMARY_NAME)
            lines = summary.read_text().splitlines()
            self.assertEqual(len(lines), 3)
            self.assertEqual(lines[1].split("\t")[:2], ["T1", "succeeded"])

            manifest_path = write_run_manifest(
                out_dir,
                workflow="batch",
                argv=["crispressobatchs", "batch"],
                results=results,
                elapsed_s=2.0,
                options=CrispressoRunOptions(),
            )
            self.assertEqual(manifest_path.name, MANIFEST_NAME)
            payload = json.loads(manifest_path.read_text())
            self.assertEqual(payload["version"], "2.1.0")
            self.assertEqual(payload["workflow"], "batch")
            self.assertEqual(len(payload["targets"]), 2)
            self.assertEqual(payload["options"]["threads"], 12)


if __name__ == "__main__":
    unittest.main()