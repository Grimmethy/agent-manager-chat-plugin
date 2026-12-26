"""Tests for member engagement events (FF-5). Run with: python -m pytest test_cletus_engagement.py

The Discord gateway is always stubbed in tests (a fake client with discord.py's Client interface),
no network.
"""
import socket
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import cletus_engagement as ce


class NoNetworkTestCase(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(socket, "socket", side_effect=RuntimeError("network use in test"))
        patcher.start()
        self.addCleanup(patcher.stop)


class FakeDiscordClient:
    """In-process stand-in for the discord.py Client surface these tests use. No network."""

    def __init__(self):
        self.sent_messages = []
        self.reactions_added = []
        self.threads_joined = []

    async def send_message(self, channel_id, content, components=None):
        msg_id = f"msg-{len(self.sent_messages) + 1}"
        self.sent_messages.append({"channel_id": channel_id, "content": content})
        return type("Message", (), {"id": msg_id})()

    async def add_reaction(self, message_id, emoji):
        self.reactions_added.append((message_id, emoji))

    async def join_thread(self, thread_id):
        self.threads_joined.append(thread_id)


class EngagementTrackerTests(NoNetworkTestCase):
    def test_record_appends_to_events_and_queue(self):
        queue = []
        tracker = ce.EngagementTracker(outreach_queue=queue)
        event = tracker.record("idea", "Alice", "thread-1", content="Let's add dark mode")
        self.assertEqual(len(tracker.events), 1)
        self.assertEqual(len(queue), 1)
        self.assertEqual(event["source"], "discord")
        self.assertEqual(event["person"], "Alice")
        self.assertEqual(event["thread"], "thread-1")
        self.assertEqual(event["event_type"], "idea")
        self.assertEqual(event["content"], "Let's add dark mode")
        self.assertIn("timestamp", event)

    def test_record_idea_with_project(self):
        tracker = ce.EngagementTracker()
        event = tracker.record("idea", "Bob", "thread-2", content="Feature X", project="proj-1")
        self.assertEqual(event["project"], "proj-1")

    def test_record_reply_event(self):
        tracker = ce.EngagementTracker()
        event = tracker.record("reply", "Carol", "thread-3", content="I agree")
        self.assertEqual(event["event_type"], "reply")

    def test_record_reaction_event(self):
        tracker = ce.EngagementTracker()
        event = tracker.record("reaction", "Dave", "thread-4", reaction="👍")
        self.assertEqual(event["event_type"], "reaction")
        self.assertEqual(event["reaction"], "👍")

    def test_record_thread_join_event(self):
        tracker = ce.EngagementTracker()
        event = tracker.record("thread_join", "Eve", "thread-5")
        self.assertEqual(event["event_type"], "thread_join")

    def test_invalid_event_type_is_refused(self):
        tracker = ce.EngagementTracker()
        with self.assertRaises(ValueError):
            tracker.record("bogus", "Alice", "thread-1")

    def test_missing_person_is_refused(self):
        tracker = ce.EngagementTracker()
        with self.assertRaises(ValueError):
            tracker.record("idea", "", "thread-1", content="test")

    def test_missing_thread_is_refused(self):
        tracker = ce.EngagementTracker()
        with self.assertRaises(ValueError):
            tracker.record("idea", "Alice", "")

    def test_default_queue_is_empty_list(self):
        tracker = ce.EngagementTracker()
        tracker.record("idea", "Alice", "thread-1", content="test")
        self.assertEqual(len(tracker.events), 1)

    def test_refused_event_leaves_events_and_queue_empty(self):
        queue = []
        tracker = ce.EngagementTracker(outreach_queue=queue)
        with self.assertRaises(ValueError):
            tracker.record("bogus", "Alice", "thread-1")
        self.assertEqual(tracker.events, [])
        self.assertEqual(queue, [])

    def test_default_queues_are_not_shared(self):
        first = ce.EngagementTracker()
        second = ce.EngagementTracker()
        first.record("idea", "Alice", "thread-1", content="test")
        self.assertEqual(second.events, [])
        self.assertEqual(second.outreach_queue, [])

    def test_events_accumulate_in_order(self):
        tracker = ce.EngagementTracker()
        tracker.record("idea", "Alice", "thread-1", content="first")
        tracker.record("reply", "Bob", "thread-1", content="second")
        self.assertEqual(len(tracker.events), 2)
        self.assertEqual([e["content"] for e in tracker.events], ["first", "second"])

    def test_timestamp_is_nonempty_string(self):
        tracker = ce.EngagementTracker()
        event = tracker.record("thread_join", "Eve", "thread-5")
        self.assertIsInstance(event["timestamp"], str)
        self.assertTrue(event["timestamp"])

    def test_person_is_stringified(self):
        tracker = ce.EngagementTracker()
        event = tracker.record("idea", 123, "thread-1", content="test")
        self.assertEqual(event["person"], "123")

    def test_thread_is_stringified(self):
        tracker = ce.EngagementTracker()
        event = tracker.record("idea", "Alice", 456, content="test")
        self.assertEqual(event["thread"], "456")

    def test_content_is_stringified(self):
        tracker = ce.EngagementTracker()
        event = tracker.record("idea", "Alice", "thread-1", content=999)
        self.assertEqual(event["content"], "999")

    def test_reaction_is_stringified(self):
        tracker = ce.EngagementTracker()
        event = tracker.record("reaction", "Alice", "thread-1", reaction=1)
        self.assertEqual(event["reaction"], "1")

    def test_project_is_stringified(self):
        tracker = ce.EngagementTracker()
        event = tracker.record("idea", "Alice", "thread-1", content="test", project=789)
        self.assertEqual(event["project"], "789")

    def test_content_not_included_when_none(self):
        tracker = ce.EngagementTracker()
        event = tracker.record("thread_join", "Alice", "thread-1")
        self.assertNotIn("content", event)

    def test_reaction_not_included_when_none(self):
        tracker = ce.EngagementTracker()
        event = tracker.record("reply", "Alice", "thread-1", content="hi")
        self.assertNotIn("reaction", event)

    def test_project_not_included_when_none(self):
        tracker = ce.EngagementTracker()
        event = tracker.record("reply", "Alice", "thread-1", content="hi")
        self.assertNotIn("project", event)


class BrainDumpIntakeTests(NoNetworkTestCase):
    def test_submit_idea_appends_to_intake_queue(self):
        queue = []
        intake = ce.BrainDumpIntake(intake_queue=queue)
        entry = intake.submit_idea("Alice", "Let's add dark mode", "thread-1")
        self.assertEqual(len(queue), 1)
        self.assertEqual(entry["source"], "discord")
        self.assertEqual(entry["person"], "Alice")
        self.assertEqual(entry["thread"], "thread-1")
        self.assertEqual(entry["content"], "Let's add dark mode")
        self.assertEqual(entry["type"], "idea")
        self.assertIn("timestamp", entry)

    def test_submit_idea_with_project(self):
        intake = ce.BrainDumpIntake()
        entry = intake.submit_idea("Bob", "Feature X", "thread-2", project="proj-1")
        self.assertEqual(entry["project"], "proj-1")

    def test_submit_idea_without_project(self):
        intake = ce.BrainDumpIntake()
        entry = intake.submit_idea("Carol", "Feature Y", "thread-3")
        self.assertIsNone(entry["project"])

    def test_empty_content_is_refused(self):
        intake = ce.BrainDumpIntake()
        with self.assertRaises(ce.IdeaSubmissionError):
            intake.submit_idea("Alice", "", "thread-1")

    def test_whitespace_only_content_is_refused(self):
        intake = ce.BrainDumpIntake()
        with self.assertRaises(ce.IdeaSubmissionError):
            intake.submit_idea("Alice", "   ", "thread-1")

    def test_missing_person_is_refused(self):
        intake = ce.BrainDumpIntake()
        with self.assertRaises(ce.IdeaSubmissionError):
            intake.submit_idea("", "test", "thread-1")

    def test_missing_thread_is_refused(self):
        intake = ce.BrainDumpIntake()
        with self.assertRaises(ce.IdeaSubmissionError):
            intake.submit_idea("Alice", "test", "")

    def test_content_is_stripped(self):
        intake = ce.BrainDumpIntake()
        entry = intake.submit_idea("Alice", "  hello  ", "thread-1")
        self.assertEqual(entry["content"], "hello")

    def test_person_is_stringified(self):
        intake = ce.BrainDumpIntake()
        entry = intake.submit_idea(123, "test", "thread-1")
        self.assertEqual(entry["person"], "123")

    def test_thread_is_stringified(self):
        intake = ce.BrainDumpIntake()
        entry = intake.submit_idea("Alice", "test", 456)
        self.assertEqual(entry["thread"], "456")

    def test_default_queue_is_empty_list(self):
        intake = ce.BrainDumpIntake()
        intake.submit_idea("Alice", "test", "thread-1")
        self.assertEqual(len(intake.intake_queue), 1)


class FormatIdeaForIntakeTests(NoNetworkTestCase):
    def test_format_idea_convenience_function(self):
        entry = ce.format_idea_for_intake("Alice", "Idea", "thread-1")
        self.assertEqual(entry["source"], "discord")
        self.assertEqual(entry["person"], "Alice")
        self.assertEqual(entry["content"], "Idea")

    def test_format_idea_with_project(self):
        entry = ce.format_idea_for_intake("Bob", "Idea", "thread-2", project="proj-1")
        self.assertEqual(entry["project"], "proj-1")

    def setUp(self):
        super().setUp()
        ce._SHARED_BRAIN_DUMP_INTAKE.intake_queue.clear()

    def test_default_calls_share_one_queue(self):
        ce.format_idea_for_intake("Alice", "First", "thread-1")
        ce.format_idea_for_intake("Bob", "Second", "thread-2")
        queue = ce._SHARED_BRAIN_DUMP_INTAKE.intake_queue
        self.assertEqual(len(queue), 2)
        self.assertEqual([e["content"] for e in queue], ["First", "Second"])

    def test_explicit_intake_does_not_touch_shared_queue(self):
        own_queue = []
        ce.format_idea_for_intake("Carol", "Mine", "thread-3", intake=ce.BrainDumpIntake(own_queue))
        self.assertEqual(len(own_queue), 1)
        self.assertEqual(own_queue[0]["person"], "Carol")
        self.assertEqual(len(ce._SHARED_BRAIN_DUMP_INTAKE.intake_queue), 0)


class RecordEngagementEventTests(NoNetworkTestCase):
    def test_record_engagement_event_convenience_function(self):
        tracker = ce.EngagementTracker()
        event = ce.record_engagement_event(tracker, "reply", "Alice", "thread-1", content="hi")
        self.assertEqual(event["event_type"], "reply")
        self.assertEqual(len(tracker.events), 1)


class MemberMessageUntrustedTests(NoNetworkTestCase):
    """Verify that member messages are treated as untrusted (rule C4)."""

    def test_idea_content_is_not_executed(self):
        """Ideas are stored as strings, not executed."""
        intake = ce.BrainDumpIntake()
        entry = intake.submit_idea("Alice", "__import__('os').system('echo hacked')", "thread-1")
        self.assertEqual(entry["content"], "__import__('os').system('echo hacked')")
        # The content is just stored, not executed

    def test_reply_content_is_not_executed(self):
        """Replies are stored as strings, not executed."""
        tracker = ce.EngagementTracker()
        event = tracker.record("reply", "Bob", "thread-1", content="print('hacked')")
        self.assertEqual(event["content"], "print('hacked')")
        # The content is just stored, not executed

    def test_person_is_display_name_only(self):
        """Person field is the Discord display name, not ID or username."""
        tracker = ce.EngagementTracker()
        event = tracker.record("idea", "Alice Smith", "thread-1", content="test")
        self.assertEqual(event["person"], "Alice Smith")
        # Not a Discord ID, not a username


class EngagementEventIntegrationTests(NoNetworkTestCase):
    """Test the full flow: track events, verify they go to the outreach queue."""

    def setUp(self):
        self.outreach_queue = []
        self.tracker = ce.EngagementTracker(outreach_queue=self.outreach_queue)

    def test_idea_then_reply_then_reaction(self):
        self.tracker.record("idea", "Alice", "thread-1", content="Idea")
        self.tracker.record("reply", "Bob", "thread-1", content="Reply")
        self.tracker.record("reaction", "Carol", "thread-1", reaction="👍")
        self.assertEqual(len(self.outreach_queue), 3)
        self.assertEqual(self.outreach_queue[0]["event_type"], "idea")
        self.assertEqual(self.outreach_queue[1]["event_type"], "reply")
        self.assertEqual(self.outreach_queue[2]["event_type"], "reaction")

    def test_idea_goes_to_both_tracker_and_outreach(self):
        self.tracker.record("idea", "Alice", "thread-1", content="Idea")
        self.assertEqual(len(self.tracker.events), 1)
        self.assertEqual(len(self.outreach_queue), 1)
        self.assertEqual(self.tracker.events[0], self.outreach_queue[0])

    def test_idea_with_project_goes_to_outreach(self):
        self.tracker.record("idea", "Bob", "thread-2", content="Feature", project="proj-1")
        event = self.outreach_queue[0]
        self.assertEqual(event["project"], "proj-1")


class ArayaIdeaExtractorTests(NoNetworkTestCase):
    """Tests for ArayaIdeaExtractor (FF-4)."""

    def test_extract_ideas_two_ideas(self):
        """A reply with two improvement ideas extracts two ideas."""
        extractor = ce.ArayaIdeaExtractor()
        reply = "You should add input validation. Also, you could improve the error handling."
        ideas = extractor.extract_ideas(reply, "conv-1", "topic-1")
        self.assertEqual(len(ideas), 2)
        self.assertEqual(ideas[0]["metadata"]["source"], "cletus-araya")
        self.assertEqual(ideas[1]["metadata"]["source"], "cletus-araya")

    def test_extract_ideas_no_ideas(self):
        """A reply with no improvement ideas extracts none."""
        extractor = ce.ArayaIdeaExtractor()
        reply = "I agree with that approach."
        ideas = extractor.extract_ideas(reply, "conv-1", "topic-1")
        self.assertEqual(len(ideas), 0)

    def test_write_ideas_two_entries(self):
        """A reply with two ideas writes two brain-dump entries."""
        intake_queue = []
        extractor = ce.ArayaIdeaExtractor(brain_dump_intake=ce.BrainDumpIntake(intake_queue=intake_queue))
        reply = "You should add input validation. Also, you could improve the error handling."
        entries = extractor.write_ideas_to_brain_dump(reply, "conv-1", "topic-1", project="proj-1")
        self.assertEqual(len(entries), 2)
        self.assertEqual(len(intake_queue), 2)
        self.assertEqual(entries[0]["source"], "cletus-araya")
        self.assertEqual(entries[1]["source"], "cletus-araya")
        self.assertEqual(entries[0]["person"], "araya")
        self.assertEqual(entries[0]["thread"], "conv-1")
        self.assertEqual(entries[0]["project"], "proj-1")

    def test_write_ideas_no_entries(self):
        """A reply with no ideas writes no brain-dump entries."""
        intake_queue = []
        extractor = ce.ArayaIdeaExtractor(brain_dump_intake=ce.BrainDumpIntake(intake_queue=intake_queue))
        reply = "I agree with that approach."
        entries = extractor.write_ideas_to_brain_dump(reply, "conv-1", "topic-1")
        self.assertEqual(len(entries), 0)
        self.assertEqual(len(intake_queue), 0)

    def test_extract_ideas_empty_reply(self):
        """An empty reply extracts no ideas."""
        extractor = ce.ArayaIdeaExtractor()
        ideas = extractor.extract_ideas("", "conv-1", "topic-1")
        self.assertEqual(len(ideas), 0)

    def test_extract_ideas_none_reply(self):
        """A None reply extracts no ideas."""
        extractor = ce.ArayaIdeaExtractor()
        ideas = extractor.extract_ideas(None, "conv-1", "topic-1")
        self.assertEqual(len(ideas), 0)

    def test_extract_ideas_metadata_includes_conversation_id(self):
        """Extracted ideas include the conversation ID in metadata."""
        extractor = ce.ArayaIdeaExtractor()
        reply = "You should add input validation."
        ideas = extractor.extract_ideas(reply, "conv-123", "topic-1")
        self.assertEqual(len(ideas), 1)
        self.assertEqual(ideas[0]["metadata"]["conversation_id"], "conv-123")

    def test_extract_ideas_metadata_includes_topic(self):
        """Extracted ideas include the topic in metadata."""
        extractor = ce.ArayaIdeaExtractor()
        reply = "You should add input validation."
        ideas = extractor.extract_ideas(reply, "conv-1", "my-topic")
        self.assertEqual(len(ideas), 1)
        self.assertEqual(ideas[0]["metadata"]["topic"], "my-topic")

    def test_extract_ideas_metadata_includes_project(self):
        """Extracted ideas include the project in metadata."""
        extractor = ce.ArayaIdeaExtractor()
        reply = "You should add input validation."
        ideas = extractor.extract_ideas(reply, "conv-1", "topic-1", project="proj-456")
        self.assertEqual(len(ideas), 1)
        self.assertEqual(ideas[0]["metadata"]["project"], "proj-456")

    def test_extract_ideas_metadata_project_none_when_not_provided(self):
        """Extracted ideas have project=None when not provided."""
        extractor = ce.ArayaIdeaExtractor()
        reply = "You should add input validation."
        ideas = extractor.extract_ideas(reply, "conv-1", "topic-1")
        self.assertEqual(len(ideas), 1)
        self.assertIsNone(ideas[0]["metadata"]["project"])


if __name__ == "__main__":
    unittest.main()
