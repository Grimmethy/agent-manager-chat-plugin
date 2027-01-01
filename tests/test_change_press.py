import types
import unittest
from unittest import mock

import test_000_sandbox_home  # noqa: F401
import cletus_asks
import discord_gateway

PRESSED = 'ask1:c:0123456789abcdef:0123456789abcdef'


def _interaction(user_id, guild_id):
    response = types.SimpleNamespace(
        send_message=mock.AsyncMock(), send_modal=mock.AsyncMock(), defer=mock.AsyncMock())
    return types.SimpleNamespace(user=types.SimpleNamespace(id=user_id), guild_id=guild_id, response=response)


def _gateway():
    return types.SimpleNamespace(owner_user_id='7')


class FakeTextInput:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


class FakeModal:
    def __init__(self, title, custom_id):
        self.title, self.custom_id, self.items = title, custom_id, []

    def add_item(self, item):
        self.items.append(item)


FAKE_DISCORD = types.SimpleNamespace(
    ui=types.SimpleNamespace(Modal=FakeModal, TextInput=FakeTextInput),
    TextStyle=types.SimpleNamespace(paragraph='paragraph'))


class ChangePressTests(unittest.TestCase):
    def test_a_change_press_in_a_server_channel_is_refused_and_decides_nothing(self):
        interaction = _interaction(7, guild_id=5)
        ask = {'id': '0123456789abcdef', 'digest': '0123456789abcdef', 'text': 'present text'}
        with mock.patch.dict('sys.modules', {'discord': FAKE_DISCORD}), \
                mock.patch.object(cletus_asks, '_latest', return_value={'0123456789abcdef': ask}), \
                mock.patch.object(cletus_asks, 'digest', return_value='0123456789abcdef'), \
                mock.patch.object(cletus_asks, 'words', return_value='present text'), \
                mock.patch.object(cletus_asks, 'press') as press:
            asyncio_run(discord_gateway.CletusGateway._change_press(_gateway(), interaction, PRESSED))
        press.assert_not_called()
        interaction.response.send_modal.assert_not_awaited()
        interaction.response.defer.assert_not_awaited()
        interaction.response.send_message.assert_awaited_once()
        self.assertTrue(interaction.response.send_message.call_args.kwargs.get('ephemeral'))

    def test_a_change_press_by_another_user_is_refused_and_decides_nothing(self):
        interaction = _interaction(8, guild_id=None)
        with mock.patch.object(cletus_asks, 'press') as press:
            asyncio_run(discord_gateway.CletusGateway._change_press(_gateway(), interaction, PRESSED))
        press.assert_not_called()
        interaction.response.send_modal.assert_not_awaited()
        interaction.response.defer.assert_not_awaited()
        self.assertIn('Nothing was decided', interaction.response.send_message.call_args.args[0])
        self.assertTrue(interaction.response.send_message.call_args.kwargs.get('ephemeral'))

    def test_a_change_press_by_the_owner_in_a_private_message_opens_the_form_with_the_present_text(self):
        ask = {'id': '0123456789abcdef', 'digest': '0123456789abcdef', 'text': 'present text'}
        interaction = _interaction(7, guild_id=None)
        with mock.patch.dict('sys.modules', {'discord': FAKE_DISCORD}), \
                mock.patch.object(cletus_asks, '_latest', return_value={'0123456789abcdef': ask}), \
                mock.patch.object(cletus_asks, 'digest', return_value='0123456789abcdef'), \
                mock.patch.object(cletus_asks, 'words', return_value='present text'), \
                mock.patch.object(cletus_asks, 'press') as press:
            asyncio_run(discord_gateway.CletusGateway._change_press(_gateway(), interaction, PRESSED))
        press.assert_not_called()
        interaction.response.defer.assert_not_awaited()
        interaction.response.send_modal.assert_awaited_once()
        form = interaction.response.send_modal.call_args.args[0]
        self.assertEqual(form.custom_id, f'change-modal:{PRESSED}')
        self.assertEqual(len(form.items), 1)
        self.assertEqual(form.items[0].kwargs['default'], 'present text')

    def test_an_id_that_only_contains_the_owner_id_is_refused_and_opens_no_form(self):
        ask = {'id': '0123456789abcdef', 'digest': '0123456789abcdef', 'text': 'present text'}
        interaction = _interaction('70', guild_id=None)
        with mock.patch.dict('sys.modules', {'discord': FAKE_DISCORD}), \
                mock.patch.object(cletus_asks, '_latest', return_value={'0123456789abcdef': ask}), \
                mock.patch.object(cletus_asks, 'digest', return_value='0123456789abcdef'), \
                mock.patch.object(cletus_asks, 'words', return_value='present text'), \
                mock.patch.object(cletus_asks, 'press') as press:
            asyncio_run(discord_gateway.CletusGateway._change_press(_gateway(), interaction, PRESSED))
        press.assert_not_called()
        interaction.response.send_modal.assert_not_awaited()
        interaction.response.defer.assert_not_awaited()
        self.assertIn('Nothing was decided', interaction.response.send_message.call_args.args[0])
        self.assertTrue(interaction.response.send_message.call_args.kwargs.get('ephemeral'))

    def test_the_form_default_is_the_words_of_the_ask_not_its_stored_text(self):
        ask = {'id': '0123456789abcdef', 'digest': '0123456789abcdef', 'text': 'stored text'}
        interaction = _interaction(7, guild_id=None)
        with mock.patch.dict('sys.modules', {'discord': FAKE_DISCORD}), \
                mock.patch.object(cletus_asks, '_latest', return_value={'0123456789abcdef': ask}), \
                mock.patch.object(cletus_asks, 'digest', return_value='0123456789abcdef'), \
                mock.patch.object(cletus_asks, 'words', return_value='words text'), \
                mock.patch.object(cletus_asks, 'press') as press:
            asyncio_run(discord_gateway.CletusGateway._change_press(_gateway(), interaction, PRESSED))
        press.assert_not_called()
        form = interaction.response.send_modal.call_args.args[0]
        self.assertEqual(form.items[0].kwargs['default'], 'words text')


def asyncio_run(coro):
    import asyncio
    return asyncio.run(coro)


class IntentTests(unittest.TestCase):
    def test_the_required_intents_are_unchanged(self):
        self.assertEqual(discord_gateway.REQUIRED_INTENTS,
                         ('guilds', 'guild_messages', 'guild_reactions', 'message_content', 'members'))


if __name__ == '__main__':
    unittest.main()
