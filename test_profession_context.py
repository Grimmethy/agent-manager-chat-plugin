"""The chosen profession's startingPages reaching a turn (profession_context.py and chat_sessions.py). A fake wikilink command and
temporary profiles; a temporary session store; the model calls are stand-ins; no real wiki, no network, no live service.

Run: .venv/bin/python -m unittest test_profession_context -v
"""
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import accounts  # noqa: E402
import chat_sessions  # noqa: E402
import claude_client  # noqa: E402
import local_tool_client  # noqa: E402
import model_stats_client  # noqa: E402
import ollama_client  # noqa: E402
import profession_context  # noqa: E402
import profession_select  # noqa: E402
import wikilink_resolver  # noqa: E402
import test_no_live_service  # noqa: E402,F401  (any connection to the live dashboard fails the run)

# Behaves like the command for resolve: pages.json beside it says what each name is; each call is appended to calls.jsonl.
FAKE = '''#!%s
import json, sys
from pathlib import Path
here = Path(__file__).parent
args = sys.argv[1:]
with open(here / "calls.jsonl", "a") as f:
    f.write(json.dumps(args) + "\\n")
page = json.loads((here / "pages.json").read_text()).get(args[-1])
if page is None:
    print(json.dumps({"ok": False, "error": "unknown-slug"}))
    sys.exit(1)
reader = args[args.index("--reader") + 1]
answer = {"ok": True, "title": page["title"], "restricted": page["trust"] != "open" and reader != "owner"}
if "--no-text" not in args and "text" in page:
    answer["text"] = page["text"]  # handed out even for a closed page, to show the caller does not keep it
print(json.dumps(answer))
''' % sys.executable

