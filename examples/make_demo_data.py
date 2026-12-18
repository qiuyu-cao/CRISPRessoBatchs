#!/usr/bin/env python
"""Create a tiny synthetic dataset so the tool can be tested end to end.

No real sequencing data is included in the repository. This script writes small
paired-end ``.fq.gz`` files with a known edit (a 3 bp deletion next to the cut
site) for two demo targets, in both layouts the tool supports:

  examples/demo/rawdata/<target>/<sample>.R1/R2.fq.gz   -> ``batch`` workflow
  examples/demo/pools/<plate>/<plate>-R-<row>-F<col>... -> ``pools`` workflow

Reads mimic amplicon sequencing: R1 and R2 are the two ends of the 300 bp
amplicon (200 bp each, 100 bp overlap), so CRISPResso2's fastp merge works the
way it does on real data. Everything is deterministic: an edit rate of ~50% is
expected in the demo output.

Usage:
    python examples/make_demo_data.py            # writes examples/demo/
    python examples/make_demo_data.py --clean    # remove it again
"""

from __future__ import annotations

import argparse
import gzip
import random
import shutil
from pathlib import Path

AMPLICON_LENGTH = 300
READ_LENGTH = 200
READS_PER_SAMPLE = 300
EDITED_FRACTION = 0.5
DELETION_SIZE = 3
RANDOM_SEED = 20261218

GUIDE_OFFSETS = {
    "DEMO_T1": (100,),
    "DEMO_T2": (100, 190),
}

_COMPLEMENT = str.maketrans("ACGT", "TGCA")


def reverse_complement(sequence: str) -> str:
    """Return the reverse complement of an ACGT sequence."""
    return sequence.translate(_COMPLEMENT)[::-1]


def random_sequence(rng: random.Random, length: int) -> str:
    """Return a reproducible random ACGT sequence."""
    return "".join(rng.choice("ACGT") for _ in range(length))


def write_fastq_pair(path_r1: Path, path_r2: Path, pairs: list[tuple[str, str]]) -> None:
    """Write paired reads as two gzipped FASTQ files with constant quality."""
    path_r1.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path_r1, "wt") as handle_r1, gzip.open(path_r2, "wt") as handle_r2:
        for index, (read1, read2) in enumerate(pairs):
            handle_r1.write(f"@demo_read{index}/1\n{read1}\n+\n{'I' * len(read1)}\n")
            handle_r2.write(f"@demo_read{index}/2\n{read2}\n+\n{'I' * len(read2)}\n")


def make_pairs(amplicon: str, cut_site: int, rng: random.Random) -> list[tuple[str, str]]:
    """Half unmodified inserts, half with a small deletion at the cut site."""
    inserts: list[str] = []
    for index in range(READS_PER_SAMPLE):
        if index < READS_PER_SAMPLE * EDITED_FRACTION:
            inserts.append(amplicon[:cut_site] + amplicon[cut_site + DELETION_SIZE :])
        else:
            inserts.append(amplicon)
    rng.shuffle(inserts)

    return [
        (insert[:READ_LENGTH], reverse_complement(insert[-READ_LENGTH:]))
        for insert in inserts
    ]


def build(out_dir: Path) -> None:
    """Write the demo tables and FASTQ files."""
    rng = random.Random(RANDOM_SEED)
    amplicon = random_sequence(rng, AMPLICON_LENGTH)
    guides = {
        name: [amplicon[start : start + 20] for start in offsets]
        for name, offsets in GUIDE_OFFSETS.items()
    }

    rows = ["name\tamplicon_seq\tsgRNA"]
    for target, target_guides in guides.items():
        rows.append(f"{target}\t{amplicon}\t{','.join(target_guides)}")

    rawdata = out_dir / "rawdata"
    for target in guides:
        cut_site = GUIDE_OFFSETS[target][0] + 17  # Cas9 cuts 3 bp upstream of the PAM
        for sample in ("S1", "S2"):
            pairs = make_pairs(amplicon, cut_site, rng)
            write_fastq_pair(
                rawdata / target / f"{sample}.R1.fq.gz",
                rawdata / target / f"{sample}.R2.fq.gz",
                pairs,
            )

    (out_dir / "batch_amp_demo.tsv").write_text("\n".join(rows) + "\n")

    # Plate layout: one plate folder, two wells per target.
    plate = out_dir / "pools" / "plateA"
    plate_name = plate.name
    wells = [
        ("A", 1, "S1", "DEMO_T1"),
        ("A", 2, "S2", "DEMO_T1"),
        ("B", 1, "S3", "DEMO_T2"),
        ("B", 2, "S4", "DEMO_T2"),
    ]

    for row, col, _, target in wells:
        cut_site = GUIDE_OFFSETS[target][0] + 17
        pairs = make_pairs(amplicon, cut_site, rng)
        write_fastq_pair(
            plate / f"{plate_name}-R{row}-F{col}.R1.fq.gz",
            plate / f"{plate_name}-R{row}-F{col}.R2.fq.gz",
            pairs,
        )

    arrays = [f"# {plate.resolve()}", "\t1\t2"]
    for row in ("A", "B"):
        cells = [
            f"{sample}|{target}"
            for plate_row, _, sample, target in wells
            if plate_row == row
        ]
        arrays.append("\t".join([row, *cells]))
    (out_dir / "pools" / "batch_arrays_demo.txt").write_text("\n".join(arrays) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--out",
        default=str(Path(__file__).resolve().parent / "demo"),
        help="output directory (default: examples/demo)",
    )
    parser.add_argument("--clean", action="store_true", help="remove the demo directory")
    args = parser.parse_args()

    out_dir = Path(args.out)
    if args.clean:
        if out_dir.exists():
            shutil.rmtree(out_dir)
            print(f"removed {out_dir}")
        return 0

    build(out_dir)
    print(f"demo data written to {out_dir}")
    print("")
    print("next steps:")
    print(f"  crispressobatchs doctor --out-dir {out_dir}/out")
    print(f"  crispressobatchs batch --mode paired --fq-dir {out_dir}/rawdata \\")
    print(f"      --batch-amp {out_dir}/batch_amp_demo.tsv --out-dir {out_dir}/out")
    print(f"  crispressobatchs pools --batch-arrays {out_dir}/pools/batch_arrays_demo.txt \\")
    print(f"      --batch-amp {out_dir}/batch_amp_demo.tsv --out-dir {out_dir}/pools_out")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())