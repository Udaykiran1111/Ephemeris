"""UI Batch 1 screenshots with headless Chrome over the DevTools protocol. Localhost only.

    venv\\Scripts\\python.exe -m tools.ui.screenshots --base http://127.0.0.1:4173 --out logs/screenshots

Needs: `npm run preview` (the production build, /api proxied) and tools.ui.serve_readonly_api on :8000.

* Throwaway Chrome profile under the scratch/temp dir; background networking, sync, component updates off.
* EVERY request is intercepted (Fetch domain): anything not on 127.0.0.1/localhost, and the paths
  /orbit_details, /api/public/ and /api/assistant, is failed and logged. The log is saved next to the shots.
* Camera angles come from the current GMST and a low-precision Sun, so "day side" really faces the Sun.
* The Plan tab gets an analyst token for the synthetic B9 user, minted in this process and injected into
  localStorage of the throwaway profile only (never printed or written to disk).
"""
from __future__ import annotations

import argparse
import base64
import json
import math
import os
import subprocess
import tempfile
import threading
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

CHROME = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
PORT = 9333
W, H = 1600, 1000
BLOCK_PATHS = ("/orbit_details", "/api/public/", "/api/assistant")
DRAG_RAD_PER_PX = 0.005                      # Globe.tsx onMouseMove
START_THETA, START_PHI = math.pi / 2, 1.25   # Globe.tsx initial camera


class CDP:
    def __init__(self, ws_url: str):
        import websocket
        self.ws = websocket.create_connection(ws_url, max_size=None, suppress_origin=True)
        self.lock, self.next_id, self.waiting, self.results = threading.Lock(), 0, {}, {}
        self.requests: list[dict] = []
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        while True:
            try:
                msg = json.loads(self.ws.recv())
            except Exception:
                return
            if "id" in msg:
                self.results[msg["id"]] = msg
                ev = self.waiting.pop(msg["id"], None)
                if ev:
                    ev.set()
            elif msg.get("method") == "Fetch.requestPaused":
                threading.Thread(target=self._paused, args=(msg["params"],), daemon=True).start()

    def _paused(self, p):
        url = p["request"]["url"]
        u = urlparse(url)
        local = u.scheme in ("data", "blob") or (u.hostname in ("127.0.0.1", "localhost"))
        blocked = (not local) or any(b in u.path for b in BLOCK_PATHS)
        self.requests.append({"url": url[:200], "blocked": blocked})
        if blocked:
            self.call("Fetch.failRequest", {"requestId": p["requestId"], "errorReason": "BlockedByClient"}, wait=False)
        else:
            self.call("Fetch.continueRequest", {"requestId": p["requestId"]}, wait=False)

    def call(self, method, params=None, wait=True, timeout=60):
        with self.lock:
            self.next_id += 1
            i = self.next_id
            ev = threading.Event()
            self.waiting[i] = ev
            self.ws.send(json.dumps({"id": i, "method": method, "params": params or {}}))
        if not wait:
            return None
        if not ev.wait(timeout):
            raise TimeoutError(method)
        r = self.results.pop(i)
        if "error" in r:
            raise RuntimeError(f"{method}: {r['error']}")
        return r.get("result", {})

    def js(self, expr):
        r = self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        return r.get("result", {}).get("value")

    def wait_for(self, expr, timeout=90, every=0.5):
        t0 = time.time()
        while time.time() - t0 < timeout:
            try:
                if self.js(expr):
                    return True
            except Exception:
                pass
            time.sleep(every)
        return False

    def goto(self, url):
        self.call("Page.navigate", {"url": url})
        self.wait_for("document.readyState === 'complete'", 60)

    def shot(self, path: Path, scale_clip: dict | None = None):
        params = {"format": "png"}
        if scale_clip:
            params["clip"] = scale_clip
        data = self.call("Page.captureScreenshot", params)["data"]
        path.write_bytes(base64.b64decode(data))
        print("saved", path, flush=True)

    def drag(self, dx: float, dy: float, x=W * 0.55, y=H * 0.5, steps=24):
        self.call("Input.dispatchMouseEvent", {"type": "mousePressed", "x": x, "y": y, "button": "left", "buttons": 1, "clickCount": 1})
        for k in range(1, steps + 1):
            self.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x + dx * k / steps, "y": y + dy * k / steps,
                                                   "button": "left", "buttons": 1})
        self.call("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": x + dx, "y": y + dy, "button": "left", "buttons": 0})

    def wheel(self, delta_y: float, x=W * 0.55, y=H * 0.5):
        for _ in range(int(abs(delta_y) // 100)):
            self.call("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": x, "y": y, "deltaX": 0,
                                                   "deltaY": 100 if delta_y > 0 else -100})


def gmst_deg(t: datetime) -> float:
    from sgp4.api import jday
    from sgp4.propagation import gstime
    jd, fr = jday(t.year, t.month, t.day, t.hour, t.minute, t.second + t.microsecond / 1e6)
    return math.degrees(gstime(jd + fr)) % 360


def sun_radec_deg(t: datetime) -> tuple[float, float]:
    """Astronomical Almanac low-precision Sun (~0.01 deg)."""
    n = (t - datetime(2000, 1, 1, 12, tzinfo=timezone.utc)).total_seconds() / 86400
    L = (280.460 + 0.9856474 * n) % 360
    g = math.radians((357.528 + 0.9856003 * n) % 360)
    lam = math.radians(L + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g))
    eps = math.radians(23.439 - 0.0000004 * n)
    ra = math.degrees(math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))) % 360
    dec = math.degrees(math.asin(math.sin(eps) * math.sin(lam)))
    return ra, dec


