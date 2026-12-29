# FF-6 Cletus thread readiness (step 1 of 5)

This document records what the Cletus community profile needs before it can run live in a job thread. It changes no code. Each claim is marked verified (with a cited line) or unverified.

## Current state

No code opens a job thread. Nothing in the repo creates a thread for the Cletus community profile.

`CletusCommunityProfile.handle_message(self, thread, message)` (`cletus_community_profile.py:110`) drafts a reply only inside the `thread` it is given. Its `_draft_reply` sets `author_id` to `self.owner_id`, and `_publish_reply` queues the reply with Outreach and then releases it through `guard_and_send_async`.

The caller is `cletus_reply.py:851`, which passes `profile.handle_message` and a `thread` dict built from the incoming Discord channel (`id`, `parent_id`, `channel_id`). `handle_message` is called from `cletus_reply.py` only. A test in `test_cletus_community.py:137` also calls it directly.

The clankers channel is a placeholder. `cletus_community_profile.py:42` sets `CLANKERS_CHANNEL_ID = "OWNER_SET_CHANNEL_ID"`, which is not a real channel id. `PLACE` at line 45 is built from it. `discord_gateway.py:50` raises `RuntimeError` at start-up while the value is still the placeholder.

## Verified facts

- `cletus_community_profile.py:42`: `CLANKERS_CHANNEL_ID` is the placeholder string `OWNER_SET_CHANNEL_ID`.
- `cletus_community_profile.py:45`: `PLACE` uses `CLANKERS_CHANNEL_ID` with `include_threads: True`.
- `discord_gateway.py:50`: the gateway refuses to start while the clankers channel id is the placeholder, and the error names `CLANKERS_CHANNEL_ID` in `cletus_community_profile.py`.
- `cletus_community_profile.py:110`: `async def handle_message(self, thread, message)`.
- `cletus_reply.py:851`: the only production caller of `handle_message`.
- `outreach_posting.py:44`: `async def create_thread(self, channel_id, name, message_id=None)`.
- `outreach_posting.py:130`: `thread = await client.create_thread(channel_id, f"[Project] {project_name}")`. This is the existing `create_thread` call pattern: a channel id plus a name, returning a thread object.
- `cletus_discord_config.py:15`: `REQUIRED = ('channel_id', 'owner_user_id', 'token_file')`. The Discord owner account is configured as `owner_user_id`.
- `cletus-discord.example.toml:4`: `owner_user_id` is documented as the only account that may command the bot (required).

## Unverified facts

- The `create_thread` pattern is verified only as a call shape in `outreach_posting.py`. The exact client class that provides it is unverified.
- `CletusCommunityProfile.__init__(owner_id, outreach_poster, ...)` at `cletus_community_profile.py:89-90` was cited by the earlier pass. It was not re-read in this step. Treat it as unverified.
- The owner id config key: the contract name `owner_id` is unverified. The config key in use is `owner_user_id` (verified above). Whether `owner_id` is read from config anywhere is unverified.
- FF-4 task-event fields (`job_id`, `task_id`, `state` with values building|in_review|merged|stopped, `private`, `source_channel_id`, `stop_reason`, `merged_summary`): unverified. A search for `task_event` returned nothing, so no task-event type exists in the repo.
- The FF-4 callback point: unverified. No callback has been located. `stop_reason` has several hits, but their locations were not checked in this step.

## Config keys

- `owner_id`: unverified. The config key in the repo is `owner_user_id` (found at `cletus_discord_config.py:15`, see Verified facts).
- `clankers_channel_id`: missing. The only evidence is the placeholder constant `CLANKERS_CHANNEL_ID` at `cletus_community_profile.py:42`. No config-file key of this name was found.
- `private_channel_id`: assuming missing - verify.
- `job_store_path`: assuming missing - verify.

## Open blockers

These are not built in this step. They belong to later steps of FF-6.

- Thread-open trigger: no task-event or callback exists yet, so nothing opens a job thread.
- Job message and job thread modules named in the shared contract (`job_messages.py`, `job_threads.py`, `job_comments.py`): not present.
- Job comment routing: not present.
- Placeholder `CLANKERS_CHANNEL_ID` (`cletus_community_profile.py:42`): the owner must set it to a real channel id. Until then `discord_gateway.py:50` blocks start-up.
- 375 px clankers check: a phone-width check of the clankers channel view. This cannot run in the draft sandbox.
- Owner sets `CLANKERS_CHANNEL_ID`: the owner must set a real channel id in config. This is manual.

## Post-merge checks

(a) Run the 375 px clankers check on a phone-width view of the clankers channel.
(b) The owner sets `CLANKERS_CHANNEL_ID` to a real channel id in config.

Both are human or live checks and cannot run in the draft sandbox.
