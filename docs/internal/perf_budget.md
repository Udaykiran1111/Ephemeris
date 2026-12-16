# Landing page performance budget (Step 12)

Enforced by `tests/test_landing_budget.py` (static checks, built-bundle sizes when `frontend/dist` exists,
and the API's gzip behaviour). Measured values from the Step 12 build are in brackets.

## Bytes
| Item | Budget | Measured |
|---|---|---|
| Landing entry JS (gzip) | ≤ 200 KB | 181 KB (three.js is most of it) |
| App CSS (gzip) | ≤ 16 KB | 12.3 KB |
| Workspace (`/explore`, `/app`) | separate chunk, not loaded on the landing page | Dashboard chunk 138 KB gzip |
| Earth textures, first paint (1k day + night) | ≤ 150 KB | 106 KB |
| Earth textures, default (4k pair) | ≤ 1.6 MB | 1.31 MB |
| Earth textures, optional (8k pair) | ≤ 4.8 MB; only on screens ≥ 3000 physical px, never with Save-Data or deviceMemory < 4 | 4.24 MB |
| Positions refresh for the hero (`/entities/positions/compact`, active, gzip on the wire) | ≤ 250 KB | 113 KB for 16,585 objects (the full `/positions/bulk` JSON is 7.66 MB raw / 1.87 MB gzip). Since 2026-12-06 compact adds one freshness letter per object (`fresh`, f/s) and bulk adds `element_epoch` (to the second) per object; the test budget (20,000 objects, gzip ≤ 250 KB) still passes (`tests/test_catalog_chips_backend.py`). |

## Requests
| Request | Budget |
|---|---|
| `/entities/positions/compact?filter=active&limit=20000` (5000 on screens < 768 px) | at most once per 30 s, only while the hero is on screen and the tab is visible; never two at once. Server: warmed at startup, 120 s cache, identical concurrent requests share one computation. |
| `/catalog/counts`, `/ingestion/status` | once on load, then every 5 min while the tab is visible (server caches 60 s) |
| `/launches/upcoming`, `/public/space-news`, `/public/apod` | once per visit; server: 3 s deadline, last-good cache |
| Images | Earth textures only, plus the APOD image when it is public domain (lazy-loaded) |

## Rendering
- `requestAnimationFrame` work only while the hero is visible and the tab is visible.
- `prefers-reduced-motion: reduce` → no auto-rotation; a frame is drawn only when textures or positions
  change. Smooth scrolling is also turned off.
- Pixel ratio capped at 2; `powerPreference: "low-power"`; objects drawn as one point cloud.
