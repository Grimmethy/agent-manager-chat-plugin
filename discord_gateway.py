'''Discord gateway for the Cletus community profile (FF-2).

One discord.py Client, started by app.py in a background thread with its own asyncio loop,
in the same process as the Flask plugin. Cletus HTTP behavior stays in cletus_gateway.py;
this module owns only the Discord connection. Reconnects are discord.py's own logic; this
module only logs each drop. Events outside the clankers channel and its threads are ignored
and counted (cletus_community_profile.in_place is the allowlist check).
'''
import asyncio
import datetime
import logging
import os
import threading

import cletus_down_watch
import cletus_freeze
import cletus_library
import cletus_community_profile as ccp
import cletus_discord_config as cdc
import cletus_greeting
import cletus_reply
import cletus_requests
import cletus_transcripts
import cletus_voice

log = logging.getLogger('discord_gateway')

# A member asks to have their own messages removed from the transcripts; the owner confirms with the request id.
REMOVE_COMMAND = '!forget-me'
CONFIRM_COMMAND = '!confirm-removal'


def _file_transcript_failure(thread_id, error_name):
    '''File a task saying the transcript disk cannot be written (at most once a day; a failed filing is retried next time).'''
    cletus_voice.file_once(os.path.join(cletus_requests.state_dir(), 'transcript-write-filed'),
                           'Cletus cannot write his transcripts',
                           f'Writing a transcript record failed ({error_name}, thread {thread_id}). The disk may be full or '
                           'unwritable. Cletus keeps answering; check transcript_dir in his settings.')

PLACEHOLDER_CHANNEL_ID = 'OWNER_SET_CHANNEL_ID'
# Least intents: guild events, guild messages, guild reactions, message content and server members
# (content is needed to read replies, members to look a member up by name; the owner enables both in the developer portal).
REQUIRED_INTENTS = ('guilds', 'guild_messages', 'guild_reactions', 'message_content', 'members')


def refuse_placeholder(channel_id):
    if str(channel_id) == PLACEHOLDER_CHANNEL_ID:
        raise RuntimeError('Discord gateway not started: the clankers channel ID is still the placeholder. The owner must set CLANKERS_CHANNEL_ID in cletus_community_profile.py.')


async def check_extra_channels(client, channel_ids):
    '''Return [(channel_id, exception class name)] for each configured extra channel the bot cannot read. One lookup per channel; never raises.'''
    unreachable = []
    for channel_id in channel_ids:
        try:
            if client.get_channel(int(channel_id)) is None:
                await client.fetch_channel(int(channel_id))
        except Exception as exc:
            unreachable.append((channel_id, type(exc).__name__))
    return unreachable


async def refresh_connected_status(client, gateway):
    '''Set the status after a connect or resume: connected only when every configured extra channel is readable, otherwise degraded, naming the channels.'''
    unreachable = await check_extra_channels(client, gateway.place['channel_ids'])
    if unreachable:
        detail = 'cannot read channel(s): ' + ', '.join(f'{cid} ({reason})' for cid, reason in unreachable)
        cdc.set_status('degraded', detail)
        log.warning('Discord gateway connected, but %s', detail)
    else:
        cdc.set_status('connected')
    return unreachable


def _watch_call(name):
    '''Tell the down-watch the connection went down or came up. A failing watch is logged and never stops the gateway.'''
    try:
        getattr(cletus_down_watch, name)()
    except Exception:
        log.exception('down-watch %s failed', name)


