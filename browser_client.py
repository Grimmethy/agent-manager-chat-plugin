"""Browser client interface for Cletus relay.

Abstracts the browser service interaction. Two implementations:
- Real: calls the browser service job API (when FF-2 exists)
- Stub: for testing without the browser service

The browser service is not yet available (waits on FF-2), so we build against
an injected client interface. Tests provide a stub.
"""


class BrowserClient:
    """Interface for browser service interactions.

    Subclasses or inject implementations. The real implementation will call
    the browser service job API when FF-2 exists.
    """

    def __init__(self, config=None):
        self.config = config or {}

    async def type_into_chat(self, text):
        """Type text into the Araya chat page.

        Returns:
            dict with 'success' (bool) and optional 'text' (str)
        """
        raise NotImplementedError("Subclasses must implement type_into_chat")

    async def wait_for_reply(self, timeout_ms=30000):
        """Wait for Araya's reply to complete.

        Returns:
            dict with 'reply' (str) and 'completed' (bool)
        """
        raise NotImplementedError("Subclasses must implement wait_for_reply")

    async def get_chat_content(self):
        """Read the current chat page content.

        Returns:
            str with the chat content
        """
        raise NotImplementedError("Subclasses must implement get_chat_content")

    async def take_screenshot(self):
        """Capture a screenshot of the chat page.

        Returns:
            str with the screenshot path, or None if not available
        """
        raise NotImplementedError("Subclasses must implement take_screenshot")


class StubBrowserClient(BrowserClient):
    """Stub implementation for testing.

    Provides deterministic responses without a real browser.
    """

    def __init__(self, config=None, reply_text="Stub reply", chat_content="Stub content"):
        super().__init__(config)
        self.reply_text = reply_text
        self.chat_content = chat_content
        self.screenshot_path = None
        self.type_calls = []
        self.wait_calls = []

    async def type_into_chat(self, text):
        self.type_calls.append(text)
        return {"success": True, "text": text}

    async def wait_for_reply(self, timeout_ms=30000):
        self.wait_calls.append(timeout_ms)
        return {"reply": self.reply_text, "completed": True}

    async def get_chat_content(self):
        return self.chat_content

    async def take_screenshot(self):
        if self.screenshot_path:
            return self.screenshot_path
        return None
