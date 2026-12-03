# Send Outlook Email AI Agent

A LangChain agent that drafts and sends emails from your own Outlook account using plain-language requests, such as *"Draft an email to priya@example.com about moving tomorrow's meeting to 3 pm"*. The model writes the draft. You review it, ask for changes if you want, and nothing is sent until you type **yes** at the preview.

## How it works

```
Your request ──► agent (LangChain create_agent, Groq model)
                    │  drafts To / Subject / Body, revises on request
                    ▼
                 send_outlook_email tool
                    │  1. validates the fields (one valid address, subject, body)
                    │  2. shows the exact email in a yellow preview panel
                    │  3. sends only if you type "yes"
                    ▼
       EMAIL_BACKEND=outlook (default)        EMAIL_BACKEND=graph
       classic Outlook desktop app            Microsoft Graph /me/sendMail
       (pywin32 COM)                          (MSAL device-code sign-in)
```

| Part | Technology |
|---|---|
| Agent | LangChain 1.x `create_agent` (LangGraph underneath), keeps the last 20 messages so "make it shorter" or "yes" refers to the latest draft |
| LLM | Groq (default), OpenRouter, Hugging Face or Ollama, all OpenAI-compatible |
| Sending | Classic Outlook desktop app (default) or Microsoft Graph |
| Terminal output | `rich` (panels, Markdown, spinner, preview) |

## Safety: you always confirm

The confirmation is enforced **in code**, not just by the prompt. `send_outlook_email` in `outlook_tool.py` calls `confirm_in_terminal` (in `main.py`), which shows the exact recipient, subject and body. The email is sent only if you answer `yes` or `y`. Anything else (including Enter, Ctrl+C) cancels it.

Other rules:

- Exactly one recipient per email. The address must look valid, and the agent is told never to invent addresses.
- Drafting and sending are separate. Asking for a draft never sends it.
- A success message means Outlook or Graph **accepted** the email. It doesn't guarantee inbox delivery.
- Plain-text bodies only. No attachments, CC or BCC.

## Sending options (`EMAIL_BACKEND`)

### `outlook` (default): Outlook desktop app

- Sends through the **classic** Outlook app already signed in on this PC, as if you clicked Send yourself. The email goes to the Outbox and a copy is kept in Sent Items.
- No app registration, sign-in code or admin consent is needed.
- It needs Windows, classic Outlook and `pywin32`. The **new** Outlook app can't be automated. If you only have that, you'll see "classic Outlook is not available on this PC".

### `graph`: Microsoft Graph API

- Sends through `https://graph.microsoft.com/v1.0/me/sendMail` as the signed-in user, with the delegated permission `Mail.Send`.
- **First send:** the terminal shows a short code. Open https://microsoft.com/devicelogin, enter the code and sign in yourself. The app never sees your password.
- The sign-in is cached in `.msal_token_cache.json` (git-ignored) and refreshed silently after that. Delete the file to sign out.
- It needs an Entra ID app registration with:
  - **Allow public client flows** = Yes (under Authentication).
  - API permission **Microsoft Graph → Delegated → Mail.Send**.
- **Work accounts (for example Xebia):** your organisation may require **admin approval** for `Mail.Send` ("Approval required" screen). Until IT approves the app, use `EMAIL_BACKEND=outlook`.
- **Personal Outlook.com accounts:** no admin approval is needed. Register the app with *"Personal Microsoft accounts only"* and set `MICROSOFT_TENANT_ID=consumers`.

`.env` for Graph:

```
EMAIL_BACKEND=graph
MICROSOFT_CLIENT_ID=<Application (client) ID>
MICROSOFT_TENANT_ID=<your tenant ID, or consumers for a personal account>
```

## Setup (once, in cmd)

```cmd
cd /d "C:\Users\KartikSarraf\python-projects\send outlook email"
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -r requirements.txt
copy .env.example .env
notepad .env
```

