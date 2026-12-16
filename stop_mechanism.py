"""Stop mechanism for Cletus relay conversations.

Signal-based stop mechanism that allows the owner to end a conversation at
any time. Used by the relay service to check for stop signals between turns.
"""


class StopMechanism:
    """Signal-based stop mechanism.

    Attributes:
        stopped: bool indicating if stop has been signaled
        reason: str explaining why the conversation was stopped
        listeners: list of callbacks to invoke when stop is signaled
    """

    def __init__(self):
        self.stopped = False
        self.reason = None
        self.listeners = []

    def stop(self, reason="Owner requested stop"):
        """Signal that the conversation should stop.

        Args:
            reason: str explaining why the conversation was stopped
        """
        self.stopped = True
        self.reason = reason
        for listener in self.listeners:
            try:
                listener(reason)
            except Exception:
                pass  # Don't let listener errors break the stop

    def is_stopped(self):
        """Check if stop has been signaled.

        Returns:
            bool: True if stop has been signaled
        """
        return self.stopped

    def get_reason(self):
        """Get the reason for stopping.

        Returns:
            str or None: the stop reason, or None if not stopped
        """
        return self.reason

    def on_stop(self, listener):
        """Register a callback for when stop is signaled.

        Args:
            listener: callable that takes a reason string
        """
        self.listeners.append(listener)

    def reset(self):
        """Reset the stop mechanism (for tests)."""
        self.stopped = False
        self.reason = None
        self.listeners = []
