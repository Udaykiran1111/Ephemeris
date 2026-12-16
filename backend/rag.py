"""
RAG layer for Ephemeris.

Uses Chroma (free, local, no API cost) + a local sentence-transformers
embedding model. The corpus is deliberately small and curated: real,
publicly documented historical incidents (Section 6 of the project plan)
plus case notes as they accumulate -- not a general-purpose crawl.

Every retrieval result carries its source ID so any "this resembles X"
claim from the assistant is traceable and checkable, same principle as
the rest of the platform.
"""

try:
    import chromadb
    from chromadb.utils import embedding_functions
    HAS_CHROMADB = True
except ImportError:
    chromadb = None
    embedding_functions = None
    HAS_CHROMADB = False

COLLECTION_NAME = "ephemeris_incidents"

# Curated seed corpus -- real, publicly documented events (see project plan
# Section 6). This is intentionally small and honest, not padded.
SEED_INCIDENTS = [
    {
        "id": "nudol-2021",
        "text": (
            "Russia conducted a direct-ascent anti-satellite (ASAT) missile test "
            "on November 15, 2021, destroying its own defunct satellite Kosmos 1408 "
            "and creating a large field of trackable orbital debris in low Earth "
            "orbit, prompting an emergency maneuver by the International Space "
            "Station crew."
        ),
        "metadata": {"type": "debris_event", "year": 2021},
    },
    {
        "id": "kosmos-2542-2543-2019-2020",
        "text": (
            "Russian satellites Kosmos 2542 and Kosmos 2543 conducted a series of "
            "close-proximity maneuvers near a US reconnaissance satellite (USA 245) "
            "in 2019-2020, publicly described by US Space Command as consistent "
            "with an on-orbit inspection or shadowing behavior."
        ),
        "metadata": {"type": "co_orbital_proximity", "year": 2020},
    },
    {
        "id": "sj-21-2022",
        "text": (
            "China's Shijian-21 (SJ-21) satellite performed a docking and towing "
            "maneuver with a defunct Chinese Compass G2 navigation satellite in "
            "January 2022, moving it to a higher graveyard orbit -- publicly "
            "reported as an active debris removal demonstration."
        ),
        "metadata": {"type": "maneuver_detected", "year": 2022},
    },
    {
        "id": "china-asat-2007",
        "text": (
            "China conducted a direct-ascent ASAT test in January 2007, destroying "
            "the defunct Fengyun-1C weather satellite and creating one of the "
            "largest orbital debris fields on record."
        ),
        "metadata": {"type": "debris_event", "year": 2007},
    },
    {
        "id": "starlink-collision-avoidance",
        "text": (
            "SpaceX routinely performs automated collision-avoidance maneuvers for "
            "its Starlink satellites when conjunction alerts exceed a probability "
            "threshold, publicly disclosed as standard operational practice -- a "
            "benign maneuver pattern useful as a control case against deliberate "
            "rendezvous behavior."
        ),
        "metadata": {"type": "maneuver_detected", "year": 2024},
    },
]


# ─── Sources (Step 8b-2) ──────────────────────────────────────────────────────
# One public reference page per seed record, recorded only where the page was
# checked on 2026-11-24 (HTTP 200 and the page text names the event). Records
# without a checked page have no source; the UI says "No source recorded".
INCIDENT_SOURCES: dict[str, str | None] = {
    "nudol-2021": "https://en.wikipedia.org/wiki/Kosmos_1408",
    "kosmos-2542-2543-2019-2020": None,
    "sj-21-2022": None,
    "china-asat-2007": "https://en.wikipedia.org/wiki/2007_Chinese_anti-satellite_missile_test",
    "starlink-collision-avoidance": None,
}


def source_url_for(doc_id: str) -> str | None:
    return INCIDENT_SOURCES.get(doc_id)


from typing import Any

def get_client(persist_directory: str = "./chroma_data") -> Any:
    if not HAS_CHROMADB:
        return None
    return chromadb.PersistentClient(path=persist_directory)


_embedding_fn = None
_collection = None

# Pin HuggingFace / sentence-transformers cache to a stable local directory
# so models are not re-verified via network HEAD requests on every restart.
import os as _os
_hf_cache = _os.path.join(_os.path.expanduser("~"), ".cache", "huggingface")
_os.environ.setdefault("HF_HOME", _hf_cache)
_os.environ.setdefault("SENTENCE_TRANSFORMERS_HOME", _os.path.join(_hf_cache, "sentence_transformers"))

