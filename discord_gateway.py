'''Discord gateway for the Cletus community profile (FF-2).

One discord.py Client, started by app.py in a background thread with its own asyncio loop,
in the same process as the Flask plugin. Cletus HTTP behavior stays in cletus_gateway.py;
this module owns only the Discord connection. Reconnects are discord.py's own logic; this
module only logs each drop. Events outside the clankers channel and its threads are ignored
and counted (cletus_community_profile.in_place is the allowlist check).
'''
import asyncio
import logging
import os
import threading
import tomllib

import cletus_community_profile as ccp

log = logging.getLogger('discord_gateway')

SECRETS_PATH = '~/.config/sgc-discord/secrets.toml'
PLACEHOLDER_CHANNEL_ID = 'OWNER_SET_CHANNEL_ID'
# Least intents: guild events, guild messages, guild reactions, and message content
# (needed to read replies; the owner enables it in the developer portal).
REQUIRED_INTENTS = ('guilds', 'guild_messages', 'guild_reactions', 'message_content')


def load_secrets(path=None):
    '''Return the [discord] table of secrets.toml. Raises RuntimeError with a clear message when
    the file or a required key is missing. The token value never appears in any message.'''
    p = os.path.expanduser(path or SECRETS_PATH)
    if not os.path.isfile(p):
        raise RuntimeError(f'Discord gateway not started: {p} is missing. Create it with a [discord] table holding bot_token and opt_in_role_id.')
    try:
        with open(p, 'rb') as f:
            data = tomllib.load(f)
    except tomllib.TOMLDecodeError:
        raise RuntimeError(f'Discord gateway not started: {p} is not valid TOML.') from None
    section = data.get('discord', {})
    for key in ('bot_token', 'opt_in_role_id'):
        if not section.get(key):
            raise RuntimeError(f'Discord gateway not started: {p} has no [discord] {key}.')
    return section


def refuse_placeholder(channel_id):
    if str(channel_id) == PLACEHOLDER_CHANNEL_ID:
        raise RuntimeError('Discord gateway not started: the clankers channel ID is still the placeholder. The owner must set CLANKERS_CHANNEL_ID in cletus_community_profile.py.')


class CletusGateway:
    def __init__(self, channel_id, opt_in_role_id, on_allowed_event=None):
        refuse_placeholder(channel_id)
        self.place = {'channel_id': str(channel_id), 'include_threads': True}
        self.opt_in_role_id = str(opt_in_role_id)
        self.on_allowed_event = on_allowed_event
        self.handled_count = 0
        self.ignored_count = 0

    def handle_event(self, kind, channel_id, parent_id=None, payload=None):
        '''Route one event. Only the clankers channel and its threads are handled; the rest is ignored and counted.'''
        channel = None if channel_id is None else str(channel_id)
        parent = None if parent_id is None else str(parent_id)
        if not ccp.in_place(channel, parent, self.place):
            self.ignored_count += 1
            return False
        self.handled_count += 1
        if self.on_allowed_event is not None:
            self.on_allowed_event(kind, payload)
        return True

    async def set_opt_in_role(self, member, role, add):
        '''Add or remove only the opt-in role. Any other role is refused.'''
        if str(role.id) != self.opt_in_role_id:
            raise PermissionError('Discord gateway may change only the opt-in role.')
        if add:
            await member.add_roles(role)
        else:
            await member.remove_roles(role)

    def on_disconnect(self):
        log.warning('Discord gateway disconnected; discord.py will reconnect')

    def on_resumed(self):
        log.info('Discord gateway resumed after a drop')


def build_discord_client(gateway):
    '''Build the real discord.py Client. discord.py is imported here, so importing this module needs no discord.py.'''
    import discord

    intents = discord.Intents.none()
    for name in REQUIRED_INTENTS:
        setattr(intents, name, True)

    class CletusClient(discord.Client):
        async def on_message(self, message):
            channel = message.channel
            gateway.handle_event('message', channel.id, getattr(channel, 'parent_id', None), message)

        async def on_disconnect(self):
            gateway.on_disconnect()

        async def on_resumed(self):
            gateway.on_resumed()

    return CletusClient(intents=intents)


def start_in_background(client, token):
    '''Run client.start(token) on its own event loop in a daemon thread. Called once, at app startup.'''
    def _run():
        try:
            asyncio.run(client.start(token))
        except Exception:
            log.exception('Discord gateway stopped with an error')
    thread = threading.Thread(target=_run, name='discord-gateway', daemon=True)
    thread.start()
    return thread


def start_discord_gateway(secrets_path=None, on_allowed_event=None):
    '''Load config and start the single gateway connection. Raises RuntimeError with a clear message
    when config is missing or discord.py is not installed; the caller logs it and carries on.'''
    import cletus_role_button as crb

    secrets = load_secrets(secrets_path)
    gateway = CletusGateway(ccp.CLANKERS_CHANNEL_ID, secrets['opt_in_role_id'], on_allowed_event)
    try:
        client = build_discord_client(gateway)
    except ImportError:
        raise RuntimeError('Discord gateway not started: discord.py is not installed.') from None

    tracker = crb.EngagementTracker()
    role_button = crb.RoleButton(client, ccp.CLANKERS_CHANNEL_ID, secrets['opt_in_role_id'],
                                  engagement_tracker=tracker)
    gateway._role_button = role_button
    gateway._engagement_tracker = tracker

    async def _on_ready():
        try:
            await role_button.post_message()
        except Exception:
            log.exception('Failed to post opt-in role button')

    client._on_ready_hook = _on_ready
    return start_in_background(client, secrets['bot_token']), gateway
