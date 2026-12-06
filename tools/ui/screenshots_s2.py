"""Screenshots of views that had no proof yet (S2). Headless Chrome over DevTools on 9333; localhost only.

    # live catalogue, read-only pool:
    venv\\Scripts\\python.exe -m tools.ui.serve_readonly_api --port 8020
    venv\\Scripts\\python.exe -m tools.ui.screenshots_s2 --set live
    # scratch database (Plan screens/sweeps are stored; a test monitor_runs record exists there only):
    venv\\Scripts\\python.exe -m tools.ui.serve_readonly_api --port 8020 --scratch-db ephemeris_seed_verify
    venv\\Scripts\\python.exe -m tools.ui.screenshots_s2 --set scratch

The production build is served by `vite preview` on 127.0.0.1:4173 with /api proxied to 8020. Every browser
request is intercepted: anything not on 127.0.0.1/localhost is failed and listed as an external host.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

from tools.ui import screenshots as base
from tools.ui.screenshots_b23 import crop

base.BLOCK_PATHS = ("/api/public/", "/api/assistant")
W, H = base.W, base.H
PLOTTED = ("[...document.querySelectorAll('section[aria-label=\"Objects\"] span')]"
           ".find(s => s.textContent === 'plotted on globe')?.nextElementSibling?.textContent")


def plotted(c) -> int:
    return int(str(c.js(PLOTTED) or "0").replace(",", "") or 0)


def wait_plotted_change(c, before: int, timeout=300) -> bool:
    return c.wait_for(f"(() => {{ const v = +(({PLOTTED}) || '0').replace(/,/g,''); return v > 0 && v !== {before}; }})()",
                      timeout)


def set_textarea(c, selector: str, text: str):
    """Set a React-controlled textarea (native setter + input event)."""
    c.js(f"""(() => {{ const el = document.querySelector({json.dumps(selector)});
        Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(el, {json.dumps(text)});
        el.dispatchEvent(new Event('input', {{bubbles: true}})); }})()""")


def click_text(c, selector: str, text: str) -> bool:
    return bool(c.js(f"""(() => {{ const b = [...document.querySelectorAll({json.dumps(selector)})]
        .find(e => e.textContent.trim().startsWith({json.dumps(text)})); if (!b) return false; b.click(); return true; }})()"""))


def run_live(c, base_url: str, out: Path, rep: dict):
    c.goto(base_url + "/app")
    c.wait_for(f"+(({PLOTTED}) || '0').replace(/,/g,'') > 0", 240)
    c.wait_for("!document.querySelector('[data-chip=all]')?.textContent.includes('…')", 60)
    time.sleep(4)
    n0 = plotted(c)
    # Footer, monitors inactive (live has no monitor_runs table: migration 013 is not applied there).
    c.wait_for("!!document.querySelector('[data-testid=monitors-inactive],[data-testid=monitors-active]')", 60)
    rep["footer_inactive"] = {"text": c.js("document.querySelector('footer')?.innerText"),
                              "inactive_badge": c.js("!!document.querySelector('[data-testid=monitors-inactive]')")}
    crop(c, out / "s2_footer_monitors_inactive.png", "footer", pad=4, scale=1.5)

    # Constellations chip
    c.js("document.querySelector('[data-chip=constellations]').click()")
    ok = wait_plotted_change(c, n0)
    time.sleep(4)
    rep["chip_constellations"] = {"loaded": ok, "plotted": plotted(c), "plotted_before_active": n0,
                                  "checked": c.js("document.querySelector('[data-chip=constellations]').getAttribute('aria-checked')"),
                                  "chip_text": c.js("document.querySelector('[data-chip=constellations]').innerText")}
    c.shot(out / "s2_chip_constellations.png")
    crop(c, out / "s2_chip_constellations_panel_2x.png", 'section[aria-label="Objects"]')

    # Freshness chips on the Active tier
    c.js("document.querySelector('[data-chip=active]').click()")
    wait_plotted_change(c, rep["chip_constellations"]["plotted"])
    time.sleep(3)
    n_active = plotted(c)
    for kind in ("fresh", "stale"):
        c.js(f"document.querySelector('[data-freshness={kind}]').click()")
        ok = wait_plotted_change(c, n_active, 120)
        time.sleep(3)
        rep[f"freshness_{kind}"] = {"changed": ok, "plotted": plotted(c), "plotted_unfiltered": n_active,
                                    "pressed": c.js(f"document.querySelector('[data-freshness={kind}]').getAttribute('aria-pressed')"),
                                    "chip_text": c.js(f"document.querySelector('[data-freshness={kind}]').innerText")}
        c.shot(out / f"s2_freshness_{kind}.png")
        crop(c, out / f"s2_freshness_{kind}_panel_2x.png", 'section[aria-label="Objects"]')
        c.js(f"document.querySelector('[data-freshness={kind}]').click()")      # clear
        wait_plotted_change(c, rep[f"freshness_{kind}"]["plotted"], 60)
        time.sleep(2)

    # Inspector with the element source
    c.js("document.getElementById('object-search').focus()")
    c.call("Input.insertText", {"text": "ISS (ZARYA)"})
    c.wait_for("document.querySelectorAll('ul[aria-label=\"Search results\"] button').length > 0", 60)
    c.js("document.querySelector('ul[aria-label=\"Search results\"] button').click()")
    ok = c.wait_for("!!document.querySelector('[data-testid=object-inspector] dl')", 120)
    time.sleep(3)
    rep["inspector"] = {"loaded": ok, "text": c.js("document.querySelector('[data-testid=object-inspector]')?.innerText")}
    c.shot(out / "s2_inspector.png")
    crop(c, out / "s2_inspector_2x.png", "[data-testid=object-inspector]")

    # "What this is and isn't"
    c.goto(base_url + "/scope")
    time.sleep(2)
    rep["scope_page"] = {"h1": c.js("document.querySelector('h1')?.innerText"),
                         "chars": c.js("document.body.innerText.length")}
    c.shot(out / "s2_scope_page.png")


def run_scratch(c, base_url: str, out: Path, rep: dict, dl: Path):
    from tests.fixtures.synthetic_ascent import synthetic_ascent
    c.call("Browser.setDownloadBehavior", {"behavior": "allow", "downloadPath": str(dl)})
    c.goto(base_url + "/app")
    ok = c.wait_for("!!document.querySelector('[data-testid=monitors-active]')", 90)
    rep["footer_active"] = {"shown": ok, "text": c.js("document.querySelector('[data-testid=monitors-active]')?.innerText")}
    crop(c, out / "s2_footer_monitors_active.png", "footer", pad=4, scale=1.5)

    # V1: synthetic example, run (stored on the scratch database), result with the 18 SDS warning
    click_text(c, "nav[aria-label=Workspace] button", "Plan")
    time.sleep(3)
    click_text(c, "button", "Insert example: 3,000 km arc")
    c.wait_for("!![...document.querySelectorAll('button')].find(b => /^Screen/.test(b.textContent.trim()) && !b.disabled)", 30)
    time.sleep(1)
    c.js("[...document.querySelectorAll('button')].find(b => /^Screen/.test(b.textContent.trim()) && !b.disabled)?.click()")
    ok = c.wait_for("!!document.querySelector('[data-testid=synthetic-banner]')", 300)
    time.sleep(3)
    notes = c.js("[...document.querySelectorAll('[role=note]')].map(e => e.innerText)") or []
    rep["v1_result"] = {"loaded": ok, "synthetic_banner": c.js("document.querySelector('[data-testid=synthetic-banner]')?.innerText"),
                        "warnings": notes, "has_18_sds": any("18" in n and "SDS" in n for n in notes),
                        "history_text": c.js("document.querySelector('ul[aria-label=\"Saved screens\"]')?.innerText")}
    c.shot(out / "s2_v1_result_synthetic_18sds.png")

    # Saved screen with Export: open the newest, click Export (download to a scratch folder)
    c.js("document.querySelector('ul[aria-label=\"Saved screens\"] li button')?.click()")
    time.sleep(3)
    before = set(dl.iterdir())
    clicked = click_text(c, "ul[aria-label=\"Saved screens\"] button", "Export")
    for _ in range(30):
        new = [p for p in set(dl.iterdir()) - before if not p.name.endswith(".crdownload")]
        if new:
            break
        time.sleep(0.5)
    exported = None
    if new:
        doc = json.loads(new[0].read_text(encoding="utf-8"))
        exported = {"file": new[0].name, "keys": sorted(doc)[:20],
                    "warning": next((str(v)[:160] for k, v in doc.items() if "warning" in k.lower()), None)}
    rep["saved_screen"] = {"export_clicked": clicked, "export": exported,
                           "banner": c.js("[...document.querySelectorAll('span')].find(s => s.textContent.startsWith('Saved screen #'))?.parentElement?.innerText")}
    crop(c, out / "s2_saved_screens_export_2x.png", 'ul[aria-label="Saved screens"]', pad=40)
    c.shot(out / "s2_saved_screen_open.png")

    # Plan V2: synthetic ascent, window starting in 3 h (30 min), sweep, result
    start = (datetime.now(timezone.utc) + timedelta(hours=3)).replace(minute=0, second=0, microsecond=0)
    doc = synthetic_ascent(window_start=start, window_hours=0.5, duration_s=900, step_s=5)
    click_text(c, "button", "Sliding window")
    time.sleep(2)
    set_textarea(c, "textarea", json.dumps(doc))
    time.sleep(0.5)
    click_text(c, "button", "Check file")
    c.wait_for("document.body.innerText.includes('Valid V2')", 60)
    time.sleep(1)
    c.js("[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Run sweep')?.click()")
    ok = c.wait_for("/COMPLETED|FAILED|Sweep failed|finished/i.test(document.querySelector('main')?.innerText || document.body.innerText)"
                    " && !/QUEUED|RUNNING/.test(document.body.innerText)", 900, every=2)
    time.sleep(3)
    rep["v2_result"] = {"finished": ok, "text": (c.js("document.body.innerText") or "")[-1500:]}
    c.shot(out / "s2_plan_v2_result.png")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=("live", "scratch"), required=True)
    ap.add_argument("--base", default="http://127.0.0.1:4173")
    ap.add_argument("--out", default="logs/screenshots")
    args = ap.parse_args(argv)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    profile = tempfile.mkdtemp(prefix="uis2-chrome-")
    dl = Path(tempfile.mkdtemp(prefix="uis2-dl-"))
    chrome = subprocess.Popen([
        base.CHROME, "--headless=new", f"--remote-debugging-port={base.PORT}", f"--user-data-dir={profile}",
        f"--window-size={W},{H}", "--no-first-run", "--no-default-browser-check", "--disable-background-networking",
        "--disable-component-update", "--disable-sync", "--disable-domain-reliability", "--disable-default-apps",
        "--disable-features=OptimizationHints,Translate,MediaRouter,AutofillServerCommunication",
        "--enable-unsafe-swiftshader", "--hide-scrollbars", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    rep: dict = {"set": args.set, "started_utc": datetime.now(timezone.utc).isoformat()}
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
        token = create_token("s2-screenshot-analyst", "analyst", 1)
        c.call("Page.addScriptToEvaluateOnNewDocument", {"source":
               f"localStorage.setItem('ephemeris_token', {json.dumps(token)}); localStorage.setItem('ephemeris_role', 'analyst');"})
        (run_live if args.set == "live" else run_scratch)(c, args.base, out, rep, *(() if args.set == "live" else (dl,)))
    except Exception as e:  # keep the report
        rep["error"] = f"{type(e).__name__}: {e}"
    finally:
        reqs = getattr(c, "requests", []) if c else []
        rep["requests_total"] = len(reqs)
        rep["requests_blocked"] = [r for r in reqs if r["blocked"]]
        rep["external_hosts_seen"] = sorted({urlparse(r["url"]).hostname for r in reqs
                                             if urlparse(r["url"]).hostname not in (None, "127.0.0.1", "localhost")})
        (out / f"s2_report_{args.set}.json").write_text(json.dumps(rep, indent=2, default=str), encoding="utf-8")
        chrome.terminate()
        try:
            chrome.wait(10)
        except Exception:
            chrome.kill()
    print(json.dumps(rep, default=str)[:3000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
