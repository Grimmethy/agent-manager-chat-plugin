"""Empty turn detail -- determines the reason and generates a detail message for
empty replies (HUB0076 sibling piece).

Reads final_event fields:
  - doneReason (str, optional): the model's stop reason (e.g. 'length', 'stop', etc.)
  - usage (object, optional): token usage with prompt/completion counts

Returns (emptyReason, detailText) tuple where:
  - emptyReason: 'length' if doneReason was 'length', else 'unknown'
  - detailText: human-readable explanation including tool count and token figures if available
"""


def empty_turn_detail(final_event: dict, tool_count: int) -> tuple[str, str]:
    """Determine why the turn was empty and generate a detail message.
    
    Args:
        final_event: The final event from the model with doneReason and usage
        tool_count: Number of tool calls made in this turn
        
    Returns:
        Tuple of (emptyReason, detailText) where:
        - emptyReason: 'length' if doneReason was 'length', else 'unknown'
        - detailText: Human-readable explanation
    """
    # Determine the reason
    done_reason = final_event.get("doneReason")
    if done_reason == "length":
        empty_reason = "length"
    else:
        empty_reason = "unknown"
    
    # Build detail text
    parts = []
    
    # Add reason
    if empty_reason == "length":
        parts.append("done_reason length")
    else:
        parts.append("done_reason unknown")
    
    # Add tool count
    parts.append(f"{tool_count} tool{'s' if tool_count != 1 else ''}")
    
    # Add usage info if available
    usage = final_event.get("usage")
    if usage:
        prompt_tokens = usage.get("prompt")
        completion_tokens = usage.get("completion")
        if prompt_tokens is not None:
            parts.append(f"{prompt_tokens} prompt token{'s' if prompt_tokens != 1 else ''}")
        if completion_tokens is not None:
            parts.append(f"{completion_tokens} completion token{'s' if completion_tokens != 1 else ''}")
    
    # Join with spaces and add period
    detail_text = " ".join(parts) + "."
    
    return empty_reason, detail_text
