"""
Ephemeris LLM assistant.

Supports three providers via LLM_PROVIDER in .env:
  - "gemini"    (default -- gemini-2.5-flash, generous free tier)
  - "groq"      (fallback -- openai/gpt-oss-120b; llama-3.3-70b-versatile
                 was moved to Groq's Enterprise/Contact-Sales tier and is
                 no longer reachable on a self-serve key)
  - "anthropic" (paid -- claude-sonnet-4-6)

Given tools:
  1. get_entity_details -- Retrieve details for a specific object by NORAD ID or name
  2. get_recent_alerts  -- Retrieve recent anomalous alerts
  3. get_open_cases     -- Retrieve open cases/investigations
  4. search_incidents   -- RAG retrieval over curated historical incidents

Every answer traces to a real declarative query result or a retrieved incident.
No user-designed SQL can ever execute in this codebase.
"""

import json
try:
    import asyncpg
except ImportError:
    asyncpg = None
from datetime import datetime
from backend.config import load_settings
from backend.object_aliases import alias_norad_id
from backend.rag import get_client as get_chroma_client, retrieve_relevant

MAX_ROWS = 200

# ----------------- Safe Declarative Tool Definitions -----------------

TOOL_ENTITY_NAME = "get_entity_details"
TOOL_ENTITY_DESC = "Retrieve orbital details, metadata and classification for a specific object using its NORAD ID or name."
TOOL_ENTITY_PARAMS = {
    "type": "object",
    "properties": {
        "norad_id": {"type": "integer", "description": "NORAD catalog ID (e.g., 25544 for ISS)."},
        "name": {"type": "string", "description": "Alternative case-insensitive object name (e.g., 'ZARYA')."}
    },
    "required": []
}

TOOL_ALERTS_NAME = "get_recent_alerts"
TOOL_ALERTS_DESC = (
    "Retrieve recent alerts from the default analyst view (Critical and High severity, excluding "
    "suppressed same-assembly/synthetic alerts and per-object catalog gaps). Filter by rule to see "
    "all severities of that rule. Conjunction alerts are TLE-based screening, not operational."
)
TOOL_ALERTS_PARAMS = {
    "type": "object",
    "properties": {
        "limit": {"type": "integer", "description": "Maximum number of alerts to return (default 10, max 50)."},
        "status": {"type": "string", "enum": ["open", "acknowledged", "closed"], "description": "Filter by status."},
        "rule": {"type": "string", "enum": ["orbit_decay_anomaly", "maneuver_detected", "catalog_gap", "conjunction_risk", "co_orbital_proximity"], "description": "Filter by rule."}
    },
    "required": []
}

TOOL_CASES_NAME = "get_open_cases"
TOOL_CASES_DESC = "Retrieve currently active investigation cases in the system."
TOOL_CASES_PARAMS = {
    "type": "object",
    "properties": {
        "limit": {"type": "integer", "description": "Maximum number of cases to return (default 5, max 20)."}
    },
    "required": []
}

SEARCH_TOOL_NAME = "search_incidents"
SEARCH_TOOL_DESCRIPTION = (
    "Search a curated corpus of real, publicly documented historical orbital "
    "incidents (e.g. ASAT tests, satellite shadowing events, debris-removal "
    "maneuvers) plus past case notes, using natural language. Returns real retrieved documents."
)
SEARCH_TOOL_PARAMETERS = {
    "type": "object",
    "properties": {
        "query": {"type": "string", "description": "Natural-language query describing the incident topic to search for."}
    },
    "required": ["query"],
}

SYSTEM_PROMPT = (
    "You are the Ephemeris orbital intelligence analyst assistant. "
    "Use the provided tools to retrieve verified, real orbital data and historical incident records. "
    "Always call at least one tool before answering so your response is grounded in real data. "
    "CRITICAL: Do NOT fabricate or invent any satellite names, NORAD IDs, or alert details. "
    "Base your answer EXCLUSIVELY on the data returned by the tools. If a tool returns no data or an empty list, state clearly that no matching records were found in the system. "
    "If the tools return nothing relevant to the question, answer exactly: 'Not found in Ephemeris records.' "
    "Never add background knowledge, history, or narrative that is not in the tool results. "
    "Cite the record ids you used (NORAD ids, alert ids, case ids, incident ids). "
    "If the only matching records are curated incident records, begin with 'The records I have match these:' "
    "and never write 'Ephemeris records show': the incident corpus is a small curated set, not a complete record."
)

