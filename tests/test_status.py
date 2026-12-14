import unittest

from mcfleet.status import parse_player_counts, strip_colors


class StatusParsingTests(unittest.TestCase):
    def test_english_vanilla(self):
        self.assertEqual(
            parse_player_counts("There are 3 of a max of 20 players online:"),
            (3, 20),
        )

    def test_slash_format(self):
        self.assertEqual(parse_player_counts("There are 4/50 players online"), (4, 50))

    def test_chinese_essentials(self):
        self.assertEqual(parse_player_counts("当前有 5 位玩家在线"), (5, None))

    def test_fallback_names(self):
        self.assertEqual(parse_player_counts("players online: Alex, Steve"), (2, None))

    def test_strips_colors(self):
        self.assertEqual(
            strip_colors("§aThere are 1 of 10 players online"),
            "There are 1 of 10 players online",
        )


if __name__ == "__main__":
    unittest.main()
