import { useCatalogCounts } from "../lib/useCatalogCounts";
import { Link } from "react-router-dom";

export default function Explore() {
  // Single source: in-orbit objects with a current (<= 3 d) element set.
  // (Previously the length of a bulk-positions response capped at 5,000.)
  const { counts } = useCatalogCounts();
  const count = counts ? counts.tiers.in_orbit.with_current_elements : null;


  return (
    <div className="bg-ink text-white min-h-screen flex flex-col items-center justify-center px-8 text-center">
      <div className="font-mono text-sm text-muted mb-4">EPHEMERIS</div>
      <h1 className="text-3xl font-bold mb-4">There's a lot up there.</h1>
      <p className="text-muted max-w-md mb-6">
        {count !== null
          ? `Ephemeris currently has up-to-date orbital elements (at most 3 days old) for ${count.toLocaleString()} objects in orbit — payloads, rocket bodies, and debris.`
          : "Loading the live catalog..."}
      </p>
      <Link
        to="/login"
        className="border border-white text-white font-semibold px-6 py-3 uppercase tracking-wide hover:bg-white hover:text-ink transition-colors"
      >
        Log in to access the full intelligence platform
      </Link>
      <Link to="/" className="text-muted text-sm mt-6 hover:text-white">← Back home</Link>
    </div>
  );
}
