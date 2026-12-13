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
    cap.style.cssText = "position:fixed;left:0;right:0;bottom:0;height:50px;background:#000;color:#fff;display:flex;" +
      "flex-direction:column;justify-content:center;font-family:'Inter Variable',Inter,system-ui,sans-serif;" +
      "text-align:center;white-space:nowrap;z-index:2147483646;pointer-events:none";
    window.__demoCaption = (title, detail) => {
      cap.replaceChildren(...[[title, "font:600 17px/22px inherit;font-size:17px"], [detail, "font-size:14px;line-height:19px;color:#c8c8c8"]]
        .filter(r => r[0]).map(([t, css]) => { const n = document.createElement('div'); n.style.cssText = css; n.textContent = t; return n; }));
      cap.style.display = title ? 'flex' : 'none';
    };
    let saved = [];
    try { saved = JSON.parse(sessionStorage.getItem('demo-caption') || '[]'); } catch (e) {}
    window.__demoCaption(saved[0], saved[1]);
    const dot = document.createElement('div');
    dot.id = 'demo-pointer';
    dot.style.cssText = "position:fixed;width:18px;height:18px;margin:-9px 0 0 -9px;border-radius:50%;" +
      "border:2px solid #fff;background:rgba(255,255,255,.25);box-shadow:0 0 4px #000;z-index:2147483647;pointer-events:none;left:-40px;top:-40px";
    const hide = document.createElement('style');
    hide.textContent = "section[aria-label='E-mail']{display:none !important}";   // no address in the video
    document.head.append(hide);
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

    def caption(self, title: str, detail: str = ""):
        self.page.evaluate("""([t, x]) => { sessionStorage.setItem('demo-caption', JSON.stringify([t, x]));
            if (window.__demoCaption) window.__demoCaption(t, x); }""", [title, detail])

    def card(self, heading: str, lines: list[str], seconds: float, keep: bool = False):
        """Full-screen explanation card over the page; removed afterwards."""
        self.page.evaluate("""([h, lines]) => { const c = document.createElement('div'); c.id = 'demo-card';
            c.style.cssText = "position:fixed;inset:0;background:#000;color:#fff;z-index:2147483647;display:flex;flex-direction:column;" +
              "align-items:center;justify-content:center;gap:18px;font-family:'Inter Variable',Inter,system-ui,sans-serif;text-align:center";
            const add = (t, css) => { const n = document.createElement('div'); n.textContent = t; n.style.cssText = css; c.append(n); };
            add(h, "font-size:34px;font-weight:600;margin-bottom:14px");
            lines.forEach(t => add(t, "font-size:20px;color:#d0d0d0;max-width:1040px;line-height:1.45"));
            document.body.append(c); }""", [heading, lines])
        self.hold(seconds)
        if not keep:
            self.page.evaluate("document.getElementById('demo-card')?.remove()")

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
    plotted = """+(([...document.querySelectorAll('section[aria-label=Objects] span')]
        .find(s => s.textContent === 'plotted on globe')?.nextElementSibling?.textContent) || '0').replace(/,/g,'')"""

    # sync marker (never kept): lets convert() line wall-clock cut times up with the video's own clock
    page.set_content("<body style='margin:0;background:#ff00ff;height:100vh'>")
    notes["sync_wall_s"] = d.now()
    d.hold(1.0)

    # 1. Introduction over the landing page
    page.goto(base + "/")
    page.wait_for_function("(document.querySelector('.lp-hero__caption')||{}).textContent?.includes('Live ·')", timeout=120000)
    d.hold(6)                                                     # textures
    d.keep()
    d.card("Ephemeris", ["A research prototype for orbital awareness, built on public data.",
                         "It shows the public satellite catalogue and screens a trajectory against it.",
                         "It is a planning pre-check. It is not for operational or safety-of-life use."], 6.5)
    d.card("How it works", ["1.  Fetch public element sets from CelesTrak, check them, and store them with their source",
                            "2.  Propagate each element set with the SGP4 model to the time on screen",
                            "3.  Compare a supplied trajectory with those positions, sample by sample",
                            "4.  Report what came close, and what could not be assessed"], 9.0)
    d.caption("Public catalogue, live globe", "The landing page propagates the catalogue to the present moment")
    d.hold(3.5); d.mark("landing")
    d.click(page.locator("a.lp-btn", has_text="Open the workspace").first, 1.0)
    d.cut()

    # 2. Workspace globe, then every object type
    page.wait_for_function(plotted + " > 0", timeout=120000)
    d.hold(5)
    d.keep()
    d.caption("Every point is placed from a public element set", "No sign-in: the workspace opens directly")
    d.move(820, 330, 0.7)
    page.mouse.down(); d.move(980, 350, 2.2); page.mouse.up()
    d.hold(2.0); d.mark("globe")
    active = page.evaluate(plotted)
    d.click(page.locator("button[data-chip=all]"), 0.8)
    d.cut()
    page.wait_for_function(f"{plotted} > {active}", timeout=180000)
    d.hold(2.5)
    d.keep()
    d.caption("Payloads, rocket bodies and debris", "Colour shows the object type; the panel also counts fresh and stale element sets")
    d.move(830, 360, 0.6)
    page.mouse.down(); d.move(700, 340, 2.2); page.mouse.up()
    d.hold(3.0); d.mark("all_objects")

    # 3. Search ISS, inspector (the element-set lookup wait is cut)
    d.caption("Search the catalogue by name or NORAD number", "Here: the International Space Station")
    search = page.locator("#object-search")
    d.click(search, 0.7)
    search.press_sequentially("ISS", delay=240)
    hit = page.locator("ul[aria-label='Search results'] button", has_text="ISS (ZARYA)").first
    d.click(hit, 0.7)
    d.hold(0.4)
    d.cut()
    inspector = page.get_by_test_id("object-inspector")
    inspector.get_by_text("Element-set epoch").wait_for(timeout=90000)
    d.hold(0.5)
    d.keep()
    d.caption("Every object shows where its data came from", "Element-set epoch, its age, the source and when it was fetched")
    d.point(inspector.get_by_text("Epoch age"), 0.8)
    d.hold(2.6)
    d.point(inspector.get_by_text("Element-set source"), 0.7)
    d.hold(2.6); d.mark("inspector")

    # 4. Time scrubber
    d.caption("Move through time, up to 48 hours either way", "Positions are propagated again from the latest element sets")
    d.click(page.get_by_role("button", name="Forward one hour"), 0.7)
    d.hold(2.0)
    d.caption("Play at 1x, 10x or 100x", "Accuracy falls as the time moves away from the element-set epoch")
    d.click(page.get_by_role("radio", name="100x"), 0.6)
    d.click(page.get_by_test_id("scrub-play"), 0.5)
    d.hold(5.0); d.mark("time")
    page.get_by_test_id("scrub-play").click()

    # 5. Alerts
    d.click(tab("Alerts"), 0.8)
    d.cut()
    banner = page.get_by_text("Showing historical alerts")
    banner.wait_for(timeout=90000)
    page.get_by_text("Loading alerts").wait_for(state="hidden", timeout=90000)
    d.hold(1.0)
    d.keep()
    d.caption("Alerts from the monitoring rules", "Close approach, orbit decay and manoeuvre; the monitors are off in this run")
    d.hold(3.0)
    d.caption("Old alerts are labelled as historical, not current", "No alerts does not mean no risk, and the panel says so")
    d.point(banner, 0.8)
    d.hold(4.0); d.mark("alerts")

    # 6. Plan: explain, load, validate, screen
    d.click(tab("Plan"), 0.8)
    d.hold(0.4)
    d.card("Screening a trajectory", [
        "Input: a CCSDS OEM file or a JSON trajectory, here NASA's published ISS ephemeris" if oem == REAL_OEM
        else "Input: a CCSDS OEM file or a JSON trajectory, here a synthetic example",
        "The file is checked, converted to the catalogue's TEME frame, and resampled every 10 seconds if needed",
        "The screened object itself, and vehicles moving with it, are excluded",
        "Each sample is compared with the catalogue, using a wider radius where the data is weaker"], 9.5)
    d.caption("1. Load the file", "It is validated before anything is screened")
    d.point(page.locator("label:has(input[aria-label='OEM file'])"), 0.8)
    d.hold(0.6)
    d.cut()
    page.locator("input[aria-label='OEM file']").set_input_files(str(oem))
    valid = page.get_by_text("Valid OEM")
    valid.wait_for(timeout=60000)
    d.hold(0.3)
    d.keep()
    d.hold(3.5); d.mark("plan_loaded")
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
    d.caption("2. Choose the time slice and screen it", "Here: two hours of the file, against the current catalogue")
    d.hold(1.6)
    d.click(page.get_by_role("button", name="Screen OEM file against catalogue"), 0.8)
    d.hold(0.8)
    d.cut()

    figures = page.locator("figure:has(svg[role=img])")
    figures.first.wait_for(timeout=300000)
    d.hold(2)
    d.keep()
    d.caption("3. Catalogue freshness is checked first", "A stale catalogue gives \"Cannot screen\" instead of a verdict")
    d.hold(3.5)
    card = page.locator("section:has(> h3:has-text('Result')) [role=status]")
    d.scroll_to(card, 1.0, 270)
    d.caption("4. The verdict reports encounters", "It never says an orbit is safe. No collision probability is computed")
    d.point(card.locator("div").first, 0.7)
    notes["verdict_text"] = card.locator("div").first.inner_text()
    d.hold(5.0); d.mark("verdict")
    excluded = page.get_by_text("Excluded:").first
    if excluded.count():
        d.scroll_to(excluded, 1.2, 260)
        d.caption("The station's own modules and docked vehicles are excluded", "Each one is named, so you can check the list")
        d.point(excluded, 0.6)
        notes["excluded_text"] = excluded.inner_text()
        d.hold(5.0); d.mark("excluded")

    notes["charts"] = figures.count()
    for title, key, detail in (
        ("Ground track", "Ground track", "Where the trajectory passes over Earth, with each encounter marked"),
        ("Altitude and speed", "Altitude and speed", "The screened slice over its two hours"),
        ("Encounters over time", "Encounters", "How close each object came, and when"),
        ("Closest objects", "Closest objects", "Each bar is compared with that object's own screening radius"),
    ):
        figure = figures.filter(has=page.locator("h4", has_text=key))
        if figure.count():
            d.scroll_to(figure.first, 0.9, 235)
            d.caption(title, detail)
            d.hold(3.8)
    d.mark("charts")
    d.scroll_to(figures.filter(has=page.locator("h4", has_text="are unresolved")), 1.0, 235)
    d.caption("Honest about what it cannot see", "Unresolved objects are counted by reason and block a CLEAR verdict")
    d.hold(6.0); d.mark("unresolved")
    inside = page.locator("section:has(> h3:has-text('Objects inside the screening radius'))")
    if inside.count():
        d.scroll_to(inside, 0.9, 235)
        d.caption("The objects behind the verdict", "Distance, time, relative speed and the age of each element set")
        d.hold(4.5); d.mark("table")

    # 7. Scope
    d.cut()
    d.hold(1.0)
    page.goto(base + "/scope")
    page.get_by_role("heading", level=1).wait_for(timeout=30000)
    d.hold(1.0)
    d.keep()
    d.caption("What this is, and what it is not", "The limits are written down in the app")
    d.hold(2.5)
    end = page.evaluate("document.scrollingElement.scrollHeight - innerHeight")
    for k in (1, 2):
        page.evaluate("y => window.scrollTo({top: y, behavior: 'smooth'})", min(end, 380 * k))
        d.hold(2.5)
    d.mark("scope")

    # 8. Developer
    d.cut()
    d.hold(1.0)
    page.goto(base + "/developer")
    page.get_by_role("heading", level=1).wait_for(timeout=30000)
    page.wait_for_function("[...document.images].every(i => i.complete)", timeout=30000)
    d.hold(0.8)
    d.keep(); d.caption("Who builds Ephemeris")
    d.move(640, 560, 0.8)
    d.hold(3.0); d.mark("developer")

    # 9. End card
    today = datetime.now()
    d.card("Ephemeris", ["Public orbital data, propagated and screened, with its limits stated.",
                         f"Recorded locally on {today.day} {today:%B %Y}. Public deployment coming."], 5.0, keep=True)
    d.mark("end")
    d.cut()
    d.hold(1.0)
    page.set_content("<body style='margin:0;background:#ff00ff;height:100vh'>")
    notes["sync_end_wall_s"] = d.now()
    d.hold(1.5)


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


