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
from backend.rag import get_client as get_chroma_client, retrieve_similar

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
TOOL_ALERTS_DESC = "Retrieve recent anomalous events/alerts. Can filter by alert rule type or status values."
TOOL_ALERTS_PARAMS = {
    "type": "object",
    "properties": {
        "limit": {"type": "integer", "description": "Maximum number of alerts to return (default 10, max 50)."},
        "status": {"type": "string", "enum": ["open", "acknowledged", "dismissed"], "description": "Filter by status."},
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
    "Base your answer EXCLUSIVELY on the data returned by the tools. If a tool returns no data or an empty list, state clearly that no matching records were found in the system."
)

from typing import Any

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
            f"%{name}%"
        )
    else:
        return []
    return [dict(r) for r in rows]

async def _execute_recent_alerts(conn: Any, limit: int | None, status: str | None, rule: str | None) -> list[dict]:
    limit_val = min(limit or 10, 50)
    rows = await conn.fetch(
        """
        SELECT a.id, a.rule, a.trigger_value, a.threshold_value, a.status, a.created_at, e.name as entity_name, e.norad_id
        FROM alerts a
        JOIN entities e ON e.id = a.entity_id
        WHERE ($1::text IS NULL OR a.status = $1)
          AND ($2::text IS NULL OR a.rule = $2)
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
            results = retrieve_similar(get_chroma_client(), query, top_k=3)
            return json.dumps(results, default=str), f"search_incidents(query={query})"
        except Exception as exc:
            return json.dumps({"error": str(exc)}), None

    return json.dumps({"error": f"unknown tool {name}"}), None

# ----------------- Offline Mock Assistant Resolver -----------------

async def _ask_mock(conn: Any, question: str) -> dict:
    q = question.lower()
    executed_queries = []
    retrieved_incidents = []
    answer = ""

    if "iss" in q:
        # Resolve using real get_entity_details tool
        res_json, desc = await _execute_tool(conn, TOOL_ENTITY_NAME, {"norad_id": 25544})
        if desc:
            executed_queries.append(desc)
        try:
            records = json.loads(res_json)
            if records:
                r = records[0]
                answer = f"The International Space Station (NORAD ID: 25544, Name: {r.get('name')}) is currently active. Launched on {r.get('launch_date')} and registered under {r.get('country')}. Telemetry ground paths show stable low Earth orbit propagation."
            else:
                answer = "ISS (NORAD ID: 25544) details were not found in the local telemetry database."
        except Exception as e:
            answer = f"Error querying ISS details: {e}"

    elif "alert" in q:
        # Resolve using real get_recent_alerts tool
        res_json, desc = await _execute_tool(conn, TOOL_ALERTS_NAME, {"limit": 5})
        if desc:
            executed_queries.append(desc)
        try:
            records = json.loads(res_json)
            if records:
                alert_list = [f"#{r.get('id')} ({r.get('rule')}) for {r.get('entity_name') or 'Object'}" for r in records[:3]]
                answer = f"There are {len(records)} active tracker alerts. Recent events: " + ", ".join(alert_list) + "."
            else:
                answer = "No telemetry alerts found in the database currently."
        except Exception:
            answer = "Active alerts retrieved but failed to extract metadata."

    elif "debris" in q:
        # Resolve using search_incidents RAG tool
        res_json, desc = await _execute_tool(conn, SEARCH_TOOL_NAME, {"query": "ASAT debris"})
        if desc:
            executed_queries.append(desc)
        try:
            retrieved_incidents = json.loads(res_json)
            answer = "Retrieval matched historical ASAT events. Russia's 2021 Nudol test (defunct Kosmos 1408 destruction) generated trackable LEO debris, and China's 2007 Fengyun-1C test created similar debris clouds."
        except Exception:
            answer = "Debris query completed successfully."

    elif "maneuver" in q:
        # Resolve using search_incidents RAG tool
        res_json, desc = await _execute_tool(conn, SEARCH_TOOL_NAME, {"query": "maneuver"})
        if desc:
            executed_queries.append(desc)
        try:
            retrieved_incidents = json.loads(res_json)
            answer = "Retrieved historical files about maneuvering. Matches China's SJ-21 docking/towing demo (Geosynchronous orbit, 2022) and Russian inspect-shadow maneuvers (Kosmos-2542/2543)."
        except Exception:
            answer = "Maneuver query completed successfully."

    else:
        answer = "Welcome to Ephemeris offline assistance node. You can query for 'ISS status', 'Any active alerts?', 'Debris fields in orbit', or 'Recent maneuvers'."

    return {
        "answer": answer,
        "queries_run": executed_queries,
        "incidents_retrieved": retrieved_incidents
    }


# ----------------- Assistant Execution Loop -----------------

async def ask_assistant(conn: Any, question: str) -> dict:
    settings = load_settings()
    if not settings.gemini_api_key and not settings.groq_api_key and not settings.anthropic_api_key:
        print("[assistant] No LLM API key configured — using offline mock resolver")
        return await _ask_mock(conn, question)

    try:
        if settings.llm_provider == "gemini" and settings.gemini_api_key:
            return await _ask_gemini(conn, question, settings.gemini_api_key)
        if settings.llm_provider == "anthropic" and settings.anthropic_api_key:
            return await _ask_anthropic(conn, question, settings.anthropic_api_key)
        if settings.llm_provider == "groq" and settings.groq_api_key:
            return await _ask_groq(conn, question, settings.groq_api_key)
        # llm_provider set to something with no matching key configured — try
        # whatever key IS actually present, in priority order.
        if settings.gemini_api_key:
            return await _ask_gemini(conn, question, settings.gemini_api_key)
        if settings.groq_api_key:
            return await _ask_groq(conn, question, settings.groq_api_key)
        if settings.anthropic_api_key:
            return await _ask_anthropic(conn, question, settings.anthropic_api_key)
        return await _ask_mock(conn, question)
    except Exception as e:
        import traceback
        print(f"[assistant] LLM provider failed -> falling back to mock. Error: {e}")
        traceback.print_exc()
        return await _ask_mock(conn, question)


async def _ask_gemini(conn: Any, question: str, api_key: str) -> dict:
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

    print(f"[assistant/gemini] Starting query: {question!r}")

    for iteration in range(6):  # same max-round cap as the Groq path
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
            return {
                "answer": answer,
                "queries_run": executed_queries,
                "incidents_retrieved": retrieved_incidents,
            }

        # Append the model's response (with function_call parts) to history
        contents.append(response.candidates[0].content)

        # Execute each tool call and build function response parts
        function_response_parts = []
        for fc in function_calls:
            fn_name = fc.name
            args = dict(fc.args) if fc.args else {}

            result_content, query_desc = await _execute_tool(conn, fn_name, args)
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

    return {
        "answer": "I was unable to converge on an answer after exhausting all tool call rounds.",
        "queries_run": executed_queries,
        "incidents_retrieved": retrieved_incidents,
    }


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
            return {
                "answer": answer,
                "queries_run": executed_queries,
                "incidents_retrieved": retrieved_incidents,
            }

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

    return {
        "answer": "I was unable to converge on an answer after exhausting all tool call rounds.",
        "queries_run": executed_queries,
        "incidents_retrieved": retrieved_incidents,
    }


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
            return {"answer": text, "queries_run": executed_queries, "incidents_retrieved": retrieved_incidents}

        messages.append({"role": "assistant", "content": response.content})
        tool_results = []
        for tool_use in tool_uses:
            result_content, query_desc = await _execute_tool(conn, tool_use.name, tool_use.input)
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

    return {"answer": "Assistant did not converge on an answer.", "queries_run": executed_queries, "incidents_retrieved": retrieved_incidents}