from typing import Any
import re

# ----------------- Grounding: "not found" instead of invented narrative -----------------

NOT_FOUND = "Not found in Ephemeris records."
NO_LOOKUP = "Not found in Ephemeris records (no Ephemeris record was consulted for this answer)."


class ToolTrace:
    """Records every tool call and its parsed result for one assistant answer."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def record(self, name: str, args: dict, result_json: str) -> None:
        try:
            parsed = json.loads(result_json)
        except Exception:
            parsed = None
        if isinstance(parsed, list):
            n, err = len(parsed), None
        elif isinstance(parsed, dict) and "error" in parsed:
            n, err = 0, str(parsed["error"])
        else:
            n, err = 0, "unparseable tool result"
        self.calls.append({"name": name, "args": dict(args or {}), "records": parsed if isinstance(parsed, list) else [],
                           "count": n, "error": err, "raw": result_json})

    @property
    def total_records(self) -> int:
        return sum(c["count"] for c in self.calls)

    def sources(self) -> list[str]:
        out: list[str] = []
        for c in self.calls:
            for r in c["records"]:
                if not isinstance(r, dict):
                    continue
                if c["name"] == SEARCH_TOOL_NAME and r.get("id"):
                    out.append(f"incident:{r['id']}")
                elif c["name"] == TOOL_ENTITY_NAME and r.get("norad_id") is not None:
                    out.append(f"NORAD {r['norad_id']}")
                elif c["name"] == TOOL_ALERTS_NAME and r.get("id") is not None:
                    out.append(f"alert #{r['id']}")
                elif c["name"] == TOOL_CASES_NAME and r.get("id") is not None:
                    out.append(f"case #{r['id']}")
        return list(dict.fromkeys(out))

    def evidence_text(self) -> str:
        return " ".join(c["raw"] for c in self.calls)


def _unverified_identifiers(answer: str, trace: ToolTrace) -> list[str]:
    """5-6 digit identifiers (NORAD/alert ids) in the answer that appear in no tool result."""
    evidence = trace.evidence_text()
    # Not part of a longer number or a decimal (12345.6), but a sentence-ending "." is fine.
    found = dict.fromkeys(re.findall(r"(?<![\w.])\d{5,6}(?!\w|\.\d)", answer or ""))
    return [n for n in found if n not in evidence]


INCIDENT_ONLY_LEAD = "The records I have match these:"
_COMPLETE_CLAIM = re.compile(
    r"(?i)\b(?:according to (?:the )?ephemeris (?:records|data)|(?:the )?ephemeris (?:records|data|incident corpus) "
    r"(?:show|shows|indicate|indicates|confirm|confirms|state|states)(?: that)?)\b[,:]?\s*")


def incident_only(trace: ToolTrace) -> bool:
    """True when every record returned came from the curated incident corpus (no catalogue/alert/case rows)."""
    with_records = [c for c in trace.calls if c["count"]]
    return bool(with_records) and all(c["name"] == SEARCH_TOOL_NAME for c in with_records)


def incident_only_wording(text: str) -> str:
    """Step 16 wording rule: an answer resting only on curated incidents says 'The records I have match
    these', never 'Ephemeris records show'. Pure."""
    body = _COMPLETE_CLAIM.sub("", text or "").strip()
    if body[:1].islower():
        body = body[0].upper() + body[1:]
    if body.lower().startswith(INCIDENT_ONLY_LEAD.lower()):
        return body
    return f"{INCIDENT_ONLY_LEAD} {body}" if body else INCIDENT_ONLY_LEAD


def finalize_answer(answer: str, queries: list[str], incidents: list[dict], trace: ToolTrace) -> dict:
    """Apply the grounding contract to any provider's final text.

    - no tool consulted, or every tool returned nothing -> NOT_FOUND (the model's text is discarded)
    - otherwise keep the text, attach the cited record ids, and flag identifiers
      that do not occur in any tool result.
    """
    base = {"queries_run": queries, "incidents_retrieved": incidents}
    if not trace.calls:
        return {**base, "answer": NO_LOOKUP, "grounded": False, "sources": []}
    if trace.total_records == 0:
        return {**base, "answer": NOT_FOUND, "grounded": False, "sources": []}
    sources = trace.sources()
    text = (answer or "").strip() or NOT_FOUND
    if text != NOT_FOUND and incident_only(trace):
        text = incident_only_wording(text)
    unverified = _unverified_identifiers(text, trace)
    if unverified:
        text += ("\n\nNote: these identifiers in the answer were not found in the retrieved records: "
                 + ", ".join(unverified) + ".")
    if sources:
        text += "\n\nSources: " + ", ".join(sources[:20])
    return {**base, "answer": text, "grounded": True, "sources": sources}

