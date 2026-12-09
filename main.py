import re

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table
from rich.text import Text

import outlook_tool
from config import describe, get_llm
from outlook_tool import save_email_draft, send_outlook_email
from prompts import SYSTEM_PROMPT

console = Console()
MAX_HISTORY = 20  # messages kept between turns, so "yes" or "make it shorter" refers to the last draft
MAX_MESSAGE_LENGTH = 4000  # same limit as the browser text box
status = None     # the "Working..." spinner, paused while asking for confirmation


def create_send_outlook_email_agent():

    llm = get_llm()

    tools = [
        send_outlook_email,
        save_email_draft,
    ]

    agent = create_agent(
        model=llm,
        tools=tools,
        system_prompt=SYSTEM_PROMPT
    )

    return agent


def ask_send_outlook_email(agent, history, question):
    """Send the question with the conversation so far; returns (answer, updated history)."""

    messages = history + [HumanMessage(question)]
    for attempt in (1, 2, 3):
        try:
            response = agent.invoke({"messages": messages if attempt < 3 else messages + [SEND_REMINDER]})
        except Exception as e:
            # Free models sometimes send a malformed tool call, which Groq rejects outright: try once more.
            if attempt == 1 and "tool call validation failed" in str(e):
                continue
            raise
        answer = response["messages"][-1].content
        if claims_sent_without_tool(answer, response["messages"][len(messages):]):
            if attempt < 3:
                continue          # ask again, the last time with an explicit reminder
            answer = NOT_SENT_REPLY
        return answer, trim_history(messages + [AIMessage(answer)])


SENT_CLAIM = re.compile(r"\b(accepted|has been sent|was sent|sent successfully|is on its way)\b", re.I)
SEND_REMINDER = HumanMessage("Reminder: you have not called send_outlook_email in this turn, so nothing was sent. "
                             "To send, call send_outlook_email now with the latest recipient, subject and body.")
NOT_SENT_REPLY = "Nothing has been sent yet. Say \"send it\" again to see the email and confirm it."


def claims_sent_without_tool(answer: str, new_messages) -> bool:
    """True when the answer says the email was sent/accepted but send_outlook_email wasn't called this turn.
    The model sometimes copies the success wording from the prompt instead of calling the tool."""
    if not SENT_CLAIM.search(answer or "") or re.search(r"\bnot\s+(been\s+)?sent\b", answer, re.I):
        return False
    return not any(isinstance(m, ToolMessage) and m.name == "send_outlook_email" for m in new_messages)


def trim_history(messages):
    """Keep the user's messages and the agent's final answers only (tool calls and results stay out),
    at most MAX_HISTORY, always starting with a user message so a question is never cut from its answer."""
    kept = [m for m in messages if isinstance(m, HumanMessage)
            or (isinstance(m, AIMessage) and m.content and not m.tool_calls)][-MAX_HISTORY:]
    while kept and not isinstance(kept[0], HumanMessage):
        kept.pop(0)
    return kept


def confirm_in_terminal(recipient, subject, body):
    """Show the exact email and send only on an explicit 'yes'."""

    if status:
        status.stop()
    preview = Table.grid(padding=(0, 2))
    preview.add_column(style="bold")
    preview.add_column()
    preview.add_row("To", recipient)
    preview.add_row("Subject", subject)
    preview.add_row("Body", body)
    console.print(Panel(preview, title="[bold yellow]Email preview[/]", title_align="left",
                        border_style="yellow", padding=(0, 1)))
    try:
        answer = Prompt.ask("[bold yellow]Send this email?[/] (yes/no)", default="no")
    except (EOFError, KeyboardInterrupt):
        answer = "no"
    approved = answer.strip().lower() in ("yes", "y")
    console.print("[green]Sending...[/]" if approved else "[red]Email not sent.[/]")
    if status:
        status.start()
    return approved


def friendly_error(e: Exception) -> str:
    msg = str(e)
    if "tokens per day" in msg or "(TPD)" in msg:
        return ("Today's free token limit for this model is used up.\n"
                "Switch model for this window:  set MODEL=openai/gpt-oss-20b")
    if "429" in msg or "rate limit" in msg.lower():
        return "Too many requests this minute. Wait a few seconds and ask again."
    if "timed out" in msg.lower() or "timeout" in msg.lower():
        return "The model didn't answer in time. Please ask again."
    if "401" in msg or "invalid api key" in msg.lower():
        return "The API key was rejected. Check GROQ_API_KEY in .env."
    return msg[:300]


def main():
    global status

    try:
        agent = create_send_outlook_email_agent()
    except Exception as e:   # e.g. the API key is missing
        console.print(Panel(str(e), title="[bold red]Cannot start[/]", title_align="left",
                            border_style="red", padding=(0, 1)))
        return
    outlook_tool.confirm_send = confirm_in_terminal
    history = []

    console.print(Panel(
        Text.assemble(("SEND OUTLOOK EMAIL AGENT\n", "bold cyan"),
                      (f"Model: {describe()}\n", "dim"),
                      ("Try: Draft an email to someone@example.com about tomorrow's meeting\n", "dim"),
                      ("Nothing is sent until you type yes at the preview  ·  Type exit to quit", "dim")),
        border_style="cyan", expand=False, padding=(1, 4)))

    while True:

        try:
            question = Prompt.ask("\n[bold green]You[/]").strip().lstrip("﻿")  # PowerShell pipes may add a BOM
        except (EOFError, KeyboardInterrupt):  # Ctrl+C / Ctrl+Z or end of piped input
            console.print("\n[cyan]Goodbye![/]")
            break

        if question.lower() in ["exit", "quit"]:
            console.print("[cyan]Goodbye![/]")
            break

        if not question:
            console.print("[yellow]Please type a request first.[/]")
            continue

        if len(question) > MAX_MESSAGE_LENGTH:
            console.print(f"[yellow]Your message is too long ({len(question)} characters). "
                          f"The limit is {MAX_MESSAGE_LENGTH}.[/]")
            continue

        try:
            with console.status("[cyan]Working...[/]", spinner="dots") as status:
                answer, history = ask_send_outlook_email(agent, history, question)
            status = None
            console.print(Panel(Markdown(answer.strip()), title="[bold cyan]Outlook Email Agent[/]",
                                title_align="left", border_style="cyan", padding=(0, 1)))

        except Exception as e:
            status = None
            console.print(Panel(friendly_error(e), title="[bold red]Error[/]", title_align="left",
                                border_style="red", padding=(0, 1)))


if __name__ == "__main__":
    main()
