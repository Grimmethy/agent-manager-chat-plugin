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
import time
import uuid

import best_model
import cletus_approval_buttons
import cletus_asks
import cletus_bot_turns as cbt
import cletus_library
import cletus_community_profile as ccp
import cletus_discord_config as cdc
import cletus_down_watch
import cletus_greeting
import cletus_handler_wake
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


def load_bot_turns(path=None):
    '''Read the listed-bot table (bots.json) once and return the bot turn rule built on it. A missing or bad file gives an
    empty table, so the gateway starts and no bot is answered.'''
    if path is None:
        path = os.path.join(os.path.expanduser('~'), '.config', 'cletus-discord', 'bots.json')
    return cbt.BotTurns(cbt.load_table(path), time.monotonic)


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
        self.bot_turns = None  # the listed-bot table with the bot turn rule; set once at startup
        self.down_watch = None  # cletus_down_watch.DownWatch, set at startup; None when no watch is wired
        self.client_loop = None  # the event loop the live client runs on, set in on_ready
        self.discord_client = None  # the live client; replaced on each restart
        self.at_first_ready = None  # called once, when the client is ready for the first time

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
            if bot_user_id is not None and str(author.id) == str(bot_user_id):
                # Cletus's own message is recorded when in place and never routed.
                if self._in_place(channel.id, parent):
                    self.record(channel.id, {'direction': 'out', 'content': content, 'user': str(author.id), 'kind': 'reply'})
                return
            # A listed bot addressed to Cletus is handled like a member; any other bot, or a webhook, is dropped.
            if getattr(message, 'webhook_id', None) or self.bot_turns is None or not self.bot_turns.listed(channel.id, parent, author.id):
                return
            if cletus_reply.is_addressed_to_cletus(message, bot_user_id) and self.handle_event('message', channel.id, parent, message):
                self.record(channel.id, {'direction': 'in', 'content': content, 'user': str(author.id), 'kind': 'message'})
            return
        if self.bot_turns is not None and self._in_place(channel.id, parent):
            # A person spoke in a handled channel: reset that channel's bot turn count, addressed or not.
            self.bot_turns.note_human(channel.id)
        is_owner = str(author.id) == str(self.owner_user_id)
        words = content.split()
        if words and words[0] in (REMOVE_COMMAND, CONFIRM_COMMAND) and self._in_place(channel.id, parent):
            if words[0] == REMOVE_COMMAND:
                await self._request_removal(message, content)
            elif is_owner:
                await self._confirm_removal(message, words)
            return
        # A message in a linked job's thread is kept as a comment, so it is routed also without his name.
        if is_owner or cletus_reply.is_addressed_to_cletus(message, bot_user_id) or cletus_reply.job_of(message) is not None:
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

    async def _post_approved(self, ask):
        '''Posts an approved text itself, in the channel the owner saw: (the question as it stands then, what to say). It is tried once, never again.'''
        try:
            channel = self.discord_client.get_channel(int(ask['channel'])) or await self.discord_client.fetch_channel(int(ask['channel']))
            await channel.send(cletus_asks.words(ask), nonce=int(ask['id'], 16))  # the nonce: a retry inside the library makes no second post
            state, said = cletus_asks.POSTED, f" It is posted in {ask['shown']}."
        except Exception as exc:
            log.error('an approved text was not posted: %s', type(exc).__name__)
            state, said = cletus_asks.NOT_POSTED, f" But I could not see it go out. Look in {ask['shown']} whether it is there; I do not try again."
        return (await asyncio.to_thread(cletus_asks.settle, ask, state))[0], said

    async def _change_press(self, interaction, pressed_id):
        '''The Change button. Only the owner in a private message gets the form with the present text; nothing is written here.'''
        async def _say(text):
            try:
                await interaction.response.send_message(text, ephemeral=True)
            except Exception:
                log.exception('Could not answer a Change press')
        if getattr(interaction, 'guild_id', None) is not None:
            await _say('This counts only in a private message. Nothing was decided.')
            return
        if not self.owner_user_id or str(interaction.user.id) != str(self.owner_user_id):
            await _say('Only the owner can answer this. Nothing was decided.')
            return
        found = cletus_asks._ID.fullmatch(pressed_id)
        ask = cletus_asks._latest().get(found.group(2)) if found else None
        if ask is None or cletus_asks.digest(ask) != found.group(3):
            await _say('That question is gone or has changed. Nothing was decided.')
            return
        import discord
        form = discord.ui.Modal(title='Change the text', custom_id=f'change-modal:{pressed_id}')
        form.add_item(discord.ui.TextInput(label='The text to post', style=discord.TextStyle.paragraph,
                                           default=cletus_asks.words(ask), max_length=cletus_asks.MAX_TEXT, required=True))
        try:
            await interaction.response.send_modal(form)
        except Exception:
            log.exception('Could not open the Change form')
            return
        message = getattr(interaction, 'message', None)
        if message is not None:  # the old question's message: its buttons come off once a change is sent
            self.__dict__.setdefault('change_messages', {})[pressed_id] = message

    async def _change_submit(self, interaction, pressed_id):
        '''The Change form, submitted. cletus_asks checks and writes the correction; the old buttons come off only after the new question was sent.'''
        async def _say(text):
            try:
                await interaction.response.send_message(text, ephemeral=True)
            except Exception:
                log.exception('Could not answer a change form')

        async def _tell_owner(text):
            try:
                await interaction.followup.send(text, ephemeral=True)
            except Exception:
                log.exception('Could not tell the owner about a change')

        def _text(data):
            for row in (data or {}).get('components', []):
                for part in row.get('components', []):
                    if 'value' in part:
                        return part['value']
            return None

        if getattr(interaction, 'guild_id', None) is not None:
            await _say('This counts only in a private message. Nothing was decided.')
            return
        found = cletus_asks._ID.fullmatch(pressed_id)
        old = cletus_asks.find(found.group(2)) if found else None
        text = _text(getattr(interaction, 'data', None))
        if old is None or text is None:
            await _say('That question is gone or has changed. Nothing was decided.')
            return
        busy, held = cletus_handler_wake.posting, []

        def holding(ask_id):  # busy from before it is written until its send has ended: a reconnect must not send it a second time
            held.append(ask_id)
            busy[ask_id] += 1
        try:
            new, said = await asyncio.to_thread(cletus_asks.apply_change, pressed_id, interaction.user.id, self.owner_user_id, text.strip(), holding)
        except Exception:
            log.exception('Could not write down a change')
            await _say('The change could not be saved, so nothing is posted. The question stays in the dashboard.')
            return
        if new is None:
            await _say(said)
            return
        old_message = self.__dict__.get('change_messages', {}).pop(pressed_id, None)
        try:
            await interaction.response.defer(ephemeral=True)
        except Exception:
            log.exception('Could not acknowledge a change form; it is handled all the same')
        try:
            await make_owner_sender(self)(new)
            await asyncio.to_thread(cletus_asks.sent, new)
        except Exception:
            log.exception('Could not send the changed question to the owner')
            try:
                _restored, back = await asyncio.to_thread(cletus_asks.restore_change, new, old)
            except Exception:
                log.exception('Could not put the old question back')
                back = 'The old question could not be checked. Look at the chat in the dashboard.'
            await _tell_owner('The changed question could not be sent to you. ' + back)
            return
        finally:
            for ask_id in held:
                busy[ask_id] -= 1
        try:
            if old_message is not None:
                await old_message.edit(view=None)
        except Exception:
            log.exception('Could not take the buttons off the changed question')
        await _tell_owner('Changed. The new question is sent to you.')

    async def on_press(self, interaction):
        '''A button press. Only the approval buttons are handled here; the account and the wording are judged in cletus_approval_buttons.press.'''
        pressed_id = (getattr(interaction, 'data', None) or {}).get('custom_id')
        if isinstance(pressed_id, str) and pressed_id.startswith('change-modal:'):
            await self._change_submit(interaction, pressed_id[len('change-modal:'):])
            return
        if isinstance(pressed_id, str) and pressed_id.startswith('ask1:c:'):
            await self._change_press(interaction, pressed_id)
            return
        asked = cletus_asks.is_ours(pressed_id)
        if not asked and not cletus_approval_buttons.is_ours(pressed_id):
            return
        try:
            await interaction.response.defer()  # Discord wants an answer within 3 seconds; the command can take minutes
        except Exception:
            log.exception('Could not acknowledge a button press; it is handled all the same')
        import manager_link
        try:
            if asked:
                if getattr(interaction, 'guild_id', None) is not None:
                    decided, text = None, 'This counts only in a private message. Nothing was decided.'
                else:
                    busy, one = cletus_handler_wake.posting, cletus_asks.asked_id(pressed_id)
                    busy[one] += 1  # before the press is stored: a reconnect in between must not take it for a post that was cut off
                    try:
                        decided, text = await asyncio.to_thread(cletus_asks.press, pressed_id, interaction.user.id, self.owner_user_id)
                        if decided and decided['state'] == cletus_asks.APPROVED:
                            decided, said = await self._post_approved(decided)
                            text += said
                    finally:  # also when the client stops in the middle: the next connect tells the owner
                        busy[one] -= 1
                if decided and not await asyncio.to_thread(cletus_handler_wake.answered, decided):
                    text += ' (My handler could not be told: tell it in its chat in the dashboard.)'
            else:
                decided, text = await asyncio.to_thread(cletus_approval_buttons.press, manager_link.default_storage_dir(), pressed_id,
                                                        interaction.user.id, self.owner_user_id)
        except Exception:
            log.exception('A button press failed')
            decided, text = False, 'Something went wrong. Look at the chat in the dashboard before you press again.'
        try:
            if decided:
                await interaction.message.edit(view=None)
        except Exception:
            log.exception('Could not take the buttons off a settled command; a second press is refused')
        try:
            await interaction.message.reply(text[:1900])
        except Exception:
            log.exception('Could not post the outcome of a button press; it is stored in the chat')

    def on_disconnect(self):
        cdc.set_status('disconnected', 'reconnecting')
        log.warning('Discord gateway disconnected; discord.py will reconnect')
        self.mark_down()

    def on_resumed(self):
        # The status is set by refresh_connected_status, which checks the configured channels first.
        log.info('Discord gateway resumed after a drop')

    def mark_down(self):
        if self.down_watch is not None:
            self.down_watch.mark_down()

    def mark_up(self):
        if self.down_watch is not None:
            self.down_watch.mark_up()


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
            gateway.client_loop = asyncio.get_running_loop()
            await refresh_connected_status(self, gateway)
            gateway.mark_up()
            cletus_handler_wake.tell_waiting()
            await asyncio.to_thread(cletus_handler_wake.resume_answers)
            first, gateway.at_first_ready = gateway.at_first_ready, None
            if first is not None:
                await asyncio.to_thread(first)
            hook = getattr(self, '_on_ready_hook', None)
            if hook is not None:
                await hook()

        async def on_message(self, message):
            await gateway.on_discord_message(message, getattr(self.user, 'id', None))

        async def on_interaction(self, interaction):
            await gateway.on_press(interaction)

        async def on_member_join(self, member):
            await greet_new_member(gateway, member)

        async def on_disconnect(self):
            gateway.on_disconnect()

        async def on_resumed(self):
            gateway.client_loop = asyncio.get_running_loop()
            await refresh_connected_status(self, gateway)
            gateway.mark_up()
            gateway.on_resumed()

    # No reply may ping anyone, whatever the model writes.
    return CletusClient(intents=intents, allowed_mentions=discord.AllowedMentions.none())


