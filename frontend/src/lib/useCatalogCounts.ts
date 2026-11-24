import { useEffect, useState } from "react";
import { CatalogCounts, fetchCatalogCounts } from "../api";

/**
 * Catalogue counts from the single source (GET /catalog/counts).
 * One request is shared by every component mounted within the cache window.
 */
const CACHE_MS = 60_000;
let cached: { at: number; value: CatalogCounts } | null = null;
let inflight: Promise<CatalogCounts> | null = null;

function load(): Promise<CatalogCounts> {
  if (cached && Date.now() - cached.at < CACHE_MS) return Promise.resolve(cached.value);
  if (!inflight) {
    inflight = fetchCatalogCounts()
      .then((value) => {
        cached = { at: Date.now(), value };
        return value;
      })
      .finally(() => {
        inflight = null;
      });
  }
  return inflight;
}

export function useCatalogCounts(): { counts: CatalogCounts | null; error: string | null } {
  const [counts, setCounts] = useState<CatalogCounts | null>(cached?.value ?? null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    load()
      .then((c) => alive && setCounts(c))
      .catch((e) => alive && setError(e instanceof Error ? e.message : "Failed to load catalogue counts"));
    return () => {
      alive = false;
    };
  }, []);

  return { counts, error };
}
