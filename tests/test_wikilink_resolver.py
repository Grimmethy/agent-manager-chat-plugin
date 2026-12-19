"""Tests for wikilink_resolver with a fake wikilink command (a script in a temporary folder; no real wiki is read).

Run: python -m unittest tests.test_wikilink_resolver
"""
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import context_panel as cp  # noqa: E402
import wikilink_resolver as wr  # noqa: E402

# Behaves like the command: pages.json beside it says what each slug is; every call's arguments are appended to calls.jsonl.
FAKE = '''#!%s
import json, sys
from pathlib import Path
here = Path(__file__).parent
args = sys.argv[1:]
with open(here / "calls.jsonl", "a") as f:
    f.write(json.dumps(args) + "\\n")
slug = args[-1]
page = json.loads((here / "pages.json").read_text()).get(slug)
if page is None:
    print(json.dumps({"ok": False, "error": "unknown-slug"}))
    sys.exit(1)
if "raw" in page:
    sys.stdout.write(page["raw"])
    sys.exit(page["exit"])
reader = args[args.index("--reader") + 1]
may = {"open": ("none", "invited", "owner"), "invite": ("invited", "owner"), "closed": ("owner",)}[page["trust"]]
answer = {"ok": True, "title": page["title"], "restricted": reader not in may}
print(json.dumps(answer))
''' % sys.executable

PAGES = {
    "doc/open": {"title": "Open Page", "trust": "open"},
    "doc/invite": {"title": "Invite Page", "trust": "invite"},
    "doc/closed": {"title": "Secret Plan", "trust": "closed"},
    "doc/exit2": {"raw": '{"ok":false,"error":"registry-invalid"}', "exit": 2},
    "doc/garbage": {"raw": "not json", "exit": 0},
    "doc/list": {"raw": "[1]", "exit": 0},
    "doc/crash": {"raw": '{"ok":true,"title":"T","restricted":false}', "exit": 3},
    "doc/noflag": {"raw": '{"ok":true,"title":"T"}', "exit": 0},
    "doc/notitle": {"raw": '{"ok":true,"restricted":false}', "exit": 0},
    "doc/notok": {"raw": '{"ok":false,"title":"T","restricted":false}', "exit": 0},
    "doc/exit1junk": {"raw": "boom", "exit": 1},
    "doc/exit1odd": {"raw": "{}", "exit": 1},
    "mem/open": {"title": "Note", "trust": "open"},
    "doc/gone": {"raw": '{"ok":false,"error":"page-missing"}', "exit": 1},
    "vault/noroot": {"raw": '{"ok":false,"error":"no-root-for-kind","kind":"vault"}', "exit": 2},
}


KINDS = ("skill", "ff", "mem", "doc", "vault")


def size_fn(slug):
    return 10


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.command = self.dir / "fake-wikilink"
        self.config = self.dir / "wikilink.toml"
        self.install()
        (self.dir / "pages.json").write_text(json.dumps(PAGES))
        self.write_config()
        wr._down_since.clear()

    def install(self):
        self.command.write_text(FAKE)
        self.command.chmod(self.command.stat().st_mode | stat.S_IXUSR)

    def write_config(self, text=None):
        if text is None:
            text = "[wikilink]\ncommand = %s\nregistry = %s\n\n[wikilink.roots]\n" % (json.dumps(str(self.command)), json.dumps(str(self.dir / "registry.txt")))
            text += "".join("%s = %s\n" % (kind, json.dumps(str(self.dir / kind))) for kind in KINDS)
        self.config.write_text(text)

    def row(self, slug, access="open"):
        return cp.build_row(slug, wr.resolver_for_chat(access, str(self.config)), size_fn)

    def calls(self):
        return [json.loads(line) for line in (self.dir / "calls.jsonl").read_text().splitlines()]


class ReaderTest(Base):
    def test_each_chat_access_asks_as_its_reader_with_the_configured_registry_and_folders(self):
        for access, reader in (("open", "none"), ("invited", "invited"), ("owner", "owner")):
            self.row("doc/open", access)
            roots = [word for kind in KINDS for word in ("--root", "%s=%s" % (kind, self.dir / kind))]
            self.assertEqual(self.calls()[-1], ["--registry", str(self.dir / "registry.txt"), *roots, "--no-text", "--reader", reader, "resolve", "doc/open"])

    def test_an_unknown_access_is_refused_and_nothing_is_asked(self):
        for access in ("none", "Owner", "", None):
            with self.assertRaises(ValueError):
                wr.resolver_for_chat(access, str(self.config))
        self.assertFalse((self.dir / "calls.jsonl").exists())


