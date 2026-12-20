#!/bin/sh
# The claude CLI for a read-only chat turn (claude_client.generate(read_only=True)). --tools limits the built-in tools that exist at
# all, and --strict-mcp-config with no --mcp-config loads no MCP server. Both come last, after every argument claude-client.js passes.
exec "${CHAT_REAL_CLAUDE_BIN:-claude}" "$@" --tools Read,Grep,Glob --strict-mcp-config