class CletusGateway:
    def __init__(self, channel_id, opt_in_role_id, on_allowed_event=None, extra_channel_ids=()):
        refuse_placeholder(channel_id)
        self.place = {'channel_id': str(channel_id), 'channel_ids': [str(c) for c in extra_channel_ids], 'include_threads': True}
        self.opt_in_role_id = str(opt_in_role_id)
        self.on_allowed_event = on_allowed_event
        self.handled_count = 0
        self.ignored_count = 0
        self.owner_user_id = ''
        self.recording = False  # turned on at startup once the transcript directory is set from the settings
        self.notify_owner = None  # async callable(text): a plain message in the owner's channel
        self.file_task = _file_transcript_failure
        self._write_failing = False
        self._tasks = set()

    def _in_place(self, channel_id, parent_id):
        return ccp.in_place(None if channel_id is None else str(channel_id), None if parent_id is None else str(parent_id), self.place)

    def _spawn(self, coro):
        try:
            task = asyncio.get_running_loop().create_task(coro)
        except RuntimeError:
            coro.close()
            return None
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def _notify_owner(self, text):
        if self.notify_owner is None:
            log.warning('No owner channel to post to: %s', text)
            return
        try:
            await self.notify_owner(text)
        except Exception:
            log.exception('Could not post a notice to the owner')

    def _alert(self, text):
        # Once per failure streak: the alert's own post is recorded too, and must not alert again while the disk is down.
        if self._write_failing:
            return
        cdc.set_status('error', 'a transcript could not be written')
        log.error('Cletus %s', text)
        self._spawn(self._notify_owner(f'(My {text}. I am still answering; the record is filed.)'))

    def _file_failure(self, thread_id, exc):
        if self._write_failing:
            return
        if self._spawn(asyncio.to_thread(self.file_task, str(thread_id), type(exc).__name__)) is None:
            threading.Thread(target=self.file_task, args=(str(thread_id), type(exc).__name__), daemon=True).start()

    def record(self, thread_id, event):
        '''Append one transcript record. Never raises: a disk failure alerts the owner and files it; the next record tries again.'''
        if not self.recording:
            return None
        try:
            status = cletus_transcripts.safe_append_event(str(thread_id), event, self._alert, self._file_failure)
        except ValueError:
            log.exception('Cletus transcript record was malformed')
            return None
        self._write_failing = status == cletus_transcripts.STATUS_FAILED
        return status

    async def on_discord_message(self, message, bot_user_id):
        '''One Discord message: record his own replies, handle the removal commands, and route the rest to the handler.'''
        channel = message.channel
        parent = getattr(channel, 'parent_id', None)
        author = message.author
        content = message.content or ''
        if author.bot:
            if bot_user_id is not None and str(author.id) == str(bot_user_id) and self._in_place(channel.id, parent):
                self.record(channel.id, {'direction': 'out', 'content': content, 'user': str(author.id), 'kind': 'reply'})
            return
        is_owner = str(author.id) == str(self.owner_user_id)
        words = content.split()
        if words and words[0] in (REMOVE_COMMAND, CONFIRM_COMMAND) and self._in_place(channel.id, parent):
            if words[0] == REMOVE_COMMAND:
                await self._request_removal(message, content)
            elif is_owner:
                await self._confirm_removal(message, words)
            return
        if is_owner or cletus_reply.is_addressed_to_cletus(message, bot_user_id):
            if self.handle_event('message', channel.id, parent, message):
                self.record(channel.id, {'direction': 'in', 'content': content, 'user': str(author.id), 'kind': 'message'})

    async def _request_removal(self, message, content):
        member = str(message.author.id)
        self.record(message.channel.id, {'direction': 'in', 'content': content, 'user': member, 'kind': 'message'})
        notice = cletus_transcripts.request_removal(str(message.channel.id), member)
        # Nothing is removed until the owner confirms.
        await self._notify_owner(f"{notice['text']} To confirm, send: {CONFIRM_COMMAND} {notice['request_id']}")

    async def _confirm_removal(self, message, words):
        request_id = words[1] if len(words) > 1 else ''
        self.record(message.channel.id, {'direction': 'in', 'content': f'{CONFIRM_COMMAND} {request_id}',
                                         'user': str(message.author.id), 'kind': 'approval'})
        result = cletus_transcripts.confirm_removal(request_id)
        if result['status'] == cletus_transcripts.STATUS_OK:
            text = f"Removal {request_id} done: {result['archived_count']} line(s) archived and removed."
        elif result['status'] == cletus_transcripts.STATUS_NOT_FOUND:
            text = f'No pending removal with id {request_id}.'
        else:
            text = f"Removal {request_id} failed ({result.get('error', 'error')}); nothing was removed. Confirm again to retry."
        await self._notify_owner(text)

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
        self.record(self.place['channel_id'], {'direction': 'out', 'user': 'cletus', 'kind': 'tool_call',
                                               'content': f"{'added' if add else 'removed'} the opt-in role for member {getattr(member, 'id', '?')}"})

    def on_disconnect(self):
        cdc.set_status('disconnected', 'reconnecting')
        log.warning('Discord gateway disconnected; discord.py will reconnect')
        _watch_call('mark_down')

    def on_ready(self):
        # The status is set by refresh_connected_status, which checks the configured channels first.
        _watch_call('mark_up')

    def on_resumed(self):
        # The status is set by refresh_connected_status, which checks the configured channels first.
        log.info('Discord gateway resumed after a drop')
        _watch_call('mark_up')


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
            await refresh_connected_status(self, gateway)
            gateway.on_ready()
            hook = getattr(self, '_on_ready_hook', None)
            if hook is not None:
                await hook()

        async def on_message(self, message):
            await gateway.on_discord_message(message, getattr(self.user, 'id', None))

        async def on_member_join(self, member):
            await greet_new_member(gateway, member)

        async def on_disconnect(self):
            gateway.on_disconnect()

        async def on_resumed(self):
            await refresh_connected_status(self, gateway)
            gateway.on_resumed()

    # No reply may ping anyone, whatever the model writes.
    return CletusClient(intents=intents, allowed_mentions=discord.AllowedMentions.none())