# ----------------- Safe Database Declarative Queries -----------------

async def _execute_entity_details(conn: Any, norad_id: int | None, name: str | None) -> list[dict]:
    if norad_id is not None:
        rows = await conn.fetch(
            """
            SELECT id, norad_id, name, object_type, country, launch_date, first_seen, last_seen, metadata
            FROM entities
            WHERE norad_id = $1
            LIMIT 1
            """,
            norad_id
        )
    elif name:
        rows = await conn.fetch(
            """
            SELECT id, norad_id, name, object_type, country, launch_date, first_seen, last_seen, metadata
            FROM entities
            WHERE name ILIKE $1
            LIMIT 5
            """,
            # SATCAT spells KOSMOS as COSMOS (Step 14: the LLM path missed "kosmos 1408").
            f"%{re.sub(r'(?i)kosmos', 'COSMOS', name)}%"
        )
    else:
        return []
    return [dict(r) for r in rows]

ENTITY_EXACT_NAME_SQL = """
    SELECT id, norad_id, name, object_type, country, launch_date, first_seen, last_seen, metadata
    FROM entities
    WHERE btrim(regexp_replace(lower(name), '[^a-z0-9]+', ' ', 'g')) = $1
       OR btrim(regexp_replace(lower(split_part(name, '(', 1)), '[^a-z0-9]+', ' ', 'g')) = $1
       OR btrim(regexp_replace(lower(substring(name from '[(]([^)]+)[)]')), '[^a-z0-9]+', ' ', 'g')) = $1
    ORDER BY (decay_date IS NULL) DESC, norad_id
    LIMIT 5
"""


def normalize_object_name(text: str) -> str:
    """Catalogue-name normalisation: lower case, punctuation to spaces, KOSMOS spelled COSMOS (SATCAT)."""
    n = " ".join(re.findall(r"[a-z0-9]+", (text or "").lower()))
    return re.sub(r"\bkosmos\b", "cosmos", n)


async def _execute_entity_exact_name(conn: Any, name: str) -> list[dict]:
    key = normalize_object_name(name)
    if len(key.replace(" ", "")) < 2:
        return []
    return [dict(r) for r in await conn.fetch(ENTITY_EXACT_NAME_SQL, key)]


async def _execute_recent_alerts(conn: Any, limit: int | None, status: str | None, rule: str | None) -> list[dict]:
    """Default analyst view: unsuppressed; Critical/High unless a rule is requested; no catalog gaps."""
    limit_val = min(limit or 10, 50)
    rows = await conn.fetch(
        """
        SELECT a.id, a.rule, a.trigger_value, a.threshold_value, a.status, a.created_at,
               a.severity, a.severity_reason, e.name as entity_name, e.norad_id
        FROM alerts a
        JOIN entities e ON e.id = a.entity_id
        WHERE ($1::text IS NULL OR a.status = $1)
          AND ($2::text IS NULL OR a.rule = $2)
          AND a.suppressed_reason IS NULL
          AND ($2::text IS NOT NULL OR (a.rule <> 'catalog_gap' AND a.severity IN ('critical', 'high')))
        ORDER BY a.created_at DESC
        LIMIT $3
        """,
        status, rule, limit_val
    )
    return [dict(r) for r in rows]

async def _execute_open_cases(conn: Any, limit: int | None) -> list[dict]:
    limit_val = min(limit or 5, 20)
    rows = await conn.fetch(
        """
        SELECT id, title, status, created_by, created_at, notes
        FROM cases
        WHERE status IN ('open', 'under_review', 'escalated')
        ORDER BY created_at DESC
        LIMIT $1
        """,
        limit_val
    )
    return [dict(r) for r in rows]

# ----------------- Tool Multiplexer -----------------

