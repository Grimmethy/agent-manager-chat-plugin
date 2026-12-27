"""Member engagement events (FF-5 of the Cletus community feature).

Three flows for member activity in the clankers channel and its threads:

1. Ideas from member messages become brain-dump entries through the
   agent-manager brain-dump intake. Tagged with source=discord, person
   (Discord display name only), thread, and project. Nothing a member
   says files a task or triggers an action.

2. Replies, reactions, and thread joins are written as engagement events
   to Outreach's engagement inbox folder. Outreach watches the folder.

3. All member messages are untrusted (rule C4). Content is treated as
   user input and never executed or used to modify state directly.

The Discord client is injected so tests can use a fake with discord.py's
Client interface. No network.
"""
from datetime import datetime, timezone
import re


class EngagementError(Exception):
    """Base class for engagement errors."""


class IdeaSubmissionError(EngagementError):
    """Failed to submit an idea to the brain-dump intake."""


class EngagementTracker:
    """Records member engagement events and forwards them to Outreach.

    Event types: 'idea', 'reply', 'reaction', 'thread_join'.
    All events are tagged with source='discord', person (display name),
    thread, and optionally project.

    The tracker is a thin recorder; the actual send to Outreach is owned
    by the caller (or the outreach queue it is wired into).
    """

    VALID_EVENT_TYPES = ("idea", "reply", "reaction", "thread_join")

    def __init__(self, outreach_queue=None):
        self.events = []
        self.outreach_queue = outreach_queue if outreach_queue is not None else []

    def record(self, event_type, person, thread, content=None, reaction=None, project=None):
        """Record one engagement event. Returns the event dict."""
        if event_type not in self.VALID_EVENT_TYPES:
            raise ValueError(
                f"Unknown event_type: {event_type!r}; must be one of {self.VALID_EVENT_TYPES}"
            )
        if not person:
            raise ValueError("person (display name) is required")
        if not thread:
            raise ValueError("thread is required")

        event = {
            "source": "discord",
            "person": str(person),
            "thread": str(thread),
            "event_type": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        if content is not None:
            event["content"] = str(content)
        if reaction is not None:
            event["reaction"] = str(reaction)
        if project is not None:
            event["project"] = str(project)

        self.events.append(event)
        self.outreach_queue.append(event)
        return event


class BrainDumpIntake:
    """Handles submitting ideas to the brain-dump intake.

    Ideas are tagged and sent to the intake. The intake processes them
    into brain-dump entries. Nothing a member says files a task or
    triggers an action.
    """

    def __init__(self, intake_queue=None):
        self.intake_queue = intake_queue if intake_queue is not None else []

    def submit_idea(self, person, content, thread, project=None, source="discord"):
        """Submit an idea to the brain-dump intake.

        Args:
            person: Discord display name (required).
            content: The idea content (required, non-empty).
            thread: The thread or channel ID where the idea was posted.
            project: Optional project ID for categorization.
            source: Source tag for the entry (default: 'discord').

        Returns:
            The formatted brain-dump entry dict.

        Raises:
            IdeaSubmissionError: If content is empty or missing.
        """
        if not person:
            raise IdeaSubmissionError("person (display name) is required")
        if not content or not str(content).strip():
            raise IdeaSubmissionError("idea content cannot be empty")
        if not thread:
            raise IdeaSubmissionError("thread is required")

        entry = {
            "source": source,
            "person": str(person),
            "thread": str(thread),
            "project": str(project) if project else None,
            "content": str(content).strip(),
            "type": "idea",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        self.intake_queue.append(entry)
        return entry


# Single in-process owner of the default brain-dump intake queue, so entries
# submitted through format_idea_for_intake persist for the process lifetime.
_SHARED_BRAIN_DUMP_INTAKE = BrainDumpIntake()


def format_idea_for_intake(person, content, thread, project=None, intake=None):
    """Format an idea for the brain-dump intake.

    This is a convenience function for the common case. For more control,
    use BrainDumpIntake.submit_idea() directly.

    Args:
        intake: Optional BrainDumpIntake to submit to. Defaults to the shared
            module-level intake, so entries persist for the process lifetime.

    Returns:
        The formatted brain-dump entry dict.
    """
    intake = intake if intake is not None else _SHARED_BRAIN_DUMP_INTAKE
    return intake.submit_idea(person, content, thread, project)


def record_engagement_event(tracker, event_type, person, thread, content=None, reaction=None, project=None):
    """Record an engagement event through a tracker.

    This is a convenience function for the common case. For more control,
    use EngagementTracker.record() directly.

    Returns:
        The event dict.
    """
    return tracker.record(event_type, person, thread, content, reaction, project)


class ArayaIdeaExtractor:
    """Extracts improvement ideas from Araya's replies.

    This class processes Araya's replies and extracts concrete improvement
    ideas. Each idea is tagged with metadata (conversation_id, topic, project)
    and written to the brain-dump intake with source='cletus-araya'.

    The extractor uses heuristic pattern matching to identify improvement
    ideas in the reply text. It does not use an LLM or external model.

    Attributes:
        brain_dump_intake: BrainDumpIntake instance for writing entries.
    """

    # Heuristic patterns for identifying improvement ideas
    IMPROVEMENT_PATTERNS = [
        r'(?i)\b(should|could|might|must)\s+\w',
        r'(?i)\b(suggest|recommend|propose)\b',
        r'(?i)\b(it would be better to|a better approach would|i think you should|i recommend|you could try)\b',
        r'(?i)\b(fix|resolve|address|handle|solve)\s+(?:this|the|a|an|some)\s+(?:issue|bug|problem|error|defect)\b',
        r'(?i)\b(need|needs|require|requires)\s+(?:to|for|of|a|an|the)\s+\w',
    ]

    def __init__(self, brain_dump_intake=None):
        """Initialize the extractor.

        Args:
            brain_dump_intake: BrainDumpIntake instance. If None, creates a new one.
        """
        self.brain_dump_intake = brain_dump_intake if brain_dump_intake is not None else BrainDumpIntake()

    def extract_ideas(self, reply_text, conversation_id, topic, project=None):
        """Extract improvement ideas from a reply.

        Args:
            reply_text: The reply text to analyze.
            conversation_id: The conversation ID.
            topic: The conversation topic.
            project: Optional project ID.

        Returns:
            A list of dicts, each with:
                - 'idea': The extracted idea text.
                - 'metadata': Dict with conversation_id, topic, project, source.
        """
        if not reply_text or not str(reply_text).strip():
            return []

        reply_text = str(reply_text).strip()
        ideas = []

        # Split into sentences
        sentences = self._split_into_sentences(reply_text)

        for sentence in sentences:
            idea, is_idea = self._is_improvement_idea(sentence)
            if is_idea:
                metadata = {
                    'conversation_id': conversation_id,
                    'topic': topic,
                    'project': project,
                    'source': 'cletus-araya',
                }
                ideas.append({
                    'idea': idea,
                    'metadata': metadata,
                })

        return ideas

    def _split_into_sentences(self, text):
        """Split text into sentences.

        Args:
            text: The text to split.

        Returns:
            A list of sentences.
        """
        # Simple sentence splitting: split on '.!? ' and clean up
        sentences = re.split(r'(?<=[.!?])\s+', text)
        return [s.strip() for s in sentences if s.strip()]

    def _is_improvement_idea(self, sentence):
        """Check if a sentence is an improvement idea.

        Args:
            sentence: The sentence to check.

        Returns:
            A tuple of (idea_text, is_idea).
        """
        for pattern in self.IMPROVEMENT_PATTERNS:
            match = re.search(pattern, sentence)
            if match:
                return sentence.strip(), True
        return None, False

    def write_ideas_to_brain_dump(self, reply_text, conversation_id, topic, project=None):
        """Extract ideas from a reply and write them to the brain-dump intake.

        Args:
            reply_text: The reply text to analyze.
            conversation_id: The conversation ID.
            topic: The conversation topic.
            project: Optional project ID.

        Returns:
            A list of written entries (may be empty).
        """
        ideas = self.extract_ideas(reply_text, conversation_id, topic, project)
        written_entries = []

        for idea_data in ideas:
            try:
                entry = self.brain_dump_intake.submit_idea(
                    person='araya',
                    content=idea_data['idea'],
                    thread=idea_data['metadata']['conversation_id'],
                    project=idea_data['metadata'].get('project'),
                    source='cletus-araya',
                )
                written_entries.append(entry)
            except Exception as e:
                # Log error and continue (don't block the conversation)
                import logging
                logging.warning(f"Failed to write idea to brain-dump: {e}")

        return written_entries
