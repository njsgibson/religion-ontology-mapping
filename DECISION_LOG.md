# Architecture & Decision Log
*An append-only log of architectural choices, scoping rules, and data modeling decisions for the Religious Mapping Project.*

### 2026-03-11: Exclusion of Instance-Level Authorities (TGN, ULAN, CONA)
* **Context:** The Getty vocabularies offer massive datasets for specific places (TGN), historical people (ULAN), and artworks (CONA). 
* **Decision:** We are strictly excluding these from the ingest pipeline.
* **Reasoning:** This ontology is scoped to conceptual architecture (e.g., "What is a Cathedral?", "What is a Monk?") rather than cataloging real-world instances (e.g., "Washington National Cathedral", "Martin Luther"). This keeps the graph conceptually pure and lightweight.

### 2026-03-11: AAT Polyhierarchy & Preferred Paths
* **Context:** Getty AAT allows concepts to have multiple parents (polyhierarchy), which breaks standard linear breadcrumb trails in tabular data.
* **Decision:** We use a "Hybrid Approach" for AAT. The `Hierarchy_Path` column uses `gvp:parentString` to map only the single, preferred top-down path. However, the `Parent_IDs` column captures all immediate parent IDs separated by pipes (`|`).
* **Reasoning:** This ensures the CSV remains human-readable and easily traversable for UI/display purposes, while preserving the true multi-parent graph logic for backend data linking.

### 2026-03-11: Bounding LCSH with Depth Limits
* **Context:** Library of Congress Subject Headings (LCSH) is a highly associative network, not a strict taxonomy. Unbounded recursive crawls lead to severe semantic drift (e.g., crawling from "Christian Sects" all the way into general "Finance" or "Biology" sub-topics).
* **Decision:** LCSH ingestion scripts must use a hard `MAX_DEPTH` cutoff (currently set to 7).
* **Reasoning:** Pruning the branches at Level 6 successfully captures specific denominations and groups ("Collective Persons") while aggressively cutting off the associative metadata "noise."

### 2026-03-11: LOINC Hierarchy Flattening
* **Context:** LOINC is a clinical observation catalog, not a taxonomic ontology. It lacks standard parent/child broader/narrower relationships.
* **Decision:** For LOINC, we construct a synthetic 2-level hierarchy using the concept's "Component" axis as the parent (e.g., Component > Primary_Label).
* **Reasoning:** This allows LOINC terms to fit into our 14-column schema's Hierarchy_Path requirement without requiring us to build an artificial ontology tree from scratch.

### 2026-03-11: Right-Sizing Caching Strategies
* **Context:** Different vocabularies require different API interactions. Some (like Getty AAT and ELSST) require hundreds of individual HTTP requests. Others (like HL7) return the entire ontology in a single, small JSON payload.
* **Decision:** "Smart Resume" client-side caching is strictly reserved for high-latency, iterative crawls (AAT, ELSST, LCSH). Scripts that rely on bulk file downloads (HL7, TGM) will intentionally overwrite their CSVs on each run.
* **Reasoning:** Adding per-concept caching to in-memory processing of a bulk file adds unnecessary code complexity with no performance benefit.

### 2026-03-11: Preservation of Description Logic (SNOMED CT)
* **Context:** SNOMED CT uses strict Description Logic, separating concepts into "Primitive" (lacking sufficient defining relationships) and "Fully Defined" (having necessary and sufficient relationships).
* **Decision:** We actively extract this status from SNOMED CT's `definitionStatus` property and map it directly into our `Concept_Type` column as `owl:Class (Primitive)` or `owl:Class (Fully Defined)`.
* **Reasoning:** Preserving this native semantic distinction ensures that future inferencing engines or ontology tools know exactly which SNOMED concepts can be automatically classified versus those that require human mapping.

