#!/bin/sh
# The claude CLI for an answer that is only text (claude_client.generate(text_only=True)): no tools, no MCP server, and no settings,
# hooks, memory or instructions of the person whose machine this is. --restricted is what keeps files out: without it the CLI attaches
# a file of this machine to the prompt wherever the text says @/path, also when a member of the server wrote it (seen 2026-12-29).
# All come last, after every argument claude-client.js passes.
export CLAUDE_CODE_DISABLE_AUTO_MEMORY=1
exec "${CHAT_REAL_CLAUDE_BIN:-claude}" "$@" --tools "" --strict-mcp-config --setting-sources "" --restricted --disallowedTools "mcp__*"