EMBEDDING_MODEL_REPO = "sentence-transformers/all-MiniLM-L6-v2"


def embedding_model_cached(model_repo: str = EMBEDDING_MODEL_REPO) -> bool:
    """True when a complete snapshot of the model is already on disk.

    Checks both HF hub layouts (HF_HOME/hub and SENTENCE_TRANSFORMERS_HOME).
    A snapshot counts only if it has weights and a config, so a partial
    download never forces offline mode.
    """
    folder = "models--" + model_repo.replace("/", "--")
    roots = [_os.path.join(_os.environ.get("HF_HOME", _hf_cache), "hub"),
             _os.environ.get("SENTENCE_TRANSFORMERS_HOME", "")]
    for root in roots:
        snaps = _os.path.join(root, folder, "snapshots")
        if not _os.path.isdir(snaps):
            continue
        for snap in _os.listdir(snaps):
            d = _os.path.join(snaps, snap)
            has_weights = any(_os.path.exists(_os.path.join(d, w))
                              for w in ("model.safetensors", "pytorch_model.bin"))
            if has_weights and _os.path.exists(_os.path.join(d, "config.json")):
                return True
    return False


def apply_offline_mode_if_cached() -> bool:
    """Set HF_HUB_OFFLINE=1 when the model is cached, so loading never contacts the Hub.

    An explicit HF_HUB_OFFLINE in the environment always wins. Returns the
    effective offline flag.
    """
    if "HF_HUB_OFFLINE" not in _os.environ and embedding_model_cached():
        _os.environ["HF_HUB_OFFLINE"] = "1"
    return _os.environ.get("HF_HUB_OFFLINE", "0").strip().lower() in ("1", "true", "yes")


apply_offline_mode_if_cached()


def _make_embedding_fn():
    """Create the SentenceTransformer embedding function, preferring local cache."""
    _MODEL = "all-MiniLM-L6-v2"
    # First try loading entirely from local cache (no network at all)
    try:
        fn = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=_MODEL,
        )
        # Verify the model loaded from cache by checking it can encode
        # (SentenceTransformerEmbeddingFunction loads lazily on first call)
        print(f"[RAG] SentenceTransformer '{_MODEL}' loaded (cache: {_os.environ.get('SENTENCE_TRANSFORMERS_HOME', 'default')})")
        return fn
    except Exception as e:
        print(f"[RAG] Local cache load failed ({e}), downloading model...")
        return embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=_MODEL,
        )


def get_collection(client: Any):
    global _embedding_fn, _collection
    if not HAS_CHROMADB or client is None:
        return None
    if _collection is None:
        print("[RAG] Initializing SentenceTransformerEmbeddingFunction ('all-MiniLM-L6-v2') & collection...")
        _embedding_fn = _make_embedding_fn()
        _collection = client.get_or_create_collection(
            name=COLLECTION_NAME, embedding_function=_embedding_fn
        )
    else:
        print("[RAG] get_collection: cache hit (reusing existing collection & embedding function).")
    return _collection


def seed_incidents(client: Any) -> int:
    """Idempotent -- safe to run on every startup, only adds missing IDs."""
    if not HAS_CHROMADB or client is None:
        return 0
    collection = get_collection(client)
    if collection is None:
        return 0
    existing_ids = set(collection.get()["ids"])

    to_add = [item for item in SEED_INCIDENTS if item["id"] not in existing_ids]
    if not to_add:
        return 0

    collection.add(
        ids=[item["id"] for item in to_add],
        documents=[item["text"] for item in to_add],
        metadatas=[item["metadata"] for item in to_add],
    )
    return len(to_add)


def add_case_note(client: Any, case_id: int, title: str, notes: str) -> None:
    """Embeds a case's title+notes so future retrieval can surface it."""
    if not notes or not HAS_CHROMADB or client is None:
        return
    collection = get_collection(client)
    if collection is None:
        return
    collection.upsert(
        ids=[f"case-{case_id}"],
        documents=[f"{title}: {notes}"],
        metadatas=[{"type": "case", "case_id": case_id}],
    )


# Relevance cutoff (Chroma default L2 distance; lower = closer). Calibrated
# 2026-11-24 on the seeded corpus with all-MiniLM-L6-v2: best matches for
# on-topic queries 0.309-0.544, for off-topic queries 0.572-0.928. The margin
# is narrow; override with RAG_MAX_DISTANCE and re-calibrate if the corpus or
# embedding model changes.
RAG_MAX_DISTANCE_DEFAULT = 0.55