### 2026-03-12: Schema iteration for SSSOM readiness
* **Context:** During TGM extraction QA, I noticed that the ontology contains crosswalks to other vocabularies (e.g., AAT, LCSH) stored in `skos:note` and `owl:sameAs`.
* **Decision:** Iterated the central schema from 14 to 15 columns, adding a dedicated `Crosswalks` column.
* **Reasoning:** Extracting and isolating extant native mapping data into its own column helps prepare the dataset for future SSSOM concept harmonization.

### 2026-03-12: Exclusion of internal associative links from the core ingestion schema  
* **Context:** During the pipeline upgrades for complex graph-based ontologies (specifically Getty AAT's `skos:related` and SNOMED CT's defining relationships/attributes), an audit revealed that internal lateral links were being successfully queried but intentionally dropped during the primary data extraction phase (Cell 1). The architectural question was raised: Should the core target schema be expanded from 15 to 16 columns to permanently capture these internal concept associations (e.g., a `Related_Concepts` column)?
* **Decision:** We will maintain the 15-column schema and discard internal lateral/associative links during Cell 1 data extraction. Lateral links will still be used as temporary scaffolding during the Lateral Discovery phase (Cell 2) to identify missing hierarchical seeds, after which they are dropped.
* **Reasoning:** The ultimate goal is to facilitate cross-ontology mapping using the Simple Standard for Sharing Ontological Mappings (SSSOM). SSSOM is designed to document external equivalence (Concept A = Concept B), which we handle via the `Crosswalks` column. It is not designed to reconstruct the internal associative graph of a single vocabulary (which is the domain of RDF/OWL). Further, flattening multi-typed, complex graph edges (e.g., SNOMED's "Interprets" or "Has interpretation" attributes) into a single CSV column creates dense, unreadable, and heavily encoded strings (e.g., `363714003:300803002 | 363713009:371150009`). This breaks the human-readability requirement of the dataset and vastly complicates downstream parsing. Finally, for the purposes of downstream harmonization, the existing schema--that is, the combination of `Formal_Label`, `Synonyms`, `Description`, and `Hierarchy_Path`--ought to provide sufficient semantic context.

### 2026-03-13: Shift to Bulk RDF/N-Triples Parsing for Institutional Ontologies
* **Context:** Initial ingestion scripts relied on recursive depth-first crawls via REST APIs. While effective for smaller subsets (e.g., targeted LCDGT queries), deep recursive calls to institutional servers (like the Library of Congress) triggered aggressive rate limiting. Despite implementing strict API politeness (persistent Keep-Alive sessions, exponential backoff, and failure queues), extraction remained prohibitively slow and prone to 503 Service Unavailable errors.
* **Decision:** For all external ontologies that provide complete vocabulary dumps, the pipeline will default to local bulk ingestion (Strategy A) rather than live API scraping (Strategy B). 
* **Reasoning:** Parsing SKOS/RDF N-Triples (`.nt`) files in-memory using Python's `rdflib` reduces extraction time from hours to seconds and guarantees zero data loss from dropped network connections. Bulk raw files are manually downloaded and placed in `data/external/` to strictly separate third-party source data from pipeline-generated outputs (`data/raw/`).

### 2026-03-13: Ephemeral "Inbox" Workflow for Lateral Discovery
* **Context:** The lateral discovery workflow (mining `skos:related` links) requires multiple iterative passes as new seeds are added. Previously, this ran the risk of repeatedly suggesting the same irrelevant "cousin" concepts that a human reviewer had already decided to ignore.
* **Decision:** We implemented a "Stateful Inbox" workflow using a single, ephemeral `lateral_candidates.csv` file. The discovery script reads this file to build an in-memory "Do Not Suggest" suppression list, tags net-new discoveries with an incrementing `Discovery_Pass` integer, and sorts the newest candidates to the top.
* **Reasoning:** This allows the pipeline to "remember" human rejections simply by leaving them in the CSV. It prevents redundant human review while keeping the repository free of permanent, cluttering history log files. Once a vocabulary is fully mapped, the ephemeral candidate CSV is safely deleted.

### 2026-03-17: Synthesizing CURIEs for Non-LOD Sources
* **Context:** Several prioritized vocabularies (e.g., ASCRG, ONS Census classifications, and ARDA) are published as flat spreadsheets or HTML tables rather than Linked Open Data (LOD). They possess local alphanumeric codes but lack globally unique, resolvable Semantic Web URIs. However, the downstream Simple Standard for Sharing Ontology Mappings (SSSOM) requires stable primary keys (CURIEs).
* **Decision:** For non-LOD sources, the pipeline synthesizes a CURIE by concatenating the registered `SOURCE_PREFIX` with the source's native internal identifier (e.g., `ASCRG:151111`, `ONS:religion-001`, `ARDA:393`). The formal `URI` column in the schema is intentionally left blank unless a stable, concept-specific web URL exists to act as a functional surrogate (as was done with ARDA's profile pages). 
* **Reasoning:** SSSOM harmonization relies fundamentally on distinct identifiers. Synthesizing a CURIE ensures these valuable sociological and demographic datasets can be mapped against formal medical and library ontologies without hallucinating fake or non-resolving URIs. Leaving the `URI` column blank accurately reflects the source's non-LOD architectural reality while maintaining schema integrity.

