'''Job-thread Discord writes: open a public thread and post one message, from a worker thread.

Both calls hand a coroutine to the gateway's live loop (gateway.client_loop) and wait for the result, the way
make_owner_alert_sender does. Thread names and text pass outgoing_filter.check first; blocked text is replaced by one
neutral line. Posts ping only owner_id. Failures are not caught here: they propagate to job_threads, which posts to the
source channel and records the reason. discord is imported inside the methods that use it.
'''
import asyncio
import concurrent.futures

import outgoing_filter

HELD_BACK_LINE = 'An update is held back.'
THREAD_NAME_LIMIT = 100
SEND_WAIT_SECONDS = 30


async def _channel(client, channel_id):
    if client is None:
        raise RuntimeError('the discord client is not ready')
    cid = int(channel_id)
    channel = client.get_channel(cid)
    if channel is None:
        channel = await client.fetch_channel(cid)
    return channel


class JobDiscord:
    def __init__(self, gateway, owner_id):
        self.gateway = gateway
        self.owner_id = owner_id

    def _run(self, coro):
        loop = self.gateway.client_loop
        if loop is None or not loop.is_running():
            coro.close()
            raise RuntimeError('the gateway loop is not running')
        future = asyncio.run_coroutine_threadsafe(coro, loop)
        try:
            return future.result(timeout=SEND_WAIT_SECONDS)  # a loop that ends meanwhile never answers
        except concurrent.futures.TimeoutError:
            future.cancel()  # the update is kept and sent again, so this send must not go out later too
            raise

    def _filtered(self, text):
        verdict = outgoing_filter.check(text)
        return HELD_BACK_LINE if verdict.blocked else text

    def create_thread(self, channel_id, name):
        import discord
        name = self._filtered(name)[:THREAD_NAME_LIMIT]

        async def _create():
            channel = await _channel(self.gateway.discord_client, channel_id)
            thread = await channel.create_thread(name=name, type=discord.ChannelType.public_thread)
            return str(thread.id)

        return self._run(_create())

    def post_to_owner(self, text):
        '''A private message to the owner, for a private job when no private channel is set.'''
        out = self._filtered(text)
        import cletus_reply

        async def _send():
            client = self.gateway.discord_client
            if client is None:
                raise RuntimeError('the discord client is not ready')
            user = client.get_user(int(self.owner_id)) or await client.fetch_user(int(self.owner_id))
            for part in cletus_reply.split_for_channel(out):
                await user.send(part)

        self._run(_send())

    def post_message(self, channel_id, text):
        import discord
        out = self._filtered(text)
        allowed = discord.AllowedMentions(
            everyone=False, roles=False,
            users=[discord.Object(id=int(self.owner_id))])

        import cletus_reply
        parts = cletus_reply.split_for_channel(out)  # the filter already checked the whole text

        async def _send():
            channel = await _channel(self.gateway.discord_client, channel_id)
            for part in parts:
                await channel.send(part, allowed_mentions=allowed)

        self._run(_send())