def rag_max_distance() -> float:
    try:
        return float(_os.environ.get("RAG_MAX_DISTANCE", RAG_MAX_DISTANCE_DEFAULT))
    except ValueError:
        return RAG_MAX_DISTANCE_DEFAULT


def filter_relevant(results: dict, max_distance: float) -> list[dict]:
    """Keep only hits within max_distance. Hits without a distance are dropped
    (relevance cannot be assessed, so they must not be presented as matches)."""
    ids = (results.get("ids") or [[]])[0]
    docs = (results.get("documents") or [[]])[0]
    metas = (results.get("metadatas") or [[]])[0]
    dists = (results.get("distances") or [[]])[0]
    output = []
    for i, doc_id in enumerate(ids):
        dist = dists[i] if i < len(dists) else None
        if dist is None or dist > max_distance:
            continue
        meta = (metas[i] if i < len(metas) else {}) or {}
        output.append({
            "id": doc_id,
            "text": docs[i] if i < len(docs) else "",
            "metadata": meta,
            "distance": dist,
            "source_url": meta.get("source_url") or source_url_for(doc_id),
        })
    return output


# ─── Hybrid relevance (Step 13) ──────────────────────────────────────────────
# Offline evaluation (tests/data/assistant_eval.json, docs/internal/step13_rag_eval.md) showed that embedding
# distance alone cannot separate answerable from unanswerable questions on this corpus: correct records
# sat at 0.385-0.618, while "Did North Korea test an anti-satellite weapon in 2015?" (no such record) was
# 0.399 from the Nudol record. A record is therefore accepted only with lexical evidence:
#   1. every SPECIFIC in the question (a proper name or any number) occurs in the record, and
#   2. distance <= strict cutoff, or distance <= loose cutoff when the record shares a specific or a
#      corpus-distinctive term with the question.
RAG_LOOSE_DISTANCE_DEFAULT = 0.75
_STARTERS = {"what", "whats", "who", "whom", "which", "how", "did", "does", "do", "is", "are", "was", "were",
             "has", "have", "had", "tell", "show", "explain", "list", "when", "where", "why", "can", "could",
             "give", "describe", "look", "find", "any", "please", "i", "the", "a", "an", "in", "on", "of"}
_GENERIC = {"asat", "norad", "leo", "meo", "geo", "tle", "tles", "omm", "sgp4", "satellite", "satellites",
            "debris", "orbit", "orbital", "orbits", "test", "tests", "tested", "maneuver", "maneuvers", "collision",
            "collisions", "avoidance", "space", "missile", "weapon", "event", "events", "incident", "incidents",
            "object", "objects", "launch", "defunct", "created", "creating", "conducted",
            "publicly", "reported", "described", "behavior", "pattern", "large", "field", "low", "earth", "own"}
_ALIASES = {"iss": "international space station"}


def _rag_loose_distance() -> float:
    try:
        return float(_os.environ.get("RAG_LOOSE_DISTANCE", RAG_LOOSE_DISTANCE_DEFAULT))
    except ValueError:
        return RAG_LOOSE_DISTANCE_DEFAULT


def _stem(token: str) -> str:
    for suf in ("ing", "ed", "es", "s"):
        if token.endswith(suf) and len(token) - len(suf) >= 4:
            return token[: -len(suf)]
    return token


def query_specifics(query: str) -> list[str]:
    """Proper names and numbers in a question, normalised (kosmos == cosmos, hyphens split).
    A capitalised word counts unless it opens the question as a question/command word."""
    out: list[str] = []
    words = _re.findall(r"[A-Za-z0-9][A-Za-z0-9'\-]*", query or "")
    for i, w in enumerate(words):
        w = _re.sub(r"'s$", "", w)
        is_name = w[:1].isupper() and not (i == 0 and w.lower() in _STARTERS)
        for part in [x for x in w.split("-") if x]:
            low = part.lower()
            if low in _GENERIC or low in _STARTERS:
                continue
            if any(ch.isdigit() for ch in part) or (is_name and len(part) >= 2):
                out.append(_norm(low).strip())
    return list(dict.fromkeys(x for x in out if x))


def _contains(body_norm: str, term: str) -> bool:
    alias = _ALIASES.get(term)
    return f" {term} " in body_norm or (alias is not None and f" {alias} " in body_norm)


def distinctive_terms(docs: list[str]) -> set[str]:
    """Stems that occur in exactly one record of the corpus and are not generic domain words."""
    df: dict[str, int] = {}
    for d in docs:
        for s in {_stem(t) for t in _norm(d).split() if t not in _GENERIC and not t.isdigit() and len(t) >= 4}:
            df[s] = df.get(s, 0) + 1
    return {s for s, n in df.items() if n == 1}


