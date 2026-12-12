// Foundry Ontology core concepts, modelled in Neo4j 5.26 (community, no APOC).
// Idempotent: every write is a MERGE, so it is safe to re-run.
//   Layer 1  (:Concept)         the concepts and how they relate
//   Layer 2  (:DatasetConcept)  the dataset <-> ontology analogy table
//   Layer 3  design guidance: principles, guidelines, structural topics, best practices,
//            anti-patterns, tool choices and tradeoffs (Foundry "Ontology design" pages)

CREATE CONSTRAINT concept_name IF NOT EXISTS FOR (c:Concept) REQUIRE c.name IS UNIQUE;
CREATE CONSTRAINT dataset_concept_name IF NOT EXISTS FOR (d:DatasetConcept) REQUIRE d.name IS UNIQUE;

// ---------- Layer 1: concepts ----------
UNWIND [
  {name:'Ontology',        kind:'Root',        definition:'Digital twin of an organization: maps datasets and models to object types, properties, link types and action types.'},
  {name:'Object Type',     kind:'Schema',      definition:'Schema definition of a real-world entity or event.', doc:'https://www.palantir.com/docs/foundry/object-link-types/object-types-overview/'},
  {name:'Object',          kind:'Instance',    definition:'A single instance of an object type: one real-world entity or event.'},
  {name:'Object Set',      kind:'Instance',    definition:'A collection of objects: a group of real-world entities or events.'},
  {name:'Property',        kind:'Schema',      definition:'Schema definition of a characteristic of an object type.', doc:'https://www.palantir.com/docs/foundry/object-link-types/properties-overview/'},
  {name:'Property Value',  kind:'Instance',    definition:'The value of a property on one object.'},
  {name:'Shared Property', kind:'Schema',      definition:'A property reusable across multiple object types, with centrally managed metadata.', doc:'https://www.palantir.com/docs/foundry/object-link-types/shared-property-overview/'},
  {name:'Link Type',       kind:'Schema',      definition:'Schema definition of a relationship between two object types.', doc:'https://www.palantir.com/docs/foundry/object-link-types/link-types-overview/'},
  {name:'Link',            kind:'Instance',    definition:'A single instance of a link type between two objects.'},
  {name:'Action Type',     kind:'Schema',      definition:'A set of edits to objects, property values and links applied at once, plus side effects on submission.', doc:'https://www.palantir.com/docs/foundry/action-types/overview/'},
  {name:'Action',          kind:'Instance',    definition:'An application of an action type by an end user.'},
  {name:'Role',            kind:'Security',    definition:'Central permissioning model; grants access to ontology resources at ontology or resource level.', doc:'https://www.palantir.com/docs/foundry/object-permissioning/ontology-permissions/'},
  {name:'Function',        kind:'Logic',       definition:'Code-based logic taking inputs (including objects and object sets) and returning an output.', doc:'https://www.palantir.com/docs/foundry/functions/overview/'},
  {name:'Interface',       kind:'Schema',      definition:'Describes the shape and capabilities of object types; provides polymorphism.', doc:'https://www.palantir.com/docs/foundry/interfaces/interface-overview/'},
  {name:'Object View',     kind:'Application', definition:'Central hub for all information and workflows about one object.', doc:'https://www.palantir.com/docs/foundry/object-views/overview/'}
] AS c
MERGE (n:Concept {name:c.name})
SET n.kind = c.kind, n.definition = c.definition, n.doc = c.doc;

// One UNWIND per relationship type (relationship types can't be parameters without APOC).
UNWIND [['Ontology','Object Type'],['Ontology','Link Type'],['Ontology','Action Type'],['Ontology','Shared Property'],['Ontology','Interface']] AS p
MATCH (a:Concept {name:p[0]}), (b:Concept {name:p[1]}) MERGE (a)-[:CONTAINS]->(b);

