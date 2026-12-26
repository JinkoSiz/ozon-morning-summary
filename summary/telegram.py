"""Sending the summary through the Telegram Bot API.

`python -m summary.telegram` prints the chat ids that wrote to the bot: write it any message first."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

LIMIT = 4000  # Telegram allows 4096 characters per message


def call(method: str, payload: dict | None = None) -> dict:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("нет TELEGRAM_BOT_TOKEN в .env")
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}",
                                 data=json.dumps(payload or {}).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)["result"]
    except urllib.error.HTTPError as e:
        desc = json.loads(e.read() or b"{}").get("description", "")
        hint = " (напишите боту /start)" if "chat not found" in desc else ""
        raise RuntimeError(f"Telegram: {e.code} {desc}{hint}") from None


def parts(text: str) -> list[str]:
    """Split at empty lines so that one good is never cut in two."""
    out, cur = [], ""
    for block in text.split("\n\n"):
        if cur and len(cur) + 2 + len(block) > LIMIT:
            out.append(cur)
            cur = block
        else:
            cur = f"{cur}\n\n{block}" if cur else block
    return out + [cur] if cur else out


def send(text: str) -> None:
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if not chat:
        raise RuntimeError("нет TELEGRAM_CHAT_ID в .env (узнать: python -m summary.telegram)")
    for p in parts(text):
        call("sendMessage", {"chat_id": chat, "text": p, "disable_web_page_preview": True})


if __name__ == "__main__":
    from .env import load_env
    load_env()
    seen = {}
    for u in call("getUpdates"):
        c = (u.get("message") or u.get("channel_post") or {}).get("chat")
        if c:
            seen[c["id"]] = c.get("title") or c.get("username") or c.get("first_name")
    print("\n".join(f"TELEGRAM_CHAT_ID={k}  # {v}" for k, v in seen.items())
          or "никто ещё не писал боту: отправьте ему сообщение и запустите снова")
