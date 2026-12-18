import tempfile
import unittest
from pathlib import Path

from crispresso_batchs.baseconvert import (
    cut_aligned_pair,
    cut_alleles_file,
    sgrna_position_in_amplicon,
    sgrna_positions_in_amplicon,
    stat_cutted_alleles,
)
from crispresso_batchs.utils import reverse_complement

AMPLICON = "ACGTACGTACGTGCTAGCTAGGTGACCTGATCGTAGCTAGCATCGATCGTAGCTAGCTGATCGATCG"


class TestGuidePositions(unittest.TestCase):
    def test_forward_guide(self):
        self.assertEqual(sgrna_positions_in_amplicon(["GCTAGCTAGG"], AMPLICON), [(13, 22)])

    def test_reverse_complement_guide(self):
        guide = reverse_complement(AMPLICON[12:22])
        start, end = sgrna_positions_in_amplicon([guide], AMPLICON)[0]
        self.assertEqual((start, end), (13, 22))

    def test_multi_guide_order_is_preserved(self):
        first = AMPLICON[12:22]
        second = AMPLICON[40:50]
        positions = sgrna_positions_in_amplicon([second, first], AMPLICON)
        self.assertEqual(positions[0], (41, 50))
        self.assertEqual(positions[1], (13, 22))

    def test_absent_guide_raises(self):
        with self.assertRaises(ValueError):
            sgrna_positions_in_amplicon(["TTTTTTTTTT"], AMPLICON)

    def test_single_guide_helper_rejects_two_guides(self):
        with self.assertRaises(ValueError):
            sgrna_position_in_amplicon("AAAAAAAAAA,TTTTTTTTTT", AMPLICON)


class TestCutting(unittest.TestCase):
    def test_cut_aligned_pair_with_deletion_in_query(self):
        reference = "ACGTACGT"
        aligned = "ACG--CGT"
        cut_aligned, cut_reference = cut_aligned_pair(aligned, reference, 1, 4)
        self.assertEqual(cut_reference, "ACGT")
        self.assertEqual(cut_aligned, "ACG-")

    def test_window_beyond_reference_is_clamped(self):
        cut_aligned, cut_reference = cut_aligned_pair("ACGT", "ACGT", 2, 99)
        self.assertEqual(cut_reference, "CGT")
        self.assertEqual(cut_aligned, "CGT")

    def test_invalid_window_returns_empty(self):
        self.assertEqual(cut_aligned_pair("ACGT", "ACGT", 4, 2), ("", ""))

    def test_cut_alleles_file_aggregates_counts(self):
        header = "\t".join(
            [
                "Aligned_Sequence",
                "Reference_Sequence",
                "Reference_Name",
                "Read_Status",
                "n_deleted",
                "n_inserted",
                "n_mutated",
                "#Reads",
                "%Reads",
            ]
        )
        rows = [
            ("ACGTACGT", "ACGTACGT", "0", "0", "0", "60", "60"),
            ("ACGTGCGT", "ACGTACGT", "0", "0", "1", "40", "40"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            alleles = Path(tmp) / "Alleles_frequency_table.txt"
            with open(alleles, "w") as handle:
                handle.write(header + "\n")
                for aligned, reference, deleted, inserted, mutated, reads, pct in rows:
                    handle.write(
                        "\t".join([aligned, reference, "ref", "MODIFIED", deleted,
                                   inserted, mutated, reads, pct]) + "\n"
                    )

            out = Path(tmp) / "cutted.txt"
            cut_alleles_file(alleles, 1, 8, out)
            lines = out.read_text().splitlines()
            self.assertEqual(lines[0].split("\t")[:2], ["ACGTACGT", "ACGTACGT"])
            self.assertEqual(float(lines[0].split("\t")[3]), 60.0)
            self.assertEqual(float(lines[1].split("\t")[3]), 40.0)


class TestStatCuttedAlleles(unittest.TestCase):
    def _stat(self, rows):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cutted.txt"
            path.write_text("\n".join("\t".join(row) for row in rows) + "\n")
            return stat_cutted_alleles(path)

    def test_a_to_g(self):
        stats = self._stat(
            [
                ("ACGTGCGT", "ACGTACGT", "40", "40.00"),
                ("ACGTACGT", "ACGTACGT", "60", "60.00"),
            ]
        )
        self.assertEqual(stats["A>G"], 40.0)
        self.assertEqual(stats["C>T/G/A"], 0.0)

    def test_cytosine_classes(self):
        stats = self._stat([("ACGTATGT", "ACGTCCGT", "50", "50.00")])
        self.assertEqual(stats["C>T/G/A"], 50.0)

    def test_indels_and_rare_alleles_are_ignored(self):
        stats = self._stat(
            [
                ("AC-TACGT", "ACGTACGT", "30", "30.00"),
                ("ACGTGCGT", "ACGTACGT", "1", "0.05"),
            ]
        )
        self.assertEqual(stats, {"A>G": 0.0, "C>T/G/A": 0.0, "A>G|C>T": 0.0})


if __name__ == "__main__":
    unittest.main()