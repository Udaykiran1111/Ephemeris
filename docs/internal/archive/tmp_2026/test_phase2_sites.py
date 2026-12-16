from backend.plan.launch_sites import LAUNCH_SITES_CATALOG, list_launch_sites

print(f"TOTAL LAUNCH SITES: {len(LAUNCH_SITES_CATALOG)}")
assert len(LAUNCH_SITES_CATALOG) >= 100, f"Expected 100+ sites, found {len(LAUNCH_SITES_CATALOG)}"

for site in LAUNCH_SITES_CATALOG:
    assert -90.0 <= site.lat <= 90.0, f"Invalid lat {site.lat} for {site.id}"
    assert -180.0 <= site.lon <= 180.0, f"Invalid lon {site.lon} for {site.id}"

print("LAUNCH SITES VALIDATION PASSED!")
