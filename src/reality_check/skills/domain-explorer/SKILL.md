---
name: domain-explorer
description: Inspect canonical domain entities, term aliases, business rules, and deprecated endpoints in the local knowledge graph.
license: MIT
metadata:
  author: reality-check
  version: "1.0"
allowed-tools: kg_get_overview kg_search_nodes kg_resolve_alias kg_get_node kg_traverse_neighborhood
---

# Domain Explorer

Follow these steps to explain how a domain concept maps to the underlying system:

1. Call `kg_get_overview` if you have not yet inspected the loaded knowledge graph.
2. Call `kg_resolve_alias` when the user mentions informal business terminology.
3. Call `kg_search_nodes` to find matching domain entities, business rules, endpoints, schemas, and UI components.
4. Call `kg_traverse_neighborhood` from the matched seed node IDs to inspect cross-layer relationships.
5. Call `read_skill_resource` on `references/checklist.md` before finalizing your answer.
