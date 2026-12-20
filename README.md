# Universal Spatial Protocol (USP) — Specification v0.2

## 1. Overview

The Universal Spatial Protocol (USP) is a renderer-agnostic, declarative state-synchronization protocol for shared spatial layers. It defines a minimal structural envelope for AI agents, human users, and automated tools to collaboratively inspect, create, update, and remove spatial elements without coupling core protocol mechanics to any specific rendering engine, coordinate system, or domain vocabulary.

### Architectural Separation (Two-Tier Design)

USP v0.2 strictly separates protocol mechanics from domain presentation:

1. USP Core (This Specification): Defines the transport-agnostic envelope, provenance (source), revisioning, mutation verbs (`upsert`, `patch`, `remove`), and the four-facet element container (`spatial`, `semantics`, `style`, `data`).
2. Domain Profiles (`profiles`): External, pluggable vocabularies (e.g., `usp.profile.diagram-2d`, `usp.profile.freeform`, `usp.profile.scene-3d`) that define concrete type strings and the internal keys of `spatial`, `semantics`, `style`, and `data`.

## 2. Core Concepts

* Layer (`layer_id`): The persistent, shared spatial surface acting as the single source of truth for a scene.
* Viewport (`viewport_id`): An optional camera or active lens scoping relative placement and read queries to a specific region of a layer.
* Source (`source`): Envelope metadata identifying the emitting actor (`agent`, `human`, or `system`) and optional `correlation_id`. Actors are provenance metadata, not scene elements.
* Element (`element`): Any addressable entity on a layer, identified by a deterministic id and composed of four open facet bags.

## 3. Protocol Envelope

Every message—whether sent from an actor to mutate a layer or broadcast from a host to synchronize subscribers—uses the USP v0.2 Envelope:

```json
{
  "usp": "0.2",
  "target": {
    "layer_id": "workspace-alpha",
    "viewport_id": "vp-main"
  },
  "source": {
    "actor_id": "agent:planner",
    "actor_type": "agent",
    "correlation_id": "turn-04"
  },
  "base_revision": 12,
  "revision": 13,
  "profiles": [
    "usp.profile.diagram-2d"
  ],
  "mutations": [
    {
      "op": "upsert",
      "element": {
        "id": "el-auth-service",
        "type": "diagram.card",
        "parent_id": "el-backend-group",
        "spatial": {},
        "semantics": {},
        "style": {},
        "data": {}
      }
    }
  ]
}
```

### Envelope Fields

| Field                 | Require  | Description                                                                            |
|-----------------------|----------|----------------------------------------------------------------------------------------|
| usp                   | Yes      | Core protocol version string ("0.2").                                                  |
| target.layer_id       | Yes      | 	Unique identifier of the target shared layer.                                          |
| target.viewport_id    | No       | 	Optional active viewport scoping placement or read queries.                            |
| source.actor_id       | Yes      | 	Unique identifier of the emitting actor (used for provenance and echo suppression).    |
| source.actor_type     | No	       | Actor category (e.g., "agent", "human", "system"). Defaults to "agent".                |
| source.correlation_id | No       | 	Groups related mutations into a single atomic undo/history transaction.                |
| base_revision         | No       | 	Optional expected layer revision prior to applying mutations (optimistic concurrency). |
| revision              | Outbound | 	Monotonically increasing layer revision stamped by the host on commit.                 |
| profiles              | No	       | List of profile identifiers advertised by the host or required by the payload.         |
| mutations             | Yes      | 	Ordered, non-empty array of upsert, patch, or remove operations.                       |

## 4. Element Data Model

USP enforces 3 structural fields and 4 open facet bags without imposing closed enumerations on their values (members of the below element's `spatial`/`semantics`/`style`/`data` are just examples):

```json
{
  "id": "el-auth-service",
  "type": "diagram.card",
  "parent_id": "el-backend-group",
  "spatial": {
    "x": 320,
    "y": 160,
    "w": 280,
    "h": 160
  },
  "semantics": {
    "label": "Auth Service",
    "summary": "Handles OAuth2 token exchange"
  },
  "style": {
    "tone": "accent"
  },
  "data": {
    "mime": "text/markdown",
    "body": "- Validates JWT\n- Rotates refresh keys",
    "state": {}
  }
}
```

### Element Fields

| Field     | 	Required | 	Role                                                                                                          |
|-----------|----------|---------------------------------------------------------------------------------------------------------------|
| id        | Yes      | 	Deterministic element identifier unique within target.layer_id.                                               |
| type      | No       | 	Open profile-defined element type string (e.g., "diagram.card", "graph.edge", "canvas.stroke", "scene.mesh"). |
| parent_id | No       | 	Optional id of a parent element for hierarchical containment (null detaches).                                 |
| spatial   | No       | 	Open object for positioning, dimensions, transforms, relative placement, or topological endpoints.            |
| semantics | No       | 	Open object for machine-readable meaning, labels, roles, summaries, and tags.                                 |
| style     | No       | 	Open object for abstract visual or sensory presentation hints.                                                |
| data      | No       | 	Open object for content payloads, MIME bindings, and mutable interactive state.                               |

## 5. Mutation Operations (op)

1. **upsert:**
    * Creates the element if id does not exist on the layer; otherwise replaces its desired state.
2. **patch:**
    * Recursively deep-merges provided facet keys onto an existing element (`id` MUST exist). Used for incremental coordinate updates, tag edits, or live data state synchronization without resending full payloads.
3. **remove:**
    * Deletes the element matching `element.id`.
    * Referential Integrity: Hosts MUST prune dangling topological references (such as edges pointing to a deleted `id`) within the same atomic revision, and either detach child `parent_id` references or cascade-delete them.

## 6. Symmetric Synchronization & Inspection

### 6.1 Outbound Sync (Layer → Actor)

* Initial Snapshot: Upon subscribing or connecting to a `layer`, the host emits a standard USP v0.2 Envelope (`source.actor_type = "system"`) containing upsert operations for the current state, alongside the host's supported profiles.
* Live Deltas: When any actor commits a mutation batch, the host broadcasts the committed USP Envelope (stamped with the new `revision`) to all other subscribed actors. Actors MUST ignore envelopes where `source.actor_id` matches their own ID.

### 6.2 Stateless Inspection (inspect)

For turn-based or CLI agents without persistent connections, hosts expose a read operation returning a standard USP v0.2 Envelope filtered by detail scope:

* **summary:** Returns structural fields (`id`, `type`, `parent_id`), `spatial`, and `semantics`, omitting heavy *data* payloads to conserve context tokens.
* **viewport:** Returns full elements intersecting `target.viewport_id` plus summary representations for off-screen elements.
* **full:** Returns complete elements for the entire layer or a requested subset of ids.

## 7. Host Conformance Rules

Any compliant USP v0.2 host MUST guarantee:

1. Atomic In-Order Batching: Mutations within a single envelope execute sequentially in one revision transaction, allowing later operations in the same array to reference `element.ids` created earlier in the batch.
2. Open-World Tolerance: Hosts MUST NOT reject unknown `type` values or unrecognized keys inside `spatial`, `semantics`, `style`, or `data`. Unknown types MUST fall back gracefully to rendering defaults.
4. Input Coalescing: Hosts SHOULD debounce rapid bursts of human `patch` events (e.g., slider drags or continuous pointer moves) on the same (`element.id`, `path`) before stamping a `revision` and notifying subscribed agents.