def describe_failure(exc):
    '''A status line for a connection that stopped. Built from the exception type, never from its text.'''
    name = type(exc).__name__
    known = {'LoginFailure': 'Discord rejected the token',
             'PrivilegedIntentsRequired': 'Discord refused a privileged intent: turn on both Server Members Intent and Message Content Intent in the Discord developer portal'}
    return known.get(name, f'connection stopped ({name})')


def _new_discord_client(gateway, handler, config):
    '''Build one live client: the handler's !ping client, the opt-in role button, and the gateway's client reference.'''
    client = build_discord_client(gateway)
    if hasattr(handler, 'reply'):
        # io-ok: only stores the client object on the handler (the function make_handler returns); no model call, no reload
        handler.client = client  # the handler's !ping command passes it to handle_ping_one_member
    gateway.discord_client = client
    if config['opt_in_role_id']:
        _attach_role_button(client, gateway, config)
    return client


def file_down_task(description, due_date=None):
    '''The friction writer for DownWatch: one task per outage, filed through the voice task filer.'''
    cletus_voice.file_once(os.path.join(cletus_requests.state_dir(), 'down-' + uuid.uuid4().hex),
                           'Cletus was down', description)


def _now_text():
    return time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())


def _log_owner_post_failure(future):
    if future.cancelled() or future.exception() is None:
        return
    log.error('Could not post a down or back notice to the owner: %s', type(future.exception()).__name__)


