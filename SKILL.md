---
name: spatial-canvas
description: Render visual diagrams, architecture maps, research boards, freeform canvases, and interactive HTML widgets onto a live 2D spatial layer via the Universal Spatial Protocol (USP v0.2). Use whenever visual layout, spatial relationships, or interactive controls communicate results better than linear text.
---

# Spatial Canvas (usp/0.2 · usp.profile.canvas-2d)

Use this skill to project structured diagrams, system architectures, multi-card comparisons, freeform boards, or interactive HTML micro-apps onto a live browser layer (`http://127.0.0.1:7331`).

## Workflow

1. Start & Share URL (First Use):
   Run `python3 scripts/usp.py start` (resolving `scripts/` relative to this `SKILL.md`). If `"already_running": false`, share `http://127.0.0.1:7331` with the user so they can open the live layer.
2. Inspect Before Editing Existing State:
   Before modifying or expanding an existing layer, run `python3 scripts/usp.py inspect --summary` to see existing element IDs, labels, and spatial bounds without wasting context tokens on full `data.body` payloads. Use `--full` only when you need to read specific element contents.
3. Batch Mutations in One Call:
   Group related elements, containers, and edges into a single `python3 scripts/usp.py mutate << 'EOF' ... EOF` invocation using deterministic semantic IDs (e.g., "el-gateway", "el-edge-gw-auth").

## CLI Commands

* `python3 scripts/usp.py start` — Ensures the local host server is running and prints its URL.
* `python3 scripts/usp.py inspect [--summary | --full] [--ids id1,id2]` — Reads current layer state as a USP v0.2 envelope.
* `python3 scripts/usp.py mutate << 'EOF' ... EOF` — Applies `upsert`, `patch`, or `remove` operations from stdin (or a file path).
* `python3 scripts/usp.py clear` — Resets the layer to an empty state.

## Best Practices for Clean Visuals

* **Avoid Manual Pixel Math**: Omit x/y for initial placement or use `spatial.place` (`{"relative_to": "<id>", "direction": "right" | "below" | "left" | "above" | "inside", "gap": 56}`).
* **Group Related Items**: Use `type: "canvas.group"` with generous dimensions (`w: 640, h: 380`) to visually cluster subsystems, then place child elements inside using `parent_id` and `"place": {"relative_to": "<group-id>", "direction": "inside"}`.
* **Keep Cards Concise**: Put short, scannable Markdown bullets in `data.body` (`w: 280, h: 160`). Reserve `data.mime: "text/html"` for interactive sliders, calculators, or charts, and `style.variant: "raw"` for chromeless SVG/visual blocks.
* **Use Semantic Tones Sparingly**: Reserve `style.tone: "accent"`, `"warning"`, and `"critical"` to highlight focal points, risks, or bottlenecks; keep standard cards `"neutral"`.

## USP v0.2 Mutation Reference

```json
{
  "usp": "0.2",
  "target": {
    "layer_id": "architecture"
  },
  "source": {
    "actor_id": "agent:assistant"
  },
  "profiles": [
    "usp.profile.canvas-2d"
  ],
  "mutations": [
    {
      "op": "upsert",
      "element": {
        "id": "el-gateway",
        "type": "canvas.card",
        "spatial": {
          "w": 280,
          "h": 150
        },
        "semantics": {
          "label": "API Gateway",
          "role": "service",
          "tags": [
            "edge"
          ]
        },
        "style": {
          "variant": "card",
          "tone": "accent",
          "emphasis": "high"
        },
        "data": {
          "mime": "text/markdown",
          "body": "- Terminates TLS\n- Rate limits per tenant"
        }
      }
    },
    {
      "op": "upsert",
      "element": {
        "id": "el-auth",
        "type": "canvas.card",
        "spatial": {
          "w": 280,
          "h": 150,
          "place": {
            "relative_to": "el-gateway",
            "direction": "right",
            "gap": 64
          }
        },
        "semantics": {
          "label": "Auth Worker",
          "role": "service"
        },
        "data": {
          "mime": "text/markdown",
          "body": "- Validates JWT\n- Checks Redis ACLs"
        }
      }
    },
    {
      "op": "upsert",
      "element": {
        "id": "el-edge-gw-auth",
        "type": "canvas.edge",
        "spatial": {
          "endpoints": {
            "from": "el-gateway",
            "to": "el-auth",
            "directed": true
          }
        },
        "semantics": {
          "label": "verifies"
        }
      }
    }
  ]
}
```

## Profile Reference (usp.profile.canvas-2d)

* **op**: `"upsert"` (create or replace), `"patch"` (partial deep-merge update), `"remove"` (deletes element and automatically prunes connected edges).
* **type**: `"canvas.card"` (default), `"canvas.group"` (background container frame), `"canvas.edge"` (requires spatial.endpoints: {"from", "to", "directed"}), `"canvas.stroke"` (freehand path requiring `spatial.points: [[x, y], ...]`).
* **style**: `variant` (`"card" | "sticky" | "pill" | "raw"`), `tone` (`"neutral" | "accent" | "warning" | "critical"`), `emphasis` (`"low" | "medium" | "high"`).
* **data.mime**: `"text/markdown"` (default), `"text/plain"`, `"application/json"`, `"image/svg+xml"`, `"text/html"` (isolated interactive widget).