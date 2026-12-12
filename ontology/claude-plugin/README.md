# neo4j-memory plugin

Claude Code plugin for the Neo4j security memory: the `neo4j-memory` MCP server plus a skill that teaches Claude
how to recall from and save to the graph.

Needs `NEO4J_MCP_TOKEN` in the `env` block of `~/.claude/settings.json` (the desktop app does not read
`~/.zshrc`; a shell export only covers `claude` started from a terminal). Install:

    /plugin marketplace add /Users/macbook/neo4j/ontology/claude-plugin
    /plugin install neo4j-memory@projectraven

If `neo4j-memory` is also registered directly (`claude mcp list`), remove that copy so the server is not loaded twice:

    claude mcp remove neo4j-memory --scope user
