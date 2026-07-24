import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cronlint import CronSyntaxError, parse_field, parse_line


class ParseFieldTest(unittest.TestCase):
    def test_wildcard_covers_range(self):
        self.assertEqual(parse_field("*", 0, 59, "minute"), frozenset(range(60)))

    def test_step_values(self):
        self.assertEqual(parse_field("*/20", 0, 59, "minute"), frozenset({0, 20, 40}))

    def test_list_and_range(self):
        self.assertEqual(parse_field("1-3,10", 0, 59, "minute"), frozenset({1, 2, 3, 10}))

    def test_out_of_range_rejected(self):
        with self.assertRaises(CronSyntaxError):
            parse_field("60", 0, 59, "minute")

    def test_reversed_range_rejected(self):
        with self.assertRaises(CronSyntaxError):
            parse_field("10-5", 0, 59, "minute")

    def test_zero_step_rejected(self):
        with self.assertRaises(CronSyntaxError):
            parse_field("*/0", 0, 59, "minute")


class ParseLineTest(unittest.TestCase):
    def test_comment_is_skipped(self):
        self.assertIsNone(parse_line("# nightly export", 1))

    def test_macro_expands(self):
        entry = parse_line("@daily /usr/local/bin/export.sh", 4)
        self.assertEqual(entry.fields["hour"], frozenset({0}))
        self.assertEqual(entry.command, "/usr/local/bin/export.sh")

    def test_short_line_rejected(self):
        with self.assertRaises(CronSyntaxError):
            parse_line("0 3 * *", 2)
