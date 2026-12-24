"""Relay service for Cletus-Araya conversations through the browser.

Orchestrates the conversation flow:
1. Owner approves brief
2. Cletus generates message
3. Message is filtered
4. Browser types message into Araya chat
5. Wait for Araya reply
6. Read reply as untrusted data
7. Append to transcript
8. Check for stop signal
9. Repeat

Built against an injected browser client (stub for tests, real for production).
"""

import asyncio
import logging
from datetime import datetime, timezone

import browser_client
import approval_flow as _approval_flow_module
import stop_mechanism
import cletus_transcripts

_log = logging.getLogger(__name__)


class RelayService:
    """Orchestrates a Cletus-Araya conversation through the browser.

    Attributes:
        browser: BrowserClient instance (stub or real)
        profile: Cletus profile dict
        conversation_id: unique ID for this conversation
        stop_signal: StopMechanism for owner-initiated stop
        approval_flow: ApprovalFlow for brief approval
        transcript_thread_id: thread ID for transcript storage
    """

    def __init__(self, browser=None, profile=None, conversation_id=None,
                 stop_signal=None, approval_flow=None):
        self.browser = browser or browser_client.StubBrowserClient()
        self.profile = profile or {"id": "default"}
        self.conversation_id = conversation_id or f"conv-{datetime.now(timezone.utc).isoformat()}"
        self.stop_signal = stop_signal or stop_mechanism.StopMechanism()
        self._approval_flow = approval_flow or _approval_flow_module.ApprovalFlow()
        self.transcript_thread_id = f"cletus-araya-{self.conversation_id}"
        self._transcript_events = []

    @property
    def approval_flow(self):
        """The approval flow instance (for external access)."""
        return self._approval_flow

    @approval_flow.setter
    def approval_flow(self, value):
        self._approval_flow = value

    def _alert(self, text):
        """Log a transcript write failure. Never raises."""
        _log.warning("%s", text)

    def _file_failure(self, thread_id, exc):
        """Log one transcript write failure with its thread id and exception text only."""
        _log.error("transcript write failed for thread %s: %s", thread_id, exc)

    def _append_transcript(self, thread_id, event):
        """Append an event without letting a disk error crash the relay. Returns the status."""
        return cletus_transcripts.safe_append_event(thread_id, event, self._alert, self._file_failure)

    async def start_conversation(self, brief):
        """Start a conversation with owner approval of the brief.

        Args:
            brief: dict with 'topic' and 'scope' for the conversation

        Returns:
            dict: approved brief if successful, None if rejected

        Raises:
            ValueError: if brief is missing required fields
        """
        if "topic" not in brief or "scope" not in brief:
            raise ValueError("Brief must have 'topic' and 'scope'")

        # Check if we can auto-approve
        if self.approval_flow.should_auto_approve():
            return brief

        # Manual approval required
        approved_brief = await self.approval_flow.approve_brief(brief, owner_approved=True)
        if approved_brief is None:
            return None

        # Append brief to transcript
        self._append_transcript(
            self.transcript_thread_id,
            {
                "direction": "out",
                "content": f"Conversation started with brief: {approved_brief['topic']}",
                "user": "owner",
                "brief": approved_brief,
            }
        )

        return approved_brief

    async def relay_message(self, message):
        """Send one message through the relay.

        1. Filter message (placeholder - filter would be applied here)
        2. Type into Araya chat
        3. Wait for reply
        4. Read reply as untrusted data
        5. Append to transcript
        6. Check for stop signal

        Args:
            message: str message to send to Araya

        Returns:
            dict with 'cletus_message', 'araya_reply', 'transcript_events'
        """
        # Filter the message (placeholder - would apply sharing rules)
        filtered_message = message  # In production, apply filter here

        # Type into Araya chat
        type_result = await self.browser.type_into_chat(filtered_message)
        if not type_result.get("success"):
            raise RuntimeError(f"Failed to type into chat: {type_result}")

        # Take screenshot of the typed message
        screenshot_path = await self.browser.take_screenshot()

        # Wait for Araya reply
        reply_result = await self.browser.wait_for_reply()
        araya_reply = reply_result.get("reply", "")

        # Append cletus message to transcript
        cletus_event = {
            "direction": "out",
            "content": filtered_message,
            "user": "cletus",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        if screenshot_path:
            cletus_event["screenshot"] = screenshot_path

        # Append araya reply to transcript (UNTRUSTED DATA - never executed)
        araya_event = {
            "direction": "in",
            "content": araya_reply,
            "user": "araya",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "untrusted": True,
        }

        # Append both to transcript
        self._append_transcript(self.transcript_thread_id, cletus_event)
        self._append_transcript(self.transcript_thread_id, araya_event)

        self._transcript_events.extend([cletus_event, araya_event])

        # Check for stop signal
        if self.stop_signal.is_stopped():
            self._append_transcript(
                self.transcript_thread_id,
                {
                    "direction": "out",
                    "content": f"Conversation stopped: {self.stop_signal.get_reason()}",
                    "user": "owner",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            )

        return {
            "cletus_message": filtered_message,
            "araya_reply": araya_reply,
            "transcript_events": [cletus_event, araya_event],
        }

    async def stop(self, reason="Owner requested stop"):
        """Stop the conversation.

        Args:
            reason: str explaining why the conversation was stopped
        """
        self.stop_signal.stop(reason)
        # Append stop event to transcript
        cletus_transcripts.append_event(
            self.transcript_thread_id,
            {
                "direction": "out",
                "content": f"Conversation stopped: {reason}",
                "user": "owner",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )

    async def run(self, brief, max_turns=None):
        """Run a conversation: approve brief, then loop relay messages.

        Args:
            brief: dict with 'topic' and 'scope'
            max_turns: optional int limit on turns (for tests)

        Returns:
            list of relay results, one per turn
        """
        # Start conversation
        approved_brief = await self.start_conversation(brief)
        if approved_brief is None:
            return []

        results = []
        turn = 0
        while not self.stop_signal.is_stopped():
            if max_turns is not None and turn >= max_turns:
                break

            # Generate a message (in production, would use Cletus profile + model)
            # For now, use the brief topic as a simple message
            message = f"Message about {brief['topic']} - turn {turn + 1}"

            result = await self.relay_message(message)
            results.append(result)
            turn += 1

        # Append stop event if conversation was stopped
        if self.stop_signal.is_stopped():
            cletus_transcripts.append_event(
                self.transcript_thread_id,
                {
                    "direction": "out",
                    "content": f"Conversation stopped: {self.stop_signal.get_reason()}",
                    "user": "owner",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            )

        return results