def describe_failure(exc):
    '''A status line for a connection that stopped. Built from the exception type, never from its text.'''
    name = type(exc).__name__
    known = {'LoginFailure': 'Discord rejected the token',
             'PrivilegedIntentsRequired': 'Discord refused a privileged intent: turn on both Server Members Intent and Message Content Intent in the Discord developer portal'}
    return known.get(name, f'connection stopped ({name})')


# A retry cannot fix these: the token or the portal settings must change first.
FATAL_FAILURES = ('LoginFailure', 'PrivilegedIntentsRequired')


def start_in_background(client, token, client_factory=None, stop_event=None, backoff=None):
    '''Run client.start(token) on its own event loop in a daemon thread. Called once, at app startup.

    A failed start is retried with a fresh client from client_factory (a closed discord client cannot be restarted),
    waiting backoff=(first, max) seconds between attempts, doubling up to max. Without a client_factory there is one attempt.
    A start that returns normally, a failure retrying cannot fix, or stop_event being set ends the loop.
    The thread has a stop_event attribute.'''
    stop = stop_event if stop_event is not None else threading.Event()
    first, longest = backoff if backoff is not None else (cdc.RESTART_BACKOFF_DEFAULT, cdc.RESTART_BACKOFF_MAX_DEFAULT)

    def _run():
        current = client
        delay = first
        while not stop.is_set():
            try:
                asyncio.run(current.start(token))
                return
            except Exception as exc:
                was_up = cdc.get_status()['state'] in ('connected', 'degraded')
                cdc.set_status('error', describe_failure(exc))
                log.error('Discord gateway stopped with an error: %s: %s', type(exc).__name__, str(exc).replace(token, '***'))
                _watch_call('mark_down')
                if client_factory is None or type(exc).__name__ in FATAL_FAILURES:
                    return
                if was_up:
                    delay = first
                if stop.wait(delay):  # poll-ok: retry wait after a failed start, runs only while down
                    return
                delay = min(max(delay * 2, first), longest)
                cdc.set_status('connecting')
                try:
                    current = client_factory()
                except Exception as build_exc:
                    cdc.set_status('error', describe_failure(build_exc))
                    log.error('Discord gateway could not build a new client: %s', type(build_exc).__name__)
    cdc.set_status('connecting')
    thread = threading.Thread(target=_run, name='discord-gateway', daemon=True)
    thread.stop_event = stop
    thread.start()
    return thread


def _send_down_alert(text):
    '''Send a down/back alert through the owner alert callback registered with cletus_freeze (the phone path).'''
    callback = getattr(cletus_freeze, '_alert_callback', None)
    if callback is None:
        log.error('Cletus down alert has no sender registered: %s', text)
        return
    callback(text, datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'), None)


def _file_down_task(description, due_date=None):
    '''File the friction task for a long outage (at most once a day).'''
    cletus_voice.file_once(os.path.join(cletus_requests.state_dir(), 'down-filed'), 'Cletus was down', description)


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
    try:
        cletus_transcripts.set_transcript_dir(cdc.get_transcript_dir(config_path))
        gateway.recording = True
    except (cdc.ConfigError, KeyError) as exc:
        log.error('Cletus transcripts are off: the transcript directory could not be read (%s)', type(exc).__name__)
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

    live = {'client': client}

    async def _post_to_owner(text):
        # A plain message in the owner's channel (the configured clankers channel).
        current = live['client']
        channel = current.get_channel(int(config['channel_id'])) or await current.fetch_channel(int(config['channel_id']))
        await channel.send(text)
    gateway.notify_owner = _post_to_owner

    if config['opt_in_role_id']:
        _attach_role_button(client, gateway, config)

    def _rebuild_client():
        old = live['client']
        new = build_discord_client(gateway)
        hook = getattr(old, '_on_ready_hook', None)
        if hook is not None:
            new._on_ready_hook = hook
        if hasattr(handler, 'reply'):
            handler.client = new  # io-ok: only stores the client object on the handler
        role_button = getattr(gateway, '_role_button', None)
        if role_button is not None and hasattr(role_button, 'client'):
            role_button.client = new
        live['client'] = new
        return new

    cletus_down_watch.configure(cletus_down_watch.DownWatch(
        lambda: datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'), _send_down_alert, _file_down_task))
    backoff = (config.get('restart_backoff_seconds', cdc.RESTART_BACKOFF_DEFAULT),
               config.get('restart_backoff_max_seconds', cdc.RESTART_BACKOFF_MAX_DEFAULT))
    return start_in_background(client, config['token'], client_factory=_rebuild_client, backoff=backoff), gateway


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
