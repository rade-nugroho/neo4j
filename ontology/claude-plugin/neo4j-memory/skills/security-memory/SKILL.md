---
name: security-memory
description: Use when auditing smart contracts, hunting bugs, arguing a finding's severity, or looking for prior art on a bug class or protocol, and whenever the user says "memory", "knowledge graph" or "Neo4j". Recalls from and saves to the user's Neo4j security memory through the neo4j-memory MCP tools.
---

# Security memory (Neo4j)

The `neo4j-memory` MCP server is the user's long-term memory for Web3 security work. Recall from it before
answering from general knowledge, and save what the user confirms.

## Tools

- `search(text, limit)`: nodes whose properties contain every word, any order. Start here. Fewer words find more.
- `describe(name)`: one node with its properties and relationships.
- `get_schema()`: labels, relationship types and properties. Call it before writing Cypher.
- `read_cypher(query, params)`: read-only Cypher. Results cap at 500 rows, so aggregate or LIMIT.
- `write_cypher(query, params)`: writes. Only for things the user asked to save.

## What is in the graph

| Need | Where |
|---|---|
| Audit checklist | `Playbook` "Audit Root Cause Question Bank" ← `AuditCategory` (`code` AC, RE, OR, BR…; `scope` Universal or Protocol type) ← `AuditQuestion` (AC-01…: bugClass, question, rootCause, codeSignals, verification, typicalImpact, priority) → `Incident`. Text is Indonesian. |
| Severity arguments | `SeverityCheck` SV-01…SV-12 → `Standard` (Immunefi) ← `Rule` |
| Prior art | `BugReport` "Immunefi #<id>" → `AuditCompetition`, `Severity`, `Researcher`, `Impact`; `Finding` → `AuditReport` (Ackee) → `Protocol`; `Writeup` → `Protocol` |
| The user's own findings | `AuditNote`; read `describe("AuditNote")` first, it returns the convention and a ready write query |

## Audit workflow

1. Classify the protocol and pick categories: all Universal ones plus the matching protocol types.
   `MATCH (q:AuditQuestion)-[:IN_CATEGORY]->(c:AuditCategory) WHERE c.scope = 'Universal' OR c.code IN $codes RETURN q.name, q.priority, q.bugClass, q.question, q.codeSignals, q.verification ORDER BY q.priority, q.name`
2. Work P1 first. Run each question's `codeSignals` on the code and answer with file:line.
3. For a suspicion, look for prior art with `search` on the bug class, then save an `AuditNote` with status `Curiga`
   and a one-sentence exploit hypothesis.
4. Raise to `Bug terkonfirmasi` only when a PoC runs. Never mark `Aman` without naming the code that prevents the bug.
5. Before writing the report, run every `SeverityCheck` question and cite the ones that apply.

## Writing rules

- MERGE on a stable `name`; link new nodes to existing ones; never delete data you did not create.
- Use `AuditNote` for the user's findings, never `BugReport` or `Finding`.
- Never store secrets, private keys or tokens.

## If the tools are missing

The server needs `NEO4J_MCP_TOKEN`. The desktop app does not read `~/.zshrc`, so the token must also be in the
`env` block of `~/.claude/settings.json`. A 401 means the token is missing there or stale. MCP servers load at
session start, so after setting or rotating the token the user must restart Claude.
