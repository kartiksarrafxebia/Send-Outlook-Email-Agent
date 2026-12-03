"""Browser chat UI for the Send Outlook Email agent (FastAPI).

Run:  .venv\\Scripts\\python.exe -m uvicorn web:app --port 8000
Open: http://127.0.0.1:8000

Same agent and tool as the terminal app (main.py). Instead of typing "yes" in the terminal, the
email preview appears in the chat with Send / Cancel buttons. The email is sent only when you
click Send: the tool itself never sends from the web UI, it just stores the email for the buttons.
"""

from __future__ import annotations

import threading
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from langchain_core.messages import AIMessage, HumanMessage
from pydantic import BaseModel, Field

import outlook_tool
from config import describe
from main import MAX_HISTORY, ask_send_outlook_email, create_send_outlook_email_agent, friendly_error
from outlook_service import send_email, validate

ROOT = Path(__file__).resolve().parent
FIELDS = ("recipient", "subject", "body")   # must match validate() / send_email() argument names
WAITING = ("Waiting for the user: the email preview is now shown in the chat with Send and Cancel "
           "buttons. Nothing has been sent yet. Tell the user to review it and click Send to send the "
           "email, or tell you what to change.")

app = FastAPI(title="Send Outlook Email Agent")
templates = Jinja2Templates(directory=ROOT / "templates")  # absolute path: works from any folder
agent = create_send_outlook_email_agent()
sessions: dict[str, dict] = {}   # browser tab id -> {"history": [...], "pending": email or None}
lock = threading.Lock()          # one agent call at a time (local, single-user app)
current: dict | None = None      # session whose agent call is running (read by the confirm hook)


def hold_for_buttons(recipients, subject, body):
    """confirm_send hook for the web UI: remember the email; the user decides with the buttons."""
    if current is None:
        return False
    current["pending"] = dict(zip(FIELDS, (recipients, subject, body)))
    return WAITING


outlook_tool.confirm_send = hold_for_buttons


def session(session_id: str) -> dict:
    return sessions.setdefault(session_id, {"history": [], "pending": None})


class ChatIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=4000)


class DecisionIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    approve: bool


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    """Render the chat page (templates/index.html)."""
    return templates.TemplateResponse(request, "index.html")


@app.get("/api/info")
def info():
    return {"model": describe()}


@app.post("/api/chat")
def chat(req: ChatIn):
    global current
    s = session(req.session_id)
    with lock:
        current, s["pending"] = s, None   # a new message replaces any email still waiting for a click
        try:
            answer, s["history"] = ask_send_outlook_email(agent, s["history"], req.message.strip())
        except Exception as e:
            return {"error": friendly_error(e), "pending": None}
        finally:
            current = None
    return {"answer": answer, "pending": s["pending"]}


@app.post("/api/decision")
def decision(req: DecisionIn):
    s = session(req.session_id)
    email = s["pending"]
    if not email:
        raise HTTPException(409, "There is no email waiting for confirmation.")
    s["pending"] = None
    if req.approve:
        problem = validate(**email)
        result = f"Not sent: {problem}" if problem else send_email(**email)
        note = "[Clicked Send]"
    else:
        result, note = "Email was not sent (cancelled by the user).", "[Clicked Cancel]"
    # Tell the agent what happened, so "send it again" or "make it shorter" makes sense next turn.
    s["history"] = (s["history"] + [HumanMessage(note), AIMessage(result)])[-MAX_HISTORY:]
    return {"result": result, "ok": req.approve and not result.startswith(("Error", "Not"))}


class ResetIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)


@app.post("/api/reset")
def reset(req: ResetIn):
    sessions.pop(req.session_id, None)
    return {"ok": True}
