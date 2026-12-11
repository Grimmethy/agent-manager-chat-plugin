"""Opt-in role button (FF-4 of the Cletus community feature).

A persistent message with a single button is posted to the clankers channel.
When a member clicks it, the bot adds the opt-in role if they do not have it,
or removes it if they do. Each toggle is recorded as an engagement event
('role_sign_up' or 'role_leave') and forwarded to an Outreach queue.

The Discord client is injected so tests can use a fake with discord.py's
Client interface. No network.
"""
from datetime import datetime, timezone


class RoleButtonError(Exception):
    """Base class for role button errors."""


class EngagementTracker:
    """Records engagement events and forwards them to an outreach queue.

    Events are dicts with member_id, role_id, event_type, and timestamp.
    The tracker is a thin recorder; the actual send to Outreach is owned by
    the caller (or the outreach queue it is wired into).
    """

    VALID_EVENT_TYPES = ("role_sign_up", "role_leave")

    def __init__(self, outreach_queue=None):
        self.events = []
        self.outreach_queue = outreach_queue if outreach_queue is not None else []

    def record(self, member_id, role_id, event_type):
        """Record one engagement event. Returns the event dict."""
        if event_type not in self.VALID_EVENT_TYPES:
            raise ValueError(f"Unknown event_type: {event_type!r}; must be one of {self.VALID_EVENT_TYPES}")
        event = {
            "member_id": str(member_id),
            "role_id": str(role_id),
            "event_type": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        self.events.append(event)
        self.outreach_queue.append(event)
        return event


class RoleButton:
    """Manages a persistent opt-in role button message.

    Posts a single message with one button into the configured channel.
    Clicking the button toggles the opt-in role for the clicking member and
    records the change as an engagement event. The button label reflects the
    member's current state.

    Args:
        client: a Discord client (real or fake) with send_message, add_role,
            remove_role, and update_message_components.
        channel_id: the channel to post the button in.
        role_id: the opt-in role ID to toggle.
        engagement_tracker: an EngagementTracker, or None for a no-op tracker.
    """

    BUTTON_CUSTOM_ID = "sgc_opt_in_role_toggle"
    BUTTON_LABEL_ADD = "Add Ping Role"
    BUTTON_LABEL_REMOVE = "Remove Ping Role"
    BUTTON_STYLE_PRIMARY = 1
    BUTTON_STYLE_SECONDARY = 2

    def __init__(self, client, channel_id, role_id, engagement_tracker=None):
        self.client = client
        self.channel_id = str(channel_id)
        self.role_id = str(role_id)
        self.tracker = engagement_tracker if engagement_tracker is not None else EngagementTracker()
        self.message_id = None
        self._has_role = {}  # member_id -> bool

    def _make_button(self, has_role):
        """Build the button spec for the current state."""
        label = self.BUTTON_LABEL_REMOVE if has_role else self.BUTTON_LABEL_ADD
        style = self.BUTTON_STYLE_SECONDARY if has_role else self.BUTTON_STYLE_PRIMARY
        return {
            "type": 1,  # ActionRow
            "components": [{
                "type": 2,  # Button
                "custom_id": self.BUTTON_CUSTOM_ID,
                "label": label,
                "style": style,
            }]
        }

    def _make_content(self, has_role):
        """Build the message content for the current state."""
        if has_role:
            return (
                "🔔 **Opt-in ping role**\n\n"
                "You are currently subscribed. Press the button below to unsubscribe.\n"
            )
        return (
            "🔔 **Opt-in ping role**\n\n"
            "You are not currently subscribed. Press the button below to subscribe.\n"
        )

    async def post_message(self):
        """Post the persistent button message. Returns the message ID."""
        content = self._make_content(False)
        components = [self._make_button(False)]
        msg = await self.client.send_message(self.channel_id, content, components=components)
        self.message_id = getattr(msg, "id", None)
        return self.message_id

    async def handle_click(self, member_id, has_role):
        """Handle a button click from a member.

        Toggles the opt-in role and records the engagement event. Only the
        opt-in role is touched; no other roles are modified.

        Returns {"toggled": True, "had_role": bool, "event_type": str}.
        """
        member_id = str(member_id)
        if has_role:
            await self.client.remove_role(member_id, self.role_id)
            event_type = "role_leave"
        else:
            await self.client.add_role(member_id, self.role_id)
            event_type = "role_sign_up"
        self._has_role[member_id] = not has_role
        self.tracker.record(member_id, self.role_id, event_type)
        return {"toggled": True, "had_role": has_role, "event_type": event_type}

    def button_label_for(self, has_role):
        """Return the button label for the given state."""
        return self.BUTTON_LABEL_REMOVE if has_role else self.BUTTON_LABEL_ADD

    def get_member_state(self, member_id):
        """Return whether a member currently has the role (None if unknown)."""
        return self._has_role.get(str(member_id))
