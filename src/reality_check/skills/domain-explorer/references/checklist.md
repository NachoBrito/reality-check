# Domain Explorer Verification Checklist

- Identify the canonical `DomainEntity` name when the user uses an alias.
- Flag every endpoint with `status: "deprecated"` explicitly.
- Distinguish verified cross-layer links (`verified: true`) from inferred links (`verified: false` with `confidence`).
- State clearly when a requested entity, attribute, rule, or endpoint is absent from the knowledge graph.