### 2026-03-17: Strict Whitespace Normalization for Text Fields
* **Context:** During ARDA ingestion, profile descriptions contained literal carriage returns, newlines (`\r\n`), and non-breaking HTML spaces. When Pandas exported these to CSV, it wrapped the strings in double quotes, but the internal line breaks persisted, which breaks flat-file parsing in downstream applications and SSSOM tools.
* **Decision:** The pipeline now strictly enforces regex-based whitespace normalization (`re.sub(r'\s+', ' ', text)`) and quotation stripping for all long-form text fields (like `Description`).
* **Reasoning:** A "Bronze Layer" must be a purely flat, machine-readable CSV. Preserving visual paragraph breaks sacrifices interoperability and data stability.

### 2026-03-17: Namespace Segregation for Internal ID Collisions
* **Context:** ARDA's website maintains two distinct databases (US Religious Groups and World Religion Family Trees) that utilize overlapping integer sequences for their internal IDs (e.g., both databases might have a group with ID "12").
* **Decision:** When synthesizing CURIEs for the World Religion dataset, the script explicitly prepends a 'W' to the local ID (e.g., `ARDA:W12` instead of `ARDA:12`).
* **Reasoning:** This ensures absolute uniqueness within the `ARDA` namespace and prevents catastrophic ID collisions during the Phase 2 deduplication and consolidation processes.

### 2026-03-17: Handling Relational Duplication in GraphQL Responses
* **Context:** During the DRH Poll ingestion, the GraphQL API returned questions in a dual-layered format: once as a flat list under the Category, and again nested deeply inside Groups.
* **Decision:** The pipeline logic prioritizes the deepest hierarchical nesting (the Group path) and uses a client-side tracking set (`processed_questions`) to actively ignore the flat categorical duplicates.
* **Reasoning:** Prioritizing the grouped structure preserves the richest possible contextual `Hierarchy_Path` (e.g., `Beliefs > Burial and Afterlife > Belief in afterlife`).

### 2026-03-17: Branching Survey Logic and Sub-Questions
* **Context:** The DRH Polls use branching survey logic, where affirmative answers to primary questions unlock conditional sub-questions (e.g., Answering "Yes" to "Constraints on sexual activity" unlocks "Monogamy" or "Castration"). 
* **Decision:** Conditional sub-questions are intentionally excluded from becoming their own standalone rows in the Bronze Layer. Instead, they are bundled into a single string and appended to the `Description` of their parent question.
* **Reasoning:** In a structural ontology, sub-questions are qualifiers of the primary concept rather than independent concepts. Bundling them provides rich semantic context for the primary concept while preventing the CSV from being cluttered with orphaned, highly specific survey conditionals.