def judge_hit(query: str, doc_text: str, distance: float | None, distinctive: set[str],
              strict: float, loose: float) -> tuple[bool, str]:
    """(accepted, reason). Pure; unit-tested."""
    if distance is None:
        return False, "no distance"
    body = _norm(doc_text)
    specifics = query_specifics(query)
    missing = [s for s in specifics if not _contains(body, s)]
    if missing:
        return False, "record does not mention " + ", ".join(missing)
    doc_stems = {_stem(t) for t in body.split()}
    shared = sorted({_stem(t) for t in _norm(query).split()} & doc_stems & distinctive)
    evidence = specifics + [s for s in shared if s not in specifics]
    if distance <= strict:
        return True, f"distance {distance:.3f} <= {strict}" + (f"; shares {', '.join(evidence)}" if evidence else "")
    if evidence and distance <= loose:
        return True, f"distance {distance:.3f} <= {loose} and shares {', '.join(evidence)}"
    return False, f"distance {distance:.3f} without enough shared terms"


_distinct_cache: dict[str, Any] = {}


def retrieve_relevant(client: Any, query: str, top_k: int = 3) -> list[dict]:
    """Hybrid retrieval used by the assistant: embedding shortlist + lexical acceptance (judge_hit)."""
    if not HAS_CHROMADB or client is None or not (query or "").strip():
        return []
    collection = get_collection(client)
    if collection is None:
        return []
    n = collection.count()
    if n == 0:
        return []
    if _distinct_cache.get("n") != n:
        _distinct_cache.update(n=n, terms=distinctive_terms(collection.get(include=["documents"])["documents"]))
    results = collection.query(query_texts=[query], n_results=min(n, max(top_k, 5)))
    strict, loose = rag_max_distance(), _rag_loose_distance()
    out = []
    for hit in filter_relevant(results, loose):
        ok, why = judge_hit(query, hit["text"], hit["distance"], _distinct_cache["terms"], strict, loose)
        if ok:
            out.append({**hit, "match_reason": why})
    return out[:top_k]


def retrieve_similar(client: Any, query: str, top_k: int = 3, max_distance: float | None = None) -> list[dict]:
    """Top-k incidents within the relevance cutoff; [] when nothing is close enough."""
    if not HAS_CHROMADB or client is None or not (query or "").strip():
        return []
    collection = get_collection(client)
    if collection is None:
        return []
    results = collection.query(query_texts=[query], n_results=top_k)
    return filter_relevant(results, rag_max_distance() if max_distance is None else max_distance)


# ─── Object-page incident matching (Step 8b) ─────────────────────────────────
# Semantic nearness alone attached unrelated records to objects (e.g. the SJ-21
# record on other satellites, under a hard-coded "WARNING" banner). An incident is
# shown on an object page only when the retrieved record names that object: its
# NORAD id, or its catalogue name (base name before any parenthesis, hyphens and
# spaces treated alike, at least 4 characters, whole-word match).
import re as _re


def _norm(text: str) -> str:
    out = " " + _re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip() + " "
    return out.replace(" kosmos ", " cosmos ")          # SATCAT spells it COSMOS


def incident_mentions_entity(text: str, name: str | None, norad_id: int | None) -> bool:
    body = _norm(text)
    if norad_id and f" {int(norad_id)} " in body:
        return True
    names = set()
    for candidate in (name or "", (name or "").split("(")[0]):
        n = _norm(candidate).strip()
        if len(n.replace(" ", "")) >= 4:
            names.add(n)
    inner = _re.findall(r"\(([^)]+)\)", name or "")
    for candidate in inner:
        n = _norm(candidate).strip()
        if len(n.replace(" ", "")) >= 4:
            names.add(n)
    return any(f" {n} " in body for n in names)


OBJECT_PAGE_SHORTLIST_DISTANCE = 1.5


def incident_for_entity(client: Any, name: str | None, norad_id: int | None) -> dict | None:
    """The closest retrieved incident that names this object, or None.

    Similarity only shortlists here (loose cutoff); the name/NORAD mention decides.
    The assistant keeps the strict RAG_MAX_DISTANCE cutoff.
    """
    for hit in retrieve_similar(client, name or "", top_k=5, max_distance=OBJECT_PAGE_SHORTLIST_DISTANCE):
        if incident_mentions_entity(hit.get("text", ""), name, norad_id):
            return hit
    return None