MATCH (a:Concept {name:'Ontology'}), (b:Concept {name:'Role'}) MERGE (a)-[:SECURED_BY]->(b);
MATCH (a:Concept {name:'Object Type'}), (b:Concept {name:'Property'}) MERGE (a)-[:HAS_PROPERTY]->(b);
MATCH (a:Concept {name:'Object Type'}), (b:Concept {name:'Shared Property'}) MERGE (a)-[:USES]->(b);
MATCH (a:Concept {name:'Object Type'}), (b:Concept {name:'Interface'}) MERGE (a)-[:IMPLEMENTS]->(b);
MATCH (a:Concept {name:'Object'}), (b:Concept {name:'Property Value'}) MERGE (a)-[:HAS_VALUE]->(b);
MATCH (a:Concept {name:'Object Set'}), (b:Concept {name:'Object'}) MERGE (a)-[:COLLECTION_OF]->(b);
MATCH (a:Concept {name:'Property Value'}), (b:Concept {name:'Property'}) MERGE (a)-[:VALUE_OF]->(b);
MATCH (a:Concept {name:'Shared Property'}), (b:Concept {name:'Property'}) MERGE (a)-[:IS_A]->(b);
MATCH (a:Concept {name:'Link Type'}), (b:Concept {name:'Object Type'}) MERGE (a)-[:FROM]->(b) MERGE (a)-[:TO]->(b);
MATCH (a:Concept {name:'Link'}), (b:Concept {name:'Object'}) MERGE (a)-[:CONNECTS]->(b);
MATCH (a:Concept {name:'Interface'}), (b:Concept {name:'Object Type'}) MERGE (a)-[:DESCRIBES_SHAPE_OF]->(b);

UNWIND [['Object','Object Type'],['Link','Link Type'],['Action','Action Type']] AS p
MATCH (a:Concept {name:p[0]}), (b:Concept {name:p[1]}) MERGE (a)-[:INSTANCE_OF]->(b);

UNWIND ['Object','Property Value','Link'] AS t
MATCH (a:Concept {name:'Action Type'}), (b:Concept {name:t}) MERGE (a)-[:EDITS]->(b);
MATCH (a:Concept {name:'Action Type'}), (b:Concept {name:'Function'}) MERGE (a)-[:MAY_CALL]->(b);

UNWIND ['Object Type','Link Type','Action Type'] AS t
MATCH (a:Concept {name:'Role'}), (b:Concept {name:t}) MERGE (a)-[:GRANTS_ACCESS_TO]->(b);

UNWIND ['Object','Object Set'] AS t
MATCH (a:Concept {name:'Function'}), (b:Concept {name:t}) MERGE (a)-[:TAKES_INPUT]->(b);
MATCH (a:Concept {name:'Function'}), (b:Concept {name:'Property Value'}) MERGE (a)-[:READS]->(b);

MATCH (a:Concept {name:'Object View'}), (b:Concept {name:'Object'}) MERGE (a)-[:HUB_FOR]->(b);
MATCH (a:Concept {name:'Object View'}), (b:Concept {name:'Link'}) MERGE (a)-[:SHOWS]->(b);

// ---------- Layer 2: dataset <-> ontology analogy ----------
UNWIND [['Dataset','Object Type'],['Row','Object'],['Column','Property'],['Field','Property Value'],['Join','Link Type']] AS p
MERGE (d:DatasetConcept {name:p[0]})
WITH d, p
MATCH (c:Concept {name:p[1]})
MERGE (d)-[:ANALOGOUS_TO]->(c);

MATCH (d:DatasetConcept {name:'Dataset'}), (c:Concept {name:'Object Type'}) MERGE (d)-[:BACKS]->(c);


