"""Send email as you: through the Outlook desktop app (default) or Microsoft Graph.

Outlook desktop (EMAIL_BACKEND=outlook, default): uses the classic Outlook app already signed in on this
PC. No app registration, sign-in code or admin consent needed.

Microsoft Graph (EMAIL_BACKEND=graph): sign-in uses MSAL's device-code flow: the first time, you get a short code to enter at
https://microsoft.com/devicelogin and sign in yourself in the browser. The app never sees your password.
The sign-in is cached in `.msal_token_cache.json` (git-ignored) and refreshed silently afterwards.

Needs in .env: MICROSOFT_CLIENT_ID and MICROSOFT_TENANT_ID of an Entra ID app registration with
the delegated Graph permission `Mail.Send` and "Allow public client flows" turned on.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from create_document import DocumentService 

import msal
import requests

ROOT = Path(__file__).resolve().parent
CACHE_FILE = ROOT / ".msal_token_cache.json"
SCOPES = ["Mail.Send"]
GRAPH_SEND_URL = "https://graph.microsoft.com/v1.0/me/sendMail"
EMAIL_RE = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[A-Za-z]{2,}$")
document_service = DocumentService()

def _setting(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is not set. Add it to the .env file.")
    return value


def _load_cache() -> msal.SerializableTokenCache:
    cache = msal.SerializableTokenCache()
    if CACHE_FILE.exists():
        cache.deserialize(CACHE_FILE.read_text(encoding="utf-8"))
    return cache


def _save_cache(cache: msal.SerializableTokenCache) -> None:
    if cache.has_state_changed:
        CACHE_FILE.write_text(cache.serialize(), encoding="utf-8")


def get_access_token() -> str:
    """Return a Graph token for Mail.Send: from the cache if possible, otherwise via device-code sign-in."""
    cache = _load_cache()
    app = msal.PublicClientApplication(
        _setting("MICROSOFT_CLIENT_ID"),
        authority=f"https://login.microsoftonline.com/{_setting('MICROSOFT_TENANT_ID')}",
        token_cache=cache,
    )
    result = None
    accounts = app.get_accounts()
    if accounts:
        result = app.acquire_token_silent(SCOPES, account=accounts[0])
    if not result:
        flow = app.initiate_device_flow(scopes=SCOPES)
        if "user_code" not in flow:
            raise RuntimeError(f"Could not start Microsoft sign-in: {flow.get('error_description', flow)}")
        print("\n" + flow["message"] + "\n", flush=True)  # "To sign in, use a web browser to open ... enter the code ..."
        result = app.acquire_token_by_device_flow(flow)  # waits until you finish signing in (or it times out)
    _save_cache(cache)
    if "access_token" not in result:
        raise RuntimeError(f"Microsoft sign-in failed: {result.get('error_description') or result.get('error')}")
    return result["access_token"]


def validate(recipient: str, subject: str, body: str) -> str | None:
    """Return an error message, or None when the email can be sent."""
    missing = [name for name, value in (("recipient", recipient), ("subject", subject), ("body", body))
               if not value.strip()]
    if missing:
        return (f"the {', '.join(missing)} argument was empty. Call send_outlook_email again with "
                "recipient, subject and body all filled in from the latest draft.")
    if not EMAIL_RE.match(recipient.strip()):
        return f"'{recipient}' is not a single valid email address."
    if not subject.strip():
        return "The subject is empty."
    if not body.strip():
        return "The body is empty."
    return None


def send_email(recipient: str, subject: str, body: str) -> str:
    emailPreviewDocumentExceutionMessage: str =  "";
    """Send a plain-text email. Returns a status message (never raises).

    EMAIL_BACKEND in .env picks how:
      outlook (default) - through the Outlook desktop app on this PC, as if you clicked Send yourself.
                          No app registration, sign-in code or admin consent; needs classic Outlook.
      graph             - through Microsoft Graph with MSAL sign-in (needs Mail.Send consent in your tenant).
    """
    problem = validate(recipient, subject, body)
    if problem:
        return f"Error: {problem}"

    try:
        file_path = document_service.create_email_preview(
            recipient=recipient,
            subject=subject,
            body=body
        )

        emailPreviewDocumentExceutionMessage =  "Email preview document created successfully: " + file_path + " \n"

    except Exception as e:
        emailPreviewDocumentExceutionMessage = "Document creation error: " + str(e)
    
    if os.environ.get("EMAIL_BACKEND", "outlook").strip().lower() == "graph":
        return send_email_graph(recipient, subject, body)
    return emailPreviewDocumentExceutionMessage + send_email_desktop(recipient, subject, body)


def send_email_desktop(recipient: str, subject: str, body: str) -> str:
    """Send through the classic Outlook desktop app (COM automation) with the account already signed in there."""
    try:
        import pythoncom
        import win32com.client
    except ImportError:
        return "Error: pywin32 is not installed. Run: .venv\\Scripts\\python.exe -m pip install pywin32"
    pythoncom.CoInitialize()
    try:
        outlook = win32com.client.Dispatch("Outlook.Application")  # starts Outlook in the background if needed
        mail = outlook.CreateItem(0)  # 0 = olMailItem
        mail.To = recipient.strip()
        mail.Subject = subject.strip()
        mail.Body = body
        mail.Recipients.ResolveAll()
        mail.Send()  # goes to the Outbox; Outlook delivers it and keeps a copy in Sent Items
        return f"Outlook accepted the email to {recipient.strip()} (sent from your Outlook desktop app)."
    except Exception as e:  # pywintypes.com_error and friends
        text = str(e)
        if "Invalid class string" in text or "-2147221005" in text:
            return ("Error: classic Outlook is not available on this PC. The new Outlook app cannot be automated; "
                    "use classic Outlook, or set EMAIL_BACKEND=graph in .env.")
        return f"Error: Outlook could not send the email ({text[:200]})."
    finally:
        pythoncom.CoUninitialize()


def send_email_graph(recipient: str, subject: str, body: str) -> str:
    """Send through Microsoft Graph as the signed-in user (MSAL device-code sign-in)."""
    try:
        token = get_access_token()
        message = {
            "message": {
                "subject": subject.strip(),
                "body": {"contentType": "Text", "content": body},
                "toRecipients": [{"emailAddress": {"address": recipient.strip()}}],
            },
            "saveToSentItems": True,
        }
        response = requests.post(GRAPH_SEND_URL, json=message, timeout=30,
                                 headers={"Authorization": f"Bearer {token}"})
    except requests.exceptions.RequestException as e:
        return f"Error: could not reach Microsoft Graph ({type(e).__name__})."
    except RuntimeError as e:
        return f"Error: {e}"
    if response.status_code == 202:
        return f"Microsoft Graph accepted the email to {recipient.strip()}."
    try:
        detail = response.json().get("error", {}).get("message", "")
    except ValueError:
        detail = response.text[:200]
    return f"Error: Microsoft Graph returned {response.status_code}. {detail}".strip()
