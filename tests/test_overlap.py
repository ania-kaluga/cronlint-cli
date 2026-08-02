import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cronlint import find_conflicts, parse_line


def entry(line, number=1):
    return parse_line(line, number)


class ConflictTest(unittest.TestCase):
    def test_identical_schedules_collide(self):
        first = entry("0 3 * * * /bin/export-a", 1)
        second = entry("0 3 * * * /bin/export-b", 2)
        found = find_conflicts([first, second])
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["kind"], "collision")
        self.assertEqual(found[0]["count"], 1)

    def test_window_flags_neighbours(self):
        first = entry("0 3 * * * /bin/a", 1)
        second = entry("20 3 * * * /bin/b", 2)
        self.assertEqual(find_conflicts([first, second]), [])
        found = find_conflicts([first, second], window=30)
        self.assertEqual(found[0]["kind"], "near")
        self.assertEqual(found[0]["gap"], 20)

    def test_distant_schedules_stay_quiet(self):
        first = entry("0 3 * * * /bin/a", 1)
        second = entry("0 9 * * * /bin/b", 2)
        self.assertEqual(find_conflicts([first, second], window=60), [])

    def test_window_wraps_past_midnight(self):
        first = entry("55 23 * * * /bin/a", 1)
        second = entry("5 0 * * * /bin/b", 2)
        found = find_conflicts([first, second], window=15)
        self.assertEqual(found[0]["gap"], 10)
