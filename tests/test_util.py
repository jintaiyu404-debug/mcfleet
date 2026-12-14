import unittest

from mcfleet.util import format_table, human_size


class UtilTests(unittest.TestCase):
    def test_format_table(self):
        table = format_table(("A", "B"), [("x", "long")])
        self.assertIn("long", table)
        self.assertIn("A", table)

    def test_human_size(self):
        self.assertEqual(human_size(512), "512 B")
        self.assertIn("KiB", human_size(2048))


if __name__ == "__main__":
    unittest.main()
