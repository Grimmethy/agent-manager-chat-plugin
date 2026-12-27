'''Tests that Cletus's reply prompt carries today's date, weekday, time zone and business days, and that a clock failure gives no reply.
Run with: .venv/bin/python -m unittest test_cletus_reply_date'''
import test_000_sandbox_home  # noqa: F401 -- first: a temporary HOME
import asyncio
import datetime as dt
import types
import unittest
from unittest import mock

import cletus_calendar
import cletus_discord_config as cdc
import cletus_freeze_test_support
import cletus_guard_test_support
import cletus_reply as cr
import cletus_voice
import outgoing_filter

OWNER = '222'
FROZEN = dt.datetime(2026, 12, 17, 23, 58, tzinfo=dt.timezone.utc)  # Thursday, late evening UTC


def setUpModule():
    cletus_freeze_test_support.unfrozen_module()  # these tests are not about the freeze
    cletus_guard_test_support.hermetic_guard_module()
    for patch in (mock.patch.object(cletus_voice, 'load', lambda path='': (cletus_voice.DEFAULT_VOICE, False)),
                  mock.patch.object(outgoing_filter, 'check', return_value=types.SimpleNamespace(blocked=False))):
        patch.start()
        unittest.addModuleCleanup(patch.stop)


class Channel:
    id = 111
    name = 'clanker-ai-tech'
    parent_id = None

    def __init__(self):
        self.sent = []

    async def history(self, limit=None, before=None):
        for earlier in ():
            yield earlier

    async def send(self, text, **reply):
        self.sent.append(text)
        return types.SimpleNamespace(id=len(self.sent))


def owner_message(channel):
    return types.SimpleNamespace(id=1, content='when is the delivery', channel=channel, to_reference=lambda **k: 'ref',
                                 author=types.SimpleNamespace(id=int(OWNER), bot=False))


def model():
    calls = []

    def generate(prompt, num_predict=0):
        calls.append(prompt)
        return {'response': 'Tuesday, December 22.'}
    generate.calls = calls
    return generate


class ClockInReplyPromptTests(unittest.TestCase):
    def setUp(self):
        cdc.set_status('connected')

    def test_owner_prompt_carries_today_weekday_and_business_days(self):
        generate = model()
        with mock.patch.object(cletus_calendar, 'host_now', return_value=FROZEN):
            asyncio.run(cr.make_handler(OWNER, generate, lambda: 'Busy lanes: 0').reply(owner_message(Channel())))
        self.assertTrue(generate.calls, 'the model was never called')
        prompt = generate.calls[0]
        self.assertIn('Thursday, 2026-12-17', prompt)
        self.assertIn('+3 Tuesday 2026-12-22', prompt)

    def test_clock_failure_returns_none_and_logs_an_error(self):
        generate = model()
        with mock.patch.object(cletus_calendar, 'host_now', side_effect=RuntimeError('clock down')):
            with self.assertLogs('cletus_reply', 'ERROR'):
                result = asyncio.run(cr.make_handler(OWNER, generate, lambda: 'Busy lanes: 0').reply(owner_message(Channel())))
        self.assertIsNone(result)
        self.assertEqual(generate.calls, [], 'no model call may happen without the clock')


if __name__ == '__main__':
    unittest.main()
