# What scripts/public/index.html Does

1. Zero-Dependency Self-Contained Canvas: Runs straight from server.py with no external CDN requirements (includes a clean built-in Markdown renderer so it works offline or behind strict firewalls).
2. Infinite Pan & Zoom Viewport:
   * Drag empty space to pan; scroll wheel to zoom smoothly toward the cursor.
   * Includes a floating HUD with connection status, current canvas_id & revision, Fit to Screen, Reset Zoom, and Clear Canvas controls.
3. Full USP v0.1 Visual Mapping:
   * kind: "group": Renders dashed spatial frames on a lower z-layer with a header badge.
   * kind: "node": Maps abstract appearance tokens (variant: card / sticky / pill; tone: neutral / accent / warning / critical; emphasis: low / medium / high) into crisp visual styling.
   * MIME Support: Renders text/markdown, text/plain, application/json (pretty-printed), and text/html (isolated inside a sandboxed ``<iframe sandbox="allow-scripts" srcdoc="...">`` so agents can drop live interactive charts or mini-apps directly onto the board).
   * kind: "edge": Computes border-intersection anchor points between endpoints.from and endpoints.to on an SVG layer, drawing smooth cubic Bezier curves, directional arrowheads, and centered edge labels.
4. Live Delta & Snapshot Sync: Connects to /events via EventSource and applies incoming upsert, patch, and remove mutations incrementally, auto-fitting the camera on initial load.