async def _execute_tool(conn: Any, name: str, tool_input: dict) -> tuple[str, str | None]:
    """Returns (result_json_string, executed_query_description)."""
    if name == TOOL_ENTITY_NAME:
        norad_id = tool_input.get("norad_id")
        obj_name = tool_input.get("name")
        try:
            aliased = alias_norad_id(obj_name) if obj_name and norad_id is None else None
            if aliased is not None:          # Step 14: common name -> catalogue object (e.g. Hubble -> HST)
                rows = await _execute_entity_details(conn, aliased, None)
                return json.dumps(rows, default=str), f"get_entity_details(name={obj_name} -> alias NORAD {aliased})"
            if tool_input.get("exact") and obj_name and norad_id is None:
                rows = await _execute_entity_exact_name(conn, obj_name)
                return json.dumps(rows, default=str), f"get_entity_details(name={obj_name}, exact match)"
            rows = await _execute_entity_details(conn, norad_id, obj_name)
            desc = f"get_entity_details(norad_id={norad_id}, name={obj_name})"
            return json.dumps(rows, default=str), desc
        except Exception as exc:
            return json.dumps({"error": str(exc)}), f"get_entity_details failed: {exc}"

    elif name == TOOL_ALERTS_NAME:
        limit = tool_input.get("limit")
        status = tool_input.get("status")
        rule = tool_input.get("rule")
        try:
            rows = await _execute_recent_alerts(conn, limit, status, rule)
            desc = f"get_recent_alerts(limit={limit}, status={status}, rule={rule})"
            return json.dumps(rows, default=str), desc
        except Exception as exc:
            return json.dumps({"error": str(exc)}), f"get_recent_alerts failed: {exc}"

    elif name == TOOL_CASES_NAME:
        limit = tool_input.get("limit")
        try:
            rows = await _execute_open_cases(conn, limit)
            desc = f"get_open_cases(limit={limit})"
            return json.dumps(rows, default=str), desc
        except Exception as exc:
            return json.dumps({"error": str(exc)}), f"get_open_cases failed: {exc}"

    elif name == SEARCH_TOOL_NAME:
        query = tool_input.get("query", "")
        try:
            results = retrieve_relevant(get_chroma_client(), query, top_k=3)
            return json.dumps(results, default=str), f"search_incidents(query={query})"
        except Exception as exc:
            return json.dumps({"error": str(exc)}), None

    return json.dumps({"error": f"unknown tool {name}"}), None

# ----------------- Offline Assistant Resolver (no LLM key) -----------------
#
# Answers only from executed tool results. It never contains factual statements
# of its own: every sentence is built from a returned record, or the answer is
# NOT_FOUND. (The previous version hard-coded narratives about ASAT tests and
# maneuvers, and asserted "stable low Earth orbit" without any orbital check.)

_ISS_WORDS = {"iss", "zarya"}
_ALERT_WORDS = {"alert", "alerts", "conjunction", "conjunctions", "decay"}
_CASE_WORDS = {"case", "cases", "investigation", "investigations"}
_MANEUVER_WORDS = {"maneuver", "maneuvers", "manoeuvre", "manoeuvres"}
_INCIDENT_WORDS = {"debris", "asat", "maneuver", "maneuvers", "manoeuvre", "manoeuvres", "shadowing",
                   "incident", "incidents", "rendezvous", "inspection", "docking", "towing", "collision"}

OFFLINE_HELP = (
    "Offline mode (no language model configured). I can look up: an object by NORAD id "
    "(e.g. 'NORAD 25544') or the ISS, the current Critical/High alerts, open cases, and the "
    "historical incident corpus (e.g. 'ASAT debris'). Answers come only from Ephemeris records."
)


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (text or "").lower()))


def _first_sentence(text: str, limit: int = 220) -> str:
    t = (text or "").strip()
    cut = re.split(r"(?<=[.!?])\s", t, maxsplit=1)[0]
    return cut if len(cut) <= limit else cut[:limit].rstrip() + "..."


_ID_CONTEXT_WORDS = ("alert", "alerts", "case", "cases", "#")
_NAME_INTENT = re.compile(
    r"\b(?:tell me about|what is|what's|whats|what happened to|look up|lookup|details (?:for|of|on)|"
    r"info(?:rmation)? (?:on|about)|show me|find)\s+(?:the\s+)?(?:satellite\s+|object\s+|spacecraft\s+)?"
    r"([A-Za-z0-9][A-Za-z0-9 ()/'\-]{1,60}?)\s*[?.!]*$", re.I)