In `.env`, set `GROQ_API_KEY` (free key from console.groq.com) and optionally `MODEL`. Leave `EMAIL_BACKEND` unset to use the Outlook desktop app. The folder name contains spaces, so keep the quotes in `cd`.

Use Python 3.11–3.13. Python 3.15 on this laptop has a broken pip, so don't create the venv with it.

## Run

```cmd
cd /d "C:\Users\KartikSarraf\python-projects\send outlook email"
.venv\Scripts\python.exe main.py
```

Example conversation:

1. `Draft an email to someone@example.com about tomorrow's meeting being moved to 3 pm`
2. `Make it more formal and shorter`
3. `Send it` → check the yellow preview → type `yes`

Type `exit` to quit.

**Tip:** send your first test email to yourself.

## Models and limits

Default: Groq `qwen/qwen3.8-27b`. Also good: `openai/gpt-oss-20b`, `openai/gpt-oss-120b`. Set `MODEL=` in `.env`, or run `set MODEL=openai/gpt-oss-20b` in cmd for one session.

Groq's free tier allows 200,000 tokens per day **per model**, shared with everything else that uses the same key (your other agents too). If you see "Today's free token limit for this model is used up", switch model or wait. The agent paces its requests and retries once if a model sends a malformed tool call.

## Settings (`.env`)

| Setting | Default | Purpose |
|---|---|---|
| `PROVIDER` | groq | `groq`, `openrouter`, `huggingface` or `ollama` |
| `MODEL` | provider default | Model id |
| `GROQ_API_KEY` / `OPENROUTER_API_KEY` / `HF_TOKEN` | | Key for your provider |
| `REQUESTS_PER_MINUTE` | 12 on Groq | Request pacing |
| `MAX_OUTPUT_TOKENS` | 900 (Qwen on Groq), 3000 (gpt-oss) | Answer length cap |
| `REASONING_EFFORT` | medium (gpt-oss) | `low` is faster |
| `EMAIL_BACKEND` | outlook | `outlook` (desktop app) or `graph` (Microsoft Graph) |
| `MICROSOFT_CLIENT_ID` | | Graph only: app registration's client ID |
| `MICROSOFT_TENANT_ID` | | Graph only: tenant ID, or `consumers` for personal accounts |

For Ollama, also run `uv pip install --python .venv\Scripts\python.exe langchain-ollama`.

## Troubleshooting

| Message | What to do |
|---|---|
| `classic Outlook is not available on this PC` | Switch to classic Outlook (toggle in the new Outlook app) or use `EMAIL_BACKEND=graph` |
| "Approval required" in the browser (Graph) | Your organisation needs an admin to approve `Mail.Send`. Click **Request approval**, or use the `outlook` backend meanwhile |
| `MICROSOFT_CLIENT_ID is not set` | Add the Graph settings to `.env`, or remove `EMAIL_BACKEND=graph` |
| `Microsoft Graph returned 401/403` | Delete `.msal_token_cache.json` and sign in again. Check that `Mail.Send` is granted |
| `Not sent: ... is not a single valid email address` | Give exactly one full address, such as `name@example.com` |
| `The API key was rejected` | Check `GROQ_API_KEY` in `.env` |

## Files

| File | Purpose |
|---|---|
| `main.py` | Interactive loop, conversation history, email preview and yes/no confirmation, friendly errors |
| `outlook_tool.py` | `send_outlook_email` tool: validates, asks for confirmation, then sends |
| `outlook_service.py` | Validation and the two senders: Outlook desktop (pywin32) and Microsoft Graph (MSAL) |
| `prompts.py` | System prompt (drafting rules, preview format, security rules) |
| `config.py` | Provider presets, model, rate limiting, retries |
| `requirements.txt` | Dependencies |
| `.env.example` | Template for `.env` (keys stay out of git) |

`.env` and `.msal_token_cache.json` are listed in `.gitignore`. Never commit them.