PAGES = {
    "skill/one": {"title": "Page One", "trust": "closed", "text": "SECRET-BODY-ONE"},
    "skill/open": {"title": "Open Page", "trust": "open", "text": "OPEN-BODY"},
    "Bare Title": {"title": "Bare Title", "trust": "open", "text": "BARE-BODY"},
    "skill/notext": {"title": "No Text", "trust": "open"},
}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.storage = self.dir / "store"
        command = self.dir / "fake-wikilink"
        command.write_text(FAKE)
        command.chmod(command.stat().st_mode | stat.S_IXUSR)
        self.pages(PAGES)
        roots = "".join('%s = "%s"\n' % (k, self.dir) for k in ("skill", "ff", "mem", "doc", "vault"))
        config = self.dir / "wikilink.toml"
        config.write_text('[wikilink]\ncommand = "%s"\nregistry = "%s"\n[wikilink.roots]\n%s' % (command, self.dir / "reg", roots))
        for patcher in (mock.patch.dict(os.environ, {"CHAT_WIKILINK_CONFIG": str(config)}),
                        mock.patch.object(profession_select, "PROFILES_DIR", self.dir),
                        mock.patch.object(model_stats_client, "record_call"),
                        mock.patch.object(ollama_client, "MODEL", return_value="fake-model"),
                        mock.patch.object(accounts, "load", return_value=[]),
                        mock.patch.object(accounts, "live_label", return_value=None)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def pages(self, pages):
        (self.dir / "pages.json").write_text(json.dumps(pages))

    def calls(self):
        path = self.dir / "calls.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def profile(self, name, pages, sharing="closed", sources=()):
        (self.dir / (name + ".persona.txt")).write_text("persona of " + name)
        data = {"name": name, "persona": name + ".persona.txt", "tools": [], "sources": list(sources), "sharing": sharing,
                "allowedUrls": [], "approval": {"start": "owner-starts", "send": "brief-approved-until-95"}, "startingPages": pages}
        (self.dir / (name + ".json")).write_text(json.dumps(data))

    def chat(self, profession, provider="local"):
        sid = chat_sessions.start_new_conversation(self.storage, [str(self.dir)], provider=provider, model=None)["id"]
        if profession:
            chat_sessions.set_profession(self.storage, sid, profession_select.choose(profession, skills=set()), {})
        return sid

    def stored(self, sid):
        return chat_sessions.get_session(self.storage, sid)

    def notes(self, sid):
        return [r["text"] for r in self.stored(sid)["transcript"] if r.get("marker") and r["text"].startswith("Not loaded")]


class LoadTest(Base):
    def test_a_chat_with_no_chosen_profession_loads_nothing(self):
        self.profile("conversational", ["skill/open"])
        sid = self.chat(None)
        self.assertEqual(profession_context.load(self.stored(sid)), ("", None))
        self.assertEqual(self.calls(), [])

    def test_slugs_and_titles_are_loaded_as_the_owner_when_nothing_leaves_the_chat(self):
        self.profile("developer", ["skill/one", "Bare Title"])
        text, note = profession_context.load(self.stored(self.chat("developer")))
        self.assertIsNone(note)
        self.assertIn("### Page One [skill/one]\n\nSECRET-BODY-ONE", text)
        self.assertIn("### Bare Title [Bare Title]\n\nBARE-BODY", text)
        for call in self.calls():
            self.assertNotIn("--no-text", call)
            self.assertEqual(call[call.index("--reader") + 1], "owner")

    def test_a_profile_that_shares_gets_open_pages_only_and_names_the_closed_one(self):
        self.profile("marketing", ["skill/one", "skill/open"], sharing="public-only")
        text, note = profession_context.load(self.stored(self.chat("marketing")))
        self.assertNotIn("SECRET-BODY-ONE", text)
        self.assertIn("OPEN-BODY", text)
        self.assertEqual(note, "Not loaded for the marketing profession: skill/one (closed to this chat).")
        self.assertTrue(text.endswith(note))
        self.assertEqual({c[c.index("--reader") + 1] for c in self.calls()}, {"none"})

    def test_a_missing_page_a_page_without_text_and_a_source_are_all_named(self):
        self.profile("developer", ["No such page", "skill/notext", "skill/open"], sources=["brain-dump"])
        text, note = profession_context.load(self.stored(self.chat("developer")))
        self.assertIn("No such page (no page for this slug)", note)
        self.assertIn("skill/notext (wikilink unavailable: the answer has no text)", note)
        self.assertIn("source brain-dump (the chat has no loader for it)", note)
        self.assertIn("OPEN-BODY", text)

    def test_no_wikilink_setup_names_every_page(self):
        self.profile("developer", ["skill/open", "skill/one"])
        sid = self.chat("developer")
        with mock.patch.dict(os.environ, {"CHAT_WIKILINK_CONFIG": str(self.dir / "none.toml")}):
            text, note = profession_context.load(self.stored(sid))
        self.assertIn("skill/open (wikilink unavailable", note)
        self.assertIn("skill/one (wikilink unavailable", note)
        self.assertEqual(text, note)

    def test_a_profile_refused_after_it_was_chosen_is_named(self):
        self.profile("developer", ["skill/open"])
        sid = self.chat("developer")
        (self.dir / "developer.json").write_text("{}")
        text, note = profession_context.load(self.stored(sid))
        self.assertIn("the profile was refused", note)
        self.assertNotIn("OPEN-BODY", text)


class ClosedTextTest(Base):
    def test_a_closed_page_s_text_is_never_kept(self):
        texts = {}
        resolve = wikilink_resolver.resolver_for_chat("open", texts=texts)
        self.assertEqual(resolve("skill/one").row, "Page One (closed)")
        self.assertEqual(resolve("skill/open"), "Open Page")
        self.assertEqual(texts, {"skill/open": "OPEN-BODY"})


class TurnTest(Base):
    def local_turn(self, sid, message="hello"):
        seen = []

        def fake(messages=None, **_kw):
            seen.append(messages)
            yield {"type": "chunk", "text": "An answer that is long enough to stand."}
            yield {"type": "final", "response": "An answer that is long enough to stand."}

        with mock.patch.object(local_tool_client, "stream_plan_with_tools", side_effect=fake):
            list(chat_sessions.stream_message(self.storage, sid, message))
        return seen[0]

    def claude_turn(self, sid):
        seen = []

        def fake(prompt, **_kw):
            seen.append(prompt)
            return {"response": "An answer.", "model": "sonnet", "sessionId": "cli-1"}

        with mock.patch.object(claude_client, "generate", side_effect=fake):
            list(chat_sessions.stream_message(self.storage, sid, "hello"))
        return seen[0]

    def test_a_local_turn_sends_the_pages_and_stores_only_the_note_once(self):
        self.profile("developer", ["skill/one", "No such page"])
        sid = self.chat("developer")
        for _ in range(2):
            messages = self.local_turn(sid)
            system = messages[0]["content"]
            self.assertIn("SECRET-BODY-ONE", system)
            self.assertIn("No such page (no page for this slug)", system)
            self.assertLess(system.index("persona of developer"), system.index("SECRET-BODY-ONE"))
            self.assertLess(system.index("SECRET-BODY-ONE"), system.index("Edits are off for this chat"))
            self.assertNotIn("Not loaded", "".join(m["content"] for m in messages[1:]))
        self.assertEqual(len(self.notes(sid)), 1)
        self.assertNotIn("SECRET-BODY-ONE", json.dumps(self.stored(sid)))
        rows = [r["text"] for r in self.stored(sid)["transcript"]]
        self.assertEqual(rows.index(self.notes(sid)[0]) + 1, rows.index("hello"))

    def test_the_note_returns_after_a_load_that_worked(self):
        self.profile("developer", ["skill/open"])
        sid = self.chat("developer")
        for pages, expected in (({}, 1), (PAGES, 1), ({}, 2)):
            self.pages(pages)
            self.local_turn(sid)
            self.assertEqual(len(self.notes(sid)), expected)

    def test_a_claude_session_gets_the_pages_on_its_first_turn_only(self):
        self.profile("developer", ["skill/one", "No such page"])
        sid = self.chat("developer", provider="claude")
        self.assertIn("SECRET-BODY-ONE", self.claude_turn(sid))
        asked = len(self.calls())
        self.assertNotIn("SECRET-BODY-ONE", self.claude_turn(sid))
        self.assertEqual(len(self.calls()), asked)
        self.assertEqual(len(self.notes(sid)), 1)
        self.assertNotIn("SECRET-BODY-ONE", json.dumps(self.stored(sid)))


if __name__ == "__main__":
    unittest.main()
