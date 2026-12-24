import tempfile
import unittest
from pathlib import Path

from crispresso_batchs.crispresso import build_command, format_command
from crispresso_batchs.types import BatchAmpRecord, CrispressoRunOptions

AMPLICON = "ACGTACGTACGTGCTAGCTAGGTGACCTGATCGTAGCTAGCATCGATCGTAGCTAGCTGATCGATCG"
GUIDE = "GCTAGCTAGG"


def _command(record: BatchAmpRecord, options: CrispressoRunOptions, paired: bool = True):
    with tempfile.TemporaryDirectory() as tmp:
        out_dir = Path(tmp)
        batch_file = out_dir / "batch.txt"
        return build_command(batch_file, out_dir, record, options, expects_paired=paired)


class TestBuildCommand(unittest.TestCase):
    def test_plots_are_not_suppressed(self):
        cmd = _command(BatchAmpRecord(name="T1", amplicon_seq=AMPLICON, sgRNA=GUIDE),
                       CrispressoRunOptions())
        self.assertNotIn("--suppress_plots", cmd)
        self.assertNotIn("--suppress_batch_summary_plots", cmd)
        self.assertFalse(any("plot_window_size" in part for part in cmd))

    def test_single_guide_window_parameters(self):
        cmd = _command(
            BatchAmpRecord(name="T1", amplicon_seq=AMPLICON, sgRNA=GUIDE),
            CrispressoRunOptions(window_center=-12, window_size=24),
        )
        self.assertEqual(cmd[cmd.index("--guide_seq") + 1], GUIDE)
        self.assertEqual(cmd[cmd.index("--quantification_window_center") + 1], "-12")
        self.assertEqual(cmd[cmd.index("--quantification_window_size") + 1], "24")
        # with a guide, nothing is excluded from the amplicon ends
        self.assertEqual(cmd[cmd.index("--exclude_bp_from_left") + 1], "0")
        self.assertEqual(cmd[cmd.index("--exclude_bp_from_right") + 1], "0")

    def test_multi_guide_is_comma_joined(self):
        cmd = _command(
            BatchAmpRecord(name="T1", amplicon_seq=AMPLICON, sgRNA=f"{GUIDE}; TGACCTGATC"),
            CrispressoRunOptions(),
        )
        self.assertEqual(cmd[cmd.index("--guide_seq") + 1], f"{GUIDE},TGACCTGATC")

    def test_multi_guide_with_coordinates_overrides_window(self):
        cmd = _command(
            BatchAmpRecord(
                name="T1",
                amplicon_seq=AMPLICON,
                sgRNA=f"{GUIDE},TGACCTGATC",
                quantification_window_coordinates="100-140",
            ),
            CrispressoRunOptions(),
        )
        self.assertEqual(cmd[cmd.index("--quantification_window_coordinates") + 1], "100-140")
        self.assertNotIn("--quantification_window_center", cmd)

    def test_no_guide_excludes_flanks(self):
        cmd = _command(BatchAmpRecord(name="T1", amplicon_seq=AMPLICON), CrispressoRunOptions())
        self.assertNotIn("--guide_seq", cmd)
        self.assertNotIn("--quantification_window_center", cmd)
        self.assertEqual(cmd[cmd.index("--exclude_bp_from_left") + 1], "10")
        self.assertEqual(cmd[cmd.index("--exclude_bp_from_right") + 1], "10")

    def test_explicit_exclude_overrides_default(self):
        cmd = _command(
            BatchAmpRecord(name="T1", amplicon_seq=AMPLICON, sgRNA=GUIDE),
            CrispressoRunOptions(exclude_bp_from_left=5, exclude_bp_from_right=7),
        )
        self.assertEqual(cmd[cmd.index("--exclude_bp_from_left") + 1], "5")
        self.assertEqual(cmd[cmd.index("--exclude_bp_from_right") + 1], "7")

    def test_paired_only_flag(self):
        record = BatchAmpRecord(name="T1", amplicon_seq=AMPLICON, sgRNA=GUIDE)
        self.assertIn("--min_paired_end_reads_overlap", _command(record, CrispressoRunOptions(), True))
        self.assertNotIn(
            "--min_paired_end_reads_overlap", _command(record, CrispressoRunOptions(), False)
        )

    def test_amplicon_and_batch_setting(self):
        cmd = _command(BatchAmpRecord(name="T1", amplicon_seq=AMPLICON, sgRNA=GUIDE),
                       CrispressoRunOptions())
        self.assertEqual(cmd[0], "CRISPRessoBatch")
        self.assertEqual(cmd[cmd.index("--amplicon_seq") + 1], AMPLICON)
        self.assertEqual(cmd[cmd.index("--batch_setting") + 1], "batch.txt")

    def test_format_command_quotes(self):
        text = format_command(["CRISPRessoBatch", "--amplicon_seq", "A C"])
        self.assertIn("'A C'", text)


if __name__ == "__main__":
    unittest.main()