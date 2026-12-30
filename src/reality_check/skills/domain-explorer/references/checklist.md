# Domain Explorer Verification Checklist

Verify every item below before you send your final answer:

- State the canonical `DomainEntity` name when the user supplies an informal alias.
- Include every returned endpoint, schema, business rule, attribute, and UI component that matches the request.
- Flag every endpoint with `status: "deprecated"` explicitly unless the user excludes deprecated endpoints.
- Separate verified cross-layer links (`verified: true`) from inferred links (`verified: false`).
- Report exact confidence decimals from tool output, such as `0.98` or `0.5`.
- When a filter excludes inferred or deprecated artifacts, omit those excluded artifacts from your answer.
- State clearly when an entity, attribute, rule, endpoint, or UI component is absent from the knowledge graph.
- Quote absent identifiers from the user prompt verbatim, such as `tracking_number`, and never invent missing artifacts.
- Never write hypothetical example paths, endpoints, or names for absent artifacts.
