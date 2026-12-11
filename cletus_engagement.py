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

    def submit_idea(self, person, content, thread, project=None):
        """Submit an idea to the brain-dump intake.

        Args:
            person: Discord display name (required).
            content: The idea content (required, non-empty).
            thread: The thread or channel ID where the idea was posted.
            project: Optional project ID for categorization.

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
            "source": "discord",
            "person": str(person),
            "thread": str(thread),
            "project": str(project) if project else None,
            "content": str(content).strip(),
            "type": "idea",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        self.intake_queue.append(entry)
        return entry


def format_idea_for_intake(person, content, thread, project=None):
    """Format an idea for the brain-dump intake.

    This is a convenience function for the common case. For more control,
    use BrainDumpIntake.submit_idea() directly.

    Returns:
        The formatted brain-dump entry dict.
    """
    intake = BrainDumpIntake()
    return intake.submit_idea(person, content, thread, project)


def record_engagement_event(tracker, event_type, person, thread, content=None, reaction=None, project=None):
    """Record an engagement event through a tracker.

    This is a convenience function for the common case. For more control,
    use EngagementTracker.record() directly.

    Returns:
        The event dict.
    """
    return tracker.record(event_type, person, thread, content, reaction, project)
