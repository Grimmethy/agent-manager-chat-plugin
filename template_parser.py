"""Parsing and validation of SAVE-TEMPLATE blocks authored in Chat.

Pure logic: no I/O and no HTTP. This module must import without `requests`, without
template_store and without PROMPTFORGE_URL. The kind registry (KINDS) lives in
template_store and is passed to _validate, so this module holds no shared state.
"""
import re

MAX_KEY_LEN = 60
MAX_TEXT_LEN = 1500
MIN_TEXT_LEN = 20

_BLOCK_RE = re.compile(
    r"^[ \t]*SAVE-TEMPLATE:[ \t]*(?P<kind>[A-Za-z_-]+)[ \t]*\|[ \t]*(?P<key>[^\n]*)\n"
    r"(?P<text>.*?)"
    r"^[ \t]*END-TEMPLATE[ \t]*$",
    re.MULTILINE | re.DOTALL,
)


def _clean_text(raw: str) -> str:
    text = raw.strip()
    # models like to wrap the body in a code fence or add a folded-scalar header
    text = re.sub(r"^```[a-z]*\s*\n?", "", text)
    text = re.sub(r"\n?```\s*$", "", text)
    text = re.sub(r"^[A-Za-z0-9 _-]+:\s*>\s*\n", "", text)  # "key: >" header line
    return " ".join(text.split())


def parse_blocks(response: str):
    """Returns (cleaned_response_without_blocks, [ {kind,key,text} ... ])."""
    blocks = [
        {"kind": m.group("kind").lower(), "key": m.group("key").strip(), "text": _clean_text(m.group("text"))}
        for m in _BLOCK_RE.finditer(response)
    ]
    return _BLOCK_RE.sub("", response).rstrip() + "\n", blocks


def _validate(block: dict, kinds: dict):
    """Returns an error message, or None when the block is valid. `kinds` is the registry."""
    kind = kinds.get(block["kind"])
    if not kind:
        return f"unknown template kind '{block['kind']}' (known: {', '.join(sorted(kinds))})"
    key = block["key"]
    if not key or len(key) > MAX_KEY_LEN or re.search(r"[:\[\]{}#&*!|>'\"%@`]", key):
        return f"template name '{key}' is empty, too long, or contains YAML-special characters"
    if len(block["text"]) < MIN_TEXT_LEN or len(block["text"]) > MAX_TEXT_LEN:
        return f"template text must be {MIN_TEXT_LEN}-{MAX_TEXT_LEN} characters (got {len(block['text'])})"
    return None
