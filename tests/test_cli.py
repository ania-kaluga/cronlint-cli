import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cronlint import main


class CliTest(unittest.TestCase):
    def make_file(self, text):
        handle = tempfile.NamedTemporaryFile("w", suffix=".cron", delete=False)
        handle.write(text)
        handle.close()
        self.addCleanup(Path(handle.name).unlink)
        return handle.name

    def run_main(self, argv):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = main(argv)
        return code, buffer.getvalue()

    def test_clean_file_exits_zero(self):
        path = self.make_file("0 3 * * * /bin/export\n0 9 * * * /bin/report\n")
        code, output = self.run_main([path])
        self.assertEqual(code, 0)
        self.assertIn("no overlapping", output)

    def test_collision_exits_one(self):
        path = self.make_file("0 3 * * * /bin/a\n0 3 * * * /bin/b\n")
        code, output = self.run_main([path, "--window", "60"])
        self.assertEqual(code, 1)
        self.assertIn("collide", output)

    def test_bad_field_exits_two(self):
        path = self.make_file("0 99 * * * /bin/a\n")
        code, _ = self.run_main([path])
        self.assertEqual(code, 2)

    def test_negative_window_exits_two(self):
        path = self.make_file("0 3 * * * /bin/a\n")
        code, _ = self.run_main([path, "--window", "-5"])
        self.assertEqual(code, 2)

    def test_json_flag_reports_counts(self):
        path = self.make_file("0 3 * * * /bin/a\n")
        code, output = self.run_main([path, "--json"])
        self.assertEqual(code, 0)
        self.assertIn('"entries": 1', output)
