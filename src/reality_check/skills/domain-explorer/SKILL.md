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

Follow these rules to inspect the knowledge graph accurately and within tool budgets:

1. If the user asks for a graph overview or counts, call `kg_get_overview`.
   Skip `kg_get_overview` for targeted entity, alias, or node questions.
2. If the user gives an exact node ID, call `kg_get_node` directly.
3. If the user mentions an informal business alias, call `kg_resolve_alias`.
   Pass `context` only if the user explicitly names a glossary context such as `PRD`.
   If the turn asks only to resolve an alias, do not call `kg_traverse_neighborhood` or `kg_get_node`.
   If `kg_resolve_alias` returns zero matches, call `kg_search_nodes`.
4. For a named entity or artifact, call `kg_search_nodes` first to get its exact node ID.
   Omit `node_types` unless the user asks for one specific node type.
   Do not stop after `kg_search_nodes` if the user asks about linked endpoints, rules, schemas, or UI components.
5. Call `kg_traverse_neighborhood` with exact seed node IDs from `kg_search_nodes` or `kg_resolve_alias`, such as `entity:Order`.
   Batch multiple seed IDs in one `start_node_ids` list.
   Always omit `edge_types` unless the user asks for one specific edge type.
   Set `verified_only` to `true` only if the user excludes inferred links.
   Set `include_deprecated` to `false` only if the user excludes deprecated endpoints.
6. If a knowledge graph tool returns a service outage error, stop immediately without retries.
   Tell the user that the knowledge graph service is unavailable and skip `references/checklist.md`.

## Required Final Step

Before you write any non-outage final answer, call `read_skill_resource` once per conversation with `skill_name` `"domain-explorer"` and `relative_path` `"references/checklist.md"`.
Never repeat an identical tool call.
