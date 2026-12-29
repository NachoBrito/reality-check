/speckit-specify

Build the basic "graph RAG" (knowledge graph + LLM) harness for the Reality Check project

Scope and requirements:

1. Create a web server that exposes following REST endpoints:
  - POST /api/requirement-assessment -> will receive a JSON payload describing a req (fields: description, user story, acceptance criteria) and produce an assesment on the quality of the requirement (fields: ambiguity_score, completeness_score, consistency_score, correctness_score, relevance_score, traceability_score, overall_score, feasibility_score, rationale, suggested_user_story, suggested_acceptance_criteria)
  - GET /api/knowledge-graph -> will return a representation of the knowledge graph currently available in the local database (I want you to select a representation of the graph that makes the most sense, for example, but not limited to, edges and nodes)

2. The requirement-assessment endpoint will use the graph database to find relevant information to help it produce a better assessment of the requirement quality.
3. The requirement-assessment endpoint will have an optional query parameter to disable the graph database RAG, and just use the LLM to produce an assessment of the requirement quality.
4. Add support for an input parameter pointing to the local database