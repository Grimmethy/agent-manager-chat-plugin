"""Choosing a profession for a chat: the list, what a profile sets, the saved and logged change, the persona on the next turns and the
two routes. Real profile files; a temporary session store and skills folder; no model, no network, no live service.

Run: .venv/bin/python -m unittest test_profession_select -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import app  # noqa: E402
import accounts  # noqa: E402
import chat_sessions  # noqa: E402
import claude_client  # noqa: E402
import handoff  # noqa: E402
import internal_api_client  # noqa: E402
import model_stats_client  # noqa: E402
import ollama_client  # noqa: E402
import profession_select  # noqa: E402
import test_no_live_service  # noqa: E402,F401  (any connection to the live dashboard fails the run)

PROFILES = Path(__file__).resolve().parent / "profiles"
LABELS = {"conversational": "Conversational", "operator": "Operator", "security": "Security", "developer": "Developer", "shopkeeper": "Shopkeeper"}
ALL_SKILLS = {"node-ops", "session-startup", "security-reviewer", "shopkeeper"}


def persona(name):
    return (PROFILES / (name + ".persona.txt")).read_text(encoding="utf-8")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.storage = self.tmp / "store"
        self.root = str(self.tmp)

    def new_chat(self, provider="local", model=None):
        return chat_sessions.start_new_conversation(self.storage, [self.root], provider=provider, model=model)

    def stored(self, sid):
        return chat_sessions.get_session(self.storage, sid)


class ListTest(Base):
    def test_the_list_is_the_static_file_with_colour_and_label(self):
        data = json.loads((PROFILES.parent / "static" / "professions.json").read_text())
        got = profession_select.read_options()
        self.assertIsNone(got["warning"])
        self.assertEqual(got["professions"], [{k: p[k] for k in ("id", "label", "colour")} for p in data["professions"]])

    def test_an_unreadable_list_gives_the_last_good_one_with_a_warning(self):
        with mock.patch.object(profession_select, "_last_good", []):
            good = profession_select.read_options()["professions"]
            bad = self.tmp / "p.json"
            bad.write_text("{not json")
            got = profession_select.read_options(bad)
            self.assertEqual(got["professions"], good)
            self.assertIn("last list that could be read", got["warning"])

    def test_an_unreadable_list_with_no_earlier_one_is_empty_and_says_so(self):
        with mock.patch.object(profession_select, "_last_good", []):
            got = profession_select.read_options(self.tmp / "missing.json")
        self.assertEqual(got["professions"], [])
        self.assertIn("no earlier list", got["warning"])


class ChooseTest(Base):
    def test_a_profile_sets_persona_provider_and_model(self):
        got = profession_select.choose("operator", skills=ALL_SKILLS)
        self.assertEqual(got, {"profession": "operator", "note": None, "persona": persona("operator"), "provider": "claude", "model": None, "fallbackProvider": "local"})

    def test_a_profession_without_a_profile_keeps_the_default_behaviour_and_says_so(self):
        got = profession_select.choose("developer", profiles_dir=self.tmp, skills=ALL_SKILLS)
        self.assertEqual((got["profession"], got["persona"], got["provider"]), ("developer", None, None))
        self.assertIn("no profile yet", got["note"])

    def test_a_missing_skill_starts_the_chat_as_conversational_with_a_note(self):
        got = profession_select.choose("operator", skills={"node-ops"})
        self.assertEqual(got["profession"], "conversational")
        self.assertEqual(got["persona"], persona("conversational"))
        self.assertEqual(got["provider"], "local")
        self.assertIn("session-startup", got["note"])

    def test_a_refused_profile_starts_the_chat_as_conversational_with_a_note(self):
        (self.tmp / "operator.json").write_text("{}")
        got = profession_select.choose("operator", profiles_dir=self.tmp, skills=ALL_SKILLS)
        self.assertEqual((got["profession"], got["persona"]), ("conversational", None))
        self.assertIn("refused", got["note"])

    def test_skills_are_md_files_and_skill_folders(self):
        (self.tmp / "a" / "folder-skill").mkdir(parents=True)
        (self.tmp / "a" / "folder-skill" / "SKILL.md").write_text("x")
        (self.tmp / "a" / "empty-folder").mkdir()
        (self.tmp / "a" / "file-skill.md").write_text("x")
        self.assertEqual(profession_select.available_skills([self.tmp / "a", self.tmp / "none"]), {"folder-skill", "file-skill"})


class SessionTest(Base):
    def choose(self, sid, name, skills=ALL_SKILLS):
        return chat_sessions.set_profession(self.storage, sid, profession_select.choose(name, skills=skills), LABELS)

    def test_a_new_chat_is_conversational_with_no_persona(self):
        chat = self.new_chat()
        self.assertEqual(chat["profession"], "conversational")
        self.assertNotIn("persona", chat)
        self.assertNotIn("persona in this chat", chat_sessions._local_system_prompt(chat))

    def test_a_reused_empty_chat_from_before_professions_gets_one(self):
        chat = self.new_chat()
        del chat["profession"]
        chat_sessions._write_session(self.storage, chat)
        again = self.new_chat()
        self.assertEqual(again["id"], chat["id"])
        self.assertEqual(self.stored(chat["id"])["profession"], "conversational")

    def test_a_change_is_saved_logged_and_shown_in_the_list(self):
        sid = self.new_chat()["id"]
        chat = self.stored(sid)
        chat["claudeSessionId"] = "cli-1"
        chat_sessions._write_session(self.storage, chat)
        self.choose(sid, "operator")
        chat = self.stored(sid)
        self.assertEqual(chat["profession"], "operator")
        self.assertIsNone(chat["claudeSessionId"])
        row = chat["transcript"][-1]
        self.assertEqual((row["marker"], row["role"], row["text"]), (True, "assistant", "Profession changed from Conversational to Operator."))
        self.assertEqual([r["profession"] for r in chat_sessions.list_sessions(self.storage)], ["operator"])

    def test_the_fallback_note_is_in_the_transcript_before_the_first_message(self):
        sid = self.new_chat()["id"]
        chat = self.choose(sid, "operator", skills=set())
        self.assertEqual(chat["profession"], "conversational")
        self.assertIn("does not exist", chat["transcript"][-1]["text"])

    def test_choosing_the_same_profession_again_adds_nothing(self):
        sid = self.new_chat()["id"]
        self.choose(sid, "operator")
        self.assertEqual(len(self.choose(sid, "operator")["transcript"]), 1)

    def test_an_ended_or_unknown_chat_is_not_changed(self):
        sid = self.new_chat()["id"]
        chat_sessions.end_session(self.storage, sid)
        self.assertIsNone(self.choose(sid, "operator"))
        self.assertIsNone(self.choose("chat-none", "operator"))
        self.assertEqual(self.stored(sid)["profession"], "conversational")

    def test_the_next_local_turn_carries_the_persona_and_not_the_change_row(self):
        sid = self.new_chat()["id"]
        self.choose(sid, "operator")
        messages = chat_sessions._build_local_messages(self.stored(sid), "hello")
        self.assertIn(persona("operator").strip(), messages[0]["content"])
        self.assertEqual([m["role"] for m in messages], ["system", "user"])

    def test_the_next_claude_turn_is_told_the_persona(self):
        sid = self.new_chat("claude", "sonnet")["id"]
        self.choose(sid, "operator")
        chat = self.stored(sid)
        chat["transcript"].append({"role": "user", "text": "hello"})
        seen = []

        def fake(prompt, **_kw):
            seen.append(prompt)
            return {"response": "ok", "model": "sonnet", "sessionId": "s"}

        with mock.patch.object(claude_client, "generate", side_effect=fake), \
                mock.patch.object(accounts, "load", return_value=[]), \
                mock.patch.object(accounts, "live_label", return_value=None), \
                mock.patch.object(model_stats_client, "record_call"):
            chat_sessions._send_claude(chat, "hello", self.storage)
        self.assertIn(persona("operator").strip(), seen[0])


class RouteTest(Base):
    def setUp(self):
        super().setUp()
        skills = self.tmp / "skills"
        skills.mkdir()
        for name in ALL_SKILLS:
            (skills / (name + ".md")).write_text("x")
        self.reserve = mock.MagicMock()
        for patcher in (mock.patch.object(app, "CHAT_STORAGE_DIR", self.storage),
                        mock.patch.object(app, "claude_defaults", return_value={"model": "sonnet", "effort": "high"}),
                        mock.patch.object(profession_select, "SKILL_DIRS", (skills,)),
                        mock.patch.object(handoff, "needs_summary", return_value=False),
                        mock.patch.object(internal_api_client, "reserve", self.reserve),
                        mock.patch.object(ollama_client, "MODEL", return_value="fake-model")):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = app.app.test_client()

    def patch(self, sid, body):
        return self.client.patch("/api/chat/%s/profession" % sid, json=body)

    def test_the_list_route(self):
        body = self.client.get("/api/chat/professions").get_json()
        self.assertTrue(body["ok"])
        self.assertEqual(len(body["professions"]), 13)

    def test_choosing_applies_the_profile_provider_with_the_claude_defaults(self):
        chat = self.new_chat()
        chat["reserved"] = True
        chat_sessions._write_session(self.storage, chat)
        resp = self.patch(chat["id"], {"profession": "operator"})
        self.assertEqual(resp.status_code, 200)
        got = resp.get_json()["session"]
        self.assertEqual((got["profession"], got["provider"], got["model"], got["effort"]), ("operator", "claude", "sonnet", "high"))
        self.assertFalse(got["reserved"])
        self.reserve.assert_called_once()
        self.assertEqual(len([r for r in got["transcript"] if r.get("marker")]), 2)
        back = self.patch(chat["id"], {"profession": "security"}).get_json()["session"]
        self.assertEqual((back["provider"], back["model"]), ("local", None))

    def test_choosing_the_profession_the_chat_has_leaves_a_swapped_provider_alone(self):
        sid = self.new_chat()["id"]
        self.patch(sid, {"profession": "operator"})
        chat_sessions.swap_session(self.storage, sid, "local", None)
        got = self.patch(sid, {"profession": "operator"}).get_json()["session"]
        self.assertEqual(got["provider"], "local")

    def test_a_profile_with_no_provider_leaves_the_chat_provider(self):
        sid = self.new_chat("claude", "opus")["id"]
        got = self.patch(sid, {"profession": "shopkeeper"}).get_json()["session"]
        self.assertEqual((got["profession"], got["provider"], got["model"]), ("shopkeeper", "claude", "opus"))

    def test_refusals(self):
        sid = self.new_chat()["id"]
        for body in ({}, {"profession": "nobody"}, {"profession": ["operator"]}, {"profession": "property-forager"}):
            self.assertEqual(self.patch(sid, body).status_code, 400, body)
        self.assertEqual(self.patch("chat-none", {"profession": "operator"}).status_code, 404)
        with mock.patch.object(chat_sessions, "_busy_sessions", {sid}):
            self.assertEqual(self.patch(sid, {"profession": "operator"}).status_code, 409)
        self.assertEqual(self.stored(sid)["profession"], "conversational")
        chat_sessions.end_session(self.storage, sid)
        self.assertEqual(self.patch(sid, {"profession": "operator"}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
