"""
Live End-to-End Test for Fixed Ephemeris Assistant & Groq Tool-Calling Flow.
"""
import asyncio
import asyncpg
import json
from backend.assistant import ask_assistant

DB = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"

async def main():
    conn = await asyncpg.connect(DB)
    
    question = (
        "Investigate KUIPER-00502 and IMAGE. Determine what happened, reconstruct the relevant timeline, "
        "identify the associated alerts and case, retrieve relevant historical context, and state what can "
        "and cannot be concluded about causality, collision risk, and intent."
    )
    
    print("=========================================================================")
    print("       LIVE END-TO-END ASSISTANT GROQ TOOL-CALLING TEST                  ")
    print("=========================================================================\n")
    print(f"Question: {question}\n")

    res = await ask_assistant(conn, question)

    print("-------------------- TEST RESULTS --------------------")
    print(f"Queries Executed ({len(res.get('queries_run', []))}):")
    for q in res.get("queries_run", []):
        print(f"  - {q}")
        
    print(f"\nHistorical Incidents Retrieved ({len(res.get('incidents_retrieved', []))}):")
    for inc in res.get("incidents_retrieved", []):
        print(f"  - Document ID: {inc.get('id')} | Distance: {inc.get('distance', 0):.4f}")

    print("\n-------------------- FINAL LLM ANSWER --------------------")
    print(res.get("answer"))

    await conn.close()

if __name__ == "__main__":
    asyncio.run(main())
