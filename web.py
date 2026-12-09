"""Browser chat UI for the Send Outlook Email agent (FastAPI).

Run:  .venv\\Scripts\\python.exe -m uvicorn web:app --port 8000
Open: http://127.0.0.1:8000

Same agent and tools as the terminal app (main.py). Instead of typing "yes" in the terminal, the
email appears in the chat with Send / Cancel buttons. The email is sent only when you click Send:
the tool itself never sends from the web UI, it just stores the email for the buttons.
"""

from __future__ import annotations

import threading
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from langchain_core.messages import AIMessage
from pydantic import BaseModel, Field

import outlook_tool
from config import describe
from main import (MAX_MESSAGE_LENGTH, ask_send_outlook_email, create_send_outlook_email_agent,
                  friendly_error, trim_history)
from outlook_service import send_email, validate

ROOT = Path(__file__).resolve().parent

app = FastAPI(title="Send Outlook Email Agent")
templates = Jinja2Templates(directory=ROOT / "templates")  # absolute path: works from any folder
sessions: dict[str, dict] = {}   # browser tab id -> {"history": [...], "pending": email or None}
lock = threading.Lock()          # one agent call at a time (local, single-user app)
current: dict | None = None      # session whose agent call is running (read by the confirm hook)
_agent = None


def get_agent():
    """Create the agent on the first question, so the page still opens when the API key is missing."""
    global _agent
    if _agent is None:
        _agent = create_send_outlook_email_agent()
    return _agent


def hold_for_buttons(recipient: str, subject: str, body: str) -> str:
    """Confirm hook for the browser: keep the email for the Send / Cancel buttons instead of sending."""
    if current is None:
        return "Not sent: no chat is waiting for this email."
    current["pending"] = {"recipient": recipient.strip(), "subject": subject.strip(), "body": body}
    return ("Not sent yet: the email is shown to the user with Send and Cancel buttons. Tell the user in one "
            "sentence to check it and click Send or Cancel. Do not call send_outlook_email again.")


outlook_tool.confirm_send = hold_for_buttons


def session(session_id: str) -> dict:
    return sessions.setdefault(session_id, {"history": [], "pending": None})


class ChatIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)


class DecisionIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    approve: bool


class ResetIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)


@app.exception_handler(RequestValidationError)
async def readable_validation_error(request: Request, exc: RequestValidationError):
    """Return one plain sentence instead of FastAPI's list of error objects."""
    field = next((str(e["loc"][-1]) for e in exc.errors() if e.get("loc")), "")
    if field == "message":
        too_long = any(e.get("type") == "string_too_long" for e in exc.errors())
        detail = (f"Your message is too long. The limit is {MAX_MESSAGE_LENGTH} characters."
                  if too_long else "Please type a request first.")
    else:
        detail = "The request was not valid. Reload the page and try again."
    return JSONResponse(status_code=422, content={"detail": detail})


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    """Render the chat page (templates/index.html)."""
    return templates.TemplateResponse(request, "index.html", {"max_length": MAX_MESSAGE_LENGTH})


@app.get("/api/info")
def info():
    return {"model": describe()}


@app.post("/api/chat")
def chat(req: ChatIn):
    global current
    message = req.message.strip()
    if not message:
        return {"error": "Please type a request first.", "pending": None}
    s = session(req.session_id)
    with lock:
        current, s["pending"] = s, None   # a new message replaces any email still waiting for a click
        try:
            answer, s["history"] = ask_send_outlook_email(get_agent(), s["history"], message)
        except Exception as e:
            return {"error": friendly_error(e), "pending": None}
        finally:
            current = None
    return {"answer": answer, "pending": s["pending"]}


@app.post("/api/decision")
def decision(req: DecisionIn):
    """Send or cancel the email waiting in this chat. Only this endpoint ever sends from the web UI."""
    s = session(req.session_id)
    with lock:
        email, s["pending"] = s["pending"], None
    if not email:
        return {"ok": False, "result": "There is no email waiting to be sent."}
    if not req.approve:
        result, ok = "Email was not sent.", False
    else:
        problem = validate(**email)
        result = f"Not sent: {problem}" if problem else send_email(**email)
        ok = not result.startswith(("Error", "Not sent"))
    # Record the outcome so follow-ups ("send it again", "what happened?") know about it.
    s["history"] = trim_history(s["history"] + [AIMessage(result)])
    return {"ok": ok, "result": result}


@app.post("/api/reset")
def reset(req: ResetIn):
    sessions.pop(req.session_id, None)
    return {"ok": True}
