"""Record the silent README demo of Ephemeris in open-access mode. Localhost only. See docs/demo/README.md.

    venv\\Scripts\\python.exe -m tools.demo.record_demo --base http://127.0.0.1:4173

Needs the app already running (`npm run start:open` on a SCRATCH database), Playwright, Google Chrome, ffmpeg.
One continuous 1280x720 take is recorded; only the marked scenes are kept (loading waits are cut).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
REAL_OEM = ROOT / "testpack" / "real_local" / "ISS.OEM_J2K_EPH.txt"
SYNTHETIC_OEM = ROOT / "testpack" / "oem" / "oem_valid_teme_utc.oem"
W, H = 1280, 720

# Caption bar + visible pointer (headless Chrome draws none). Re-applied after every full page load.
OVERLAY_JS = """
(() => {
  const make = () => {
    if (!document.body || document.getElementById('demo-caption')) return;
    const cap = document.createElement('div');
    cap.id = 'demo-caption';
    cap.style.cssText = "position:fixed;left:0;right:0;bottom:0;height:40px;background:#000;color:#fff;" +
      "font:500 17px/40px 'Inter Variable',Inter,system-ui,sans-serif;text-align:center;z-index:2147483646;pointer-events:none";
    try { cap.textContent = sessionStorage.getItem('demo-caption') || ''; } catch (e) {}
    cap.style.display = cap.textContent ? 'block' : 'none';
    const dot = document.createElement('div');
    dot.id = 'demo-pointer';
    dot.style.cssText = "position:fixed;width:18px;height:18px;margin:-9px 0 0 -9px;border-radius:50%;" +
      "border:2px solid #fff;background:rgba(255,255,255,.25);box-shadow:0 0 4px #000;z-index:2147483647;pointer-events:none;left:-40px;top:-40px";
    document.body.append(cap, dot);
  };
  addEventListener('mousemove', e => { make(); const d = document.getElementById('demo-pointer');
    if (d) { d.style.left = e.clientX + 'px'; d.style.top = e.clientY + 'px'; } }, true);
  addEventListener('DOMContentLoaded', make);
  setInterval(make, 100);
})();
"""


class Demo:
    def __init__(self, page):
        self.page, self.t0 = page, time.monotonic()
        self.segments: list[list[float]] = []
        self.marks: dict[str, float] = {}       # name -> time in the CUT video
        self.pos = (W * 0.5, H * 0.5)

    # --- scenes ---
    def now(self) -> float:
        return time.monotonic() - self.t0

    def keep(self):
        self.segments.append([self.now(), 0.0])

    def cut(self):
        self.segments[-1][1] = self.now()

    def mark(self, name: str):
        done = sum(b - a for a, b in self.segments[:-1])
        self.marks[name] = done + self.now() - self.segments[-1][0]

    def hold(self, seconds: float):
        self.page.wait_for_timeout(int(seconds * 1000))

    def caption(self, text: str):
        self.page.evaluate("""t => { sessionStorage.setItem('demo-caption', t);
            const c = document.getElementById('demo-caption');
            if (c) { c.textContent = t; c.style.display = t ? 'block' : 'none'; } }""", text)

    # --- human-paced pointer ---
    def move(self, x: float, y: float, seconds: float = 0.6):
        x0, y0 = self.pos
        t0, k = time.monotonic(), 0.0
        while k < 1:                        # by elapsed time: each step's overhead does not stretch the move
            k = min(1.0, (time.monotonic() - t0) / seconds)
            e = k * k * (3 - 2 * k)
            self.page.mouse.move(x0 + (x - x0) * e, y0 + (y - y0) * e)
            self.page.wait_for_timeout(16)
        self.pos = (x, y)

    def point(self, locator, seconds: float = 0.6):
        locator.wait_for(state="visible", timeout=30000)
        box = locator.bounding_box()
        self.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, seconds)

    def click(self, locator, seconds: float = 0.6):
        self.point(locator, seconds)
        self.hold(0.15)
        locator.click()

    def scroll_to(self, locator, seconds: float = 1.0, top: float = 90):
        """Smoothly scroll the locator's own scroll container so it sits `top` px below the viewport top."""
        locator.first.evaluate("""(el, [ms, top]) => new Promise(done => {
            let s = el.parentElement;
            while (s && !(s.scrollHeight > s.clientHeight + 4 && /auto|scroll/.test(getComputedStyle(s).overflowY))) s = s.parentElement;
            s = s || document.scrollingElement;
            const from = s.scrollTop, by = el.getBoundingClientRect().top - top, t0 = performance.now();
            const step = t => { const k = Math.min(1, (t - t0) / ms);
              s.scrollTo({ top: from + by * k * k * (3 - 2 * k), behavior: 'instant' });
              k < 1 ? requestAnimationFrame(step) : done(); };
            requestAnimationFrame(step);
        })""", [seconds * 1000, top])


