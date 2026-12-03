from typing import Callable, Optional, Union

from langchain_core.tools import tool

from outlook_service import send_email, validate

# Set by main.py (terminal): shows the email and returns True only if the user typed "yes".
# Set by web.py (browser): stores the email for the Send/Cancel buttons and returns a message string,
# so the tool itself never sends from the web UI.
# Sending is gated here, in code - not only by the model following its prompt.
confirm_send: Optional[Callable[[str, str, str], Union[bool, str]]] = None


@tool
def send_outlook_email(
    recipient: str = "",
    subject: str = "",
    body: str = "",
) -> str:
    """
    Send an email from the user's own Outlook account.
    The app shows the user the exact email and asks for a yes/no confirmation before anything is sent.

    Args:
        recipient: One recipient email address, exactly as the user gave it.
        subject: Email subject.
        body: Complete email body (plain text).

    Returns:
        Sending status, or a message that the user cancelled.
    """
    problem = validate(recipient, subject, body)
    if problem:
        return f"Not sent: {problem}"
    decision = confirm_send(recipient, subject, body) if confirm_send else False
    if isinstance(decision, str):  # web UI: preview shown with Send/Cancel buttons; web.py sends on click
        return decision
    if decision is not True:
        return "Not sent: the user did not confirm. Email was not sent."
    return send_email(recipient=recipient, subject=subject, body=body)
