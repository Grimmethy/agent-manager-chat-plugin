"""Cletus community profile (FF-1 of the Cletus community feature).

The third Cletus profile: a static description read when a Discord message event arrives.
Nothing here runs on a timer. Fields marked OWNER are filled in by the shop owner.

Sharing filter C1/C2 is applied by FF-2 of the same entry. Replies go to Outreach's queue,
and Outreach owns the 95% counter.
"""

# OWNER: replace this text with the shop's voice.
SHOP_VOICE = (
    "OWNER: describe the shop's voice here. Until it is written, Cletus speaks plainly, "
    "briefly and kindly, and says when he does not know something."
)

# Public sources only. OWNER: list the concrete public locations.
SOURCES = {
    "public_repos": [],
    "feature_forge_public_parts": [],
    "monocle_research_files": [],
    "daily_summaries": [],
}

# OWNER: the Discord channel ID of the clankers and AI tech channel. Placeholder until set.
CLANKERS_CHANNEL_ID = "OWNER_SET_CHANNEL_ID"

# Place: the clankers and AI tech channel and its threads only.
PLACE = {"channel_id": CLANKERS_CHANNEL_ID, "include_threads": True}

# Tools: an explicit allowlist. No GitHub write and no browser.
TOOLS = ("github_read", "discord_reply")

SHARING_FILTER = "C1/C2"

REPLY_ROUTE = "outreach_queue"


def in_place(channel_id, parent_id=None, place=PLACE):
    """True when a message is in the clankers channel itself, or in a thread whose parent is that channel."""
    target = place["channel_id"]
    if channel_id == target:
        return True
    return bool(place.get("include_threads")) and parent_id == target


def route_reply(reply_text, outreach_queue):
    """Put a reply on Outreach's queue, tagged with the sharing filter. Outreach decides what happens next."""
    if not isinstance(outreach_queue, list):
        raise TypeError("outreach_queue must be a list")
    item = {"text": reply_text, "sharing_filter": SHARING_FILTER}
    outreach_queue.append(item)
    return item
