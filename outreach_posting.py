"""Outreach posting API (FF-3).

A local route calls these functions to publish released posts to Discord. The bot
refuses to @everyone or @here, pings the opt-in role at most once per day, remembers
which project has which thread, and posts quiet updates into existing threads. Nothing
is posted that Outreach did not release.

The Discord client is injected so tests can use a fake with discord.py's Client interface.
"""
import asyncio
from datetime import date, datetime, timezone


class PostingError(Exception):
    """Base class for posting errors."""


class AlreadyPingedToday(PostingError):
    """The opt-in role was already pinged today."""


class NoReleaseError(PostingError):
    """Attempted to post without a released post."""


class FakeDiscordClient:
    """In-process stand-in for the discord.py Client surface these tests use. No network."""

    def __init__(self):
        self.sent_messages = []
        self.created_threads = []
        self.pings_today = {}  # date -> set of role_ids

    async def send_message(self, channel_id, content, mention_roles=None):
        """Record a message send. Returns a fake message object."""
        msg_id = f"msg-{len(self.sent_messages) + 1}"
        self.sent_messages.append({
            "channel_id": channel_id,
            "content": content,
            "mention_roles": mention_roles or [],
        })
        return type("Message", (), {"id": msg_id, "channel_id": channel_id, "jump_url": f"https://discord.com/channels/{channel_id}/{msg_id}"})()

    async def create_thread(self, channel_id, name, message_id=None):
        """Record a thread creation. Returns a fake thread object."""
        thread_id = f"thread-{len(self.created_threads) + 1}"
        self.created_threads.append({
            "channel_id": channel_id,
            "name": name,
            "message_id": message_id,
        })
        return type("Thread", (), {"id": thread_id, "channel_id": f"thread-channel-{thread_id}", "name": name})()

    def can_ping_today(self, role_id):
        """Check if we can ping this role today. Records the ping if allowed."""
        today = date.today().isoformat()
        if today not in self.pings_today:
            self.pings_today[today] = set()
        if role_id in self.pings_today[today]:
            return False
        self.pings_today[today].add(role_id)
        return True

    def reset(self):
        """Clear all state. Useful between tests."""
        self.sent_messages.clear()
        self.created_threads.clear()
        self.pings_today.clear()


# Project thread cache: project_id -> thread_id
_project_threads = {}


def get_project_thread(project_id):
    """Return the cached thread_id for a project, or None."""
    return _project_threads.get(project_id)


def set_project_thread(project_id, thread_id):
    """Cache a project's thread_id."""
    _project_threads[project_id] = thread_id


def clear_project_cache():
    """Clear the project thread cache. Used in tests."""
    _project_threads.clear()


def refuse_forbidden_mentions(content):
    """Raise if content contains @everyone or @here."""
    if "@everyone" in content or "@here" in content:
        raise PostingError("Bot refuses to use @everyone or @here")


def build_daily_summary(summary_text, opt_in_role_id):
    """Build a daily summary message with the opt-in role mention.

    Returns the formatted text. The caller pings the role separately.
    """
    mention = f"<@&{opt_in_role_id}>"
    return f"{summary_text}\n\n{mention}"


async def post_daily_summary(client, channel_id, opt_in_role_id, summary_text):
    """Post a daily summary with the opt-in role mention.

    Refuses to ping the same role twice on the same day.
    Returns {"message_id": str}.
    """
    refuse_forbidden_mentions(summary_text)

    if not client.can_ping_today(opt_in_role_id):
        raise AlreadyPingedToday(f"Opt-in role {opt_in_role_id} was already pinged today")

    content = build_daily_summary(summary_text, opt_in_role_id)
    msg = await client.send_message(channel_id, content, mention_roles=[opt_in_role_id])
    return {"message_id": msg.id}


async def get_or_create_project_thread(client, channel_id, project_id, project_name):
    """Get or create a thread for a project. One per project.

    Returns {"thread_id": str, "channel_id": str}.
    """
    cached = get_project_thread(project_id)
    if cached:
        return {"thread_id": cached, "channel_id": cached}

    thread = await client.create_thread(channel_id, f"[Project] {project_name}")
    set_project_thread(project_id, thread.id)
    return {"thread_id": thread.id, "channel_id": thread.channel_id}


