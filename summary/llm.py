"""One request to an OpenAI-compatible chat API (OpenRouter by default), the answer as JSON by a schema.
Standard library only, so the project runs without installing anything."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request


class LLMError(RuntimeError):
    pass


def ask(system: str, user: str, schema: dict, *, model: str | None = None, timeout: int = 60, max_tokens: int = 8000,
        extra: dict | None = None) -> tuple[dict, dict]:
    key = os.environ.get("LLM_API_KEY")
    if not key:
        raise LLMError("нет LLM_API_KEY")
    url = os.environ.get("LLM_URL", "https://openrouter.ai/api/v1").rstrip("/") + "/chat/completions"
    model = model or os.environ.get("LLM_MODEL", "anthropic/claude-haiku-5.5")
    body = {"model": model, "max_tokens": max_tokens, **(extra or {}),
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "summary", "strict": True, "schema": schema}}}
    if "openrouter" in url:
        body["usage"] = {"include": True}      # OpenRouter puts the price of the call into the answer
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST", headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    started, last = time.monotonic(), None
    for wait in (3, 10, None):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = json.load(r)
            if "error" not in data:
                break
            last = data["error"]
        except urllib.error.HTTPError as e:
            last = f"{e.code} {e.read()[:200].decode(errors='replace')}"
            if e.code not in (408, 429, 500, 502, 503, 504):
                wait = None
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            last = repr(e)
        if wait is None:
            raise LLMError(f"модель не ответила: {str(last)[:200]}")
        time.sleep(wait)
    choice = data["choices"][0]
    if choice.get("finish_reason") == "length":
        raise LLMError("ответ модели обрезан")
    try:
        answer = json.loads(choice["message"]["content"])
    except (TypeError, ValueError) as e:
        raise LLMError("модель вернула не JSON") from e
    u = data.get("usage") or {}
    return answer, {"model": data.get("model", model), "seconds": round(time.monotonic() - started, 1),
                    "prompt_tokens": u.get("prompt_tokens"), "completion_tokens": u.get("completion_tokens"),
                    "cost_usd": u.get("cost")}
