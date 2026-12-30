import os
import subprocess
import sys
import unittest

import template_parser as tp

HERE = os.path.dirname(os.path.abspath(__file__))
KINDS = {"scene": {"target": "backgrounds"}}
GOOD_BODY = "basketball court with bleachers and hoops"


class IsolationTests(unittest.TestCase):
    def test_parser_loads_without_requests(self):
        code = (
            "import sys; sys.modules['requests'] = None; "
            "import template_parser; print(template_parser.parse_blocks('hi')[1])"
        )
        r = subprocess.run([sys.executable, "-c", code], cwd=HERE, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), "[]")


class ParseTests(unittest.TestCase):
    def test_valid_block(self):
        r = "SAVE-TEMPLATE: scene | gym\n" + GOOD_BODY + "\nEND-TEMPLATE\n"
        cleaned, blocks = tp.parse_blocks(r)
        self.assertEqual(cleaned, "\n")
        self.assertEqual(blocks, [{"kind": "scene", "key": "gym", "text": GOOD_BODY}])

    def test_fenced_body_is_cleaned(self):
        r = "SAVE-TEMPLATE: scene | gym\n```yaml\n" + GOOD_BODY + "\n```\nEND-TEMPLATE"
        _, blocks = tp.parse_blocks(r)
        self.assertEqual(blocks[0]["text"], GOOD_BODY)

    def test_folded_header_is_cleaned(self):
        r = "SAVE-TEMPLATE: scene | gym\ngym: >\n  " + GOOD_BODY + "\nEND-TEMPLATE"
        _, blocks = tp.parse_blocks(r)
        self.assertEqual(blocks[0]["text"], GOOD_BODY)

    def test_two_blocks(self):
        r = ("SAVE-TEMPLATE: scene | a\nfirst body text here long enough\nEND-TEMPLATE\n"
             "middle\n"
             "SAVE-TEMPLATE: scene | b\nsecond body text here long enough\nEND-TEMPLATE\n")
        cleaned, blocks = tp.parse_blocks(r)
        self.assertEqual([b["key"] for b in blocks], ["a", "b"])
        self.assertIn("middle", cleaned)
        self.assertNotIn("SAVE-TEMPLATE", cleaned)

    def test_no_block_returns_text_and_empty_list(self):
        self.assertEqual(tp.parse_blocks("hello"), ("hello\n", []))

    def test_key_with_colon_is_kept_verbatim_then_rejected(self):
        r = "SAVE-TEMPLATE: scene | a: b\n" + GOOD_BODY + "\nEND-TEMPLATE"
        _, blocks = tp.parse_blocks(r)
        self.assertEqual(blocks[0]["key"], "a: b")
        self.assertIn("YAML-special", tp._validate(blocks[0], KINDS))


class ValidateTests(unittest.TestCase):
    def _block(self, **kw):
        b = {"kind": "scene", "key": "gym", "text": GOOD_BODY}
        b.update(kw)
        return b

    def test_unknown_kind(self):
        msg = tp._validate(self._block(kind="prop"), KINDS)
        self.assertEqual(msg, "unknown template kind 'prop' (known: scene)")

    def test_empty_key(self):
        self.assertIn("empty, too long", tp._validate(self._block(key=""), KINDS))

    def test_key_too_long(self):
        self.assertIn("empty, too long", tp._validate(self._block(key="k" * (tp.MAX_KEY_LEN + 1)), KINDS))

    def test_text_under_minimum(self):
        self.assertEqual(tp._validate(self._block(text="short"), KINDS),
                         "template text must be 20-1500 characters (got 5)")

    def test_text_over_maximum(self):
        self.assertEqual(tp._validate(self._block(text="x" * 1501), KINDS),
                         "template text must be 20-1500 characters (got 1501)")

    def test_valid_block_returns_none(self):
        self.assertIsNone(tp._validate(self._block(), KINDS))

    def test_registry_is_passed_not_imported(self):
        self.assertIsNone(tp._validate(self._block(kind="prop"), {"prop": {"target": "x"}}))


class BranchTests(unittest.TestCase):
    def test_kind_is_lowercased_before_lookup(self):
        r = "SAVE-TEMPLATE: SCENE | gym\n" + GOOD_BODY + "\nEND-TEMPLATE"
        _, blocks = tp.parse_blocks(r)
        self.assertEqual(blocks[0]["kind"], "scene")
        self.assertIsNone(tp._validate(blocks[0], KINDS))

    def test_key_surrounding_whitespace_is_stripped(self):
        r = "SAVE-TEMPLATE: scene |   gym  \n" + GOOD_BODY + "\nEND-TEMPLATE"
        _, blocks = tp.parse_blocks(r)
        self.assertEqual(blocks[0]["key"], "gym")

    def test_text_exactly_at_limits_is_valid(self):
        base = {"kind": "scene", "key": "gym"}
        self.assertIsNone(tp._validate(dict(base, text="x" * tp.MIN_TEXT_LEN), KINDS))
        self.assertIsNone(tp._validate(dict(base, text="y" * tp.MAX_TEXT_LEN), KINDS))

    def test_text_one_under_minimum_is_rejected(self):
        base = {"kind": "scene", "key": "gym"}
        self.assertEqual(tp._validate(dict(base, text="x" * (tp.MIN_TEXT_LEN - 1)), KINDS),
                         "template text must be 20-1500 characters (got 19)")

    def test_clean_text_collapses_all_whitespace(self):
        self.assertEqual(tp._clean_text("  alpha\n\n  beta\tgamma \n"), "alpha beta gamma")

    def test_clean_text_removes_fence_and_folded_header(self):
        self.assertEqual(tp._clean_text("```\ngym: >\n  alpha beta\n```"), "alpha beta")


class StoreUsesParserTests(unittest.TestCase):
    def test_store_uses_parser_functions(self):
        import template_store as ts
        self.assertIs(ts.parse_blocks, tp.parse_blocks)
        self.assertIs(ts._validate, tp._validate)
        self.assertIs(ts._clean_text, tp._clean_text)
        self.assertEqual(tp.parse_blocks.__module__, "template_parser")


if __name__ == "__main__":
    unittest.main()
