#!/bin/sh
# The claude CLI for an answer that is only text (claude_client.generate(text_only=True)): no tools, no MCP server, and no settings,
# hooks or instructions of the person whose machine this is. All come last, after every argument claude-client.js passes.
exec "${CHAT_REAL_CLAUDE_BIN:-claude}" "$@" --tools "" --strict-mcp-config --setting-sources ""
