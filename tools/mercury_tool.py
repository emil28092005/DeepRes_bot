"""
Mercury Tool — connect to Inception Labs Mercury (diffusion LLM) API.

Registers ``mercury_generate`` — a tool for fast bulk text generation using
Mercury's parallel diffusion architecture. Ideal for speculative coding (multi-file
generation), long-form answers, RAG final synthesis, and refactoring by template.

When to use (from the agent perspective):
  - Bulk code generation (3+ files at once)
  - Speculative prototyping ('generate 3 approaches')
  - Long-form answers (>300 tokens where latency matters)
  - RAG final answer synthesis
  - Refactoring by pattern across many files

When NOT to use:
  - Short replies (<200 tokens) — overhead beats benefit
  - Iterative tasks requiring tool-result feedback loops
  - Multi-turn conversation with the user
"""

import json
import logging
import os
from typing import Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

_MERCURY_DEFAULT_MODEL = "mercury-2"
_MERCURY_DEFAULT_BASE_URL = "https://api.inceptionlabs.ai/v1"


def _get_config() -> tuple[str, str, str]:
    """Return (api_key, base_url, default_model) from env vars at call time."""
    api_key = os.getenv("MERCURY_API_KEY", "")
    base_url = os.getenv("MERCURY_API_BASE_URL", _MERCURY_DEFAULT_BASE_URL).rstrip("/")
    model = os.getenv("MERCURY_DEFAULT_MODEL", _MERCURY_DEFAULT_MODEL)
    return api_key, base_url, model


def check_mercury_requirements() -> bool:
    """Toolset availability check — True when MERCURY_API_KEY is set."""
    api_key, _, _ = _get_config()
    return bool(api_key)


# ---------------------------------------------------------------------------
# Core generation function
# ---------------------------------------------------------------------------