### 2026-03-18: Implementation of an 'Interim' Data Layer
* **Context:** The `data/processed/` directory was becoming cluttered. It was acting as both a temporary workbench for mapping files and the final destination for app-ready data, which blurred the lines of data lineage.
* **Decision:** Adopted a stricter, Medallion-style folder hierarchy: `raw/`, `interim/`, and `processed/`.
* **Reasoning:**  This physically isolates in-progress AI categorizations, error logs, and human-review workbenches into the `interim/` folder. It guarantees that the `processed/` folder only ever contains the finalized, clean dataset ready for downstream applications.

### 2026-03-18: Incremental LLM Categorization
* **Context:** Processing the entire 8,000+ row dataset through the Gemini API for every new batch of ingested data is costly, time-consuming, and runs the risk of accidentally overwriting previous human corrections.
* **Decision:** Implemented an incremental queue for the zero-shot LLM classification script. The pipeline now cross-references `master_ontology_dataset.csv` against `category_mapping_ai.csv` and only sends net-new or previously failed concepts to the API.
* **Reasoning:** This minimizes API calls, avoids redundant processing, and permanently protects human-audited categories from being overwritten by subsequent AI runs.

### 2026-03-18: Excel Power Query Enforcement for Auditing
* **Context:** Opening intermediate CSV files directly in Excel corrupted the data. Excel's auto-formatting heuristics converted CURIE strings (e.g., `AAT:300404244`) into scientific notation and rounded decimal confidence scores to integers.
* **Decision:** Established a strict manual protocol requiring all human audits to import data via Excel's "Get Data" (Power Query) workflow.
* **Reasoning:** Power Query allows the user to explicitly force the `CURIE` column to a Text format and the `confidence` column to a Decimal format before the data loads into the spreadsheet, preventing silent data corruption.

### 2026-03-18: Dropping AI Metadata in Final Merge
* **Context:** Passing the AI's raw `category` and `confidence` scores into the final application dataset alongside the human-audited `final_category` created confusion regarding which column represented the single source of truth.
* **Decision:** The final dataset generation script (`03_build_final_dataset.ipynb`) explicitly drops the intermediate AI columns, appending only the authoritative `final_category` and a `review_status` lifecycle flag.
* **Reasoning:** Downstream web applications and end-users should only interact with the finalized, human-verified data. Dropping the intermediate columns keeps the schema clean and prevents accidental reliance on unverified AI predictions.

### 2026-03-21: ARDA Structural Hierarchy and Root Node Synthesis
* **Context:** The ARDA pipeline extracts three distinct datasets (US Religious Groups, World Religions Family Trees, and Measurements). Initially, these extracts were floating without a unifying root, and intermediate categories (like "Families" or "Measurement Categories") were being incorrectly mapped as text strings in the `Parent_IDs` column rather than resolvable alphanumeric IDs.
* **Decision:** The pipeline now synthesizes explicit master root nodes for each dataset (`US_RG`, `WORLD_TREES`, `M_ROOT`). Furthermore, it extracts hidden native IDs from the ARDA DOM (e.g., Family IDs from hyperlinks and Category IDs from hidden `<select>` dropdowns) to dynamically generate intermediate concept rows.
* **Reasoning:** SSSOM mapping requires strict ID-to-ID hierarchical relationships. Synthesizing the root nodes successfully segregates the three ontologies to prevent cross-graph pollution, while extracting native IDs for intermediate tiers correctly anchors the vertical taxonomy without hallucinating fake data.

### 2026-03-21: Transition to tripartite CDC architecture for categorization
* **Context:** The previous categorization processing pipeline relied on manual Excel Power Query imports and risked overwriting historical human audits if synthesized source IDs mutated or if the extraction pipeline was run multiple times.
* **Decision:** Replaced the insert-only categorization script with a hash-based Change Data Capture (CDC) engine. State is now managed across three isolated files: Master (Metadata), CSV (AI Log), and Excel (Human Audit).
* **Reasoning:** Generating a deterministic SHA-256 hash of the semantic columns allows the pipeline to accurately detect upstream metadata mutations. Isolating the human edits to a single `category_human` column and merging it back onto uncorrupted master data prevents human typos from corrupting the core metadata. Furthermore, syncing the Excel file programmatically using `xlsxwriter` eliminates the manual Power Query steps and protects data types from Excel's auto-formatting corruption.

