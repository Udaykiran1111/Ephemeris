"""UI Batches 2 and 3 screenshots (headless Chrome over DevTools; localhost only). Reuses tools/ui/screenshots.py.

    venv\\Scripts\\python.exe -m tools.ui.screenshots_b23 --base http://127.0.0.1:4173 --out logs/screenshots

Needs `npm run preview` (production build; /api proxied to :8000) and tools.ui.serve_readonly_api on :8000.
Every request is intercepted; anything not on 127.0.0.1/localhost, /api/public/ and /api/assistant is failed
and logged. The signed-in views use a one-hour analyst token for the synthetic B9 user, injected into the
throwaway profile only.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from tools.ui import screenshots as base

base.BLOCK_PATHS = ("/api/public/", "/api/assistant")     # orbit_details is local-only since Part A
W, H = base.W, base.H


def rect(c, selector: str) -> dict | None:
    return c.js(f"""(() => {{ const e = document.querySelector({json.dumps(selector)}); if (!e) return null;
                     const r = e.getBoundingClientRect(); return {{x: r.x, y: r.y, width: r.width, height: r.height}}; }})()""")


def crop(c, path: Path, selector: str, pad: int = 12, scale: float = 2) -> bool:
    r = rect(c, selector)
    if not r:
        return False
    c.shot(path, {"x": max(0, r["x"] - pad), "y": max(0, r["y"] - pad), "width": r["width"] + 2 * pad,
                  "height": r["height"] + 2 * pad, "scale": scale})
    return True


def key(c, k: str):
    code = f"Key{k.upper()}" if len(k) == 1 else k
    c.call("Input.dispatchKeyEvent", {"type": "keyDown", "key": k, "text": k, "code": code})
    c.call("Input.dispatchKeyEvent", {"type": "keyUp", "key": k, "code": code})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:4173")
    ap.add_argument("--out", default="logs/screenshots")
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    profile = tempfile.mkdtemp(prefix="ui23-chrome-")
    chrome = subprocess.Popen([
        base.CHROME, "--headless=new", f"--remote-debugging-port={base.PORT}", f"--user-data-dir={profile}",
        f"--window-size={W},{H}", "--no-first-run", "--no-default-browser-check", "--disable-background-networking",
        "--disable-component-update", "--disable-sync", "--disable-domain-reliability", "--disable-default-apps",
        "--disable-features=OptimizationHints,Translate,MediaRouter,AutofillServerCommunication",
        "--enable-unsafe-swiftshader", "--hide-scrollbars", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    report: dict = {"started_utc": datetime.now(timezone.utc).isoformat(), "shots": {}}
    c = None
    try:
        for _ in range(60):
            try:
                tabs = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{base.PORT}/json/list", timeout=2).read())
                page = next(t for t in tabs if t.get("type") == "page")
                break
            except Exception:
                time.sleep(0.5)
        c = base.CDP(page["webSocketDebuggerUrl"])
        c.call("Fetch.enable", {"patterns": [{"urlPattern": "*"}]})
        c.call("Page.enable")
        c.call("Runtime.enable")
        c.call("Emulation.setDeviceMetricsOverride", {"width": W, "height": H, "deviceScaleFactor": 1, "mobile": False})

        from backend.auth import create_token
        from backend.config import resolve_jwt_secret
        resolve_jwt_secret()
        token = create_token("b9-e2e-synthetic", "analyst", 1)
        c.call("Page.addScriptToEvaluateOnNewDocument", {"source":
               f"localStorage.setItem('ephemeris_token', {json.dumps(token)}); localStorage.setItem('ephemeris_role', 'analyst');"})

        plotted_js = ("[...document.querySelectorAll('section[aria-label=\"Objects\"] span')]"
                      ".find(s => s.textContent === 'plotted on globe')?.nextElementSibling?.textContent")
        n = lambda: int(str(c.js(plotted_js) or "0").replace(",", ""))  # noqa: E731

        # 1. Global tab: chips (Active first, then Debris)
        c.goto(args.base + "/app")
        c.wait_for(f"+({plotted_js} || '0').replace(/,/g,'') > 0", 180)
        c.wait_for("!document.querySelector('[data-chip=all]')?.textContent.includes('…')", 60)
        time.sleep(5)
        report["shots"]["chips_active"] = {"plotted": n(), "chips": c.js(
            "[...document.querySelectorAll('[data-chip]')].map(b => b.textContent.trim())")}
        c.shot(out / "ui23_global_chips_active.png")
        crop(c, out / "ui23_objects_panel_2x.png", 'section[aria-label="Objects"]')
        active_n = n()
        c.js("document.querySelector('[data-chip=debris]').click()")
        loaded = c.wait_for(f"+({plotted_js} || '0').replace(/,/g,'') > 0 && +({plotted_js}).replace(/,/g,'') !== {active_n}", 300)
        time.sleep(5)
        dx, dy = base.drag_to(-30.0, 60.0, datetime.now(timezone.utc))
        c.drag(dx, dy)
        time.sleep(2)
        report["shots"]["chips_debris"] = {"plotted": n(), "loaded": loaded,
                                           "checked": c.js("document.querySelector('[data-chip=debris]').getAttribute('aria-checked')")}
        c.shot(out / "ui23_global_chips_debris.png")
        crop(c, out / "ui23_objects_panel_debris_2x.png", 'section[aria-label="Objects"]')

        # 2. Inspector drawer: search ISS, open the first result
        c.js("document.querySelector('[data-chip=active]').click()")
        c.js("document.getElementById('object-search').focus()")
        c.call("Input.insertText", {"text": "ISS (ZARYA)"})
        c.wait_for("document.querySelectorAll('ul[aria-label=\"Search results\"] button').length > 0", 60)
        c.js("document.querySelector('ul[aria-label=\"Search results\"] button').click()")
        insp = c.wait_for("!!document.querySelector('[data-testid=object-inspector] dl')", 120)
        time.sleep(3)
        report["shots"]["inspector"] = {"details_loaded": insp,
                                        "text": c.js("document.querySelector('[data-testid=object-inspector]')?.innerText")}
        c.shot(out / "ui23_global_inspector.png")
        crop(c, out / "ui23_inspector_2x.png", "[data-testid=object-inspector]")

        # 3. Scrubber: 100x, play for a few seconds
        c.js("[...document.querySelectorAll('[aria-label=\"Playback speed\"] button')].find(b => b.textContent === '100x').click()")
        c.js("document.querySelector('[data-testid=scrub-play]').click()")
        time.sleep(6)
        report["shots"]["scrubber"] = {"text": c.js("document.querySelector('section[aria-label=Time]')?.innerText"),
                                       "event_ticks": c.js("document.querySelectorAll('[data-event-kind]').length")}
        crop(c, out / "ui23_scrubber_2x.png", "section[aria-label=Time]")
        c.js("document.querySelector('[data-testid=scrub-play]').click()")

        # 4. Tool-rail tooltip (hover) and the Data sources panel (keyboard shortcut D)
        r = rect(c, "[data-rail=sources]")
        if r:
            c.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": r["x"] + r["width"] / 2, "y": r["y"] + r["height"] / 2})
            time.sleep(0.8)
            report["shots"]["tooltip"] = {"text": c.js("document.querySelector('[role=tooltip]')?.innerText")}
            c.shot(out / "ui23_rail_tooltip_2x.png", {"x": r["x"] - 260, "y": r["y"] - 170, "width": 320, "height": 230, "scale": 2})
            c.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": 40, "y": 500})
        c.js("document.activeElement && document.activeElement.blur()")
        key(c, "d")
        ok = c.wait_for("!!document.querySelector('[data-testid=data-sources] [data-source=celestrak]') && "
                        "!document.querySelector('[data-source=celestrak]').innerText.includes('Loading')", 60)
        time.sleep(1.5)
        report["shots"]["sources"] = {"opened_by_key": ok,
                                      "text": c.js("document.querySelector('[data-testid=data-sources]')?.innerText")}
        c.shot(out / "ui23_global_data_sources.png")
        crop(c, out / "ui23_data_sources_2x.png", 'aside[aria-label="Side panel"]', scale=1.5)

        # 5. Plan tab
        c.js("[...document.querySelectorAll('nav[aria-label=Workspace] button')].find(b => b.textContent.trim() === 'Plan').click()")
        time.sleep(4)
        c.shot(out / "ui23_plan.png")
    finally:
        reqs = getattr(c, "requests", []) if c else []
        report["requests_total"] = len(reqs)
        report["requests_blocked"] = [r for r in reqs if r["blocked"]]
        report["external_hosts_seen"] = sorted({urlparse(r["url"]).hostname for r in reqs
                                                if urlparse(r["url"]).hostname not in (None, "127.0.0.1", "localhost")})
        (out / "ui23_screenshots_report.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
        chrome.terminate()
        try:
            chrome.wait(10)
        except Exception:
            chrome.kill()
    print(json.dumps({k: report[k] for k in ("shots", "requests_total", "requests_blocked", "external_hosts_seen")},
                     indent=1, default=str)[:6000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
