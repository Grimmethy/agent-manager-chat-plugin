import pathlib
import tomllib
import unittest

EXAMPLE = pathlib.Path(__file__).resolve().parent.parent / "cletus-discord.example.toml"


class DiscordExampleConfigTest(unittest.TestCase):
    def setUp(self):
        self.assertTrue(EXAMPLE.is_file(), f"missing example config: {EXAMPLE}")
        self.lines = EXAMPLE.read_text(encoding="utf-8").splitlines()

    def _comment_block_above_extra_channels(self):
        idx = next(
            i for i, line in enumerate(self.lines)
            if line.lstrip().startswith("extra_channel_ids")
        )
        block = []
        i = idx - 1
        while i >= 0 and self.lines[i].lstrip().startswith("#"):
            block.insert(0, self.lines[i])
            i -= 1
        return "\n".join(block)

    def test_comment_names_required_permissions(self):
        block = self._comment_block_above_extra_channels()
        for perm in ("View Channel", "Read Message History", "Send Messages"):
            self.assertIn(perm, block)

    def test_extra_channel_ids_still_defaults_to_empty_list(self):
        data = tomllib.loads(EXAMPLE.read_text(encoding="utf-8"))
        self.assertEqual(data["discord"]["extra_channel_ids"], [])


if __name__ == "__main__":
    unittest.main()