def video_clock(raw: Path, start_wall_s: float, end_wall_s: float) -> tuple[float, float]:
    """(offset, rate) so that video_time = offset + rate * wall_time, from the two magenta sync markers."""
    px = subprocess.run([find_ffmpeg(), "-loglevel", "error", "-i", str(raw), "-vf", "fps=25,crop=16:16:0:0,scale=1:1",
                         "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], check=True, capture_output=True).stdout
    magenta = [px[i] > 200 and px[i + 1] < 60 and px[i + 2] > 200 for i in range(0, len(px) - 2, 3)]
    starts = [i / 25 for i, m in enumerate(magenta) if m and (i == 0 or not magenta[i - 1])]
    if len(starts) < 2:
        raise SystemExit("sync markers not found in the recording")
    rate = (starts[-1] - starts[0]) / (end_wall_s - start_wall_s)
    return starts[0] - rate * start_wall_s, rate


def convert(raw: Path, segments, marks, out: Path, work: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    mp4, webp, poster = out / "ephemeris_demo.mp4", out / "ephemeris_demo_preview.webp", out / "ephemeris_demo_poster.png"
    parts = [f"[0:v]tpad=stop_mode=clone:stop_duration=3,trim=start={a:.3f}:end={b:.3f},setpts=PTS-STARTPTS[v{i}]" for i, (a, b) in enumerate(segments)]
    chain = ";".join(parts) + ";" + "".join(f"[v{i}]" for i in range(len(segments))) + f"concat=n={len(segments)}:v=1[v]"
    ff("-i", str(raw), "-filter_complex", chain, "-map", "[v]", "-an", "-r", "25", "-c:v", "libx264",
       "-preset", "slow", "-crf", "23", "-maxrate", "700k", "-bufsize", "2800k", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-map_metadata", "-1", str(mp4))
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
    off, rate = video_clock(raw, notes["sync_wall_s"], notes["sync_end_wall_s"])
    notes["video_clock"] = {"offset_s": round(off, 3), "rate": round(rate, 5)}
    cuts = [[off + rate * x, off + rate * y] for x, y in d.segments]
    marks = {}
    for name, t in d.marks.items():                                  # marks move with the corrected cuts
        marks[name] = rate * t
    notes["sizes"] = convert(raw, cuts, marks, Path(a.out), work)
    (work / "report.json").write_text(json.dumps(notes, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in notes.items() if k != "segments"}, indent=1))
    print("work folder:", work)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
