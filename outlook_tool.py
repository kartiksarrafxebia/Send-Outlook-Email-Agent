from typing import Callable, Optional

from langchain_core.tools import tool

from outlook_service import send_email, validate

# Set by main.py: shows the email and returns True only if the user typed "yes".
# Sending is gated here, in code - not only by the model following its prompt.
confirm_send: Optional[Callable[[str, str, str], bool]] = None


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
    if confirm_send is None or not confirm_send(recipient, subject, body):
        return "Not sent: the user did not confirm. Email was not sent."
    return send_email(recipient=recipient, subject=subject, body=body)
