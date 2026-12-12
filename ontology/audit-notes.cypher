// AuditNote: the user's own audit findings and observations in the memory graph.
// Run each statement through write_cypher (statements are separated by a blank line). Idempotent.

CREATE CONSTRAINT IF NOT EXISTS FOR (n:AuditNote) REQUIRE n.name IS UNIQUE;

CREATE CONSTRAINT IF NOT EXISTS FOR (n:Convention) REQUIRE n.name IS UNIQUE;

CREATE INDEX IF NOT EXISTS FOR (n:AuditNote) ON (n.project);

MERGE (c:Convention {name: 'AuditNote'})
SET c.purpose = 'One finding, suspicion or checked-and-safe result from the user\'s own audits. Do not use BugReport (Immunefi competition reports) or Finding (Ackee audit findings) for this.',
    c.naming = 'name = "<project>: <short title>", unique and stable; MERGE on it so re-saving updates the note.',
    c.properties = [
      'project: protocol or program being audited (required)',
      'title: one-line statement of the issue (required)',
      'status: Belum dicek | Curiga | Bug terkonfirmasi | Aman | Tidak relevan (required; same values as the Playbook)',
      'severity: Critical | High | Medium | Low | Insight (when status is Curiga or Bug terkonfirmasi)',
      'location: file:line or contract.function',
      'text: what is wrong and why; for Aman, the code line that prevents the bug',
      'hypothesis: one-sentence exploit hypothesis (required for Curiga)',
      'poc: PoC test name or path (required for Bug terkonfirmasi)',
      'created, updated: dates'],
    c.relationships = [
      '(AuditNote)-[:ANSWERS]->(AuditQuestion): the checklist question it answers',
      '(AuditNote)-[:HAS_SEVERITY]->(Severity)',
      '(AuditNote)-[:ABOUT]->(Protocol): MERGE the protocol by name',
      '(AuditNote)-[:SIMILAR_TO]->(BugReport | Finding | Incident | Writeup): prior art for the same bug class',
      '(AuditNote)-[:SUPPORTED_BY]->(SeverityCheck): severity rules used to argue the severity'],
    c.example = 'MERGE (n:AuditNote {name: $project + \': \' + $title}) ON CREATE SET n.created = date() SET n.project = $project, n.title = $title, n.status = $status, n.severity = $severity, n.location = $location, n.text = $text, n.updated = date() MERGE (p:Protocol {name: $project}) MERGE (n)-[:ABOUT]->(p) WITH n MATCH (q:AuditQuestion {name: $question}) MERGE (n)-[:ANSWERS]->(q) WITH n MATCH (s:Severity {name: $severity}) MERGE (n)-[:HAS_SEVERITY]->(s)',
    c.rules = ['Never write secrets, private keys or unreleased exploit code for live funds.',
               'Do not mark Aman without naming the code that prevents the bug.',
               'Do not delete other notes; update status instead.'];

MATCH (c:Convention {name: 'AuditNote'}), (p:Playbook {name: 'Audit Root Cause Question Bank'})
MERGE (c)-[:APPLIES_TO]->(p);
