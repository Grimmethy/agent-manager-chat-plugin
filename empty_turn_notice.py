"""Empty-turn notice helper (HUB0076 1/2).

Pure function: builds the emptyReason and the italic detail line shown when a local chat
turn ends with no answer. Makes no model or network calls.

Assumed frame shape (UNVERIFIED: agent-manager src/local-tool-client.js ~836-859 was not
readable from this checkout, so these names are assumptions -- verify, and change only
this extractor if they differ):
  final_event['doneReason']            -> str, optional
  final_event['usage']['prompt_tokens']     -> int, optional
  final_event['usage']['completion_tokens'] -> int, optional
  final_event['usage']['context_size']      -> int, optional (context window, from the frame)
"""

UNKNOWN_REASON = "unknown"


def _as_int(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    return None


def empty_turn_detail(final_event: dict, tool_count: int) -> tuple[str, str]:
    frame = final_event if isinstance(final_event, dict) else {}

    reason = frame.get("doneReason")
    if not isinstance(reason, str) or not reason:
        reason = UNKNOWN_REASON

    usage = frame.get("usage")
    if not isinstance(usage, dict):
        usage = {}
    prompt = _as_int(usage.get("prompt_tokens")) or 0
    completion = _as_int(usage.get("completion_tokens")) or 0
    ctx = _as_int(usage.get("context_size"))

    n = _as_int(tool_count) or 0

    head = f"*(No answer: done_reason {reason} after {n} tool calls"
    if ctx and ctx > 0 and (prompt or completion):
        # Whole thousands, rounded to nearest (assumption: verify against the spec).
        used_k = round((prompt + completion) / 1000)
        ctx_k = round(ctx / 1000)
        detail = f"{head}, {used_k}k of {ctx_k}k context used.)*"
    else:
        detail = f"{head}.)*"
    return reason, detail
