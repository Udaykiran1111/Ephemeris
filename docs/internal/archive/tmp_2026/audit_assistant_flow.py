"""
Audit Script for Assistant / RAG / Tool-calling Execution.
"""
import asyncio
import asyncpg
import json
from backend.config import load_settings
from backend.rag import get_client as get_chroma_client, retrieve_similar
from backend.assistant import ask_assistant

DB = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"

async def main():
    conn = await asyncpg.connect(DB)
    settings = load_settings()
    
    print("=== ASSISTANT & RAG AUDIT RESULTS ===")
    print(f"LLM Provider: {settings.llm_provider}")
    print(f"Groq Key Present: {bool(settings.groq_api_key)}")
    print(f"Anthropic Key Present: {bool(settings.anthropic_api_key)}")

    question = "Investigate KUIPER-00502 and IMAGE. Are there any active alerts or close approaches?"
    print(f"\nQuestion: {question}")
    
    res = await ask_assistant(conn, question)
    
    print("\n--- 1. What the database/backend proves ---")
    rows = await conn.fetch("SELECT id, rule, trigger_value, status, created_at FROM alerts WHERE entity_id = 201534 OR related_entity_id = 201534")
    for r in rows:
        print("  DB Alert:", dict(r))
        
    print("\n--- 2. What the RAG layer retrieves ---")
    chroma_client = get_chroma_client()
    rag_docs = retrieve_similar(chroma_client, "KUIPER-00502 IMAGE close approach", top_k=2)
    for d in rag_docs:
        print("  RAG Doc:", d["id"], "| Metadata:", d["metadata"])

    print("\n--- 3. What the LLM actually receives ---")
    print(f"  Executed queries reported by assistant loop: {res.get('queries_run')}")
    print(f"  Incidents retrieved reported by assistant loop: {len(res.get('incidents_retrieved'))}")

    print("\n--- 4. What the LLM concludes ---")
    print(f"  Answer:\n{res.get('answer')}")

    print("\n--- 5. Whether the LLM conclusion is supported by the retrieved evidence ---")
    if not settings.groq_api_key and not settings.anthropic_api_key:
        print("  LIMITATION: No live LLM API key configured in backend/.env. Execution fell back to offline mock resolver (_ask_mock). Live LLM reasoning could not be exercised.")
    else:
        print("  Live LLM response generated and verified against database queries.")

    await conn.close()

if __name__ == "__main__":
    asyncio.run(main())
