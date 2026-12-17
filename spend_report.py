"""Spend and limits report (accounts entry FF-1, chat plugin side): a pure function from what the caller read.

build_report(accounts, usages, lanes) never reads a file, makes a call or reads a clock. The caller passes in
  accounts -- accounts.public_view output: [{'label', 'host', 'live'}, ...]
  usages   -- {label: usage.read_usage(...) result or None}
  lanes    -- the number of cloud lanes that are on, or None when the caller does not know.
Failure states come back as data: an account whose usage cannot be read is status 'unknown' with the reason, never a guessed
percentage; a lane count that is missing or not a whole number is count None with the reason. Per-profession spend is not
recorded anywhere yet, so it is reported as 'not recorded yet'. No token, token path or file path is ever returned.
"""

# The cost warning shows when MORE than this many cloud lanes are on. Source: owner answer 2026-12-16, Round 4 answer 2 in
# design-multi-chat-professions-2026-12-16.md ("Going above three shows a small 'are you sure' info box ... heavy cost"); the same
# document says there is NO cap on lanes, so this number only decides when the warning shows and limits nothing.
COST_WARNING_ABOVE_LANES = 3

PROFESSION_SPEND_STATUS = "not recorded yet"


def _account_row(account, usage):
    row = {"label": account.get("label"), "host": account.get("host"), "live": bool(account.get("live"))}
    if not isinstance(usage, dict):
        row.update({
            "status": "unknown",
            "reason": "no usage snapshot for this account: it is missing, unreadable or not valid",
            "fiveHour": None,
            "weekly": None,
            "stale": None,
        })
        return row
    row.update({
        "status": "ok",
        "reason": None,
        "fiveHour": usage.get("fiveHour"),
        "weekly": usage.get("weekly"),
        "stale": bool(usage.get("stale")),
    })
    return row


def _lanes(lanes):
    if lanes is None:
        return {"count": None, "reason": "the caller did not give a lane count"}
    if isinstance(lanes, bool) or not isinstance(lanes, int) or lanes < 0:
        return {"count": None, "reason": "the lane count is not a whole number of zero or more"}
    return {"count": lanes, "reason": None}


def _cost_warning(lane_count):
    active = lane_count is not None and lane_count > COST_WARNING_ABOVE_LANES
    return {
        "active": active,
        "aboveLanes": COST_WARNING_ABOVE_LANES,
        "text": "That many cloud lanes can easily incur heavy cost." if active else None,
    }


def build_report(accounts, usages, lanes):
    usages = usages if isinstance(usages, dict) else {}
    rows = [_account_row(a, usages.get(a.get("label"))) for a in (accounts or []) if isinstance(a, dict)]
    lane_info = _lanes(lanes)
    return {
        "accounts": rows,
        "lanes": lane_info,
        "costWarning": _cost_warning(lane_info["count"]),
        "professions": {"status": PROFESSION_SPEND_STATUS, "items": []},
    }
