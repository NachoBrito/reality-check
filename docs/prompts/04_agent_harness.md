/speckit-specify

Build the basic agentic harness for the Reality Check project

Scope and requirements:

1. Add a new websocket endpoint /api/ws/chat that allows users to chat with the knowledge graph.
2. Add support for skills following the https://github.com/agentskills/agentskills format
3. Add support for MCP servers following the https://github.com/modelcontextprotocol/modelcontextprotocol format
4. Expose the knowledge graph as an MCP server, with tools the agent can use to understand the underlying system.
5. Generate a basic HTML interface to interact with the agent. Start simple: send a message and get a response.  Show the response as streaming text.