def explicit_norad_id(question: str) -> int | None:
    """A catalogue number the question names: 'NORAD 25544', 'NORAD ID 20580', or a bare 5-6 digit number
    ('satellite 48274', 'look up 43013') that is not an alert/case id. Pure; unit-tested."""
    q = (question or "").lower()
    m = re.search(r"\bnorad\s*(?:cat(?:alog(?:ue)?)?\s*)?(?:id|number|no\.?)?\s*#?\s*(\d{1,6})\b", q)
    if m:
        return int(m.group(1))
    for m in re.finditer(r"(?<![\w.#])(\d{5,6})(?![\w.])", q):
        before = q[: m.start()].split()
        if before and before[-1].strip(":#") in _ID_CONTEXT_WORDS:
            continue
        return int(m.group(1))
    return None


def object_name_candidate(question: str) -> str | None:
    """The object name after a lookup phrase ('tell me about TIANGONG-2' -> 'TIANGONG-2'). Pure."""
    m = _NAME_INTENT.search((question or "").strip())
    return m.group(1).strip() if m else None


def _catalogue_sentence(rows: list[dict]) -> str:
    out = []
    for r in rows[:3]:
        parts = [f"{r.get('name')} (NORAD {r.get('norad_id')})", f"object type: {r.get('object_type')}"]
        if r.get("launch_date"):
            parts.append(f"launch date: {r.get('launch_date')}")
        if r.get("country"):
            parts.append(f"country: {r.get('country')}")
        out.append("; ".join(parts))
    return "Catalogue record: " + " | ".join(out) + "."


async def _ask_mock(conn: Any, question: str) -> dict:
    words = _words(question)
    trace = ToolTrace()
    queries: list[str] = []
    incidents: list[dict] = []

    async def run(name: str, args: dict) -> list:
        res_json, desc = await _execute_tool(conn, name, args)
        if desc:
            queries.append(desc)
        trace.record(name, args, res_json)
        return trace.calls[-1]["records"]

    norad = explicit_norad_id(question)
    if norad is None and (words & _ISS_WORDS or "international space station" in (question or "").lower()):
        norad = 25544
    if norad is not None:
        rows = await run(TOOL_ENTITY_NAME, {"norad_id": norad})
        if not rows:
            return finalize_answer("", queries, incidents, trace)
        return finalize_answer(_catalogue_sentence(rows), queries, incidents, trace)

    if words & _MANEUVER_WORDS and words & {"detected", "detect", "detection", "alert", "alerts", "flagged"}:
        rows = await run(TOOL_ALERTS_NAME, {"limit": 10, "rule": "maneuver_detected"})
        if not rows:
            return finalize_answer("", queries, incidents, trace)
        listed = [f"alert #{r.get('id')} on {r.get('entity_name')} (NORAD {r.get('norad_id')}), "
                  f"{r.get('trigger_value'):.3f} deg/day" if r.get("trigger_value") is not None else
                  f"alert #{r.get('id')} on {r.get('entity_name')} (NORAD {r.get('norad_id')})" for r in rows[:5]]
        answer = (f"{len(rows)} recent maneuver_detected alert(s) from the EXPERIMENTAL inclination-change "
                  "heuristic (not a validated maneuver detector; not confirmed maneuvers): " + "; ".join(listed) + ".")
        return finalize_answer(answer, queries, incidents, trace)

    if words & _ALERT_WORDS:
        rows = await run(TOOL_ALERTS_NAME, {"limit": 10})
        if not rows:
            return finalize_answer("", queries, incidents, trace)
        listed = [f"alert #{r.get('id')} ({r.get('severity')}, {r.get('rule')}) on "
                  f"{r.get('entity_name')} (NORAD {r.get('norad_id')})" for r in rows[:5]]
        answer = (f"{len(rows)} alert(s) in the default view (Critical/High, unsuppressed), newest first: "
                  + "; ".join(listed) + ".")
        return finalize_answer(answer, queries, incidents, trace)

    if words & _CASE_WORDS:
        rows = await run(TOOL_CASES_NAME, {"limit": 5})
        if not rows:
            return finalize_answer("", queries, incidents, trace)
        listed = [f"case #{r.get('id')} '{r.get('title')}' ({r.get('status')})" for r in rows]
        answer = f"{len(rows)} active case(s): " + "; ".join(listed) + "."
        return finalize_answer(answer, queries, incidents, trace)

    # Step 13: a named object ("tell me about GOES 16") is matched by exact catalogue name, and the
    # incident corpus is searched for every remaining question (hybrid acceptance in backend.rag), not
    # only when a trigger word is present.
    parts: list[str] = []
    candidate = object_name_candidate(question)
    if candidate:
        rows = await run(TOOL_ENTITY_NAME, {"name": candidate, "exact": True})
        if rows:
            parts.append(_catalogue_sentence(rows))
    hits = await run(SEARCH_TOOL_NAME, {"query": question})
    incidents.extend(h for h in hits if isinstance(h, dict))
    if hits:
        parts.append(("The records I have match these: " if not parts else "Matching curated incident records: ")
                     + " ".join(f"[{h.get('id')}] {_first_sentence(h.get('text', ''))}" for h in hits))
    if parts:
        return finalize_answer(" ".join(parts), queries, incidents, trace)
    if trace.calls:
        return finalize_answer("", queries, incidents, trace)
    return {"answer": OFFLINE_HELP, "queries_run": [], "incidents_retrieved": [],
            "grounded": False, "sources": []}


