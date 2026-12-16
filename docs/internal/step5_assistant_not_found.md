# Step 5 — Assistant says "not found" instead of inventing narrative

Date: 2026-11-24 (Asia/Kolkata). No database or external-service changes.

## Contract (`backend/assistant.py: finalize_answer`)
Every answer path (offline resolver, Gemini, Groq, Anthropic) records each tool call in a `ToolTrace`
and returns through `finalize_answer`:
- no tool consulted → `"Not found in Ephemeris records (no Ephemeris record was consulted for this answer)."`
- every tool returned nothing / errored → `"Not found in Ephemeris records."` — the model's text is discarded
- otherwise the text is kept, cited record ids are appended (`Sources: NORAD 25544, alert #…, incident:…`),
  and 5–6 digit identifiers that occur in no tool result are flagged in a note.
Responses carry `grounded` and `sources`; the UI labels ungrounded answers as insufficient evidence.

## Removed
Hard-coded offline narratives (Nudol/Kosmos 1408, Fengyun-1C, SJ-21, Kosmos-2542/2543) and the unverified
"stable low Earth orbit" claim. The offline resolver now builds every sentence from returned records,
matches whole words (`"iss" in q` matched "mission"/"issue"), searches the corpus with the user's own
question, and routes "maneuver detected" questions to the experimental maneuver alerts (labelled).

## RAG relevance cutoff (`backend/rag.py`)
Hits farther than `RAG_MAX_DISTANCE` (default 0.55, Chroma L2) are dropped; hits without a distance are
dropped. Calibrated on a copy of `chroma_data` with all-MiniLM-L6-v2: on-topic best matches 0.309–0.544,
off-topic 0.572–0.928. The margin is narrow — re-calibrate if the corpus or model changes.

## Alerts tool
`get_recent_alerts` uses the default analyst view (unsuppressed, Critical/High, no catalog gaps unless a
rule is requested) and exposes severity; status filter `closed` replaces `dismissed`.

## Verification
- 137/137 offline tests, incl. a simulated LLM that invents the Nudol narrative after an empty tool result
  (discarded → NOT_FOUND) and one that answers without any tool (→ NO_LOOKUP).
- Read-only end-to-end run of the offline resolver against the live DB with the real embedding model on a
  copy of the RAG store: ISS answered from its catalogue row; unknown NORAD and "Iridium collision"
  (not in corpus) → NOT_FOUND; alerts/cases/incidents answered with citations only.
- `ask_assistant` with the configured LLM key was deliberately not exercised (it would send questions to
  an external provider).
