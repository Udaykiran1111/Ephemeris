from fastapi import APIRouter, Depends
from pydantic import BaseModel
from backend.db import get_pool
from backend.auth import get_current_user
from backend.audit import log_action
from backend.assistant import ask_assistant

router = APIRouter(prefix="/assistant", tags=["assistant"])


class AskRequest(BaseModel):
    question: str


class AskResponse(BaseModel):
    answer: str
    queries_run: list[str]
    incidents_retrieved: list[dict]
    # Step 5: False when the answer is 'Not found' / no record was consulted
    grounded: bool = False
    sources: list[str] = []
    # Which path answered (gemini / offline) and why, with today's cap counters (backend.assistant_quota).
    assistant_quota: dict | None = None


@router.post("/ask", response_model=AskResponse)
async def ask(body: AskRequest, user: dict = Depends(get_current_user)):
    pool = get_pool()
    async with pool.acquire() as conn:
        result = await ask_assistant(conn, body.question, user=user["username"])

    await log_action(user["username"], "query", "assistant", None, {
        "question": body.question,
        "queries_run": result["queries_run"],
    })
    return result
