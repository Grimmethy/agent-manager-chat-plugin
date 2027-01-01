"""Stream-level check that _filtered removes empty bold spans from what the client receives."""
import unittest

import test_000_sandbox_home  # noqa: F401
import cletus_model as cm


def _run(chunks):
    """Drive _filtered with a fake send that yields the given text chunks; return the emitted text."""
    def send(body):
        for c in chunks:
            yield {"message": {"content": c}, "done": False}
        yield {"message": {"content": ""}, "done": True}

    gen = cm._filtered(send, {})
    out = []
    try:
        while True:
            out.append(next(gen))
    except StopIteration:
        pass
    return "".join(out)


class EmptyBoldStreamTests(unittest.TestCase):
    def test_empty_bold_span_mid_stream_is_removed(self):
        self.assertEqual(_run(["Answer **** here"]), "Answer  here")

    def test_text_without_empty_bold_is_unchanged(self):
        self.assertEqual(_run(["**Title** body text"]), "**Title** body text")

    def test_empty_bold_span_held_until_finish_is_removed(self):
        self.assertEqual(_run(["Done ** ", "**"]), "Done ")


if __name__ == "__main__":
    unittest.main()
