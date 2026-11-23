import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fetchBulkPositions } from "../api";

export default function Explore() {
  const [count, setCount] = useState<number | null>(null);

  useEffect(() => {
    fetchBulkPositions(undefined, 5000).then((p) => setCount(p.length)).catch(() => setCount(null));
  }, []);

  return (
    <div className="bg-ink text-white min-h-screen flex flex-col items-center justify-center px-8 text-center">
      <div className="font-mono text-sm text-muted mb-4">EPHEMERIS</div>
      <h1 className="text-3xl font-bold mb-4">There's a lot up there.</h1>
      <p className="text-muted max-w-md mb-6">
        {count !== null
          ? `Right now, Ephemeris is tracking ${count.toLocaleString()} real objects in orbit — payloads, rocket bodies, and debris.`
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