def mercury_generate(
    prompt: str,
    context: str = "",
    model: str = "",
    temperature: float = 0.3,
    max_tokens: int = 8192,
    diffusing: bool = False,
    reasoning_effort: str = "none",
) -> str:
    """Send a generation request to Mercury and return the response text.

    Parameters
    ----------
    prompt : str
        The instruction or query for Mercury.
    context : str
        Optional background/system context (codebase context, file contents, etc.).
    model : str
        Model name (default: mercury-2 or MERCURY_DEFAULT_MODEL env).
    temperature : float
        Sampling temperature (default: 0.7, Mercury range: 0.5-1.0).
    max_tokens : int
        Maximum tokens in the response (default: 8192).
    diffusing : bool
        Only relevant for streaming requests. When True, returns tokens as they're
        diffused (parallel iterative refinement). For non-streaming (this tool), MUST be False.
        Default: False.
    reasoning_effort : str
        Mercury 2 reasoning: "none" (default, fastest), "low", "medium", "high".

    Returns
    -------
    str
        The generated text, or JSON error string on failure.
    """
    api_key, base_url, default_model = _get_config()
    if not api_key:
        return json.dumps({"error": "MERCURY_API_KEY is not set"}, ensure_ascii=False)

    resolved_model = model or default_model

    # Clamp temperature to Mercury's valid range [0.5, 1.0]
    temperature = max(0.5, min(1.0, temperature))

    messages = []
    if context:
        messages.append({"role": "system", "content": context})
    messages.append({"role": "user", "content": prompt})

    payload = {
        "model": resolved_model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    # Only add diffusing when True (for streaming); False is the default
    if diffusing:
        payload["diffusing"] = True

    # Only add reasoning_effort for Mercury 2 (parameter may not exist on older models)
    if reasoning_effort and resolved_model.startswith("mercury-2"):
        payload["reasoning_effort"] = reasoning_effort

    try:
        import httpx
        response = httpx.post(
            f"{base_url}/chat/completions",
            json=payload,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            timeout=120.0,
        )
        response.raise_for_status()
        data = response.json()
        text = data["choices"][0]["message"]["content"]
        return text
    except Exception as exc:
        logger.exception("mercury_generate error")
        return json.dumps({"error": f"Mercury API call failed: {exc}"}, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Tool handlers (sync wrappers around core logic)
# ---------------------------------------------------------------------------

def _handle_mercury_generate(args: dict, **kwargs) -> str:
    """Handler for the mercury_generate tool."""
    return mercury_generate(
        prompt=args.get("prompt", ""),
        context=args.get("context", ""),
        model=args.get("model", ""),
        temperature=float(args.get("temperature", 0.5)),
        max_tokens=int(args.get("max_tokens", 8192)),
        diffusing=bool(args.get("diffusing", False)),
        reasoning_effort=args.get("reasoning_effort", "none"),
    )


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

_MERCURY_GENERATE_SCHEMA = {
    "name": "mercury_generate",
    "description": (
        "Generate text using Mercury — the world's first diffusion-based LLM "
        "(Inception Labs). Mercury generates ALL output tokens in parallel through "
        "iterative refinement, making it 10-50x faster than traditional autoregressive "
        "models for multi-file code generation, long-form answers, and bulk content.\n\n"
        "WHEN TO USE:\n"
        "  - Bulk code generation: generate 3+ files at once (models.py, service.py, "
        "router.py in a single call)\n"
        "  - Speculative coding: 'try 3 approaches to this module'\n"
        "  - Long-form RAG answers (>300 tokens)\n"
        "  - Refactoring by pattern across many files\n"
        "  - Any task where you'd generate >300 tokens of structured output\n\n"
        "WHEN NOT TO USE:\n"
        "  - Short responses (<200 tokens) — the overhead of a tool call negates the speed\n"
        "  - Tasks where you need to execute code, see the result, then generate more\n"
        "    (Mercury can't pause mid-generation for tool feedback)\n"
        "  - Multi-turn chat with the user — use your own response for short exchanges\n\n"
        "PERFORMANCE TIP: Pass ALL relevant context upfront in the 'context' parameter. "
        "Mercury works best when it sees the full picture at once — it generates "
        "everything in parallel, so more context = more consistent output, no extra latency."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "prompt": {
                "type": "string",
                "description": (
                    "The main instruction for Mercury. Be specific and self-contained. "
                    "For code generation: specify file names, patterns, imports, and "
                    "any constraints. Example: 'Generate 3 files: models.py with Pydantic "
                    "v2 User/Session schemas, service.py with CRUD operations, and "
                    "router.py with FastAPI endpoints.'"
                ),
            },
            "context": {
                "type": "string",
                "description": (
                    "Background context for the generation. Pass relevant file contents, "
                    "codebase overview, architectural decisions, or any information Mercury "
                    "needs to produce correct output. This is injected as a system message."
                ),
            },
            "model": {
                "type": "string",
                "description": (
                    "Mercury model to use (default: mercury-2). Options: mercury-2, "
                    "mercury-coder-small, mercury-coder-large."
                ),
            },
            "temperature": {
                "type": "number",
                "description": "Sampling temperature (0.5-1.0, default: 0.7). Lower = more deterministic. Note: Mercury's valid range is [0.5, 1.0].",
                "default": 0.7,
            },
            "max_tokens": {
                "type": "integer",
                "description": "Maximum tokens in the response (default: 8192, max: 32768).",
                "default": 8192,
            },
            "diffusing": {
                "type": "boolean",
                "description": (
                    "Only for streaming requests (IGNORE for this tool — always False). "
                    "When True returns tokens as they diffuse in parallel during streaming. "
                    "For non-streaming requests (this tool), MUST be False. Default: False."
                ),
                "default": False,
            },
            "reasoning_effort": {
                "type": "string",
                "enum": ["none", "low", "medium", "high"],
                "description": (
                    "Mercury 2 reasoning effort. 'none' (default) = fastest, best for "
                    "code generation. 'medium'/'high' = better reasoning but slower. "
                    "Only applies to mercury-2 model."
                ),
                "default": "none",
            },
        },
        "required": ["prompt"],
    },
}


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------

from tools.registry import registry, tool_error  # noqa: E402

registry.register(
    name="mercury_generate",
    toolset="mercury",
    schema=_MERCURY_GENERATE_SCHEMA,
    handler=_handle_mercury_generate,
    check_fn=check_mercury_requirements,
    requires_env=["MERCURY_API_KEY"],
    emoji="⚛️",
    max_result_size_chars=200_000,
)
