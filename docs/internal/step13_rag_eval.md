# Step 13 — assistant retrieval: diagnosis, evaluation, fix

Run 2026-11-25 against the live database through the **offline resolver only**
(`backend.assistant._ask_mock`), inside a read-only transaction, embedding model from the local cache.
No language-model provider was called. Numbers: `docs/internal/step13_rag_eval.json`; re-run with
`python -m backend.assistant_eval [--set tests/data/assistant_eval_holdout.json]`.

## 1. What is indexed
| Index | Contents | Count | Source |
|---|---|---:|---|
| Chroma collection `ephemeris_incidents` (`./chroma_data`, all-MiniLM-L6-v2, L2 distance) | curated historical incidents | 5 | `SEED_INCIDENTS` in `backend/rag.py`: nudol-2021, china-asat-2007 (debris events), kosmos-2542-2543-2019-2020 (co-orbital proximity), sj-21-2022, starlink-collision-avoidance (maneuvers). Source URL recorded for 2 of 5. |
| same collection | case notes | **0** | `add_case_note()` exists but **nothing calls it**, so case 5's notes were never indexed. Cases are still answered from the database (`get_open_cases`). Not changed in this step. |
| PostgreSQL (not an index; declarative queries) | entities 71,294; alerts; cases 1 open | — | `get_entity_details`, `get_recent_alerts`, `get_open_cases` |

## 2. How "found" vs "not found" was decided (before)
1. **Keyword routing first.** The offline resolver chose one tool from fixed word lists: `NORAD <n>` or
   ISS/"space station" → entity; alert words → alerts; case words → cases; one of 13 incident words
   (debris, asat, maneuver, collision, …) → incident search. **Anything else returned the help text without
   any lookup.**
2. **Incident search:** top 3 by embedding distance, kept if distance ≤ 0.55 (`RAG_MAX_DISTANCE`).
3. **Grounding contract** (`finalize_answer`): found ⇔ at least one tool returned at least one record.

The 0.544 / 0.572 calibration margin was not the main problem. Measured distances on the evaluation set:
correct records at **0.385–0.618** (Kosmos 1408 0.582, Fengyun-1C 0.618: both rejected by 0.55), while
"Did North Korea test an anti-satellite weapon in 2015?" (no such record) is **0.399** from the Nudol record
and "Did the USA test an ASAT weapon in 2008?" is 0.522. **No single cutoff separates them.**

## 3. Evaluation set
`tests/data/assistant_eval.json`: 25 questions — 16 answerable (7 objects by NORAD id or name incl. ISS,
6 incident questions, 3 alerts/cases/maneuvers) and 9 not answerable (unknown NORAD id, unknown name,
3 off-topic, 4 near-topic events not in the corpus: Kessler, Iridium–Cosmos 2009, Mission Shakti, a
fictitious North Korean test). Scoring: found with none of the expected sources = false positive.

`tests/data/assistant_eval_holdout.json`: 14 more questions written **after** the fix was designed, run
once, reported unchanged.

## 4. Results
| Set | | Correct | Precision | Recall | TP / FP / FN / TN |
|---|---|---:|---:|---:|---|
| Main (25) | before | 16 | 1.000 | 0.438 | 7 / 0 / 9 / 9 |
| Main (25) | after | **25** | 1.000 | **1.000** | 16 / 0 / 0 / 9 |
| Held-out (14) | before | 7 | 0.600 | 0.375 | 3 / 2 / 5 / 4 |
| Held-out (14) | after | **13** | **0.889** | **1.000** | 8 / 1 / 0 / 5 |

The main set was used to design the fix, so its 25/25 is optimistic; the held-out row is the honest one.

### Every wrong answer — before
Main set (all false negatives, 9):
- F04 "What is satellite 48274?" — bare number not recognised
- F05 "Look up 43013" — same
- F06 "Tell me about TIANGONG-2", F07 "Tell me about GOES 16" — no name lookup
- F09 "Tell me about Kosmos 1408", F10 "What happened to Fengyun-1C?", F11 "Which satellites shadowed USA 245?",
  F12 "Has any satellite towed a dead satellite to a graveyard orbit?", F13 "How do Starlink satellites avoid
  collisions?" — no trigger word, so the corpus was never searched (F09/F10 would also have failed the cutoff)

Held-out set (7):
- H01 "tell me about kosmos 1408", H03 "What is CSS (TIANHE)?", H04 "Who destroyed the Fengyun 1C weather
  satellite?", H05 "Which spacecraft moved a Compass G2 satellite?", H10 "did russia shoot down a satellite in
  2021" — not found (routing)
- **H12 "Did the USA test an ASAT weapon in 2008?" → answered with the Russian Nudol 2021 record** (wrong record, distance 0.522)
- H14 "explain how a debris field forms after an asat test" → China 2007 record (expected not found)

### Every wrong answer — after
Main set: none.
Held-out set (1):
- H14 "explain how a debris field forms after an asat test" → China 2007 and Nudol 2021 records. The question
  asks for an explanation the corpus does not contain; the records are relevant events. Counted as a false
  positive; not tuned away.

Weak but counted correct: H06 "Did the ISS crew have to take shelter because of debris?" returns the ISS
catalogue record only (the ISS rule answers first); the Nudol record, which is the real answer, is not shown.

## 5. The fix
- **Hybrid acceptance** (`backend/rag.py: judge_hit`, used by `retrieve_relevant` for the assistant, both
  offline and LLM tool paths): a record is accepted only if (1) every *specific* in the question — a proper
  name or any number — occurs in the record (KOSMOS = COSMOS, ISS = International Space Station), and
  (2) distance ≤ 0.55, or ≤ 0.75 (`RAG_LOOSE_DISTANCE`) when the record shares a specific or a term found in
  only one record of the corpus (e.g. *graveyard*, *Starlink*). Generic domain words (debris, ASAT, test,
  collision, …) never count as evidence.
- **Object-ID matching:** `NORAD <n>` in any form, or a bare 5–6 digit number not preceded by "alert"/"case";
  exact catalogue-name lookup after "tell me about / what is / what happened to / look up …"
  (`ENTITY_EXACT_NAME_SQL`: whole name, name before the parenthesis, or the parenthetical; no substring match).
- **Routing:** every question not taken by the alert/case rules now gets a name lookup and an incident
  search, so "not found" means *searched and nothing matched*; the offline help text is no longer shown for questions.
  "Space station" alone no longer means the ISS ("the Chinese space station" used to return the ISS).
- Object pages keep their own rule (`incident_for_entity`: loose shortlist + the record must name the object).

## 6. Known limits
- Lower-case place names without a number ("did north korea test an asat weapon") are not detected as
  specifics; such a question can still match an ASAT record within 0.55.
- No alias table: "Hubble" does not find HST (NORAD 20580); an honest not-found.
- The corpus is 5 records; any calibration on it is fragile. Indexing case notes (`add_case_note` has no
  caller) is a separate decision.