def run_scenes(d: Demo, base: str, oem: Path, notes: dict):
    page = d.page
    tab = lambda name: page.locator("nav[aria-label=Workspace] button", has_text=name)  # noqa: E731

    # sync marker (never kept): lets convert() line wall-clock cut times up with the video's own clock
    page.set_content("<body style='margin:0;background:#ff00ff;height:100vh'>")
    notes["sync_wall_s"] = d.now()
    d.hold(1.0)

    # 1. Landing
    page.goto(base + "/")
    page.wait_for_function("(document.querySelector('.lp-hero__caption')||{}).textContent?.includes('Live ·')", timeout=120000)
    d.hold(6)                                                     # textures
    d.keep(); d.caption("Public catalogue, live globe")
    d.hold(1.8); d.mark("landing")
    d.click(page.locator("a.lp-btn", has_text="Open the workspace").first, 1.0)
    d.cut()

    # 2. Workspace globe
    page.wait_for_function("""+(([...document.querySelectorAll('section[aria-label=Objects] span')]
        .find(s => s.textContent === 'plotted on globe')?.nextElementSibling?.textContent) || '0').replace(/,/g,'') > 0""", timeout=120000)
    d.hold(5)
    d.keep(); d.caption("Every point is placed from a public element set")
    d.move(820, 330, 0.6)
    page.mouse.down(); d.move(980, 350, 1.8); page.mouse.up()
    d.hold(0.5); d.mark("globe")

    # 3. Search ISS, inspector (the element-set lookup wait is cut)
    d.caption("Search the catalogue and check how old the data is")
    search = page.locator("#object-search")
    d.click(search, 0.5)
    search.press_sequentially("ISS", delay=200)
    hit = page.locator("ul[aria-label='Search results'] button", has_text="ISS (ZARYA)").first
    d.click(hit, 0.5)
    d.hold(0.4)
    d.cut()
    inspector = page.get_by_test_id("object-inspector")
    inspector.get_by_text("Element-set epoch").wait_for(timeout=90000)
    d.hold(0.5)
    d.keep()
    d.point(inspector.get_by_text("Epoch age"), 0.7)
    d.hold(1.4); d.mark("inspector")

    # 4. Time scrubber
    d.caption("Move through time, propagated from the latest element sets")
    d.click(page.get_by_role("button", name="Forward one hour"), 0.5)
    d.hold(0.4)
    d.click(page.get_by_role("radio", name="100x"), 0.3)
    d.click(page.get_by_test_id("scrub-play"), 0.3)
    d.hold(2.0); d.mark("time")
    page.get_by_test_id("scrub-play").click()

    # 5. Alerts
    d.click(tab("Alerts"), 0.6)
    d.cut()
    banner = page.get_by_text("Showing historical alerts")
    banner.wait_for(timeout=90000)
    page.get_by_text("Loading alerts").wait_for(state="hidden", timeout=90000)
    d.hold(1.0)
    d.keep(); d.caption("Old alerts are labelled as historical, not current")
    d.point(banner, 0.7)
    d.hold(1.8); d.mark("alerts")

    # 6. Plan: load, validate, screen
    d.click(tab("Plan"), 0.6)
    d.hold(0.3)
    d.caption("Screen a launch trajectory or a real NASA OEM file" if oem == REAL_OEM
              else "Screen a launch trajectory or an OEM file (synthetic example)")
    d.point(page.locator("label:has(input[aria-label='OEM file'])"), 0.6)
    d.hold(0.3)
    d.cut()
    page.locator("input[aria-label='OEM file']").set_input_files(str(oem))
    valid = page.get_by_text("Valid OEM")
    valid.wait_for(timeout=60000)
    d.hold(0.3)
    d.keep()
    d.hold(1.4); d.mark("plan_loaded")
    d.cut()
    if oem == REAL_OEM:
        # the file starts days ago; screen a 2 h slice from the next full hour, so catalogue epochs precede it
        start = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        page.get_by_label("Screening window start, UTC").fill(start.strftime("%Y-%m-%dT%H:%M"))
        page.get_by_label("Screening window end, UTC").fill((start + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M"))
        page.get_by_role("button", name="Check window").click()
        page.wait_for_timeout(500)
        valid.wait_for(timeout=60000)
        notes["window_start_utc"] = start.isoformat()
        d.hold(0.5)
    d.keep()
    d.click(page.get_by_role("button", name="Screen OEM file against catalogue"), 0.7)
    d.hold(0.3)
    d.cut()

    figures = page.locator("figure:has(svg[role=img])")
    figures.first.wait_for(timeout=300000)
    d.hold(2)
    d.keep(); d.caption("Verdicts never say safe or cleared")
    card = page.locator("section:has(> h3:has-text('Result')) [role=status]")
    d.scroll_to(card, 0.8, 270)
    d.point(card.locator("div").first, 0.6)
    notes["verdict_text"] = card.locator("div").first.inner_text()
    d.hold(1.6); d.mark("verdict")
    excluded = page.get_by_text("Excluded:").first
    if excluded.count():
        d.scroll_to(excluded, 0.8, 260)
        d.caption("The screened object and co-moving vehicles are excluded by name")
        d.point(excluded, 0.5)
        notes["excluded_text"] = excluded.inner_text()
        d.hold(1.8); d.mark("excluded")
    notes["charts"] = figures.count()
    d.caption("Charts of the screened slice")
    for i in (0, 2):
        d.scroll_to(figures.nth(i), 0.7, 235)
        d.hold(0.8)
    d.mark("charts")
    d.caption("Honest about what it cannot see")
    d.scroll_to(figures.filter(has=page.locator("h4", has_text="are unresolved")), 0.8, 235)
    d.hold(1.7); d.mark("unresolved")

    # 7. Developer
    d.click(page.locator("a[href='/developer']").first, 0.6)
    d.cut()
    page.get_by_role("heading", level=1).wait_for(timeout=30000)
    page.wait_for_function("[...document.images].every(i => i.complete)", timeout=30000)
    page.add_style_tag(content="section[aria-label='E-mail']{display:none !important}")   # no address in the video
    d.hold(0.8)
    d.keep(); d.caption("Who builds Ephemeris")
    d.move(640, 560, 0.7)
    d.hold(1.6); d.mark("developer")

    # 8. End card
    today = datetime.now()
    page.evaluate("""t => { const c = document.createElement('div');
        c.style.cssText = "position:fixed;inset:0;background:#000;color:#fff;z-index:2147483647;display:flex;" +
          "align-items:center;justify-content:center;font:500 30px 'Inter Variable',Inter,system-ui,sans-serif";
        c.textContent = t; document.body.append(c); }""",
                  f"Recorded locally on {today.day} {today:%B %Y}. Public deployment coming.")
    d.hold(2.4); d.mark("end")
    d.cut()


def find_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    winget = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / "ffmpeg.exe"
    if not exe and winget.exists():
        exe = str(winget)
    if not exe:
        raise SystemExit("ffmpeg not found: winget install Gyan.FFmpeg")
    return exe


def ff(*args: str):
    subprocess.run([find_ffmpeg(), "-y", "-loglevel", "error", *args], check=True)


def video_offset(raw: Path, sync_wall_s: float) -> float:
    """Seconds to add to a wall-clock time to get the matching time in the raw video (25 fps)."""
    px = subprocess.run([find_ffmpeg(), "-loglevel", "error", "-i", str(raw), "-t", "60", "-vf",
                         "fps=25,crop=16:16:0:0,scale=1:1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                        check=True, capture_output=True).stdout
    for i in range(0, len(px) - 2, 3):
        r, g, b = px[i:i + 3]
        if r > 200 and g < 60 and b > 200:
            return i // 3 / 25 - sync_wall_s
    raise SystemExit("sync marker not found in the recording")


def convert(raw: Path, segments, marks, out: Path, work: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    mp4, webp, poster = out / "ephemeris_demo.mp4", out / "ephemeris_demo_preview.webp", out / "ephemeris_demo_poster.png"
    parts = [f"[0:v]tpad=stop_mode=clone:stop_duration=3,trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS[v{i}]" for i, (a, b) in enumerate(segments)]
    chain = ";".join(parts) + ";" + "".join(f"[v{i}]" for i in range(len(segments))) + f"concat=n={len(segments)}:v=1[v]"
    ff("-i", str(raw), "-filter_complex", chain, "-map", "[v]", "-an", "-r", "25", "-c:v", "libx264",
       "-preset", "slow", "-crf", "24", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-map_metadata", "-1", str(mp4))
    ff("-i", str(mp4), "-vf", "fps=6,scale=640:-2:flags=lanczos", "-an", "-c:v", "libwebp_anim",
       "-q:v", "45", "-compression_level", "6", "-loop", "0", str(webp))
    ff("-ss", f"{marks.get('globe', 5) - 1.0:.2f}", "-i", str(mp4), "-frames:v", "1", str(poster))
    frames = work / "frames"
    frames.mkdir(exist_ok=True)
    for name, t in marks.items():
        ff("-ss", f"{max(0, t - 0.2):.2f}", "-i", str(mp4), "-frames:v", "1", str(frames / f"{name}.png"))
    return {p.name: p.stat().st_size for p in (mp4, webp, poster)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:4173")
    ap.add_argument("--out", default=str(ROOT / "docs" / "demo"))
    ap.add_argument("--work", help="raw video, report and check frames (default: a new temp folder)")
    a = ap.parse_args(argv)
    if urlparse(a.base).hostname not in ("127.0.0.1", "localhost"):
        raise SystemExit("--base must be on localhost")
    find_ffmpeg()
    work = Path(a.work) if a.work else Path(tempfile.mkdtemp(prefix="ephemeris-demo-"))
    work.mkdir(parents=True, exist_ok=True)
    oem = REAL_OEM if REAL_OEM.exists() else SYNTHETIC_OEM
    notes: dict = {"oem": oem.name, "console_errors": [], "blocked_hosts": []}

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True, args=[
            "--enable-gpu", "--use-angle=d3d11", "--ignore-gpu-blocklist", "--hide-scrollbars"])
        context = browser.new_context(viewport={"width": W, "height": H}, record_video_dir=str(work),
                                      record_video_size={"width": W, "height": H})

        def guard(route):
            host = urlparse(route.request.url).hostname
            if host in ("127.0.0.1", "localhost", None):
                route.continue_()
            else:
                notes["blocked_hosts"].append(host)
                route.abort()

        context.route("**/*", guard)
        context.add_init_script(OVERLAY_JS)
        page = context.new_page()
        d = Demo(page)
        page.on("console", lambda m: m.type == "error" and notes["console_errors"].append(m.text[:200]))
        page.on("pageerror", lambda e: notes["console_errors"].append(str(e)[:200]))
        try:
            run_scenes(d, a.base, oem, notes)
        except Exception:
            page.screenshot(path=str(work / "failure.png"))
            print(f"failed; see {work / 'failure.png'}", file=sys.stderr)
            raise
        finally:
            raw = Path(page.video.path())
            context.close()
            browser.close()
    notes["segments"], notes["marks"] = d.segments, d.marks
    notes["duration_s"] = round(sum(b - x for x, b in d.segments), 1)
    notes["video_offset_s"] = off = round(video_offset(raw, notes["sync_wall_s"]), 2)
    notes["sizes"] = convert(raw, [[x + off, y + off] for x, y in d.segments], d.marks, Path(a.out), work)
    (work / "report.json").write_text(json.dumps(notes, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in notes.items() if k != "segments"}, indent=1))
    print("work folder:", work)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