### 2026-03-24: Mitigating LCSH Polyhierarchical Drift via Breadth-First Search (BFS)
* **Context:** The Library of Congress Subject Headings (LCSH) is a highly associative, polyhierarchical graph. Standard Depth-First Search (DFS) path resolution frequently resulted in severe semantic drift. For example, traversing upward from the religious concept "Confession" would often route through the legal concept "Confidential communications," resulting in an invalid, multi-domain `Hierarchy_Path`.
* **Decision:** Replaced DFS with a Breadth-First Search (BFS) algorithm for all associative graph ancestry resolution. The script explores all parents level-by-level, returning the first path that intersects with a predefined set of `CORE_ROOT_LABELS`.
* **Reasoning:** BFS mathematically guarantees the shortest, most direct path back to a conceptual root. In an associative graph like LCSH, "path length equals drift." Prioritizing the shortest path successfully filters out circuitous routes through unrelated disciplines (like law or psychology), keeping the visual breadcrumb trail conceptually pure.

### 2026-03-24: Structural Pruning of Pre-Coordinated Headings (LCSH)
* **Context:** LCSH relies heavily on pre-coordinated "Complex Subjects" (compound strings separated by double hyphens, e.g., "Caste--India" or "Theology, Practical--Methodology") to create highly specific bibliographic indices. These nodes pollute the conceptual ontology and cause valid branches to be improperly nested under geographic or methodological parents.
* **Decision:** Implemented a strict structural filter (Gate 1). The crawler explicitly rejects any node identified by the LOC API as a `http://www.loc.gov/mads/rdf/v1#ComplexSubject`, or any node whose label contains the `--` delimiter. Crucially, the BFS path builder also rejects any upward lineage that contains a complex ancestor.
* **Reasoning:** This project is scoped to mapping conceptual architecture, not bibliographic or geographical instances. Pruning complex subjects forces the crawler to stay within the "pure" topical hierarchy, preventing geographic data from corrupting the sociological or theological taxonomy.

### 2026-03-25: Consolidation to a Unified LCSH Extraction Script
* **Context:** The initial LCSH ingestion strategy used two separate scripts: one for specific taxonomic groups (using DFS) and one for broad concepts (using BFS). A review of the groups output revealed path instability (e.g., blank node IDs like `_:b121`), circuitous semantic drift (e.g., routing to the Virgin Mary via "Amusements > Amateur plays"), and structural pollution (e.g., "Japan--Civilization--Pure Land influences").
* **Decision:** Abandoned the dual-script architecture. The taxonomic seeds (e.g., "Sects", "Cults") were merged into the broad script to create a single, unified extraction pipeline powered entirely by Breadth-First Search (BFS) and strict structural gating.
* **Reasoning:** Forcing all seeds through the BFS logic guarantees that even highly specific sects receive the shortest, most direct path back to a core religious root, completely eliminating the multi-domain scenic routes and blank-node resolution errors caused by the legacy DFS crawler. 

### 2026-03-25: Acceptance of the LCSH "Purity Trap" Trade-off
* **Context:** The strict structural filter (Gate 1) drops any LCSH node tagged as a `ComplexSubject` (e.g., pre-coordinated strings like "Prayer--Catholic Church") to prevent bibliographic and geographic noise from polluting the conceptual ontology. However, we discovered this creates a "purity trap": valid downstream concepts (like "Rosary") whose only upward paths route through a Complex Subject are completely blocked from ingestion.
* **Decision:** We will maintain the strict structural block and accept the resulting data loss, rather than engineering a "permeable" BFS that crawls through complex nodes and attempts to clean the resulting path strings.
* **Reasoning:** A core goal of this project is to build a clean, structurally sound conceptual framework. Attempting to dynamically parse and strip complex pre-coordinated strings introduces significant risk of accidentally ingesting the massive volume of geographic and methodological noise that LCSH is known for. We are explicitly prioritizing strict conceptual boundaries over exhaustive vocabulary coverage.