def drag_to(lat_deg: float, lon_deg: float, t: datetime) -> tuple[float, float]:
    """Pixels to drag from the initial camera so it looks down on (lat, lon). Scene ECI azimuth = -theta."""
    theta = -math.radians((gmst_deg(t) + lon_deg) % 360)
    d_theta = (theta - START_THETA + math.pi) % (2 * math.pi) - math.pi
    phi = max(0.2, min(math.pi - 0.2, math.radians(90 - lat_deg)))
    return d_theta / DRAG_RAD_PER_PX, -(phi - START_PHI) / DRAG_RAD_PER_PX


def font_report(c: CDP) -> dict:
    return c.js("""(async () => { await document.fonts.ready;
      const faces = [...document.fonts].filter(f => f.status === 'loaded').map(f => f.family + ' ' + f.weight + ' ' + f.unicodeRange.slice(0, 22));
      return { body: getComputedStyle(document.body).fontFamily, inter: document.fonts.check("13px 'Inter Variable'"),
               loaded: faces, bg: getComputedStyle(document.body).backgroundColor }; })()""")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:4173")
    ap.add_argument("--out", default="logs/screenshots")
    ap.add_argument("--only", help="comma-separated shot names (landing, ui1_global_*, plan); default all")
    args = ap.parse_args(argv)
    only = set(args.only.split(",")) if args.only else None
    want = lambda name: only is None or name in only  # noqa: E731
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    profile = tempfile.mkdtemp(prefix="ui1-chrome-")
    chrome = subprocess.Popen([
        CHROME, "--headless=new", f"--remote-debugging-port={PORT}", f"--user-data-dir={profile}",
        f"--window-size={W},{H}", "--no-first-run", "--no-default-browser-check", "--disable-background-networking",
        "--disable-component-update", "--disable-sync", "--disable-domain-reliability", "--disable-default-apps",
        "--disable-features=OptimizationHints,Translate,MediaRouter,AutofillServerCommunication",
        "--enable-unsafe-swiftshader", "--hide-scrollbars",
        "--host-resolver-rules=MAP localhost 127.0.0.1",      # the build calls http://localhost:8000 (frontend/.env)
        "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    report: dict = {"started_utc": datetime.now(timezone.utc).isoformat(), "shots": {}, "fonts": {}}
    try:
        for _ in range(60):
            try:
                tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/list", timeout=2).read())
                page = next(t for t in tabs if t.get("type") == "page")
                break
            except Exception:
                time.sleep(0.5)
        c = CDP(page["webSocketDebuggerUrl"])
        c.call("Fetch.enable", {"patterns": [{"urlPattern": "*"}]})
        c.call("Page.enable")
        c.call("Runtime.enable")
        c.call("Emulation.setDeviceMetricsOverride", {"width": W, "height": H, "deviceScaleFactor": 1, "mobile": False})

        # 1. Landing page
        if want("landing"):
            c.goto(args.base + "/")
            ok = c.wait_for("(document.querySelector('.lp-hero__caption')||{}).textContent?.includes('Live ·')", 120)
            time.sleep(8)                                         # 4k textures
            report["fonts"]["landing"] = font_report(c)
            report["shots"]["landing"] = {"positions_loaded": ok,
                                          "caption": c.js("document.querySelector('.lp-hero__caption')?.textContent")}
            c.shot(out / "ui1_landing.png")

        # 2. Global tab, active payloads (all white): day side over Antarctica, the Sahara, all types, night
        now = datetime.now(timezone.utc)
        ra, dec = sun_radec_deg(now)
        sub_lon = ((ra - gmst_deg(now) + 180) % 360) - 180
        report["sun"] = {"ra_deg": round(ra, 2), "dec_deg": round(dec, 2), "subsolar_lon_deg": round(sub_lon, 1),
                         "gmst_deg": round(gmst_deg(now), 2), "at_utc": now.isoformat()}
        views = [
            ("ui1_global_day_antarctica", -80.0, sub_lon, "active"),
            ("ui1_global_day_sahara", 22.0, 13.0, "active"),
            ("ui1_global_day_inorbit", -45.0, sub_lon, "in_orbit"),
            ("ui1_global_night", 25.0, ((sub_lon + 180 + 180) % 360) - 180 - 40, "active"),
        ]
        plotted_js = ("[...document.querySelectorAll('section[aria-label=\"Objects\"] span')]"
                      ".find(s => s.textContent === 'plotted on globe')?.nextElementSibling?.textContent")
        for name, lat, lon, tier in views:
            if not want(name):
                continue
            c.goto(args.base + "/explore")
            loaded = c.wait_for(f"+({plotted_js} || '0').replace(/,/g,'') > 0", 120)
            if tier == "in_orbit":
                active_n = int(str(c.js(plotted_js) or "0").replace(",", ""))
                c.js("[...document.querySelectorAll('button[role=radio]')].find(b => b.textContent.trim() === 'In orbit')?.click()")
                # wait until MORE than the active view is plotted, and the debris row has a count
                loaded = c.wait_for(f"+({plotted_js} || '0').replace(/,/g,'') > {active_n}", 300) and c.wait_for(
                    "+([...document.querySelectorAll('section[aria-label=\"Objects\"] div')]"
                    ".find(d => d.textContent.startsWith('Debris'))?.textContent || '0').replace(/[^0-9]/g,'') > 0", 60)
            time.sleep(4)
            dx, dy = drag_to(lat, lon, datetime.now(timezone.utc))
            c.drag(dx, dy)
            c.wheel(-400)                                   # closer: radius 8.6 -> ~6.2
            time.sleep(2.5)
            report["shots"][name] = {"lat": lat, "lon": round(lon, 1), "tier": tier, "drag_px": [round(dx), round(dy)],
                                     "positions_loaded": loaded, "plotted": c.js(plotted_js)}
            c.shot(out / f"{name}.png")
            # 2x detail of the centre (outline visibility)
            c.shot(out / f"{name}_detail2x.png", {"x": W * 0.55 - 200, "y": H * 0.5 - 125, "width": 400, "height": 250, "scale": 2})
        if any(want(v[0]) for v in views):
            report["fonts"]["global"] = font_report(c)

        # 3. Plan tab (analyst token for the synthetic B9 user; throwaway profile only)
        if want("plan"):
            from backend.auth import create_token
            from backend.config import resolve_jwt_secret
            resolve_jwt_secret()
            token = create_token("b9-e2e-synthetic", "analyst", 1)
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source":
                   f"localStorage.setItem('ephemeris_token', {json.dumps(token)}); localStorage.setItem('ephemeris_role', 'analyst');"})
            c.goto(args.base + "/app")
            c.wait_for("[...document.querySelectorAll('nav[aria-label=Workspace] button')].some(b => b.textContent.trim() === 'Plan')", 60)
            time.sleep(3)
            c.js("[...document.querySelectorAll('nav[aria-label=Workspace] button')].find(b => b.textContent.trim() === 'Plan').click()")
            time.sleep(4)
            c.shot(out / "ui1_plan.png")
            # Sliding-window mode with the saved synthetic sweep (read-only GET): the strip canvas on black
            opened = c.js("""(() => { const b = [...document.querySelectorAll('button')].find(b => /Sliding window/i.test(b.textContent));
                                      if (b) b.click(); return !!b; })()""")
            time.sleep(3)
            c.wait_for("[...document.querySelectorAll('h3')].some(h => h.textContent.includes('Saved sweeps') && h.parentElement.querySelector('button'))", 20)
            opened_sweep = c.js("""(() => { const h = [...document.querySelectorAll('h3')].find(h => h.textContent.includes('Saved sweeps'));
                                            const b = h && h.parentElement.querySelector('button');
                                            if (b) b.click(); return !!b; })()""")
            strip = c.wait_for("!!document.querySelector('canvas[aria-label], section canvas')", 30) if opened_sweep else False
            time.sleep(3)
            report["shots"]["plan"] = {"sliding_mode": opened, "opened_saved_sweep": opened_sweep, "strip_canvas": strip}
            c.shot(out / "ui1_plan_sweep.png")
            report["fonts"]["plan"] = font_report(c)
    finally:
        report["requests_total"] = len(c.requests) if "c" in locals() else 0
        report["requests_blocked"] = [r for r in getattr(locals().get("c"), "requests", []) if r["blocked"]]
        report["external_hosts_seen"] = sorted({urlparse(r["url"]).hostname for r in getattr(locals().get("c"), "requests", [])
                                                if urlparse(r["url"]).hostname not in (None, "127.0.0.1", "localhost")})
        (out / "ui1_screenshots_report.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
        chrome.terminate()
        try:
            chrome.wait(10)
        except Exception:
            chrome.kill()
    print(json.dumps({k: report[k] for k in ("shots", "fonts", "requests_total", "requests_blocked", "external_hosts_seen")},
                     indent=1, default=str)[:5000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