# ----------------- Assistant Execution Loop -----------------

async def ask_assistant(conn: Any, question: str, user: str | None = None) -> dict:
    """Answer a question. Every external LLM request is counted against the daily site and per-user caps
    (backend.assistant_quota); past a cap, on a missing key or on a provider error the offline curated-record
    resolver answers instead. `assistant_quota` in the result says which path answered and why."""
    from backend import assistant_quota as quota
    settings = load_settings()

    async def offline(reason: str) -> dict:
        res = await _ask_mock(conn, question)
        res["assistant_quota"] = {"mode": "offline", "reason": reason, **quota.snapshot(user)}
        return res

    if not settings.gemini_api_key and not settings.groq_api_key and not settings.anthropic_api_key:
        print("[assistant] No LLM API key configured — using offline mock resolver")
        return await offline("no_llm_key")

    try:
        provider = None
        if settings.llm_provider == "gemini" and settings.gemini_api_key:
            provider = "gemini"
        elif settings.llm_provider == "anthropic" and settings.anthropic_api_key:
            provider = "anthropic"
        elif settings.llm_provider == "groq" and settings.groq_api_key:
            provider = "groq"
        # llm_provider set to something with no matching key configured — try
        # whatever key IS actually present, in priority order.
        elif settings.gemini_api_key:
            provider = "gemini"
        elif settings.groq_api_key:
            provider = "groq"
        else:
            provider = "anthropic"
        if provider == "gemini":
            res = await _ask_gemini(conn, question, settings.gemini_api_key, user=user)
        else:
            quota.reserve(user)                        # one unit per question for the other providers
            res = await (_ask_groq(conn, question, settings.groq_api_key) if provider == "groq"
                         else _ask_anthropic(conn, question, settings.anthropic_api_key))
        res["assistant_quota"] = {"mode": provider, "reason": None, **quota.snapshot(user)}
        return res
    except quota.QuotaExhausted as e:
        print(f"[assistant] LLM daily cap reached ({e.reason}) -> offline curated-record answer")
        return await offline(e.reason)
    except Exception as e:
        import traceback
        print(f"[assistant] LLM provider failed -> falling back to mock. Error: {type(e).__name__}")
        traceback.print_exc()
        return await offline("llm_error")


