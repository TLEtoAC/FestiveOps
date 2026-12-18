"""Integration | Resolve a single operator-selected model and credential before I/O."""

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit

# Provider endpoints are trust boundaries. Custom hosts use an isolated credential.
PROVIDERS = {
    "openai": ("https://api.openai.com/v1/", "OPENAI_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/", "GEMINI_API_KEY"),
    "compatible": (None, "LLM_API_KEY"),
}


@dataclass(frozen=True)
class Settings:
    """One validated provider selection. Keep the credential out of representations."""

    provider: str
    model: str
    expected_model: str
    endpoint: str
    key: str = field(repr=False)


def check_environment(provider, env):
    """Reject implicit SDK routing or cross-provider headers before client creation."""
    blocked = ["OPENAI_CUSTOM_HEADERS", "OPENAI_BASE_URL"]
    if provider != "openai":
        blocked.extend(["OPENAI_ORG_ID", "OPENAI_PROJECT_ID", "OPENAI_ADMIN_KEY"])
    for name in blocked:
        if env.get(name):
            raise ValueError(f"Unset {name} for this provider")


def configure(env):
    """Validate process settings and return one binding or raise a sanitized ValueError."""
    provider = env.get("LLM_PROVIDER", "").strip().lower()
    if provider not in PROVIDERS:
        raise ValueError("Select LLM_PROVIDER from " + ", ".join(PROVIDERS))
    endpoint, variable = PROVIDERS[provider]
    model = env.get("LLM_MODEL", "").strip()
    expected = env.get("LLM_RESPONSE_MODEL", model).strip()
    if not all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:/-]{0,199}", name)
               for name in (model, expected)):
        raise ValueError("Set valid LLM_MODEL and optional LLM_RESPONSE_MODEL identifiers")
    check_environment(provider, env)
    if endpoint is None:
        endpoint = env.get("LLM_BASE_URL", "")
        try:
            parsed = urlsplit(endpoint)
            if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                    or parsed.query or parsed.fragment or parsed.port == 0 or "\\" in endpoint
                    or any(c.isspace() for c in endpoint)):
                raise ValueError
        except ValueError:
            raise ValueError("LLM_BASE_URL requires an HTTPS API root without credentials or query") from None
    elif env.get("LLM_BASE_URL"):
        raise ValueError("LLM_BASE_URL is only for compatible providers")
    key = env.get(variable, "").strip()
    if not key:
        raise ValueError(f"{variable} is required for {provider}")
    return Settings(provider, model, expected, endpoint, key)