### 2026-05-08: OCLC FAST: Targeted Ancestry Stitching (BFS)
* **Context:** FAST retains the intense polyhierarchy of LCSH. Concepts frequently have dozens of overlapping, cross-disciplinary broader parents.
* **Challenge:** When attempting to build a clean breadcrumb trail (`Hierarchy_Path`), standard upward shortest-path algorithms often return the quickest path to *any* root, frequently resulting in "orphan" contexts.
* **Decision:** Implemented a Targeted Breadth-First Search (BFS) path-resolution algorithm. The BFS engine climbs upward, actively hunting for the explicit pre-calculated paths of the specific target seeds that initiated the crawl. 
* **Rationale:** This mathematically guarantees that the constructed breadcrumb trail anchors the concept to its most relevant, domain-specific lineage, completely eliminating cross-disciplinary "scenic routes" in the final UI.

### 2026-05-08: OCLC FAST: Retention of Pre-coordinated Topical Strings
* **Context:** While FAST breaks apart cross-facet strings (e.g., separating "Religion" and "France"), it intentionally retains pre-coordinated *topical* subdivisions as unique URIs (e.g., `Buddhism--Rituals` or `God (Christianity)--Attributes`). 
* **Challenge:** These compound strings can appear messy and counter-intuitive in a modern ontology. However, attempting to programmatically split them or block them based on the `--` delimiter would miss the many valid concepts that are structurally children of these pre-coordinated nodes.
* **Decision:** Pre-coordinated topical strings are ingested unaltered as valid, unique concepts exactly as OCLC minted them. 
* **Rationale:** Preserving the exact strings ensures that the URIs remain globally resolvable. Prioritizing structural graph integrity over aesthetic label purity ensures we do not accidentally orphan downstream hierarchies.

### 2026-05-08: OCLC FAST: Ephemeral Lateral Discovery and Acceptance of Non-Exhaustiveness
* **Context:** Because FAST lacks a unified upper ontology (there is no single `FAST:000001 Religion` root), dozens of valid concepts (e.g., "Baptists", "Economy of God") exist as isolated topological roots.
* **Challenge:** If a concept is an isolated root, a downward crawl from a broader seed will never find it. The alternative--a brute-force lexical sweep of all 5.3 million concept triples for keywords--would introduce an unacceptable amount of semantic noise and false positives.
* **Decision:** The pipeline uses an "ephemeral inbox" approach. It scans ingested concepts for lateral `skos:related` links, deduplicates them, and outputs net-new topical candidates for human review. Once major orphaned domains are identified and added as seeds, the ingestion is considered complete.
* **Rationale:** This methodology explicitly accepts non-exhaustiveness. It prioritizes capturing a robust, representative core of the FAST graph via mathematically sound relationships rather than attempting a brittle, full-database keyword sweep that would pollute the Bronze Layer.

### 2026-05-08: OCLC FAST: Dynamic Deprecation and Cross-Facet Artifact Handling
* **Context:** FAST contains legacy string-based identifiers (e.g., `fst00800399`) and lateral links that point to facets we intentionally did not load (e.g., Form/Genre).
* **Challenge:** Hardcoding status flags risks ingesting dead concepts or crashing the script when it requests labels for nodes that do not exist in the isolated Topical memory graph.
* **Decision:** The extraction script dynamically parses `rdfs:comment` to detect "deprecated" flags. Furthermore, lateral discovery implicitly drops any candidate that lacks a `skos:prefLabel` in the local memory graph.
* **Rationale:** This creates a self-healing extraction loop. Deprecated legacy nodes are successfully flagged for downstream SSSOM rejection, and out-of-scope cross-facet concepts are silently ignored, maintaining strict topical purity without crashing the pipeline.

