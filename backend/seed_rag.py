"""
Seeds the Chroma vector store with the curated historical-incident corpus.
Idempotent -- safe to re-run any time. Run once after setup:

    python -m backend.seed_rag
"""

from backend.rag import get_client, seed_incidents


def main():
    client = get_client()
    added = seed_incidents(client)
    print(f"RAG corpus seeded -- {added} new incidents added (0 means already up to date)")


if __name__ == "__main__":
    main()
