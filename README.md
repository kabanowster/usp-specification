# Universal Spatial Protocol (USP) — Specification v0.1

## 1. Overview

The Universal Spatial Protocol (USP) is a renderer-agnostic, declarative state-mutation protocol for shared spatial canvases. It enables AI agents, human users, and automated tools to collaboratively inspect, create, arrange, and interact with visual artifacts on a shared surface without coupling agent logic to any specific frontend framework, graphics engine, or transport layer.

### Design Goals

1. Declarative Desired State: Actors express what should exist on the surface rather than imperative draw commands.
2. Symmetric Transport: Reading state (snapshots/deltas) and writing state (mutations) use the exact same envelope structure.
3. LLM Token Ergonomics: Sensible host defaults, deterministic actor-assigned IDs, and relative placement eliminate geometry math and boilerplate.
4. Renderer Agnosticism: Abstract visual tokens and MIME-typed payloads allow the same USP stream to render in HTML/SVG, React Flow, tldraw, Excalidraw, or 3D engines.

## 2. Core Concepts

* Canvas (canvas_id): The persistent, shared spatial document acting as the single source of truth.
* Viewport (viewport_id): An optional camera/lens scoping relative placement and read queries to a specific active region of a canvas.
* Source (source): Envelope metadata identifying the actor (agent, human, or system) and correlation_id responsible for a mutation batch. Actors are not stored as scene nodes.
* Node (node): The fundamental spatial entity. Nodes represent cards, groups/frames, edges, or interactive widgets.

## 3. Protocol Envelope

Every message—whether sent from an actor to mutate the canvas or broadcast from the canvas to synchronize actors—uses the USP Envelope:

```json
{
   "usp": "0.1",
   "target": {
      "canvas_id": "string",
      "viewport_id": "string (optional)"
   },
   "source": {
      "actor_id": "string",
      "actor_type": "agent | human | system",
      "correlation_id": "string (optional)"
   },
   "revision": 14,
   "base_revision": 13,
   "mutations": [
      {
         "op": "upsert | patch | remove",
         "node": {
            "...": "..."
         }
      }
   ]
}
```

### Envelope Fields

| Field                 | Required | Description                                                                    |
|-----------------------|----------|--------------------------------------------------------------------------------|
| usp                   | Yes      | Protocol version string ("0.1").                                               |
| target.canvas_id      | Yes      | Unique identifier of the target canvas.                                        |
| target.viewport_id    | No	       | Active viewport context for auto-placement and scoped reads.                   |
| source.actor_id       | Yes      | Unique identifier of the emitting actor (used for echo suppression).           |
| source.actor_type     | No       | 	One of "agent", "human", or "system". Defaults to "agent".                     |
| source.correlation_id | No       | 	Groups multiple mutations into a single atomic undo/history step.              |
| base_revision         | No       | Expected canvas revision prior to applying mutations (optimistic concurrency). |
| revision              | Outbound | Monotonically increasing canvas revision assigned by the host after commit.    |
| mutations             | Yes      | Ordered array of upsert, patch, or remove operations.                          |

## 4. Node Data Model

A node separates spatial layout, machine semantics, abstract appearance, and payload/state into four orthogonal facets:

```json
{
   "id": "node-auth-service",
   "kind": "node",
   "parent_id": "frame-backend",
   "geometry": {
      "x": 320,
      "y": 160,
      "w": 280,
      "h": 160,
      "z": 1,
      "pinned": false,
      "place": {
         "relative_to": "node-api-gateway",
         "direction": "right",
         "gap": 48
      }
   },
   "semantics": {
      "label": "Auth Service",
      "role": "service",
      "summary": "Issues JWTs and validates OAuth2 sessions",
      "tags": [
         "security",
         "core"
      ]
   },
   "appearance": {
      "variant": "card",
      "tone": "accent",
      "emphasis": "medium"
   },
   "content": {
      "mime": "text/markdown",
      "body": "### Auth Service\n- OAuth2 / OIDC\n- Redis session store",
      "state": {}
   }
}
```

### 4.1 Node Kinds (kind)

* node (default): Standard spatial item or interactive widget.
* group: Container/frame capable of holding child nodes (parent_id) and defining child auto-layout (layout: "free" | "row" | "column" | "grid").
* edge: Connector between two nodes. Requires endpoints:

```json
"endpoints": {
   "from": "node-api-gateway",
   "to": "node-auth-service",
   "directed": true
}
```

### 4.2 Minimal Valid Node (Defaults)

To minimize token overhead, hosts MUST apply defaults for omitted fields:

* kind → "node"
* geometry → Host places node automatically inside target.viewport_id without overlapping existing nodes.
* appearance → { "variant": "card", "tone": "neutral", "emphasis": "medium" }
* content.mime → "text/markdown"

## 5. Mutation Operations (op)

1. upsert:
   * Creates the node if id does not exist; otherwise replaces its desired state.
   * Human Pin Protection: If an existing node has geometry.pinned == true (set when a human manually moves/resizes it), the host MUST preserve the human's coordinates during an agent upsert unless geometry.force == true.
2. patch:
   * Recursively deep-merges provided fields onto the existing node (id MUST exist). Ideal for moving coordinates, updating content.state, or toggling tags without resending content.body.
3. remove:
   * Deletes the node matching node.id.
   * Referential Integrity: Hosts MUST automatically remove any edge referencing the deleted id and either detach child parent_id references or cascade-delete if "cascade": true is specified.

## 6. Symmetric Synchronization & Inspection

### 6.1 Outbound Sync (Canvas → Actor)

* Initial Snapshot: Upon connecting or requesting state, the host emits a standard USP Envelope with source.actor_type = "system" containing upsert operations for the current scene.
* Live Deltas: When any actor commits a mutation batch, the host broadcasts the committed USP Envelope (stamped with the new revision) to all other subscribed actors. Actors MUST ignore envelopes where source.actor_id matches their own ID.

### 6.2 Stateless Inspection (inspect)

For turn-based or CLI agents that do not hold persistent connections, hosts expose an inspect read operation returning a standard USP Envelope filtered by detail level:

* summary: Returns id, kind, parent_id, geometry (bounds), semantics (label, role, summary), and endpoints—omitting content.body to minimize context usage.
* viewport: Returns full nodes intersecting target.viewport_id plus summary data for off-screen nodes.
* full: Returns complete node payloads for the entire canvas or a requested list of ids.

## 7. Host Conformance Rules

Any compliant USP host renderer MUST guarantee:

1. Deterministic ID Resolution: Multiple mutations within the same envelope can reference newly created node IDs earlier in the same array (e.g., creating two nodes and an edge connecting them in one batch).
2. Collision-Free Auto-Placement: Omitted coordinates or place directives (above, below, left, right, inside) resolve deterministically without overlapping existing siblings.
3. Human Priority: Direct human manipulation sets geometry.pinned = true and emits a patch envelope with source.actor_type = "human".
4. MIME Fallback: If a renderer does not support a node's content.mime (e.g., text/html or application/vnd.a2ui+json), it MUST gracefully fall back to rendering semantics.label and semantics.summary.