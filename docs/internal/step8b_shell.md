# Step 8b — Layout shell and Global tab

Date: 2026-11-24. No database change. Reference `design_ref/reference_target_style.png` used for composition
only (no branding, names, icons or assets; `design_ref/` is gitignored).

## Shell (Global tab)
- Full-bleed globe inside a rounded outer frame; procedural star field.
- Centred top tab bar (Global · Alerts · Cases · Data & AI · Plan); own mark top-left with "Public orbital
  data only"; Disconnect top-right.
- Left floating glass **Objects** panel (`components/shell/ObjectsPanel.tsx`): Active payloads / In orbit
  switch; counts that double as the globe legend (colour dot + word + number); current/stale/plotted;
  search and result list. Active view shows payloads only and says so (the old Debris 0 / Rockets 0 tiles
  are gone).
- Right glass panel switched by a vertical **icon rail** (`IconRail.tsx`, `SidePanel.tsx`): object details
  (JourneyPanel, 8a charts unchanged), Critical/High alerts (14 days), assistant with fixed follow-up chips.
  Plan is visibly disabled until 8c. Ingestion-status dot at the foot of the rail.
- Bottom-centre **time scrubber placeholder** (`TimeScrubberPlaceholder.tsx`): live UTC clock, Live badge,
  slider visibly disabled, "Scrubbing (±48 h) arrives in Step 8c".
- Status line kept (ingestion status, newest alert, honest data-scope text).
- Overlay chips on the globe (plotted count, altitude scale, legend) removed — they overlapped the globe edge.
- Alerts / Cases / Data & AI / Plan keep their previous layout under the new tab bar until the owner reviews
  the Global tab.

## Globe (`components/Globe.tsx`)
- NASA Blue Marble (day) + Black Marble (night) with a day/night terminator, atmosphere glow, white dashed
  orbit ring for the selection. Sources and credit: `docs/internal/earth_textures.md`.
- **Bug fixed — objects were mirrored east–west.** ECI → scene used (x, z, y), a reflection; the textured
  Earth uses a right-handed frame. Now (x, z, −y). Check against API sub-points (5 live objects): new mapping
  longitude = API longitude exactly; old mapping put the ISS at +86.6° instead of −142.5°.
- Removed the decorative wireframe grid and LEO/MEO/GEO rings, and the "ground track" (an inertial orbit
  projected onto the sphere, which is not a ground track).
- Camera focus stays outside the object's shell (GEO objects were behind the camera).
- Point colours: categorical slots 1–3 (payload `#3987e5`, rocket body `#d95926`, debris `#199e70`);
  dataviz validator, dark, all pairs, surface `#05070c`: all checks pass (worst CVD ΔE 9.4, normal 20.9,
  contrast ≥ 3:1). Selection is white + ring, not a fourth hue.

## Other fixes
- Alerts PDF: no forced page break (tables start on page 1; `CondPageBreak(35 mm)` only); ≥ 15 % value-axis
  headroom so column totals are not clipped; legend lists only series present ("Critical: none in this
  window"); tables scaled to the frame width. Tests: `tests/test_alert_report_pdf.py` (9).
- Intel tab: removed the hard-coded "WARNING – INTELLIGENCE RECORD CONJUNCTION" banner and "weapon tests"
  text. An incident record is shown only when the retrieved record names the object (NORAD id or catalogue
  name, whole-word; Kosmos ≡ Cosmos); otherwise "Not found in Ephemeris records". The API adds
  `rag_incident_id`. Tests: `tests/test_incident_match.py` (4).

## Verification
155/155 offline tests; frontend build. Real browser: headless Chrome (DevTools protocol, throwaway profile),
backend with `ENABLE_BACKGROUND_JOBS=false` and `SEED_DEMO_DATA=false` for that process only (log:
"skipping anomaly/conjunction loops"). Screenshots in `logs/screenshots/` (gitignored), prefix `8b_`.