async def _ask_gemini(conn: Any, question: str, api_key: str, user: str | None = None) -> dict:
    """
    Calls Gemini (function calling) with the same declarative tool set as
    the Groq/Anthropic paths, using the new google.genai unified SDK.
    Same tracing contract: every answer must be grounded in an executed tool call.
    """
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)

    # Declare tools using the new types system
    tool_declarations = types.Tool(function_declarations=[
        types.FunctionDeclaration(
            name=TOOL_ENTITY_NAME,
            description=TOOL_ENTITY_DESC,
            parameters=TOOL_ENTITY_PARAMS,
        ),
        types.FunctionDeclaration(
            name=TOOL_ALERTS_NAME,
            description=TOOL_ALERTS_DESC,
            parameters=TOOL_ALERTS_PARAMS,
        ),
        types.FunctionDeclaration(
            name=TOOL_CASES_NAME,
            description=TOOL_CASES_DESC,
            parameters=TOOL_CASES_PARAMS,
        ),
        types.FunctionDeclaration(
            name=SEARCH_TOOL_NAME,
            description=SEARCH_TOOL_DESCRIPTION,
            parameters=SEARCH_TOOL_PARAMETERS,
        ),
    ])

    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        tools=[tool_declarations],
    )

    # Build conversation history for multi-turn
    contents: list[types.Content] = [
        types.Content(role="user", parts=[types.Part.from_text(text=question)])
    ]

    executed_queries: list[str] = []
    retrieved_incidents: list[dict] = []
    trace = ToolTrace()

    print(f"[assistant/gemini] Starting query: {question!r}")

    from backend import assistant_quota as quota
    for iteration in range(6):  # same max-round cap as the Groq path
        quota.reserve(user)     # every Gemini request counts against the daily caps (raises when exhausted)
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=contents,
            config=config,
        )

        # Check for function calls in the response
        function_calls = []
        if response.candidates and response.candidates[0].content and response.candidates[0].content.parts:
            for part in response.candidates[0].content.parts:
                if part.function_call:
                    function_calls.append(part.function_call)

        if not function_calls:
            # No tool calls — extract text answer
            answer = ""
            if response.candidates and response.candidates[0].content and response.candidates[0].content.parts:
                answer = "".join(
                    part.text for part in response.candidates[0].content.parts
                    if part.text
                )
            print(f"[assistant/gemini] Final answer after {iteration+1} round(s). Queries: {executed_queries}")
            return finalize_answer(answer, executed_queries, retrieved_incidents, trace)

        # Append the model's response (with function_call parts) to history
        contents.append(response.candidates[0].content)

        # Execute each tool call and build function response parts
        function_response_parts = []
        for fc in function_calls:
            fn_name = fc.name
            args = dict(fc.args) if fc.args else {}

            result_content, query_desc = await _execute_tool(conn, fn_name, args)
            trace.record(fn_name, args, result_content)
            print(f"[assistant/gemini] Tool called: {fn_name}({args}) -> {len(result_content)} bytes")

            if query_desc:
                executed_queries.append(query_desc)
            if fn_name == SEARCH_TOOL_NAME:
                try:
                    retrieved_incidents.extend(json.loads(result_content))
                except Exception:
                    pass

            try:
                parsed_result = json.loads(result_content)
            except Exception:
                parsed_result = result_content

            function_response_parts.append(
                types.Part.from_function_response(
                    name=fn_name,
                    response={"result": parsed_result},
                )
            )

        # Append function responses as a user turn and continue the loop
        contents.append(types.Content(role="user", parts=function_response_parts))

    return finalize_answer("I was unable to converge on an answer after exhausting all tool call rounds.",
                           executed_queries, retrieved_incidents, trace)


