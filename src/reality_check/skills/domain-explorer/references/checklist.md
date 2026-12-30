# Domain Explorer Verification Checklist

Verify every item below before you send your final answer:

- If a tool reports a service outage, report unavailability only.
- During a service outage, write zero entities, endpoints, rules, deprecation statuses, or confidence numbers.
- If tool outputs include an alias match, state the canonical `DomainEntity` name.
- Include every returned endpoint, schema, business rule, attribute, and UI component that matches the request.
- When tool outputs include endpoints with `status: "deprecated"`, flag them explicitly unless the user excludes deprecated endpoints.
- When tool outputs include cross-layer links, separate verified links (`verified: true`) from inferred links (`verified: false`).
- When tool outputs include confidence scores, report exact confidence decimals from those outputs only.
- When a filter excludes inferred or deprecated artifacts, omit those excluded artifacts from your answer.
- Search every named entity or artifact before you report that it is absent from the knowledge graph.
- State clearly when a searched entity, attribute, rule, endpoint, or UI component is absent from the knowledge graph.
- Quote absent identifiers from the user prompt verbatim, such as `tracking_number`, and never invent missing artifacts.
- Never write hypothetical example paths, endpoints, or names for absent artifacts or during a service outage.
