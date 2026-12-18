# Demo video

Silent 1280x720 recording of a local open-access run, with explanation cards and two-line captions.

| File | What it is |
|---|---|
| `ephemeris_demo.mp4` | H.264, no audio |
| `ephemeris_demo.gif` | 18 s, 800 px montage used at the top of the main README (made from the MP4 and the V2 heatmap still) |
| `ephemeris_demo_preview.webp` | 640 px animated preview |
| `ephemeris_demo_poster.png` | still image for the video |

## Re-record

Use a **scratch database copy**, never the live one: screening stores a saved screen.

Needs Docker (`ephemeris1-db`), Google Chrome, `ffmpeg` (`winget install Gyan.FFmpeg`) and:

```
venv/Scripts/python.exe -m pip install playwright
venv/Scripts/python.exe -m playwright install ffmpeg
```

1. Check that ingestion is current (`python -m pipeline.scheduler --status`). With a stale catalogue the
   screen says "Cannot screen": run an ingestion tick first; do not override freshness.
2. Copy the database and apply the migrations the live one does not have (Git Bash, from the repo root):
   ```
   docker exec ephemeris1-db createdb -U ephemeris ephemeris_demo
   docker exec ephemeris1-db sh -c "pg_dump -U ephemeris -Fc ephemeris | pg_restore -U ephemeris -d ephemeris_demo --exit-on-error"
   for f in 013_monitor_runs 014_user_accounts 015_visitor_alert_marks; do
     docker exec -i ephemeris1-db psql -U ephemeris -d ephemeris_demo -v ON_ERROR_STOP=1 < db/migrations/$f.sql
   done
   ```
3. Write `tmp/demo.env` (git-ignored): `DATABASE_URL=` pointing at `ephemeris_demo`, plus
   `SEED_DEMO_DATA=false` and `ENABLE_PUBLIC_UPSTREAM=false`.
4. Start the app, then record from a second terminal:
   ```
   cd frontend && npm run start:open -- --api-port 8020 --web-port 4173 --env-file ../tmp/demo.env
   venv/Scripts/python.exe -m tools.demo.record_demo
   ```
   If Vite refuses because another dev server of this project is running, stop that one first.
5. Check the frames in the printed work folder before committing: captions, no error overlay, no personal
   data beyond the Developer page, each file under 10 MB.

The script uses `testpack/real_local/ISS.OEM_J2K_EPH.txt` if present (2-hour window from the next full
hour), otherwise the synthetic OEM in `testpack/oem/`. The synthetic path has not been recorded or checked.
