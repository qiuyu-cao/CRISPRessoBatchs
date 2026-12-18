import unittest

from crispresso_batchs.cli import EXIT_USAGE, _options_from_args, build_parser, main


class TestParser(unittest.TestCase):
    def test_batch_defaults(self):
        args = build_parser().parse_args(
            ["batch", "--fq-dir", "a", "--batch-amp", "b", "--out-dir", "c"]
        )
        self.assertEqual(args.mode, "paired")
        self.assertEqual(args.threads, 12)
        self.assertEqual(args.jobs, 1)
        self.assertFalse(args.dry_run)
        self.assertFalse(args.force)

    def test_options_mapping(self):
        args = build_parser().parse_args(
            [
                "batch",
                "--fq-dir",
                "a",
                "--batch-amp",
                "b",
                "--out-dir",
                "c",
                "--force",
                "--threads",
                "4",
                "--window-center",
                "-5",
            ]
        )
        options = _options_from_args(args)
        self.assertFalse(options.skip_existing)
        self.assertEqual(options.threads, 4)
        self.assertEqual(options.window_center, -5)

    def test_invalid_mode_rejected(self):
        with self.assertRaises(SystemExit):
            build_parser().parse_args(
                ["batch", "--fq-dir", "a", "--batch-amp", "b", "--out-dir", "c", "--mode", "bogus"]
            )

    def test_missing_required_argument_rejected(self):
        with self.assertRaises(SystemExit):
            build_parser().parse_args(["batch", "--fq-dir", "a"])

    def test_version_flag_exits_zero(self):
        with self.assertRaises(SystemExit) as ctx:
            build_parser().parse_args(["--version"])
        self.assertEqual(ctx.exception.code, 0)


class TestMain(unittest.TestCase):
    def test_version_command(self):
        self.assertEqual(main(["version"]), 0)

    def test_missing_fastq_dir_returns_usage_code(self):
        code = main(
            [
                "batch",
                "--fq-dir",
                "/nonexistent/fastq",
                "--batch-amp",
                "/nonexistent/batch_amp.xlsx",
                "--out-dir",
                "/tmp/crispressobatchs_test_out",
            ]
        )
        self.assertEqual(code, EXIT_USAGE)

    def test_zero_threads_rejected(self):
        with self.assertRaises(SystemExit) as ctx:
            main(
                [
                    "batch",
                    "--fq-dir",
                    "a",
                    "--batch-amp",
                    "b",
                    "--out-dir",
                    "c",
                    "--threads",
                    "0",
                ]
            )
        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()