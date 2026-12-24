"""Which command action kinds need the owner's confirm on the dashboard (FF-4).

Money, outward-facing and permanent-delete kinds need the dashboard Confirm as well as the order in Discord. Merges need only the owner's Discord button.
Any kind not listed as Discord-only is classed 'dashboard', so a new or unknown kind is dangerous until it is classed here.
"""

DASHBOARD_CONFIRM_KINDS = frozenset({"money", "outward", "permanent_delete"})
DISCORD_ONLY_KINDS = frozenset({"merge"})


def classify(kind) -> str:
    """'discord' for a kind listed as Discord-only; 'dashboard' for everything else, including a missing or unknown kind."""
    if isinstance(kind, str) and kind in DISCORD_ONLY_KINDS:
        return "discord"
    return "dashboard"


def is_dangerous(kind) -> bool:
    """True when the kind needs the owner's dashboard confirm before it may run."""
    return classify(kind) == "dashboard"
