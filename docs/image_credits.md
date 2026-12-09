# Image credits and licences

Every image the app can display, with its source and licence. NASA and generated images are preferred;
no third-party photos, logos or text are used. `tests/test_landing_budget.py` fails if a file in
`frontend/public/` is not listed here or if a hotlinked photo service reappears in the frontend.

## Files shipped in `frontend/public/`
| File | What | Source | Licence / credit |
|---|---|---|---|
| `textures/earth_day_1024.jpg`, `earth_day_4096.jpg`, `earth_day_8192.jpg` | Earth, daytime | NASA Blue Marble: Next Generation, December 2004, `world.200412.3x21600x10800.jpg` from https://assets.science.nasa.gov/content/dam/science/esd/eo/images/bmng/bmng-base/december/ (sha256 `b0ffc9d1…3b278`), resized | NASA imagery, not subject to US copyright. Credit: "NASA Earth Observatory" (Reto Stöckli, NASA Goddard Space Flight Center). No NASA endorsement implied. |
| `textures/earth_night_1024.jpg`, `earth_night_4096.jpg`, `earth_night_8192.jpg` | Earth at night (city lights) | NASA Black Marble 2016, `BlackMarble_2016_3km.jpg` from https://assets.science.nasa.gov/content/dam/science/esd/eo/images/imagerecords/144000/144898/ (sha256 `230aac44…6725`), resized | NASA imagery, not subject to US copyright. Credit: "NASA Earth Observatory" (Suomi NPP VIIRS). Also used as the Login page background. |
| `logo1.jpg`, `logo2.png`, `logo2-mark.png`, `name1.png`, `name2.png`, `name3.png` | Earlier mark and wordmark, now used only in the PDF report header | Project's own artwork | © Ephemeris project. Not for reuse outside this project. |
| `developer/uday-kiran.webp` | Portrait on /developer | The owner's own photo (`devloper/IMG_1705.png`, cropped square, 480 px, WebP) | © Uday Kiran. Not for reuse. |
| `brand/ephemeris-logo.png`, `brand/ephemeris-logo@2x.png`, `brand/favicon-32.png`, `brand/favicon-192.png` | The Ephemeris logo on every top bar and page; favicons are its letter E on a black tile | The owner's own logo (`devloper/logo.png`, 737 x 87, transparent), trimmed and resized to 32 and 64 px high | © Ephemeris project. Not for reuse outside this project. |
| `world.png` | Flat world map | **Origin not recorded** | Used only by `IssOrbitWidget`, which no page renders. Do not ship it on a page until its source and licence are confirmed. |

Retired (moved to `_to_delete/step12/`, not shipped): `earth_day_bmng_200412_4096.jpg`,
`earth_night_blackmarble_2016_2048.jpg` (earlier NASA derivatives of the same sources).

## Images loaded at runtime
| Where | What | Licence handling |
|---|---|---|
| Landing page, "NASA picture of the day" | Image from NASA's APOD API (`/public/apod`) | NASA's API includes a `copyright` field for images NASA does not hold rights to. The image is shown **only when that field is absent** (NASA image, public domain), credited "NASA (public domain), via the Astronomy Picture of the Day API". Otherwise only the title and a link to apod.nasa.gov are shown. The API is also only trusted for images under `https://apod.nasa.gov/apod/image/`: on 2026-11-25 it returned the NASA insignia (`science.nasa.gov/.../nasa-logo@2x.png`, title "NASA Science") with no copyright field. Such records are rejected, so no NASA logo can appear on the page. |
| Landing page, news | **No images.** Headlines only, linking to the publisher, with the line "articles belong to their publishers". Article thumbnails belong to the publishers and are not displayed. |

## Generated in code (no asset)
Star fields, orbit rings, object points, atmosphere glow, icons (inline SVG): drawn by the app.

## Not images, noted for completeness
- Inter is self-hosted from `@fontsource-variable/inter` (SIL Open Font License), bundled into the build; no font host is contacted (UI Batch 1).
- `IssOrbitWidget` (not rendered anywhere) hotlinks a three.js example texture
  (`cdn.jsdelivr.net/gh/mrdoob/three.js@r150/examples/textures/planets/earth_atmos_2048.jpg`); keep it unused
  or switch it to the NASA textures above before rendering it.

Removed in Step 12: seven Unsplash photos hotlinked by the old landing page (including the hero, a
rocket-booster landing photo) and the Unsplash photo hotlinked as the Login background. None had a
recorded credit or licence.