// ---------- Layer 3: design guidance ----------
CREATE CONSTRAINT principle_name IF NOT EXISTS FOR (n:Principle) REQUIRE n.name IS UNIQUE;
CREATE CONSTRAINT guideline_name IF NOT EXISTS FOR (n:Guideline) REQUIRE n.name IS UNIQUE;
CREATE CONSTRAINT topic_name IF NOT EXISTS FOR (n:StructuralTopic) REQUIRE n.name IS UNIQUE;
CREATE CONSTRAINT practice_name IF NOT EXISTS FOR (n:BestPractice) REQUIRE n.name IS UNIQUE;
CREATE CONSTRAINT antipattern_name IF NOT EXISTS FOR (n:AntiPattern) REQUIRE n.name IS UNIQUE;
CREATE CONSTRAINT tool_name IF NOT EXISTS FOR (n:Tool) REQUIRE n.name IS UNIQUE;
CREATE CONSTRAINT tradeoff_name IF NOT EXISTS FOR (n:Tradeoff) REQUIRE n.name IS UNIQUE;
UNWIND [
{name:'Derived Property', kind:'Schema', definition:'Property computed or aggregated from linked objects at query time; stays correct as links change.', is:'Property'},
{name:'Struct', kind:'Schema', definition:'Multi-field property grouping semantically related fields, with main fields and metadata.', is:'Property'},
{name:'Reducer', kind:'Schema', definition:'Surfaces the most relevant value of a multi-valued struct property.'},
{name:'Object-backed Link Type', kind:'Schema', definition:'Link type backed by a linking object type that carries relationship metadata (role, dates, status, allocation).', is:'Link Type'},
{name:'Visibility', kind:'Metadata', definition:'Controls prominence of object types and properties in Object Views, Object Explorer and Quicksearch.'},
{name:'Pipeline', kind:'Logic', definition:'Batch or streaming data transformation that backs object types.'},
{name:'Automation', kind:'Logic', definition:'Event-driven reaction to ontology changes that orchestrates actions or notifications.'},
{name:'Schedule', kind:'Logic', definition:'Time- or event-based orchestration of pipeline builds.'},
{name:'Row-level Security', kind:'Security', definition:'Controls which objects a user can view.'},
{name:'Column-level Security', kind:'Security', definition:'Controls which properties a user can view on visible objects.'},
{name:'Cell-level Security', kind:'Security', definition:'Intersection of row- and column-level restrictions.'}
] AS c
MERGE (n:Concept {name:c.name}) SET n.kind = c.kind, n.definition = c.definition
WITH n, c WHERE c.is IS NOT NULL
MATCH (p:Concept {name:c.is}) MERGE (n)-[:IS_A]->(p);
MATCH (r:Concept {name:'Reducer'}), (s:Concept {name:'Struct'}) MERGE (r)-[:SELECTS_FROM]->(s);
MATCH (l:Concept {name:'Object-backed Link Type'}), (o:Concept {name:'Object Type'}) MERGE (l)-[:BACKED_BY]->(o);
MATCH (i:Concept {name:'Interface'}) MERGE (i)-[:EXTENDS]->(i);
UNWIND ['Object Type','Property'] AS t
MATCH (v:Concept {name:'Visibility'}), (x:Concept {name:t}) MERGE (v)-[:APPLIES_TO]->(x);
MATCH (a:Concept {name:'Automation'}), (x:Concept {name:'Action Type'}) MERGE (a)-[:TRIGGERS]->(x);
MATCH (a:Concept {name:'Schedule'}), (x:Concept {name:'Pipeline'}) MERGE (a)-[:TRIGGERS]->(x);
MATCH (p:Concept {name:'Pipeline'}), (x:Concept {name:'Object Type'}) MERGE (p)-[:BACKS]->(x);
UNWIND ['Row-level Security','Column-level Security'] AS t
MATCH (c:Concept {name:'Cell-level Security'}), (x:Concept {name:t}) MERGE (c)-[:COMBINES]->(x);
UNWIND ['Row-level Security','Column-level Security'] AS t
MATCH (r:Concept {name:'Role'}), (x:Concept {name:t}) MERGE (r)-[:ENFORCED_BY]->(x);
UNWIND [
{name:'Domain-driven design', priority:1, coreIdea:'Model the real world, not the source data.'},
{name:'Do not repeat yourself', priority:2, coreIdea:'If you built the same thing three times, refactor (rule of three).'},
{name:'Open for extension, closed for modification', priority:3, coreIdea:'Protect core models. Enable builders to extend them.'},
{name:'Composition over deep hierarchies', priority:4, coreIdea:'Favor multiple inheritance via interfaces. Keep things pluggable.'}
] AS p
MERGE (n:Principle {name:p.name}) SET n.priority = p.priority, n.coreIdea = p.coreIdea;
MATCH (a:Principle), (b:Principle) WHERE b.priority = a.priority + 1 MERGE (a)-[:TAKES_PRECEDENCE_OVER]->(b);
UNWIND [['Domain-driven design','Object Type'],['Domain-driven design','Link Type'],['Do not repeat yourself','Interface'],['Open for extension, closed for modification','Interface'],['Composition over deep hierarchies','Interface']] AS r
MATCH (p:Principle {name:r[0]}), (c:Concept {name:r[1]}) MERGE (p)-[:SHAPES]->(c);
UNWIND [
{name:'Normalization and derived properties', rule:'Store each fact once. Use derived properties for convenience.', concerns:['Property','Derived Property','Pipeline'], supports:[]},
{name:'Structs', rule:'Group semantically related fields into structs.', concerns:['Struct','Reducer','Property'], supports:['Domain-driven design']},
{name:'Interfaces', rule:'Use interfaces to build reusable, future-proof abstractions.', concerns:['Interface'], supports:['Do not repeat yourself','Open for extension, closed for modification','Composition over deep hierarchies']},
{name:'Links and object-backed link types', rule:'Links should represent semantically meaningful relationships.', concerns:['Link Type','Object-backed Link Type'], supports:['Domain-driven design']},
{name:'Naming conventions', rule:'Optimize for human readability and agent navigability.', concerns:['Object Type','Property','Link Type'], supports:['Domain-driven design']},
{name:'Security design', rule:'Design security semantically, following the principle of least privilege.', concerns:['Role','Row-level Security','Column-level Security','Cell-level Security'], supports:['Do not repeat yourself']}
] AS t
MERGE (n:StructuralTopic {name:t.name}) SET n.rule = t.rule
WITH n, t
CALL (n, t) { UNWIND t.concerns AS c MATCH (x:Concept {name:c}) MERGE (n)-[:CONCERNS]->(x) }
CALL (n, t) { UNWIND t.supports AS p MATCH (x:Principle {name:p}) MERGE (n)-[:SUPPORTS]->(x) };
UNWIND [
['Domain-driven design', ['Identify real-world entities before looking at source schemas','Separate identity from observation','Name things for humans','Model the domain, then map the data','Mark non-semantic types as hidden']],
['Do not repeat yourself', ['Audit for duplicates','Consolidate shared logic','Unify team-specific copies','Apply the rule of three']],
['Open for extension, closed for modification', ['Identify what is essential','Design for extension','Extend rather than modify','Enforce security boundaries']],
['Composition over deep hierarchies', ['Design interfaces around capabilities or roles','Use taxonomic interfaces for aggregation','Target interfaces in workflows','Compose rather than inherit']]
] AS g
MATCH (p:Principle {name:g[0]})
UNWIND range(0, size(g[1])-1) AS i
MERGE (b:BestPractice {name:g[1][i]})
MERGE (b)-[r:PRACTICE_OF]->(p) SET r.order = i + 1;
UNWIND [
['Normalization and derived properties', ['Store each fact in one place','Use derived properties','Monitor performance','Document any denormalization']],
['Structs', ['Identify multi-field properties','Define the struct','Designate a main field','Use reducers','Capture metadata']],
['Interfaces', ['Identify common shapes','Design interfaces around capabilities or taxonomy','Target interfaces in workflows','Extend interfaces for multi-level abstraction','Scaffold now, consolidate later']],
['Links and object-backed link types', ['Validate semantic meaning','Evaluate whether the relationship carries metadata','Expose the right level of detail','Name links for clarity']],
['Naming conventions', ['Establish naming conventions before building','Follow the established conventions','Qualify ambiguous properties','Name links by relationship','Review names with end users']],
['Security design', ['Start restrictive, open up deliberately','Use row-level and column-level security together','Align security with domain boundaries','Avoid duplicating object types for security','Review new ontology paths for access-control consistency']]
] AS g
MATCH (t:StructuralTopic {name:g[0]})
UNWIND range(0, size(g[1])-1) AS i
MERGE (b:BestPractice {name:g[1][i]})
MERGE (b)-[r:PRACTICE_OF]->(t) SET r.order = i + 1;
UNWIND [
{name:'System Silos', description:'Separate object types for the same entity per source system.', solution:'Merge data in pipelines; create unified object types.', causes:['Different teams own different source systems','Uncertainty about how to merge sources','Desire to preserve system-specific fields'], concerns:['Object Type','Pipeline'], violates:['Domain-driven design','Do not repeat yourself']},
{name:'The Kitchen Sink', description:'Including unnecessary technical columns as properties.', solution:'Curate properties intentionally; exclude ETL metadata.', causes:['Just-in-case mentality','Unclear which fields are meaningful','Direct mapping from source without curation','Fear of losing data'], concerns:['Property','Visibility'], violates:['Domain-driven design']},
{name:'Department Silos', description:'Each department creates its own version of shared entities.', solution:'Create shared object types; use properties and links for department-specific data.', causes:['Departments work in isolation','Each team believes its view is unique','No central ontology governance','Teams want control over their data'], concerns:['Object Type','Link Type','Column-level Security'], violates:['Do not repeat yourself']},
{name:'The God Object', description:'One object type represents multiple distinct entities.', solution:'Create distinct object types; use interfaces for shared characteristics.', causes:['Over-abstraction from superficial similarity','Desire to minimize object types','No clear entity definitions','Scope creep'], indicators:['Many frequently-null properties','Property meaning depends on a type property','Asking what kind of object this is','Heavy conditional business rules'], concerns:['Object Type','Interface'], violates:['Domain-driven design','Open for extension, closed for modification','Composition over deep hierarchies']},
{name:'The Golden Hammer', description:'Relying on one tool (actions, pipelines or functions) for every problem.', solution:'Match the tool to the job.', causes:['Familiarity with one tool','Wanting users to control computations','Unfamiliarity with the full platform','Thinking in only one layer'], concerns:['Action Type','Pipeline','Function','Automation','Schedule'], violates:[]},
{name:'Action Sprawl', description:'Many single-property actions instead of cohesive business operations.', solution:'Design actions around business operations that bundle related changes.', causes:['Actions seen as column updates','Incremental building','Not knowing actions can bundle changes','Mimicking CRUD'], indicators:['More than 10 action types per object type','Actions always performed in sequence','Names like Set/Update [Property]','Users complain about too many steps'], concerns:['Action Type'], violates:['Domain-driven design']},
{name:'The Time Machine', description:'Modeling historical versions as separate objects or object types.', solution:'Single object per entity with linked history/amendment objects and time series properties.', causes:['Wanting full change history','Misunderstanding temporal modeling','File-versioning mental model','Unaware of time series or linked history'], indicators:['Multiple objects for one entity at different times','version/revision/isCurrent properties','Object count grows with changes','Users unsure which object to link'], concerns:['Object Type','Object','Link Type'], violates:['Domain-driven design']},
{name:'The Misnomer', description:'Vague, generic or misleading names for ontology elements.', solution:'Use specific, descriptive names; qualify ambiguous properties; name links by relationship.', causes:['Personal shorthand','Source column names carried over','Brevity over clarity','No naming conventions','Assuming context makes meaning obvious'], indicators:['Users ask what a property means','Same name fits multiple concepts','Generic single-word property names','Generic related-to links'], concerns:['Object Type','Property','Link Type'], violates:['Domain-driven design']}
] AS a
MERGE (n:AntiPattern {name:a.name})
SET n.description = a.description, n.solution = a.solution, n.causes = a.causes, n.indicators = a.indicators
WITH n, a
CALL (n, a) { UNWIND a.concerns AS c MATCH (x:Concept {name:c}) MERGE (n)-[:CONCERNS]->(x) }
CALL (n, a) { UNWIND a.violates AS p MATCH (x:Principle {name:p}) MERGE (n)-[:VIOLATES]->(x) };
UNWIND [['The Misnomer','Naming conventions'],['The Kitchen Sink','Normalization and derived properties'],['The God Object','Interfaces'],['Department Silos','Security design']] AS r
MATCH (a:AntiPattern {name:r[0]}), (t:StructuralTopic {name:r[1]}) MERGE (t)-[:PREVENTS]->(a);
MATCH (a:AntiPattern {name:'The God Object'}), (b:AntiPattern {name:'Department Silos'}) MERGE (b)-[:RELATED_TO]->(a);
UNWIND [
{name:'Action types', concept:'Action Type', bestFor:'Human decisions, user-initiated edits to one or a few objects, input-driven changes applied immediately.', notIdealFor:'Batch calculations, scheduled updates, event-driven reactions without humans.'},
{name:'Pipelines (batch)', concept:'Pipeline', bestFor:'Batch processing, aggregations, cleansing, enrichment, pre-computing derived values.', notIdealFor:'Real-time reactions to object changes, logic requiring human input.'},
{name:'Pipelines (streaming)', concept:'Pipeline', bestFor:'Continuous low-latency processing as source data arrives.', notIdealFor:'Infrequent updates, human input, reacting to ontology-level events.'},
{name:'Automations', concept:'Automation', bestFor:'Event-driven reactions to ontology changes, orchestrating actions or notifications.', notIdealFor:'Heavy data processing, complex joins, human judgment.'},
{name:'Functions', concept:'Function', bestFor:'Complex real-time computations across objects, validation, values depending on live ontology state.', notIdealFor:'Simple derivations computable in a pipeline, large batch processing.'},
{name:'Schedules', concept:'Schedule', bestFor:'Recurring pipeline builds, time- or event-based data refresh.', notIdealFor:'Real-time reactions to individual object changes.'}
] AS t
MERGE (n:Tool {name:t.name}) SET n.bestFor = t.bestFor, n.notIdealFor = t.notIdealFor
WITH n, t
MATCH (c:Concept {name:t.concept}), (a:AntiPattern {name:'The Golden Hammer'})
MERGE (n)-[:IS]->(c)
MERGE (a)-[:AVOIDED_BY_CHOOSING]->(n);
UNWIND [
{n:1, name:'Model reality, not systems', text:'Object types represent real-world entities, not source systems or departments.', principle:'Domain-driven design'},
{n:2, name:'Curate intentionally', text:'Every property should have clear business or technical value.', topic:'Normalization and derived properties'},
{n:3, name:'Prioritize what users see', text:'Use visibility to make core types and key properties prominent and hide technical resources.', concept:'Visibility'},
{n:4, name:'Collaborate across teams', text:'Involve stakeholders from multiple teams; silos cause duplication.', principle:'Do not repeat yourself'},
{n:5, name:'Keep object types focused', text:'Each object type represents one distinct entity.', principle:'Domain-driven design'},
{n:6, name:'Choose the right tool', text:'Action types for human or agentic decisions, pipelines for automated transformations.', antiPattern:'The Golden Hammer'},
{n:7, name:'Use interfaces for abstraction', text:'Model shared characteristics with interfaces rather than wide, sparse object types.', principle:'Composition over deep hierarchies'},
{n:8, name:'Document your decisions', text:'Document object types, properties and links in Ontology Manager.'},
{n:9, name:'Validate against real business questions', text:'Run task-based analytical exercises to confirm people and agents can navigate the ontology.'}
] AS g
MERGE (n:Guideline {name:g.name}) SET n.number = g.n, n.text = g.text
WITH n, g
OPTIONAL MATCH (p:Principle {name:g.principle})
OPTIONAL MATCH (t:StructuralTopic {name:g.topic})
OPTIONAL MATCH (c:Concept {name:g.concept})
OPTIONAL MATCH (a:AntiPattern {name:g.antiPattern})
FOREACH (x IN [y IN [p, t, c, a] WHERE y IS NOT NULL] | MERGE (n)-[:GROUNDED_IN]->(x));
UNWIND [
{name:'Steer toward good design without being a roadblock', detail:'Under a tight deadline, build something reasonable now with a clear path to improvement.'},
{name:'Name the tradeoffs explicitly', detail:'When recommending a shortcut, explain what is traded away and when it might matter.'},
{name:'Prefer incremental improvement over big-bang refactors', detail:'An imperfect ontology in use beats a perfect one still being designed.'},
{name:'Defend the critical invariants', detail:'Naming quality, semantic clarity and security design are hard to fix later; cut corners elsewhere.'}
] AS t
MERGE (n:Tradeoff {name:t.name}) SET n.detail = t.detail
WITH n
MATCH (p:Principle) MERGE (n)-[:TEMPERS]->(p);
UNWIND ['Naming conventions','Security design'] AS t
MATCH (d:Tradeoff {name:'Defend the critical invariants'}), (x:StructuralTopic {name:t}) MERGE (d)-[:PROTECTS]->(x);
MATCH (n) RETURN labels(n)[0] AS label, count(*) AS nodes ORDER BY label;
