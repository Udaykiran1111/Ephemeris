"""
Database migration script to create launch_plans and launch_conjunctions tables in PostgreSQL.
"""
import asyncio
import asyncpg

DB_URL = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"

MIGRATION_SQL = """
CREATE TABLE IF NOT EXISTS launch_plans (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name TEXT NOT NULL,
    launch_site_lat DOUBLE PRECISION NOT NULL,
    launch_site_lon DOUBLE PRECISION NOT NULL,
    target_apogee_km DOUBLE PRECISION NOT NULL,
    target_perigee_km DOUBLE PRECISION NOT NULL,
    target_inclination_deg DOUBLE PRECISION NOT NULL,
    vehicle_class TEXT NOT NULL,
    candidate_launch_time TIMESTAMPTZ NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE IF NOT EXISTS launch_conjunctions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    launch_plan_id UUID REFERENCES launch_plans(id) ON DELETE CASCADE,
    candidate_launch_time TIMESTAMPTZ NOT NULL,
    trajectory_timestamp TIMESTAMPTZ NOT NULL,
    norad_id INTEGER NOT NULL,
    miss_distance_km DOUBLE PRECISION NOT NULL,
    relative_velocity_km_s DOUBLE PRECISION NOT NULL,
    risk_level TEXT NOT NULL,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_launch_conjunctions_plan ON launch_conjunctions(launch_plan_id);
CREATE INDEX IF NOT EXISTS idx_launch_conjunctions_time ON launch_conjunctions(candidate_launch_time);
"""

async def main():
    print(f"Connecting to database: {DB_URL}...")
    conn = await asyncpg.connect(DB_URL)
    try:
        await conn.execute(MIGRATION_SQL)
        print("MIGRATION SUCCESS: Created tables launch_plans and launch_conjunctions with spatial indexes.")
    finally:
        await conn.close()

if __name__ == "__main__":
    asyncio.run(main())