def make_owner_alert_sender(gateway, post_to_owner):
    '''A sync alert sender for DownWatch. It schedules the owner post on the live client loop and returns at once,
    so it never blocks the loop it runs on. Raises when that loop is not running; DownWatch logs the failure.'''
    def send(text):
        loop = gateway.client_loop
        if loop is None or not loop.is_running():
            raise RuntimeError('the gateway loop is not running')
        asyncio.run_coroutine_threadsafe(post_to_owner(text), loop).add_done_callback(_log_owner_post_failure)
    return send


def make_owner_offer(gateway):
    '''A sync function(ask) that sends one question of the handler with its buttons to the owner as a private message. It waits for Discord and raises when they
    were not sent. Call it from a thread, never on the client loop.'''
    send = make_owner_sender(gateway)
    return lambda ask: _on_client_loop(gateway, send, ask)


def make_owner_sender(gateway):
    '''The async sender of one question to the owner: the question with its buttons as a private message. Awaited on the client loop.'''
    async def _send(ask):
        live, owner = gateway.discord_client, int(gateway.owner_user_id)
        user = live.get_user(owner) or await live.fetch_user(owner)
        await user.send(cletus_asks.message(ask), view=cletus_approval_buttons.make_view(*cletus_asks.button_ids(ask), cletus_asks.change_id(ask)))
    return _send


