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

Follow these rules in order to inspect the knowledge graph accurately and within tool budgets:

1. Call `read_skill_resource` immediately with `skill_name` `"domain-explorer"` and `relative_path` `"references/checklist.md"` to unlock the knowledge graph tools.
   Never answer before you unlock and call the required knowledge graph tools.
   Read the checklist once per conversation and never repeat an identical tool call.
2. If the user asks for a graph overview or counts, call `kg_get_overview`.
   Skip `kg_get_overview` for targeted entity, alias, or node questions.
3. If the user supplies an exact node ID to inspect one node, call `kg_get_node`.
   For cross-layer entity mapping or follow-up mapping questions, call `kg_traverse_neighborhood` instead of `kg_get_node`.
4. If the user mentions an informal business alias, call `kg_resolve_alias`.
   For named API endpoints, schemas, or UI components, call `kg_search_nodes` instead of `kg_resolve_alias`.
   If the prompt writes an uppercase acronym tag verbatim (`PRD`, `ERP`, or `CRM`), pass that exact tag as `context`.
   Otherwise, omit `context`.
   Never pass generic words such as `business`, `glossary`, or `entity`.
   If `kg_resolve_alias` returns zero matches, call `kg_search_nodes` only if you did not already search that term in this turn.
   If the user asks for attributes, standard concepts, rules, endpoints, schemas, or UI components, call `kg_traverse_neighborhood`.
   Pass every resolved entity ID from all alias calls together in one `start_node_ids` list.
   Never infer attributes or UI components from an entity description.
   If the turn asks solely to resolve an alias, do not call `kg_traverse_neighborhood` or `kg_get_node`.
5. Call `kg_search_nodes` with each plain name from the prompt, without an `entity:` prefix, to get its exact node ID.
   If the prompt names two or more entities or artifacts, call `kg_search_nodes` for every named item before `kg_traverse_neighborhood`.
   Never report an unsearched item as absent.
   For cross-layer entity queries, omit `node_types` so `kg_search_nodes` returns the `DomainEntity` seed ID.
   Set `node_types` only if the user asks for one specific node type.
   After you search every named item, call `kg_traverse_neighborhood` to inspect linked entities, attributes, rules, endpoints, schemas, or UI components.
   Call `kg_traverse_neighborhood` for artifact-to-entity queries even when a node description says unmapped.
6. Call `kg_traverse_neighborhood` with exact seed node IDs from `kg_search_nodes` or `kg_resolve_alias`, such as `entity:Order`.
   Batch multiple seed IDs in one `start_node_ids` list.
   Keep `direction` set to `"both"` for cross-layer queries because `WRITES` and other cross-layer edges point into `DomainEntity` nodes.
   Do not set `edge_types` for entity mapping or cross-layer queries.
   Set `edge_types` only if the user names one exact edge type in ALL CAPS.
   Set `verified_only` to `true` only if the user excludes inferred links.
   Keep `verified_only` set to `false` when the user asks which links are verified or inferred.
   Keep `include_deprecated` set to `true` when the user asks which endpoints are deprecated.
   Set `include_deprecated` to `false` only if the user excludes deprecated endpoints.
7. If a knowledge graph tool returns a service outage error, stop immediately without retries.
   Report only that the knowledge graph service is unavailable.
   Do not guess entities, endpoints, rules, deprecation flags, or confidence scores.
