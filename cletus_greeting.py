'''Cletus greets each new member once, in the welcome channel (community-manager FF-4, greeting half only).

The text is a fixed template from this machine's Cletus settings (cletus_discord_config.py): no model writes it. It names the
new member with a real mention, says who Cletus is, and points to the start channel with a channel mention. Nothing else is
mentioned. Only the home server (the one that holds the configured channel_id) is greeted; a join in any other server is ignored: no post,
no status, no request. With no home channel given, nobody is greeted. A member is greeted once: greeted ids are kept in one file in the handler's state folder, so a rejoin or a restart
does not greet again. The post goes through outgoing_filter.guard_and_send_async, the one guarded send path every Cletus post uses (never a raw
channel.send). A frozen Cletus (cletus_freeze_gate.is_frozen) does not greet. When the privacy check is unavailable or Discord
refuses the post, the status line shows an error and one request is filed on the handler's list.
discord.py is imported only inside functions, so this module imports without it.
'''
import logging
import os

import cletus_discord_config as cdc
import cletus_freeze_gate
import cletus_requests
import outgoing_filter

log = logging.getLogger('cletus_greeting')

MESSAGE_LIMIT = 2000  # Discord's maximum length for one message
DEFAULT_TEMPLATE = "Welcome, {member}! I'm Cletus, this community's helper. A good place to start is {start}."
GREETED_FILE = 'greeted-members.txt'
STATUS_PREFIX = 'a welcome greeting could not be sent'


def render(template, member_id, start_channel_id):
    '''The greeting text: {member} becomes a mention of that member, {start} a mention of the start channel. Only ids go in.'''
    return (template or DEFAULT_TEMPLATE).replace('{member}', f'<@{int(member_id)}>').replace('{start}', f'<#{int(start_channel_id)}>')


def _discord_mentions(member):
    import discord  # local import: this module must import without discord.py (see discord_gateway.py)
    return discord.AllowedMentions(everyone=False, roles=False, users=[member])


def _greeted_path():
    return os.path.join(cletus_requests.state_dir(), GREETED_FILE)


def greeted_ids():
    try:
        with open(_greeted_path(), encoding='utf-8') as f:
            return {line.strip() for line in f if line.strip()}
    except FileNotFoundError:
        return set()


def _remember(member_id):
    with open(_greeted_path(), 'a', encoding='utf-8') as f:
        f.write(f'{member_id}\n')


class Greeter:
    def __init__(self, start_channel_id, welcome_channel_id='', template='', mentions=_discord_mentions, home_channel_id=''):
        self.start_channel_id = str(start_channel_id)
        self.welcome_channel_id = str(welcome_channel_id or '')
        self.template = template or DEFAULT_TEMPLATE
        self.mentions = mentions
        self.home_channel_id = str(home_channel_id or '')
        self._in_flight = set()

    def _is_home(self, guild):
        return bool(self.home_channel_id) and guild.get_channel(int(self.home_channel_id)) is not None

    def _channel(self, guild):
        if self.welcome_channel_id:
            return guild.get_channel(int(self.welcome_channel_id))
        return guild.system_channel

    def _fail(self, member, channel, reason):
        cdc.set_status('error', f'{STATUS_PREFIX} ({reason})')
        log.error('Cletus greeting for member %s not posted: %s', member.id, reason)
        words = f'Welcome greeting for new member {member.id} was not posted: {reason}.'
        try:
            cletus_requests.add(f'greeting-{member.id}', member.id, getattr(channel, 'id', ''), words, asker='background')
        except OSError:
            log.exception('Cletus could not file the failed greeting on his handler list')

    async def greet(self, member):
        '''Greet one member who just joined. Never raises: the gateway loop must go on whatever happens here.'''
        try:
            await self._greet(member)
        except Exception:
            log.exception('Cletus greeting stopped on an unexpected error')
            self._fail(member, None, 'unexpected error')

    async def _greet(self, member):
        member_id = str(member.id)
        if not self._is_home(member.guild):
            return  # another server: Cletus does nothing there by himself
        if member.bot or member_id in self._in_flight or member_id in greeted_ids():
            return
        if cletus_freeze_gate.is_frozen():
            return  # a frozen Cletus says nothing, and the member stays un-greeted
        channel = self._channel(member.guild)
        if channel is None:
            self._fail(member, None, 'no welcome channel')
            return
        text = render(self.template, member.id, self.start_channel_id)
        if len(text) > MESSAGE_LIMIT:
            self._fail(member, channel, 'greeting text too long')
            return
        if member.guild.get_member(member.id) is None:
            return  # left before the greeting could be posted: nothing to say, not an error
        self._in_flight.add(member_id)
        try:
            if not await self._post(member, channel, text):
                return
            try:
                _remember(member_id)
            except OSError:
                log.exception('Cletus could not record a greeted member')
                self._fail(member, channel, 'could not record the member as greeted')
                return
        finally:
            self._in_flight.discard(member_id)
        status = cdc.get_status()
        if status['state'] == 'error' and status['detail'].startswith(STATUS_PREFIX):
            cdc.set_status('connected')

    async def _post(self, member, channel, text):
        '''Send the greeting through the same guarded path as every other Cletus post. True only when the greeting itself was posted.
        The guard's fixed notices (privacy check unavailable, send failed) are refused here: a welcome channel should not show them.'''
        reasons = []

        async def send(out):
            if reasons or sent_calls:
                raise RuntimeError('only the greeting itself is posted in the welcome channel')
            sent_calls.append(out)
            result = await channel.send(out, allowed_mentions=self.mentions(member))
            posted.append(out)
            return result

        sent_calls, posted = [], []
        await outgoing_filter.guard_and_send_async(send, text, reasons.append)
        if not posted or reasons:
            self._fail(member, channel, 'Discord refused the greeting' if sent_calls else 'the privacy check is unavailable')
            return False
        return True