### 2026-05-09: Transition to Dual Node/Edge Relational Architecture
* **Context:** Flattening graph data into a single 15-column table forced complex relationships into pipe-separated strings and failed to adequately capture the edge metadata required for downstream harmonization.
* **Decision:** Replaced the single-table approach with a standardized relational architecture: a 15-column Node table defining concepts, and a 13-column Edge table defining relationships.
* **Reasoning:** Separating nodes from edges aligns the pipeline natively with graph architecture and SSSOM mapping standards. It allows us to explicitly track crosswalks, broader/narrower hierarchies, and lateral associations independently without losing structural fidelity.

### 2026-05-09: Reversal on Internal Associative Links
* **Context:** A previous architectural decision (2026-03-12) dictated that internal lateral links (like `skos:related`) should be discarded from the primary extraction to keep the single CSV clean, using them only for ephemeral discovery.
* **Decision:** This decision is reversed. Scripts must now extract all explicit relational assertions—including lateral and associative links—directly into the Edge table.
* **Reasoning:** The shift to a dual-table architecture means we can now capture the complete native graph structure without cluttering the primary Node definitions. While we still refuse to *crawl* down lateral links during extraction to prevent semantic drift, recording the edge preserves the source's full structural intent for downstream analysts.

### 2026-05-09: Strict Enforcement of SSSOM Provenance
* **Context:** The Simple Standard for Sharing Ontology Mappings (SSSOM) requires strict provenance detailing the intellectual origin of a mapping. Initial scripts lacked the capacity to distinguish between native source assertions and pipeline-inferred hierarchies.
* **Decision:** Expanded the Edge schema to 13 columns to include `Mapping_Provider`, `Author_ID`, and `Mapping_Tool`. Native Linked Open Data links assert the host institution's ROR ID as the provider.
* **Reasoning:** Explicitly attributing native LOD links to their host institutions versus logging pipeline-inferred links (using `semapv:StructuralMatching` and the developer's ORCiD) eliminates data provenance gaps and ensures accountability for future harmonization.

### 2026-05-09: Centralization of SSSOM Predicate Mapping
* **Context:** Previously, individual extraction scripts hardcoded mapping dictionaries for relational edges, leading to maintenance debt and inconsistent predicate usage across different vocabularies.
* **Decision:** Moved all predicate mapping to a centralized `GLOBAL_EDGE_MAPPING` dictionary within the central `ingest_schema_manager.py`.
* **Reasoning:** This ensures all scripts inherit a unified mapping strategy. Native structural links are preserved while safely translating domain-specific properties into their SSSOM equivalents without requiring script rewrites.

### 2026-05-09: Resolution of MADS/SKOS Redundancy (The "Double-Dip")
* **Context:** The Library of Congress natively asserts external crosswalks twice: once using standard `skos:closeMatch` and again using their proprietary `mads:hasCloseExternalAuthority`, creating duplicate edge rows.
* **Decision:** We updated the `GLOBAL_EDGE_MAPPING` dictionary to explicitly map MADS external authority properties to their SKOS equivalents during extraction.
* **Reasoning:** By squashing the predicates into standard SKOS before writing, the centralized exact-signature deduplication engine recognizes them as identical assertions and silently drops the redundant MADS row, keeping the Bronze Layer clean.

### 2026-05-09: SSSOM CURIE Fallback and Raw Data Preservation
* **Context:** Encountered malformed crosswalk URIs (e.g., ending in `.html`) and unmatched external domains in sources like AFSET. Previously, the pipeline synthesized fake domain prefixes for unknown sources (e.g., `id.loc.gov:gf2014`).
* **Decision:** We prioritize the "Raw Truth" principle for the Bronze Layer and will not clean dirty URLs at extraction. If an external source is not explicitly listed in `source_registry.csv`, the pipeline strictly passes the full URI into the `Object_CURIE` column rather than synthesizing a domain-based prefix.
* **Reasoning:** This guarantees link resolvability in the application layer and defers data cleaning to the Silver Layer. Full URIs act as a safe fallback that SSSOM permits when formal prefixes are unavailable.