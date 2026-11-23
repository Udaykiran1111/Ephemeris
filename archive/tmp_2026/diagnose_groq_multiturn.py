"""
Diagnostic script for Groq multi-turn tool-calling failure.
Prints exact request payload, response payload, and raw failed_generation exception details.
"""
import asyncio
import asyncpg
import json
import traceback
from openai import AsyncOpenAI
from backend.config import load_settings
from backend.assistant import (
    TOOL_ENTITY_NAME, TOOL_ENTITY_DESC, TOOL_ENTITY_PARAMS,
    TOOL_ALERTS_NAME, TOOL_ALERTS_DESC, TOOL_ALERTS_PARAMS,
    TOOL_CASES_NAME, TOOL_CASES_DESC, TOOL_CASES_PARAMS,
    SEARCH_TOOL_NAME, SEARCH_TOOL_DESCRIPTION, SEARCH_TOOL_PARAMETERS,
    _execute_tool
)

DB = "postgresql://ephemeris:ephemeris@127.0.0.1:5435/ephemeris"

async def main():
    conn = await asyncpg.connect(DB)
    settings = load_settings()
    client = AsyncOpenAI(api_key=settings.groq_api_key, base_url="https://api.groq.com/openai/v1")

    tools = [
        {"type": "function", "function": {"name": TOOL_ENTITY_NAME, "description": TOOL_ENTITY_DESC, "parameters": TOOL_ENTITY_PARAMS}},
        {"type": "function", "function": {"name": TOOL_ALERTS_NAME,  "description": TOOL_ALERTS_DESC,  "parameters": TOOL_ALERTS_PARAMS}},
        {"type": "function", "function": {"name": TOOL_CASES_NAME,   "description": TOOL_CASES_DESC,   "parameters": TOOL_CASES_PARAMS}},
        {"type": "function", "function": {"name": SEARCH_TOOL_NAME,  "description": SEARCH_TOOL_DESCRIPTION, "parameters": SEARCH_TOOL_PARAMETERS}},
    ]

    system_prompt = (
        "You are the Ephemeris orbital intelligence analyst assistant. "
        "Use the provided tools to retrieve verified, real orbital data and historical incident records. "
        "Always call at least one tool before answering so your response is grounded in real data. "
        "Be concise, specific, and reference NORAD IDs and alert IDs where relevant."
    )
    
    question = "Investigate KUIPER-00502 and IMAGE. Determine what happened, reconstruct the relevant timeline, identify the associated alerts and case, retrieve relevant historical context, and state what can and cannot be concluded about causality, collision risk, and intent."

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user",   "content": question},
    ]

    print("=== TURN 1: Sending request to Groq ===")
    try:
        response = await client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=messages,
            tools=tools,
            tool_choice="auto",
            max_tokens=1024,
        )
        choice = response.choices[0].message
        print(f"Turn 1 choice content: {choice.content!r}")
        print(f"Turn 1 tool calls: {choice.tool_calls}")

        if choice.tool_calls:
            # Append assistant message
            assistant_msg = {
                "role": "assistant",
                "content": choice.content or None, # test None vs empty string
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                    }
                    for tc in choice.tool_calls
                ],
            }
            messages.append(assistant_msg)

            # Execute tool calls and append results
            for tc in choice.tool_calls:
                fn_name = tc.function.name
                args = json.loads(tc.function.arguments) if tc.function.arguments else {}
                res_content, desc = await _execute_tool(conn, fn_name, args)
                print(f"Executed tool {fn_name}({args}) -> {len(res_content)} bytes")
                
                tool_msg = {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "name": fn_name,
                    "content": res_content,
                }
                messages.append(tool_msg)

            print("\n=== TURN 2: Sending messages payload to Groq ===")
            print("Payload messages:")
            print(json.dumps(messages, indent=2, default=str))

            response2 = await client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=messages,
                tools=tools,
                tool_choice="auto",
                max_tokens=1024,
            )
            choice2 = response2.choices[0].message
            print(f"\nTurn 2 choice content: {choice2.content!r}")
            print(f"Turn 2 tool calls: {choice2.tool_calls}")

    except Exception as exc:
        print(f"\n>>> EXCEPTION CAUGHT: {exc.__class__.__name__}: {exc}")
        if hasattr(exc, "response"):
            try:
                print("Response JSON:", exc.response.json())
            except Exception:
                pass
        traceback.print_exc()

    await conn.close()

if __name__ == "__main__":
    asyncio.run(main())
