# Domain Explorer Verification Checklist

Verify every item below before you send your final answer:

- If a tool reports a service outage, report unavailability only. Write zero entities, endpoints, rules, statuses, or confidence numbers.
- If tool outputs include an alias match, state the canonical `DomainEntity` name.
- Include all returned domain attributes, standard concepts, business rules, and relationships even when zero technical artifacts exist.
- Unless the user excludes inferred links, list both verified (`verified: true`) and inferred (`verified: false`) returned endpoints, schemas, and UI components.
- Separate verified links (`verified: true`) from inferred links (`verified: false`).
- Report the exact `confidence` decimal from tool outputs for every alias match and every inferred cross-layer edge (`verified: false`).
- When tool outputs include endpoints with `status: "deprecated"`, flag them explicitly unless the user excludes deprecated endpoints.
- When you flag deprecated endpoints for an entity, also list any returned active endpoints for that entity as contrast.
- When a filter excludes inferred or deprecated artifacts, omit those excluded artifacts from your answer.
- An inferred link is strictly a tool edge with `verified: false`. Never guess endpoints, schemas, rules, or UI components from domain logic.
- Search every named entity or artifact before you report it as absent from the knowledge graph.
- Quote absent prompt identifiers verbatim, such as `tracking_number`. Never write hypothetical or example URL paths, endpoints, schemas, or UI names for absent artifacts.
