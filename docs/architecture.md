# Architecture

## Current path

```mermaid
flowchart TD
  Books[Learned textbooks · local bookshelf] --> Catalog[PDF outline / index / glossary + full-body BM25 index]
  Paper[Paper PDF] --> Structure[PDF blocks · sections · abstract · caption references]
  Structure --> D[LLM: source-bound events, roles, conditions, knowledge types]
  D --> Story[LLM: paper roles, core-sentence selection and inter-sentence relations]
  Story --> Questions[LLM: what / why / how / when / comparison needs]
  Catalog --> Retrieval[Question-specific passage retrieval and table cells]
  Questions --> Retrieval
  Retrieval --> Review[LLM: question answer, useful foundation, scope and remaining limit]
  Story --> Map[Paper-centered reading map]
  Review --> Map
  Map --> Evidence[Question · exact textbook quote · original book/page · PDF highlight]
```

The paper is structured as a knowledge graph. Textbooks are indexed as source passages; their entire contents are not sent through paragraph-level LLM extraction. Explicit deeper-analysis endpoints can analyze retrieved passages, but this is separate from initial map preparation.

## LLM responsibilities and validation

- `native_extraction.py` extracts predicates, participants, conditions and typed knowledge from paper paragraphs. Token indices and original quotations are validated. A bounded JSON repair and sentence-aligned chunk recovery retain failed responses; unresolved chunks remain unknown. An invalid type-to-participant index is withheld as an unclear annotation after the scientific spans validate; it never invents a replacement relation or source phrase. JSON parsing, source grounding, schema/annotation and backend failures are recorded separately. Chunking cannot recover relations across chunk boundaries.
- `paper_content_roles.py` classifies paper roles and ranks indispensable context, design, contribution, decisive results and conclusions using the abstract and sentence inventory. These are author-stated roles and estimated importance, not validated novelty or learner mastery.
- `paper_claim_relations.py` reviews relations between selected paper sentences. Layout uses those directions and the rhetorical flow; geometric distance is not a calibrated difficulty metric.
- `reading_prompts.py` supplies one domain-independent question/review policy. `prepared_background.py`, `reading_foundations.py` and `background_gap_repair.py` retrieve alternative useful foundations. `background_explanation_precision.py` checks source grounding and narrows the displayed target aspect.

Publisher index adapters are attempted only on the uploaded PDF, with explicit adapter provenance. `textbook_catalog.py` falls back to that PDF’s outline and full body when an index is unavailable. `table_passages.py` preserves real row labels and exact cell text on retrieved pages. Candidate ranking is not semantic confirmation. Source sentence indices, contiguous quotations, PDF pages and target substrings are validated separately from the LLM’s explanation judgment.

## Storage and user interface

`learning_library.py` registers textbooks by content hash and snapshots each run’s selected books. Each quoted combined-PDF page maps back to the original book and page. A textbook is a reference for what a student studied, not a measurement of what the student remembers.

The browser uses Cytoscape and directed layout, with canvas sentence regions and reviewed explanation overlays. Shared paper concepts retain their identities and shared regions. The paper layout is computed without textbook support slots; adding explanations does not reposition its core nodes. Unmapped foundations appear as local connected cards. Repeated evidence for the same displayed aspect can be explored together. Blue marks refer to reviewed foundations, not proof of a novel result or a readiness percentage.

Selecting a sentence opens questions and textbook excerpts in the inspector. Base/Paper comparison reuses the same paper graph. PDF highlighting and textbook chapter navigation use saved source coordinates. GET requests display saved analysis and never silently launch paid inference.

## Runtime and evaluation

`demo_api.py` and `run_analysis.py` share `native_document_pipeline.py`. `execution_protocol.py` records model IDs, prompts, source/code hashes and cache policy. `--cache-policy off` bypasses inference caches; PDF catalogs remain deterministic source-bound indexes. `compare_textbooks.py` explicitly freezes the paper analysis for controlled book comparisons. `evaluate_reading_evidence.py` separates mechanical citation checks, content judgments, direct-answer baselines and optional independent fact checking.

The current public repository excludes the former PURE/SRL/NLI model paths, per-paper structure overrides, topic-specific normalization files and one-off experiment scripts. Historical raw runs and copyrighted inputs stay in the original private research workspace.
