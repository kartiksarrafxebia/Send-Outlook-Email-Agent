
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_openai import ChatOpenAI

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env", encoding="utf-8-sig")  # utf-8-sig: also reads files Notepad saved "with BOM"


@dataclass(frozen=True)
class Provider:
    name: str
    base_url: str
    key_env: str            # environment variable holding the API key ("" = no key needed)
    default_model: str      # pinned model id; override with MODEL in .env
    rpm: int                # requests per minute we allow ourselves (stay under the free tier)


PROVIDERS = {
    # Groq free tier: 30 requests/min, 14,400/day, no card. Fastest option.
    "groq": Provider("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY", "qwen/qwen3.8-27b", 12),
    # OpenRouter: one key, 20+ free models. Free models come and go - pin the exact id (":free" suffix).
    "openrouter": Provider("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY",
                           "qwen/qwen3-coder:free", 15),
    # Hugging Face Inference Providers router. Small free credit - quick tests only.
    "huggingface": Provider("huggingface", "https://router.huggingface.co/v1", "HF_TOKEN",
                            "Qwen/Qwen3-32B", 10),
    # Ollama on this laptop: no limits, no cost, works offline. Run `ollama pull qwen3:4b-instruct-2507` first.
    "ollama": Provider("ollama", "http://localhost:11434/v1", "", "qwen3:4b-instruct-2507", 600),
}


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def provider_settings(provider: str | None = None, model: str | None = None) -> tuple[Provider, str]:
    name = (provider or env("PROVIDER", "groq")).lower()
    if name not in PROVIDERS:
        raise ValueError(f"Unknown provider '{name}'. Choose one of: {', '.join(PROVIDERS)}")
    p = PROVIDERS[name]
    return p, (model or env("MODEL") or p.default_model)


def get_llm(provider: str | None = None, model: str | None = None, temperature: float = 0.0):
    """Build a LangChain chat model for any OpenAI-compatible provider, with rate limiting and retries."""
    p, model_id = provider_settings(provider, model)
    if p.name == "ollama":
        # Native Ollama integration: Ollama's OpenAI endpoint is stuck at the server's default context
        # (often 4096 tokens) and silently truncates longer prompts. ChatOllama sets num_ctx per request.
        from langchain_ollama import ChatOllama
        think = env("OLLAMA_THINK", "true").lower() in {"1", "true", "yes"}
        return ChatOllama(
            model=model_id,
            base_url=env("OLLAMA_URL", "http://localhost:11434"),
            temperature=temperature,
            num_ctx=int(env("OLLAMA_NUM_CTX", "16384")),
            reasoning=think,        # thinking: slower but more accurate reviews; set OLLAMA_THINK=false for speed
            keep_alive="30m",
        )
    api_key = env(p.key_env) if p.key_env else "ollama"
    if p.key_env and not api_key:
        raise RuntimeError(f"{p.key_env} is not set. Create a .env file in the project folder "
                           f"(copy .env.example) and add {p.key_env}=<your key>.")
    rpm = int(env("REQUESTS_PER_MINUTE", str(p.rpm)))
    limiter = InMemoryRateLimiter(requests_per_second=rpm / 60, check_every_n_seconds=0.2, max_bucket_size=3)
    base_url = env("BASE_URL") or p.base_url  # BASE_URL lets you point at any other OpenAI-compatible server
    headers = {"X-Title": "Send Outlook Email Agent"} if p.name == "openrouter" else None
    extra = {}
    # Reasoning models (gpt-oss) can spend the whole capped answer on thinking and return nothing.
    if "gpt-oss" in model_id or env("REASONING_EFFORT"):
        extra["reasoning_effort"] = env("REASONING_EFFORT", "medium")  # low = fast but misses issues
    return ChatOpenAI(
        **extra,
        model=model_id,
        base_url=base_url,
        api_key=api_key,
        temperature=temperature,
        # Free tiers count the *requested* output size against the tokens-per-minute limit (Groq: 8,000),
        # so an uncapped request is rejected as "too large" (413). Cap the answer length.
        max_tokens=int(env("MAX_OUTPUT_TOKENS", default_max_tokens(p.name, model_id))),
        max_retries=6,          # the OpenAI client backs off and honours Retry-After on 429s
        timeout=180,
        rate_limiter=limiter,   # paces requests so quick questions don't trip the per-minute limit
        default_headers=headers,
    )


def default_max_tokens(provider: str, model_id: str) -> str:
    if "gpt-oss" in model_id:
        return "3000"   # reasoning models need room to think before they answer
    return "900" if provider == "groq" else "2048"  # Groq free tier: 1,000 output tokens/minute on Qwen


def describe(provider: str | None = None, model: str | None = None) -> str:
    p, model_id = provider_settings(provider, model)
    return f"{p.name} / {model_id}"
