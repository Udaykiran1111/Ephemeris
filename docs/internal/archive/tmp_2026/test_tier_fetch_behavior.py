import requests

base_url = "http://localhost:8000/entities"

print("==========================================================================")
print("=== VERIFYING TASK 4: TIER FETCH BEHAVIOR & HISTORICAL CATALOG MODE ===")
print("==========================================================================")

tiers = ["active", "in_orbit", "all"]

for tier in tiers:
    print(f"\n--- TIER: filter={tier} ---")
    stats_res = requests.get(f"{base_url}/stats/summary?filter={tier}")
    pos_res = requests.get(f"{base_url}/positions/bulk?limit=20000&filter={tier}")
    
    sdata = stats_res.json()
    pdata = pos_res.json()
    
    print(f"[STATS    ] Total: {sdata.get('total_entities')}, In-Orbit: {sdata.get('in_orbit_entities')}, Active: {sdata.get('active_entities')}")
    print(f"[STATS BY-TYPE] Payloads: {sdata.get('by_type', {}).get('payload')}, Debris: {sdata.get('by_type', {}).get('debris')}, Rockets: {sdata.get('by_type', {}).get('rocket_body')}")
    print(f"[POSITIONS] Objects propagated & returned: {len(pdata)}")
