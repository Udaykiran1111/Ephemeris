"""Enumerate every registered HTTP path of a FastAPI app.

FastAPI >= 0.140 keeps included routers as lazy `_IncludedRouter` entries, so
`app.routes` does NOT list their paths (a naive `path in app.routes` check
passes vacuously). This walks the included routers and also unions the
OpenAPI paths, so routes hidden from the schema are still found.
"""


def registered_paths(app) -> set[str]:
    paths: set[str] = set(app.openapi().get("paths", {}))

    def walk(routes, prefix=""):
        for r in routes:
            orig = getattr(r, "original_router", None)
            if orig is not None:
                walk(orig.routes, prefix)  # router paths already include its prefix
            elif getattr(r, "path", None):
                paths.add(prefix + r.path)
            elif getattr(r, "routes", None):
                walk(r.routes, prefix)

    walk(app.routes)
    return paths
