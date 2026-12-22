from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from asyncpg import Connection

from connectors import execute_external_action
from cron_utils import compute_next_run
from security import safe_http_get

log = logging.getLogger("digitwin.tasks")


def _as_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        parsed = json.loads(value)
        return parsed if isinstance(parsed, dict) else {}
    raise ValueError(f"expected JSON object, got {type(value).__name__}")


def _safe_next_run(cadence_cron: str | None) -> datetime:
    expr = (cadence_cron or "*/5 * * * *").strip()
    try:
        return compute_next_run(expr)
    except ValueError:
        log.warning("invalid cadence_cron %r; defaulting to +5 minutes", expr)
        return datetime.now(timezone.utc) + timedelta(minutes=5)


async def claim_task(conn: Connection, task_id: str) -> dict[str, Any] | None:
    row = await conn.fetchrow(
        """
        UPDATE tasks
           SET status='processing',
               started_at=now(),
               attempt_count=attempt_count + 1
         WHERE id=$1::uuid AND status='pending' AND requires_approval=FALSE
        RETURNING id, user_id, agent_id, conversation_id, title, payload,
                  status, requires_approval, attempt_count, max_attempts
        """,
        task_id,
    )
    return dict(row) if row else None


async def reap_stuck_tasks(conn: Connection, stale_after_minutes: int = 15) -> dict[str, int]:
    """Recover tasks left in 'processing' after worker crashes or timeouts."""
    timeout_mins = max(1, int(stale_after_minutes))

    requeued_rows = await conn.fetch(
        """
        UPDATE tasks
           SET status='pending',
               started_at=NULL,
               reaped_at=now(),
               error='requeued by stuck-task reaper'
         WHERE status='processing'
           AND started_at < now() - make_interval(mins => $1)
           AND attempt_count < max_attempts
        RETURNING id, user_id, attempt_count, max_attempts
        """,
        timeout_mins,
    )
    for row in requeued_rows:
        await conn.execute(
            """
            INSERT INTO audit_log (user_id, event, detail)
            VALUES ($1, 'task_reaped_requeued', $2::jsonb)
            """,
            row["user_id"],
            {
                "task_id": str(row["id"]),
                "attempt_count": row["attempt_count"],
                "max_attempts": row["max_attempts"],
            },
        )

    failed_rows = await conn.fetch(
        """
        UPDATE tasks
           SET status='failed',
               finished_at=now(),
               reaped_at=now(),
               error='exceeded max attempts after worker timeout'
         WHERE status='processing'
           AND started_at < now() - make_interval(mins => $1)
           AND attempt_count >= max_attempts
        RETURNING id, user_id, attempt_count, max_attempts
        """,
        timeout_mins,
    )
    for row in failed_rows:
        await conn.execute(
            """
            INSERT INTO audit_log (user_id, event, detail)
            VALUES ($1, 'task_reaped_failed', $2::jsonb)
            """,
            row["user_id"],
            {
                "task_id": str(row["id"]),
                "attempt_count": row["attempt_count"],
                "max_attempts": row["max_attempts"],
            },
        )

    return {"requeued": len(requeued_rows), "failed": len(failed_rows)}


async def claim_radar_watch(conn: Connection, watch_id: str) -> dict[str, Any] | None:
    existing = await conn.fetchrow(
        "SELECT cadence_cron FROM radar_watches WHERE id=$1::uuid AND active=TRUE",
        watch_id,
    )
    if not existing:
        return None
    next_run = _safe_next_run(existing["cadence_cron"])
    row = await conn.fetchrow(
        """
        UPDATE radar_watches
           SET last_run_at=now(), next_run_at=$2
         WHERE id=$1::uuid
           AND active=TRUE
           AND next_run_at IS NOT NULL
           AND next_run_at<=now()
        RETURNING id, user_id, kind, target, trigger_rule, cadence_cron, next_run_at
        """,
        watch_id,
        next_run,
    )
    return dict(row) if row else None


async def execute_task(conn: Connection, task: dict[str, Any]) -> bool:
    try:
        payload = _as_dict(task.get("payload"))
        steps = payload.get("steps", [])
        if isinstance(steps, str):
            steps = json.loads(steps)
        if not isinstance(steps, list):
            raise ValueError("task payload 'steps' must be a list")

        for index, step in enumerate(steps):
            if not isinstance(step, dict):
                raise ValueError(f"step {index} must be an object")
            action = str(step.get("action", "unknown"))
            step_input = _as_dict(step.get("input"))
            output = await _dispatch(action, step_input)
            await conn.execute(
                """
                INSERT INTO task_steps (task_id, step_index, action, input, output, status, finished_at)
                VALUES ($1::uuid, $2, $3, $4::jsonb, $5::jsonb, 'ok', now())
                ON CONFLICT (task_id, step_index) DO UPDATE
                   SET output=EXCLUDED.output, status='ok', finished_at=now()
                """,
                str(task["id"]),
                index,
                action,
                step_input,
                output,
            )
        await conn.execute(
            "UPDATE tasks SET status='completed', error=NULL, finished_at=now() WHERE id=$1::uuid",
            str(task["id"]),
        )
        return True
    except Exception as exc:
        log.exception("task %s failed", task["id"])
        await conn.execute(
            "UPDATE tasks SET status='failed', error=$2, finished_at=now() WHERE id=$1::uuid",
            str(task["id"]),
            str(exc)[:4000],
        )
        return False


async def _dispatch(action: str, inputs: dict[str, Any]) -> dict[str, Any]:
    if action in ("echo", "noop"):
        return {"echo": inputs}
    if action == "summarize_text":
        text = str(inputs.get("text", ""))
        return {"summary": text[:280], "char_count": len(text)}
    if action == "http_check":
        url = inputs.get("url")
        if not url:
            raise ValueError("http_check requires a valid http(s) url")
        final_url, status_code, ok, _body = await safe_http_get(str(url))
        return {"url": final_url, "status_code": status_code, "ok": ok}
    if action == "external_action":
        return await execute_external_action(inputs)
    raise ValueError(f"unknown action: {action}")


async def execute_radar(conn: Connection, watch: dict[str, Any]) -> None:
    target = _as_dict(watch.get("target"))
    trigger_rule = _as_dict(watch.get("trigger_rule"))

    url = target.get("url")
    contains_raw = trigger_rule.get("contains")
    contains_keyword = str(contains_raw).strip() if contains_raw is not None else ""

    if not url:
        result: dict[str, Any] = {
            "evaluated": False,
            "triggered": False,
            "error": "target.url is missing",
        }
    else:
        try:
            final_url, status_code, ok, body = await safe_http_get(str(url))
            triggered = bool(contains_keyword and contains_keyword.lower() in body.lower())
            result = {
                "evaluated": True,
                "url": final_url,
                "status_code": status_code,
                "ok": ok,
                "keyword_configured": bool(contains_keyword),
                "triggered": triggered,
            }
            if triggered:
                await conn.execute(
                    """
                    INSERT INTO tasks (user_id, title, payload, status, requires_approval)
                    VALUES ($1, $2, $3::jsonb, 'pending', FALSE)
                    """,
                    watch["user_id"],
                    f"Radar Alert: {watch['kind']}",
                    {"steps": [{"action": "echo", "input": result}]},
                )
        except Exception as exc:
            result = {"evaluated": False, "triggered": False, "error": str(exc)[:500]}

    await conn.execute(
        "UPDATE radar_watches SET last_result=$2::jsonb WHERE id=$1::uuid",
        str(watch["id"]),
        result,
    )
