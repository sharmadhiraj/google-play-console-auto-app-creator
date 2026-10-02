import unittest

from app_publishing.play.console import countries


class CountTargetedTests(unittest.TestCase):
    def test_summary_count_wins(self):
        self.assertEqual(countries.count_targeted("Production\n175 countries / regions\n"), 175)

    def test_counts_targeted_rows_when_header_shows_zero(self):
        text = "All countries / regions (0)\nAlbania\nTargeted\nAlgeria\nTargeted\n"
        self.assertEqual(countries.count_targeted(text), 2)

    def test_zero_when_nothing_targeted(self):
        self.assertEqual(countries.count_targeted("Add countries / regions\n"), 0)


if __name__ == "__main__":
    unittest.main()