class RowTest(Base):
    def test_a_page_the_reader_may_see_shows_its_title_and_size(self):
        row = self.row("doc/open")
        self.assertEqual((row["title"], row["size"], row["closed"], row["unresolved"], row["since"]), ("Open Page", 10, False, False, None))
        self.assertEqual(self.row("doc/closed", "owner")["title"], "Secret Plan")

    def test_a_page_the_reader_may_not_see_shows_only_title_and_closed(self):
        for slug, access, title in (("doc/closed", "open", "Secret Plan"), ("doc/closed", "invited", "Secret Plan"), ("doc/invite", "open", "Invite Page")):
            row = self.row(slug, access)
            self.assertEqual(row, {"slug": slug, "title": title + " (closed)", "size": None, "unresolved": False, "source": "context",
                                   "reason": None, "closed": True, "since": None})
        self.assertFalse(self.row("doc/invite", "invited")["closed"])

    def test_an_unknown_slug_is_not_found_and_not_a_failure_of_the_command(self):
        row = self.row("doc/nothing")
        self.assertEqual((row["title"], row["unresolved"], row["reason"], row["since"]), ("not found", True, "no page for this slug", None))

    def test_a_dangling_link_is_not_found(self):
        for slug in ("doc/gone", "vault/unregistered"):
            row = self.row(slug)
            self.assertEqual((row["title"], row["unresolved"], row["reason"], row["since"]), ("not found", True, "no page for this slug", None))

    def test_a_posted_link_is_resolved_through_the_command(self):
        out = cp.add_links_from_message([], "see [[doc/closed|the plan]]", wr.resolver_for_chat("open", str(self.config)), size_fn)
        self.assertEqual([(r["title"], r["closed"], r["source"]) for r in out["rows"]], [("Secret Plan (closed)", True, "posted link")])


class UnavailableTest(Base):
    def assert_unavailable(self, row, slug):
        self.assertEqual((row["title"], row["unresolved"], row["size"], row["closed"]), ("[[%s]]" % slug, True, None, False))
        self.assertTrue(row["reason"].startswith("wikilink unavailable: "), row["reason"])
        self.assertRegex(row["since"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00$")

    def test_exit_2_and_answers_that_cannot_be_trusted_show_the_plain_link(self):
        for slug in ("doc/exit2", "doc/garbage", "doc/list", "doc/crash", "doc/noflag", "doc/notitle", "doc/notok", "doc/exit1junk", "doc/exit1odd"):
            self.assert_unavailable(self.row(slug), slug)
        self.assert_unavailable(self.row("vault/noroot"), "vault/noroot")
        self.assertIn("exit 2 registry-invalid", self.row("doc/exit2")["reason"])

    def test_a_missing_command_shows_the_plain_link_and_works_again_when_it_is_back(self):
        self.command.unlink()
        self.assert_unavailable(self.row("doc/open"), "doc/open")
        self.install()
        row = self.row("doc/open")
        self.assertEqual((row["title"], row["since"]), ("Open Page", None))

    def test_since_stays_at_the_first_failure_of_that_kind_until_it_answers_again(self):
        first, later = "2000-01-01T00:00:00+00:00", "doc/exit2"
        self.row(later)
        key = (str(self.config), "doc")
        wr._down_since[key] = first
        self.assertEqual(self.row(later)["since"], first)
        self.row("mem/open")
        self.assertEqual(self.row(later)["since"], first)
        self.row("doc/open")
        self.assertNotEqual(self.row(later)["since"], first)

    def test_a_missing_or_incomplete_config_shows_the_plain_link(self):
        good = self.config.read_text()
        for kind in KINDS:
            self.write_config("".join(line for line in good.splitlines(True) if not line.startswith(kind + " = ")))
            row = self.row("doc/open")
            self.assert_unavailable(row, "doc/open")
            self.assertEqual(row["reason"], "wikilink unavailable: the config file has no folder for: %s" % kind)
        for text in ("not = [toml", "", "wikilink = 3\n", good.replace("command =", "other ="), good.replace("registry =", "other ="),
                     good.replace("[wikilink.roots]", "[elsewhere]"), good.replace('doc = "', 'doc = 3 # "')):
            self.write_config(text)
            self.assert_unavailable(self.row("doc/open"), "doc/open")
        self.config.unlink()
        self.assert_unavailable(self.row("doc/open"), "doc/open")
        self.assertFalse((self.dir / "calls.jsonl").exists())

    def test_the_config_file_is_named_by_the_environment_when_none_is_passed(self):
        with mock.patch.dict(os.environ, {"CHAT_WIKILINK_CONFIG": str(self.config)}):
            self.assertEqual(cp.build_row("doc/open", wr.resolver_for_chat("open"), size_fn)["title"], "Open Page")


if __name__ == "__main__":
    unittest.main()
