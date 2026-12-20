# USP Profile: usp.profile.canvas-2d (v0.1)

## 1. Profile Identity

* Profile ID: `usp.profile.canvas-2d`
* Target Core: USP v0.2 (`"usp": "0.2"`)
* Purpose: Defines standard 2D element types, Cartesian spatial layout rules, relative placement directives, visual design tokens, and MIME-based content payloads for infinite 2D canvases (HTML/SVG, tldraw, Excalidraw, React Flow, and terminal TUIs).

## 2. Element Types (element.type)

A compliant *usp.profile.canvas-2d* host recognizes four standard type values (defaulting to `canvas.card` when omitted):

| type                    | Visual Role                                                                       | Default Dimensions (w × h) |
|-------------------------|-----------------------------------------------------------------------------------|----------------------------|
| `canvas.card` (default) | Bounded content block, note, pill, or embedded interactive widget.                | 	280 × 150                  |
| `canvas.group`          | Spatial container/frame grouping child elements (`parent_id`) on a lower z-layer. | 	640 × 420                  |
| `canvas.edge`           | Topological connector linking two elements (`from` → `to`).                       | 	Derived from endpoints     |
| `canvas.stroke`         | Freehand vector path, polyline, or highlight markup on the 2D plane.              | 	Derived from points        |

## 3. Facet Specifications

### 3.1 `spatial` Facet

Defines 2D Cartesian coordinates, relative placement hints, and topological connections:

```json
"spatial": {
  "x": 320,
  "y": 160,
  "w": 280,
  "h": 150,
  "z": 1,
  "pinned": false,
  "place": {
    "relative_to": "el-gateway",
    "direction": "right",
    "gap": 48
  },
  "endpoints": {
    "from": "el-gateway",
    "to": "el-auth",
    "directed": true
  },
  "points": [
    [
      10,
      20
    ],
    [
      45,
      60
    ],
    [
      90,
      55
    ]
  ]
}
```

* `x, y, w, h, z`: Position (top-left origin), size, and stacking order in abstract 2D canvas units.
* `pinned` (*boolean*): Set to true when manually positioned by a human; hosts preserve x/y across agent upserts unless `force: true` is passed.
* `place` (*object*): Declarative placement relative to another element (`relative_to`), supporting direction (`"right"` | `"left"` | `"below"` | `"above"` | `"inside"`) and optional `gap` (default 48).
* `endpoints` (*required for `"canvas.edge"`*): `{ "from": "<id>", "to": "<id>", "directed": true }`.
* `points` (*required for `"canvas.stroke"`*): Ordered array of `[x, y]` coordinate pairs.

### 3.2 `semantics` Facet

Provides machine-readable context for LLM inspection (`inspect --summary`) and non-graphical fallbacks:

```json
"semantics": {
  "label": "Auth Service",
  "role": "service",
  "summary": "Validates JWTs and manages OAuth2 refresh tokens",
  "tags": [
    "security",
    "core"
  ]
}
```

* `label` (*string*): Primary human - and agent-readable title (defaults to `element.id`).
* `role` (*string*): Open semantic classification (e.g., "service", "decision", "note", "widget", "metric").
* `summary` (*string*): Concise plain-text description rendered when `data.body` is omitted or unsupported by the host (such as a terminal TUI).
* `tags` (*string[]*): Optional flat keywords for filtering or visual badges.

### 3.3 `style` Facet

Abstract, renderer-agnostic presentation tokens mapped by each host to its native theme:

```json
"style": {
  "variant": "card",
  "tone": "accent",
  "emphasis": "medium"
}
```

* `variant`: `"card"` (default) | `"sticky"` (note styling) | `"pill"` (rounded badge) | `"raw"` (chromeless/frameless—renders `data.body` directly on the canvas with no header or border).
* `tone`: `"neutral"` (default) | `"accent"` | `"warning"` | `"critical"`.
* `emphasis`: `"low"` (muted/dashed) | `"medium"` (default) | `"high"` (bold border/highlight).

### 3.4 `data` Facet

Carries the element's content payload and mutable interactive state:

```json
"data": {
  "mime": "text/markdown",
  "body": "### Token Flow\n- Validates JWT\n- Rotates refresh keys",
  "state": {
    "threshold_ms": 150
  }
}
```

* `mime` (*string*): Content format identifier (defaults to `"text/markdown"`). Standard profile MIME types:
    * `"text/markdown"` — Formatted prose, lists, and code blocks.
    * `"text/plain"` — Preformatted plain text.
    * `"application/json"` — Structured data block.
    * `"image/svg+xml"` / `"image/png"` — Vector or raster visual (inline XML or URI).
    * `"text/html"` — Self-contained interactive micro-app (isolated sandbox in DOM hosts; degrades to `semantics.summary` in non-DOM hosts).
* `body` (*string | object*): Payload matching mime.
* `state` (*object*): Live key-value bag for interactive controls (sliders, toggles, selections), synced incrementally via patch.

## 4. Complete Example (usp/0.2 + usp.profile.canvas-2d)

```json
{
  "usp": "0.2",
  "target": {
    "layer_id": "system-design"
  },
  "source": {
    "actor_id": "agent:architect",
    "actor_type": "agent"
  },
  "profiles": [
    "usp.profile.canvas-2d"
  ],
  "mutations": [
    {
      "op": "upsert",
      "element": {
        "id": "el-cluster",
        "type": "canvas.group",
        "spatial": {
          "x": 40,
          "y": 40,
          "w": 680,
          "h": 340
        },
        "semantics": {
          "label": "Edge Tier",
          "role": "cluster"
        }
      }
    },
    {
      "op": "upsert",
      "element": {
        "id": "el-gw",
        "type": "canvas.card",
        "parent_id": "el-cluster",
        "spatial": {
          "place": {
            "relative_to": "el-cluster",
            "direction": "inside"
          }
        },
        "semantics": {
          "label": "API Gateway",
          "role": "service",
          "tags": [
            "tls",
            "rate-limit"
          ]
        },
        "style": {
          "variant": "card",
          "tone": "accent",
          "emphasis": "high"
        },
        "data": {
          "mime": "text/markdown",
          "body": "- Terminates TLS 1.3\n- Enforces tenant quotas"
        }
      }
    },
    {
      "op": "upsert",
      "element": {
        "id": "el-note",
        "type": "canvas.card",
        "spatial": {
          "place": {
            "relative_to": "el-gw",
            "direction": "right",
            "gap": 64
          }
        },
        "semantics": {
          "label": "Latency Target"
        },
        "style": {
          "variant": "sticky",
          "tone": "warning"
        },
        "data": {
          "body": "Keep p99 overhead under **5ms**."
        }
      }
    },
    {
      "op": "upsert",
      "element": {
        "id": "el-link",
        "type": "canvas.edge",
        "spatial": {
          "endpoints": {
            "from": "el-gw",
            "to": "el-note",
            "directed": true
          }
        },
        "semantics": {
          "label": "constrained by"
        }
      }
    }
  ]
}
```