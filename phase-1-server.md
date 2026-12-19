# What scripts/server.py Does

1. In-Memory + Atomic Disk Store: Maintains the canonical usp/0.1 scene in memory and persists it atomically to /tmp/usp-scene.json (or USP_STATE_FILE).
2. Batch Mutation Engine (POST /mutate):
   * Processes upsert, patch (recursive deep-merge), and remove sequentially so forward ID references (e.g., creating two nodes and an edge between them in one payload) work cleanly.
   * Automatically cleans up dangling edge nodes when an endpoint node is removed.
   * Resolves geometry.place directives (right, left, below, above, inside) using actual node dimensions (defaulting to 280×150 for nodes and 640×420 for groups).
   * Runs a deterministic collision-avoidance nudge pass so unpinned nodes never stack on top of one another.
3. Symmetric Inspection (GET /inspect?detail=summary|full): Returns a valid USP envelope (summary omits content.body to save agent context tokens).
4. Live Browser Stream (GET /events): Uses Server-Sent Events (SSE) to push the initial snapshot on connect and every committed USP mutation envelope live to open browser tabs.