def _on_client_loop(gateway, call, *given):
    loop = gateway.client_loop
    if loop is None or not loop.is_running():
        raise RuntimeError('the gateway loop is not running')
    running = asyncio.run_coroutine_threadsafe(call(*given), loop)
    try:
        return running.result(30)
    except TimeoutError:
        running.cancel()
        raise


def make_place_finder(gateway):
    '''A sync function(place, channel id of the request) -> (channel id, its name and server for the owner). LookupError says why there is none.'''
    async def _find(place, asked_in):
        live = gateway.discord_client
        if place == cletus_asks.HERE:
            channel = live.get_channel(int(asked_in)) or await live.fetch_channel(int(asked_in))
        else:
            named = [channel for guild in live.guilds for channel in guild.text_channels if '#' + channel.name == place]
            if len(named) != 1:
                raise LookupError('more than one channel has that name' if named else 'I know no channel of that name')
            channel = named[0]
        guild = getattr(channel, 'guild', None)
        if guild is None:
            raise LookupError('the request came in a private message, so that is no channel to post in')
        allowed = channel.permissions_for(guild.me)
        if not (allowed.view_channel and (allowed.send_messages_in_threads if getattr(channel, 'parent_id', None) else allowed.send_messages)):
            raise LookupError('I may not write in that channel')
        shown = f'#{channel.name} on {guild.name}'
        return channel.id, ''.join(mark if mark.isprintable() and mark != '`' else ' ' for mark in shown)

    return lambda place, asked_in: _on_client_loop(gateway, _find, place, asked_in)


