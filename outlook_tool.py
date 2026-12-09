from typing import Callable, Optional, Union

from langchain_core.tools import tool

from create_document import DocumentService
from outlook_service import EMAIL_RE, send_email, validate

# Set by main.py (terminal): shows the email and returns True only if the user typed "yes".
# Set by web.py (browser): stores the email for the Send/Cancel buttons and returns a message string,
# so the tool itself never sends from the web UI.
# Sending is gated here, in code - not only by the model following its prompt. With no hook set,
# nothing is sent.
confirm_send: Optional[Callable[[str, str, str], Union[bool, str]]] = None

document_service = DocumentService()


@tool
def send_outlook_email(
    recipient: str = "",
    subject: str = "",
    body: str = "",
) -> str:
    """
    Send an email from the user's own Outlook account.
    The app shows the user the exact email and asks them to confirm before anything is sent.

    Args:
        recipient: One recipient email address, exactly as the user gave it.
        subject: Email subject.
        body: Complete email body (plain text).

    Returns:
        Sending status, a message that the email is waiting for the user's confirmation,
        or a message that the user cancelled.
    """
    problem = validate(recipient, subject, body)
    if problem:
        return f"Not sent: {problem}"

    if confirm_send is None:
        return "Not sent: this app has no way to ask the user for confirmation."
    decision = confirm_send(recipient, subject, body)
    if isinstance(decision, str):   # web UI: waiting for the Send / Cancel buttons
        return decision
    if not decision:
        return "Not sent: the user cancelled."
    return send_email(recipient=recipient, subject=subject, body=body)


@tool
def save_email_draft(
    recipient: str = "",
    subject: str = "",
    body: str = "",
) -> str:
    """
    Save an email draft as a Word document in the project's drafts folder. Never sends anything.
    Use it when the user asks to save, keep or export the draft.

    Args:
        recipient: Recipient email address, or empty if the user has not given one yet.
        subject: Email subject.
        body: Complete email body (plain text).

    Returns:
        The saved file's path, or why it could not be saved.
    """
    if not subject.strip() or not body.strip():
        return "Not saved: the subject and body must both be filled in from the latest draft."
    if recipient.strip() and not EMAIL_RE.match(recipient.strip()):
        return f"Not saved: '{recipient}' is not a single valid email address."
    try:
        path = document_service.save_draft(recipient.strip(), subject.strip(), body)
    except Exception as e:
        return f"Not saved: {e}"
    return f"Draft saved to {path} (not sent)."
