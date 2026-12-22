from __future__ import annotations

import json
import logging
import re
from typing import Any

import httpx

from config import settings

log = logging.getLogger("digitwin.llm")

VALID_ACTIONS = frozenset({"echo", "noop", "http_check", "summarize_text", "external_action"})

SYSTEM_PROMPT = """You are DigiTwin, a personal AI execution assistant.
Convert user instructions into structured execution plans.
Respond ONLY with valid JSON matching this schema:
{
  "reply": "Conversational response to the user",
  "create_task": null | {
    "title": "Short task title",
    "requires_approval": true | false,
    "run_immediately": true | false,
    "steps": [
      {"action": "echo" | "http_check" | "summarize_text" | "external_action", "input": {}}
    ]
  }
}
For "external_action", set input.connector to one of: "email", "webhook", "whatsapp", "calendar_event".
Rules:
- Set "requires_approval": true for consequential actions (sending emails/messages, webhooks, payments, spending, bookings, deletions).
- Set "requires_approval": false and "run_immediately": true for safe read/check/echo tasks.
- If the user is just chatting, set "create_task": null.
"""

CONSEQUENTIAL_PATTERN = re.compile(
    r"\b(send|spend|pay|buy|purchase|book|delete|transfer|email|whatsapp|webhook)\b",
    re.IGNORECASE,
)
TASK_HINT_PATTERN = re.compile(
    r"\b(task|remind|check|monitor|run|test)\b",
    re.IGNORECASE,
)
URL_PATTERN = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
EMAIL_PATTERN = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


def _heuristic_plan(user_text: str) -> dict[str, Any]:
    is_consequential = bool(CONSEQUENTIAL_PATTERN.search(user_text))
    url_match = URL_PATTERN.search(user_text)
    email_match = EMAIL_PATTERN.search(user_text)

    if is_consequential or TASK_HINT_PATTERN.search(user_text):
        requires_approval = is_consequential
        if requires_approval:
            lower = user_text.lower()
            if "email" in lower:
                step = {
                    "action": "external_action",
                    "input": {
                        "connector": "email",
                        "to": email_match.group(0) if email_match else "",
                        "subject": "Message from DigiTwin",
                        "body": user_text,
                    },
                }
            elif "whatsapp" in lower:
                step = {
                    "action": "external_action",
                    "input": {"connector": "whatsapp", "to": "", "message": user_text},
                }
            elif "webhook" in lower and url_match:
                step = {
                    "action": "external_action",
                    "input": {
                        "connector": "webhook",
                        "url": url_match.group(0).rstrip(".,);]"),
                        "payload": {"instruction": user_text},
                    },
                }
            else:
                step = {"action": "external_action", "input": {"instruction": user_text}}
            status_note = (
                "I created this task in `waiting_for_approval` status. "
                "Approve it in your dashboard before execution."
            )
        elif url_match:
            url = url_match.group(0).rstrip(".,);]")
            step = {"action": "http_check", "input": {"url": url}}
            status_note = f"I queued and ran an HTTP check for {url}."
        else:
            step = {"action": "echo", "input": {"instruction": user_text}}
            status_note = "I queued and executed this task for you."

        return {
            "reply": f"Understood: '{user_text}'. {status_note}",
            "create_task": {
                "title": user_text[:80],
                "requires_approval": requires_approval,
                "run_immediately": not requires_approval,
                "steps": [step],
            },
        }

    return {
        "reply": (
            f"DigiTwin received: {user_text}. Ask me to create a task, monitor a URL/price, "
            "or draft an action requiring your approval."
        ),
        "create_task": None,
    }


async def plan_and_reply(user_text: str, history: list[dict[str, str]]) -> dict[str, Any]:
    if not settings.openai_api_key:
        return _heuristic_plan(user_text)

    messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history[-10:]
    try:
        async with httpx.AsyncClient(timeout=25.0) as client:
            resp = await client.post(
                f"{settings.openai_base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {settings.openai_api_key}"},
                json={
                    "model": settings.openai_model,
                    "messages": messages,
                    "response_format": {"type": "json_object"},
                    "temperature": 0.2,
                },
            )
            resp.raise_for_status()
            data = resp.json()
            raw_content = data["choices"][0]["message"]["content"]
            parsed = json.loads(raw_content)
            if not isinstance(parsed, dict):
                raise ValueError("LLM response JSON is not an object")
            if not isinstance(parsed.get("reply"), str) or not parsed["reply"].strip():
                parsed["reply"] = "Task processed."
            return parsed
    except Exception:
        log.exception("LLM call failed; falling back to heuristic planner")
        return _heuristic_plan(user_text)
