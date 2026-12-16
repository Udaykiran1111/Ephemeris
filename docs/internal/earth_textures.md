# Earth textures (Step 8b; replaced in Step 12)

**Superseded:** Step 12 replaced these files with a 1k / 4k / 8k day+night set from NASA's higher-resolution
sources; see `docs/image_credits.md`. The files below were moved to `_to_delete/step12/`.

Both files are NASA imagery, downloaded once on 2026-11-24 and resized locally (Pillow, Lanczos). No other
image assets are used by the globe; stars, icons and panels are drawn in code.

| File in `frontend/public/textures/` | Source | Original | Stored as |
|---|---|---|---|
| `earth_day_bmng_200412_4096.jpg` | NASA Blue Marble: Next Generation, December 2004 base map — `https://assets.science.nasa.gov/content/dam/science/esd/eo/images/bmng/bmng-base/december/world.200412.3x5400x2700.jpg` | 5400×2700 JPEG, sha256 `3d38a8ec…dcc26` | 4096×2048, q86 (~0.9 MB) |
| `earth_night_blackmarble_2016_2048.jpg` | NASA Black Marble 2016 (night lights), 0.1° — `https://assets.science.nasa.gov/content/dam/science/esd/eo/images/imagerecords/144000/144898/BlackMarble_2016_01deg.jpg` | 3600×1800 JPEG, sha256 `d87de751…7ec1` | 2048×1024, q86 (~0.16 MB) |

## Credit and terms
- Blue Marble: Next Generation page (science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/):
  "Anyone using or republishing Blue Marble: Next Generation please credit “NASA Earth Observatory.”"
  Produced by Reto Stöckli, NASA Earth Observatory (NASA Goddard Space Flight Center).
- Black Marble 2016: NASA Earth Observatory (Suomi NPP VIIRS). Credit "NASA Earth Observatory".
- The pages state no separate licence. NASA imagery is generally not subject to US copyright; NASA's media
  usage guidelines ask for credit and forbid implying NASA endorsement. Ephemeris shows no NASA logo and
  implies no endorsement.

## Use in the shader
Day/night blend by the sub-solar direction (Astronomical Almanac low-precision Sun, ~0.01°), soft terminator
(smoothstep −0.10…0.14), night lights shown on the dark side, thin Fresnel atmosphere. See
`frontend/src/components/Globe.tsx`.
