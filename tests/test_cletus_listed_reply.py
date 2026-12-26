import asyncio
import unittest
from types import SimpleNamespace
from unittest import mock

import test_000_sandbox_home  # noqa: F401  (must run before any Cletus import)
import cletus_reply

BOT = '999'
OWNER = '500'
MEMBER = '111'
OTHER = '222'
CHANNEL = 'c1'
LISTED = {CHANNEL: [MEMBER]}


def msg(author_id, channel_id=CHANNEL, mentions=(), reference=None, bot=False, text='hi there'):
    message = SimpleNamespace(
        id=1,
        author=SimpleNamespace(id=author_id, bot=bot),
        channel=SimpleNamespace(id=channel_id, parent_id=None),
        mentions=[SimpleNamespace(id=m) for m in mentions],
        reference=reference,
        content=text,
        webhook_id=None,
    )
    return message


def reply_to(author_id):
    return SimpleNamespace(resolved=SimpleNamespace(author=SimpleNamespace(id=author_id)), cached_message=None)


class ListedReplyTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        patches = [
            mock.patch.object(cletus_reply.cletus_snapshot, 'message_text', mock.AsyncMock(side_effect=lambda m: m.content)),
            mock.patch.object(cletus_reply.cletus_snapshot, 'attachments', mock.AsyncMock(return_value=[])),
            mock.patch.object(cletus_reply.cletus_snapshot, 'attachment_notice', mock.AsyncMock(return_value='')),
            mock.patch.object(cletus_reply.cletus_history, 'read', mock.AsyncMock(return_value='')),
            mock.patch.object(cletus_reply.cdc, 'set_status'),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        self.answer_member = mock.patch.object(cletus_reply.cletus_member, 'answer_member', return_value=None).start()
        self.addCleanup(mock.patch.stopall)

    async def run_reply(self, message, listed):
        return await cletus_reply.answer_member_message(
            message, OWNER, BOT, mock.Mock(), '', None, None, None, 'persona', 1000, None, listed=listed)

    async def test_listed_member_plain_message_is_answered(self):
        handled = await self.run_reply(msg(MEMBER), LISTED)
        self.assertTrue(handled)
        self.answer_member.assert_called_once()

    async def test_unlisted_member_plain_message_is_not_answered(self):
        await self.run_reply(msg(OTHER), LISTED)
        self.answer_member.assert_not_called()

    async def test_listed_member_wrong_channel_is_not_answered(self):
        await self.run_reply(msg(MEMBER, channel_id='c2'), LISTED)
        self.answer_member.assert_not_called()

    async def test_listed_member_aimed_at_another_person_is_not_answered(self):
        await self.run_reply(msg(MEMBER, mentions=[OTHER]), LISTED)
        self.answer_member.assert_not_called()

    async def test_listed_member_replying_to_another_person_is_not_answered(self):
        await self.run_reply(msg(MEMBER, reference=reply_to(OTHER)), LISTED)
        self.answer_member.assert_not_called()

    async def test_listed_bot_author_is_not_answered(self):
        await self.run_reply(msg(MEMBER, bot=True), LISTED)
        self.answer_member.assert_not_called()

    async def test_missing_table_keeps_today_behaviour(self):
        await self.run_reply(msg(MEMBER), {})
        self.answer_member.assert_not_called()

    async def test_owner_message_is_not_taken_by_the_member_path(self):
        handled = await self.run_reply(msg(OWNER), LISTED)
        self.assertFalse(handled)
        self.answer_member.assert_not_called()


if __name__ == '__main__':
    unittest.main()
