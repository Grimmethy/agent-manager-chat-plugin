'''Discord gateway for the Cletus community profile (FF-2).

One discord.py Client, started by app.py in a background thread with its own asyncio loop,
in the same process as the Flask plugin. Cletus HTTP behavior stays in cletus_gateway.py;
this module owns only the Discord connection. Reconnects are discord.py's own logic; this
module only logs each drop. Events outside the clankers channel and its threads are ignored
and counted (cletus_community_profile.in_place is the allowlist check).
'''
import asyncio
import logging
import threading

import cletus_library
import cletus_community_profile as ccp
import cletus_discord_config as cdc
import cletus_greeting
import cletus_reply

log = logging.getLogger('discord_gateway')

PLACEHOLDER_CHANNEL_ID = 'OWNER_SET_CHANNEL_ID'
# Least intents: guild events, guild messages, guild reactions, message content and server members
# (content is needed to read replies, members to look a member up by name; the owner enables both in the developer portal).
REQUIRED_INTENTS = ('guilds', 'guild_messages', 'guild_reactions', 'message_content', 'members')


def refuse_placeholder(channel_id):
    if str(channel_id) == PLACEHOLDER_CHANNEL_ID:
        raise RuntimeError('Discord gateway not started: the clankers channel ID is still the placeholder. The owner must set CLANKERS_CHANNEL_ID in cletus_community_profile.py.')


class CletusGateway:
    def __init__(self, channel_id, opt_in_role_id, on_allowed_event=None, extra_channel_ids=()):
        refuse_placeholder(channel_id)
        self.place = {'channel_id': str(channel_id), 'channel_ids': [str(c) for c in extra_channel_ids], 'include_threads': True}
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
        cdc.set_status('disconnected', 'reconnecting')
        log.warning('Discord gateway disconnected; discord.py will reconnect')

    def on_resumed(self):
        cdc.set_status('connected')
        log.info('Discord gateway resumed after a drop')


async def greet_new_member(gateway, member):
    '''The member-join event: greet through the gateway's greeter, if one is set (no start channel in the settings means nobody is greeted).'''
    greeter = getattr(gateway, 'greeter', None)
    if greeter is not None:
        await greeter.greet(member)


def build_discord_client(gateway):
    '''Build the real discord.py Client. discord.py is imported here, so importing this module needs no discord.py.'''
    import discord

    intents = discord.Intents.none()
    for name in REQUIRED_INTENTS:
        setattr(intents, name, True)

    class CletusClient(discord.Client):
        async def on_ready(self):
            cdc.set_status('connected')
            hook = getattr(self, '_on_ready_hook', None)
            if hook is not None:
                await hook()

        async def on_message(self, message):
            if message.author.bot:
                return
            channel = message.channel
            is_owner = str(message.author.id) == gateway.owner_user_id
            if is_owner or cletus_reply.is_addressed_to_cletus(message, self.user.id):
                gateway.handle_event('message', channel.id, getattr(channel, 'parent_id', None), message)

        async def on_member_join(self, member):
            await greet_new_member(gateway, member)

        async def on_disconnect(self):
            gateway.on_disconnect()

        async def on_resumed(self):
            gateway.on_resumed()

    # No reply may ping anyone, whatever the model writes.
    return CletusClient(intents=intents, allowed_mentions=discord.AllowedMentions.none())


def describe_failure(exc):
    '''A status line for a connection that stopped. Built from the exception type, never from its text.'''
    name = type(exc).__name__
    known = {'LoginFailure': 'Discord rejected the token',
             'PrivilegedIntentsRequired': 'Discord refused a privileged intent: turn on both Server Members Intent and Message Content Intent in the Discord developer portal'}
    return known.get(name, f'connection stopped ({name})')


def start_in_background(client, token):
    '''Run client.start(token) on its own event loop in a daemon thread. Called once, at app startup.'''
    def _run():
        try:
            asyncio.run(client.start(token))
        except Exception as exc:
            cdc.set_status('error', describe_failure(exc))
            log.error('Discord gateway stopped with an error: %s: %s', type(exc).__name__, str(exc).replace(token, '***'))
    cdc.set_status('connecting')
    thread = threading.Thread(target=_run, name='discord-gateway', daemon=True)
    thread.start()
    return thread


def start_discord_gateway(config_path=None, on_allowed_event=None):
    '''Load this machine's settings and start the single gateway connection. Raises RuntimeError with a clear message
    when a setting is missing or discord.py is not installed; the caller logs it and carries on.'''
    try:
        config = cdc.load(config_path)
    except cdc.ConfigError as exc:
        cdc.set_status('off', str(exc))
        raise RuntimeError(f'Discord gateway not started: {exc}') from None

    handler = on_allowed_event or cletus_reply.make_handler(config['owner_user_id'],
                                                             history_chars=config['history_chars'],
                                                             voice_file=config['voice_file'],
                                                             pools_dir=config['pools_dir'],
                                                             channel_pools=config['channel_pools'],
                                                             use_pools=True,
                                                             library=cletus_library.CONFIG,
                                                             book=config['book'])
    gateway = CletusGateway(config['channel_id'], config['opt_in_role_id'], handler, config['extra_channel_ids'])
    gateway.owner_user_id = config['owner_user_id']
    if config.get('start_channel_id'):  # without a start channel nobody is greeted
        gateway.greeter = cletus_greeting.Greeter(config['start_channel_id'], config.get('welcome_channel_id', ''), config.get('greeting_text', ''))
    ccp.PLACE['channel_id'] = config['channel_id']
    ccp.PLACE['channel_ids'] = list(config['extra_channel_ids'])
    try:
        client = build_discord_client(gateway)
    except ImportError:
        cdc.set_status('off', 'discord.py is not installed')
        raise RuntimeError('Discord gateway not started: discord.py is not installed.') from None
    if hasattr(handler, 'reply'):
        # io-ok: only stores the client object on the handler (the function make_handler returns); no model call, no reload
        handler.client = client  # the handler's !ping command passes it to handle_ping_one_member

    if config['opt_in_role_id']:
        _attach_role_button(client, gateway, config)
    return start_in_background(client, config['token']), gateway


def _attach_role_button(client, gateway, config):
    import cletus_role_button as crb

    tracker = crb.EngagementTracker()
    role_button = crb.RoleButton(client, config['channel_id'], config['opt_in_role_id'], engagement_tracker=tracker)
    gateway._role_button = role_button
    gateway._engagement_tracker = tracker

    async def _on_ready():
        try:
            await role_button.post_message()
        except Exception:
            log.exception('Failed to post opt-in role button')

    client._on_ready_hook = _on_ready