async def _ask_groq(conn: Any, question: str, api_key: str) -> dict:
    """
    Calls Groq via AsyncOpenAI for true async/non-blocking execution.

    Model note: llama-3.3-70b-versatile was moved to Groq's
    Enterprise/Contact-Sales tier and returns a 404 model_not_found error
    on self-serve keys. Using openai/gpt-oss-120b instead, which as of
    this writing is on Groq's self-serve Production tier with published
    per-token pricing. If this ALSO starts 404ing, check
    https://console.groq.com/docs/models for the current valid self-serve
    model ID before assuming your key is broken -- Groq's free/self-serve
    lineup has been actively restructured more than once.
    """
    from openai import AsyncOpenAI

    client = AsyncOpenAI(api_key=api_key, base_url="https://api.groq.com/openai/v1")

    tools = [
        {"type": "function", "function": {"name": TOOL_ENTITY_NAME, "description": TOOL_ENTITY_DESC, "parameters": TOOL_ENTITY_PARAMS}},
        {"type": "function", "function": {"name": TOOL_ALERTS_NAME,  "description": TOOL_ALERTS_DESC,  "parameters": TOOL_ALERTS_PARAMS}},
        {"type": "function", "function": {"name": TOOL_CASES_NAME,   "description": TOOL_CASES_DESC,   "parameters": TOOL_CASES_PARAMS}},
        {"type": "function", "function": {"name": SEARCH_TOOL_NAME,  "description": SEARCH_TOOL_DESCRIPTION, "parameters": SEARCH_TOOL_PARAMETERS}},
    ]

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user",   "content": question},
    ]
    executed_queries: list[str] = []
    retrieved_incidents: list[dict] = []
    trace = ToolTrace()

    print(f"[assistant/groq] Starting query: {question!r}")

    for iteration in range(6):  # max 6 tool-call rounds
        response = await client.chat.completions.create(
            model="openai/gpt-oss-120b",
            messages=messages,
            tools=tools,
            tool_choice="auto",
            max_tokens=1024,
        )
        choice = response.choices[0].message

        if not choice.tool_calls:
            # LLM decided it has enough context -- return final answer
            answer = choice.content or ""
            print(f"[assistant/groq] Final answer after {iteration+1} round(s). Queries: {executed_queries}")
            return finalize_answer(answer, executed_queries, retrieved_incidents, trace)

        # Append assistant turn with tool calls
        messages.append({
            "role": "assistant",
            "content": choice.content or None,
            "tool_calls": [
                {
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                }
                for tc in choice.tool_calls
            ],
        })

        # Execute each tool call and append results
        for tool_call in choice.tool_calls:
            fn_name = tool_call.function.name
            try:
                args = json.loads(tool_call.function.arguments)
            except json.JSONDecodeError:
                args = {}

            result_content, query_desc = await _execute_tool(conn, fn_name, args)
            trace.record(fn_name, args, result_content)
            print(f"[assistant/groq] Tool called: {fn_name}({args}) -> {len(result_content)} bytes")

            if query_desc:
                executed_queries.append(query_desc)
            if fn_name == SEARCH_TOOL_NAME:
                try:
                    retrieved_incidents.extend(json.loads(result_content))
                except Exception:
                    pass

            messages.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "name": fn_name,
                "content": result_content,
            })

    return finalize_answer("I was unable to converge on an answer after exhausting all tool call rounds.",
                           executed_queries, retrieved_incidents, trace)


async def _ask_anthropic(conn: Any, question: str, api_key: str) -> dict:
    from anthropic import Anthropic

    client = Anthropic(api_key=api_key)
    tools = [
        {"name": TOOL_ENTITY_NAME, "description": TOOL_ENTITY_DESC, "input_schema": TOOL_ENTITY_PARAMS},
        {"name": TOOL_ALERTS_NAME, "description": TOOL_ALERTS_DESC, "input_schema": TOOL_ALERTS_PARAMS},
        {"name": TOOL_CASES_NAME, "description": TOOL_CASES_DESC, "input_schema": TOOL_CASES_PARAMS},
        {"name": SEARCH_TOOL_NAME, "description": SEARCH_TOOL_DESCRIPTION, "input_schema": SEARCH_TOOL_PARAMETERS},
    ]

    messages = [{"role": "user", "content": question}]
    executed_queries = []
    retrieved_incidents = []
    trace = ToolTrace()

    print(f"[assistant/anthropic] Starting query: {question!r}")

    for iteration in range(5):
        response = client.messages.create(
            model="claude-sonnet-4-6", max_tokens=1024,
            system=SYSTEM_PROMPT,
            tools=tools, messages=messages,
        )
        tool_uses = [b for b in response.content if b.type == "tool_use"]
        if not tool_uses:
            text = "".join(b.text for b in response.content if b.type == "text")
            print(f"[assistant/anthropic] Final answer after {iteration+1} round(s). Queries: {executed_queries}")
            return finalize_answer(text, executed_queries, retrieved_incidents, trace)

        messages.append({"role": "assistant", "content": response.content})
        tool_results = []
        for tool_use in tool_uses:
            result_content, query_desc = await _execute_tool(conn, tool_use.name, tool_use.input)
            trace.record(tool_use.name, tool_use.input, result_content)
            print(f"[assistant/anthropic] Tool called: {tool_use.name}({tool_use.input}) -> {len(result_content)} bytes")
            if query_desc:
                executed_queries.append(query_desc)
            if tool_use.name == SEARCH_TOOL_NAME:
                try:
                    retrieved_incidents.extend(json.loads(result_content))
                except Exception:
                    pass
            tool_results.append({"type": "tool_result", "tool_use_id": tool_use.id, "content": result_content})
        messages.append({"role": "user", "content": tool_results})

    return finalize_answer("Assistant did not converge on an answer.", executed_queries, retrieved_incidents, trace)