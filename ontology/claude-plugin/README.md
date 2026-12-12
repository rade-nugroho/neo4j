# neo4j-memory plugin

Claude Code plugin for the Neo4j security memory: the `neo4j-memory` MCP server plus a `security-memory` skill that
teaches Claude how to recall from and save to the graph.

## Setup

1. Get the plugin folder. Clone the repo and switch to the branch that has it:

       git clone --branch ontology-memory https://github.com/rade-nugroho/neo4j.git

2. Give Claude the token. Copy the value of `SERVICE_PASSWORD_64_MCPTOKEN` from the `neo4j` service's environment
   variables in Coolify and add it to `~/.claude/settings.json`:

       {
         "env": {
           "NEO4J_MCP_TOKEN": "<paste the token here>"
         }
       }

   The desktop app does not read `~/.zshrc`, so a shell export only covers `claude` started from a terminal. If the
   file already has other settings, add only the `env` entry. Never commit the token.

3. Install the plugin, using the path where you cloned the repo:

       claude plugin marketplace add /path/to/neo4j/ontology/claude-plugin
       claude plugin install neo4j-memory@projectraven

   Inside Claude Code the same commands are `/plugin marketplace add …` and `/plugin install …`. They are not shell
   commands.

4. Restart Claude (Cmd+Q, then reopen) and check the connection:

       claude mcp list

   `plugin:neo4j-memory:neo4j-memory` should show `✔ Connected`.

Every new session then has the five memory tools (`search`, `describe`, `get_schema`, `read_cypher`, `write_cypher`)
and the `security-memory` skill.

## Notes

- The plugin is read in place from the cloned folder. Do not move or delete it after installing; edits take effect
  at the next session start.
- If `neo4j-memory` is also registered directly (`claude mcp list` shows it without the `plugin:` prefix), remove
  that copy so the server is not loaded twice:

      claude mcp remove neo4j-memory --scope user

- After a token rotation, update `~/.claude/settings.json` (and `~/.zshrc`, if the token is exported there too) and
  restart Claude.

## Troubleshooting

- **401 / "Server rejected the configured Authorization header"**: the token in `~/.claude/settings.json` is missing
  or out of date.
- **"Couldn't start sign-in for neo4j-memory"**: ignore the sign-in button. The server uses a static token and has
  no sign-in.
- **Tools missing in an open session**: MCP servers load at session start, so open a new session.