def start_in_background(client, token, gateway=None, client_factory=None, stop_event=None, backoff=None):
    '''Run client.start(token) on its own event loop in a daemon thread. After a failed start, wait and then start a fresh
    client, until stop_event is set. The fresh client comes from client_factory, or from build_discord_client(gateway) when
    only a gateway is given. With neither, the single start attempt runs once, as before.'''
    if client_factory is None and gateway is not None:
        def client_factory():
            return build_discord_client(gateway)
    min_seconds, max_seconds = backoff if backoff is not None else cdc.restart_backoff()
    stop_event = stop_event if stop_event is not None else threading.Event()

    def _run():
        current = client
        attempt = 0
        while True:
            attempt += 1
            try:
                if attempt > 1:
                    cdc.set_status('connecting', f'restart attempt {attempt}')
                    current = client_factory()
                asyncio.run(current.start(token))
                return
            except Exception as exc:
                cdc.set_status('error', describe_failure(exc))
                log.error('Discord gateway stopped with an error: %s: %s', type(exc).__name__, str(exc).replace(token, '***'))
                if gateway is not None:
                    gateway.mark_down()
            if client_factory is None or stop_event.is_set():
                return
            delay = min(max_seconds, min_seconds * 2 ** min(attempt - 1, 20))
            log.info('Discord gateway will try again in %g seconds', delay)
            if stop_event.wait(timeout=delay):  # poll-ok: retry wait after a failed start, runs only while down
                return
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

    bot_turns = load_bot_turns()
    handler = on_allowed_event or cletus_reply.make_handler(config['owner_user_id'],
                                                             bot_turns=bot_turns,
                                                             history_chars=config['history_chars'],
                                                             voice_file=config['voice_file'],
                                                             pools_dir=config['pools_dir'],
                                                             channel_pools=config['channel_pools'],
                                                             use_pools=True,
                                                             library=cletus_library.CONFIG,
                                                             book=config['book'],
                                                             owner_generate=best_model.for_reply)
    gateway = CletusGateway(config['channel_id'], config['opt_in_role_id'], handler, config['extra_channel_ids'])
    gateway.owner_user_id = config['owner_user_id']
    gateway.bot_turns = bot_turns
    try:
        cletus_transcripts.set_transcript_dir(cdc.get_transcript_dir(config_path))
        gateway.recording = True
    except (cdc.ConfigError, KeyError) as exc:
        log.error('Cletus transcripts are off: the transcript directory could not be read (%s)', type(exc).__name__)
    if config.get('start_channel_id'):  # without a start channel nobody is greeted
        gateway.greeter = cletus_greeting.Greeter(config['start_channel_id'], config.get('welcome_channel_id', ''), config.get('greeting_text', ''),
                                                  home_channel_id=config['channel_id'])
    ccp.PLACE['channel_id'] = config['channel_id']
    ccp.PLACE['channel_ids'] = list(config['extra_channel_ids'])
    try:
        client = _new_discord_client(gateway, handler, config)
    except ImportError:
        cdc.set_status('off', 'discord.py is not installed')
        raise RuntimeError('Discord gateway not started: discord.py is not installed.') from None
    async def _post_to_owner(text):
        # A plain message in the owner's channel (the configured clankers channel), on the live client.
        live = gateway.discord_client
        channel = live.get_channel(int(config['channel_id'])) or await live.fetch_channel(int(config['channel_id']))
        await channel.send(text)
    gateway.notify_owner = _post_to_owner
    cletus_handler_wake.tell_owner = make_owner_alert_sender(gateway, _post_to_owner)
    cletus_handler_wake.offer_owner = make_owner_offer(gateway)
    cletus_handler_wake.find_place = make_place_finder(gateway)
    gateway.down_watch = cletus_down_watch.DownWatch(_now_text, make_owner_alert_sender(gateway, _post_to_owner), file_down_task)

    import job_watch
    if job_watch.threads_on():  # CLETUS_JOB_THREADS must be exactly '1'; independent of the owner-turn switch
        def _start_job_watch():
            try:
                import job_store
                job_watch.start(gateway, {'owner_id': config['owner_user_id'], 'clankers_channel_id': config['channel_id'],
                                          'private_channel_id': config.get('private_channel_id')}, job_store.default_store())
            except Exception as exc:  # the bot answers without job threads
                log.error('the job watch did not start: %s', type(exc).__name__)
        gateway.at_first_ready = _start_job_watch

    def _fresh_client():
        return _new_discord_client(gateway, handler, config)
    return start_in_background(client, config['token'], gateway=gateway, client_factory=_fresh_client,
                               backoff=(config.get('restart_min_seconds', cdc.RESTART_MIN_DEFAULT),
                                       config.get('restart_max_seconds', cdc.RESTART_MAX_DEFAULT))), gateway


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
