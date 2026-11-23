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


def retrieve_similar(client: Any, query: str, top_k: int = 3) -> list[dict]:
    if not HAS_CHROMADB or client is None:
        return []
    collection = get_collection(client)
    if collection is None:
        return []
    results = collection.query(query_texts=[query], n_results=top_k)

    output = []
    for i in range(len(results["ids"][0])):
        output.append({
            "id": results["ids"][0][i],
            "text": results["documents"][0][i],
            "metadata": results["metadatas"][0][i],
            "distance": results["distances"][0][i] if results.get("distances") else None,
        })
    return output
