"""Screenshots for S5 (developer page, Plan charts, logo). Headless Chrome over DevTools on 9333; localhost only.

    # production build served by `vite preview` on 127.0.0.1:4173 (/api proxied to 8020 when a page needs data)
    venv\\Scripts\\python.exe -m tools.ui.screenshots_s5 --shot /developer=e_developer.png[@1600x1000x1] ...
        [--token] [--js "expression to run after load"] [--wait "JS condition"] [--clip x,y,w,h]

Each --shot is PATH=FILE[@WxHxSCALE]. Every browser request is intercepted; anything not on 127.0.0.1/localhost is
failed and reported (base.CDP). --token stores a short-lived analyst token for login-mode builds.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from tools.ui import screenshots as base

base.BLOCK_PATHS = ("/api/public/", "/api/assistant")


def parse_shot(spec: str) -> tuple[str, str, int, int, float]:
    path, _, rest = spec.rpartition("=")
    name, _, size = rest.partition("@")
    w, h, s = (size.split("x") if size else ("1600", "1000", "1"))
    return path, name, int(w), int(h), float(s)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:4173")
    ap.add_argument("--out", default="logs/screenshots")
    ap.add_argument("--shot", action="append", required=True)
    ap.add_argument("--token", action="store_true")
    ap.add_argument("--js", action="append", default=[])
    ap.add_argument("--wait", default="true")
    ap.add_argument("--settle", type=float, default=1.5)
    ap.add_argument("--clip")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    profile = tempfile.mkdtemp(prefix="uis5-chrome-")
    chrome = subprocess.Popen([
        base.CHROME, "--headless=new", f"--remote-debugging-port={base.PORT}", f"--user-data-dir={profile}",
        "--window-size=1600,1000", "--no-first-run", "--no-default-browser-check", "--disable-background-networking",
        "--disable-component-update", "--disable-sync", "--disable-domain-reliability", "--disable-default-apps",
        "--disable-features=OptimizationHints,Translate,MediaRouter,AutofillServerCommunication",
        "--enable-unsafe-swiftshader", "--hide-scrollbars", "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    c = None
    rep: dict = {"shots": []}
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
        if a.token:
            from backend.auth import create_token
            token = create_token("s5-screenshot-analyst", "analyst", 1)
            c.call("Page.addScriptToEvaluateOnNewDocument", {"source":
                   f"localStorage.setItem('ephemeris_token', {json.dumps(token)}); localStorage.setItem('ephemeris_role', 'analyst');"})
        for spec in a.shot:
            path, name, w, h, s = parse_shot(spec)
            c.call("Emulation.setDeviceMetricsOverride", {"width": w, "height": h, "deviceScaleFactor": s, "mobile": w < 700})
            c.goto(a.base + path)
            c.wait_for(a.wait, 120)
            for expr in a.js:
                c.js(expr)
            time.sleep(a.settle)
            clip = None
            if a.clip:
                x, y, cw, ch = (float(v) for v in a.clip.split(","))
                clip = {"x": x, "y": y, "width": cw, "height": ch, "scale": 1}
            c.shot(out / name, clip)
            rep["shots"].append(name)
    except Exception as e:
        rep["error"] = f"{type(e).__name__}: {e}"
    finally:
        reqs = getattr(c, "requests", []) if c else []
        rep["external_hosts_seen"] = sorted({urlparse(r["url"]).hostname for r in reqs
                                             if urlparse(r["url"]).hostname not in (None, "127.0.0.1", "localhost")})
        chrome.terminate()
        try:
            chrome.wait(10)
        except Exception:
            chrome.kill()
    print(json.dumps(rep)[:800])
    return 0 if "error" not in rep else 1


if __name__ == "__main__":
    raise SystemExit(main())