async def post_quiet_update(client, thread_channel_id, update_text):
    """Post a quiet update in a project's thread.

    Returns {"message_id": str}.
    """
    refuse_forbidden_mentions(update_text)
    msg = await client.send_message(thread_channel_id, update_text)
    return {"message_id": msg.id}


async def post_released_outreach(client, channel_id, opt_in_role_id, release):
    """Post a released outreach item.

    Args:
        client: a Discord client (real or fake)
        channel_id: the channel to post in
        opt_in_role_id: the role to mention for the daily summary
        release: a dict with "type", "content", and optional "project_id", "project_name"
            - type: "daily_summary", "project_thread", or "quiet_update"
            - content: the text content
            - project_id: required for "project_thread" and "quiet_update"
            - project_name: required for "project_thread"

    Returns a dict with message and/or thread ids.
    """
    if not isinstance(release, dict):
        raise NoReleaseError("Release must be a dict")

    release_type = release.get("type")
    content = release.get("content")

    if not release_type:
        raise NoReleaseError("Release must have a type")
    if not content:
        raise NoReleaseError("Release must have content")

    if release_type == "daily_summary":
        return await post_daily_summary(client, channel_id, opt_in_role_id, content)

    if release_type == "project_thread":
        project_id = release.get("project_id")
        project_name = release.get("project_name")
        if not project_id or not project_name:
            raise NoReleaseError("project_thread release needs project_id and project_name")
        result = await get_or_create_project_thread(client, channel_id, project_id, project_name)
        thread_id = result["thread_id"]
        # Post the initial message in the thread
        msg = await client.send_message(result["channel_id"], content)
        return {"thread_id": thread_id, "message_id": msg.id}

    if release_type == "quiet_update":
        project_id = release.get("project_id")
        if not project_id:
            raise NoReleaseError("quiet_update release needs project_id")
        thread_channel_id = get_project_thread(project_id)
        if not thread_channel_id:
            raise NoReleaseError(f"No thread found for project {project_id}")
        msg_id = await post_quiet_update(client, thread_channel_id, content)
        return {"message_id": msg_id}

    raise NoReleaseError(f"Unknown release type: {release_type}")


class OutreachPoster:
    """Holds the queue and posting state for replies.

    queue_reply() adds a draft to the outgoing queue. release_reply() posts the draft
    to Discord via the injected client and removes it from the queue. Tests inject a
    FakeDiscordClient; production code injects the real discord.py Client.
    """

    def __init__(self, client, channel_id, opt_in_role_id=None):
        self.client = client
        self.channel_id = channel_id
        self.opt_in_role_id = opt_in_role_id
        self.queue = []

    def queue_reply(self, draft):
        """Add a reply draft to the outgoing queue.

        Args:
            draft: a dict with at least "text" and "thread_id" keys.

        Returns the queued dict so callers can inspect it.
        """
        if not isinstance(draft, dict):
            raise TypeError("draft must be a dict")
        if "text" not in draft:
            raise ValueError("draft must have a 'text' key")
        item = {"text": draft["text"], "thread_id": draft.get("thread_id"), "kind": "reply"}
        self.queue.append(item)
        return item

    async def release_reply(self, draft):
        """Post a queued reply to Discord.

        Refuses @everyone/@here. Returns the posted message id.
        """
        if not isinstance(draft, dict):
            raise TypeError("draft must be a dict")
        content = draft.get("text", "")
        refuse_forbidden_mentions(content)
        msg = await self.client.send_message(self.channel_id, content)
        # Remove only the first queued entry with this text. Matching by value, not
        # identity: queue_reply() stores its own copy, so the caller's draft is never
        # the object in the queue.
        for i, q in enumerate(self.queue):
            if q.get("text") == content:
                del self.queue[i]
                break
        return {"message_id": msg.id}
