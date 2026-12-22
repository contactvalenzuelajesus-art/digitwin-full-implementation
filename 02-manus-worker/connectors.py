from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from typing import Any
from uuid import uuid4

from config import settings
from security import safe_http_request

_E164_RE = re.compile(r"^\+?[1-9]\d{7,14}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ConnectorError(RuntimeError):
    """Raised when a connector is misconfigured, receives invalid inputs, or fails upstream."""


def _build_ics(summary: str, start_iso: str, end_iso: str, description: str = "") -> str:
    def _fmt(val: str) -> str:
        dt = datetime.fromisoformat(val.replace("Z", "+00:00")).astimezone(timezone.utc)
        return dt.strftime("%Y%m%dT%H%M%SZ")

    now_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    uid = f"{uuid4()}@digitwin.local"
    safe_summary = summary.replace("\r", " ").replace("\n", " ")
    safe_desc = description.replace("\r", " ").replace("\n", "\\n")
    return (
        "BEGIN:VCALENDAR\r\n"
        "VERSION:2.0\r\n"
        "PRODID:-//DigiTwin//Assistant//EN\r\n"
        "BEGIN:VEVENT\r\n"
        f"UID:{uid}\r\n"
        f"DTSTAMP:{now_stamp}\r\n"
        f"DTSTART:{_fmt(start_iso)}\r\n"
        f"DTEND:{_fmt(end_iso)}\r\n"
        f"SUMMARY:{safe_summary}\r\n"
        f"DESCRIPTION:{safe_desc}\r\n"
        "END:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )


def _send_smtp_sync(msg: EmailMessage) -> None:
    if settings.smtp_use_ssl:
        ctx = ssl.create_default_context()
        with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, context=ctx, timeout=15) as server:
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
    else:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            server.ehlo()
            ctx = ssl.create_default_context()
            server.starttls(context=ctx)
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)


async def _connector_email(inputs: dict[str, Any]) -> dict[str, Any]:
    to_addr = str(inputs.get("to", "")).strip()
    subject = str(inputs.get("subject", "Message from DigiTwin")).strip()[:200]
    body = str(inputs.get("body") or inputs.get("instruction") or "").strip()
    if not _EMAIL_RE.match(to_addr):
        raise ConnectorError("email connector requires a valid 'to' email address")
    if not body:
        raise ConnectorError("email connector requires a non-empty 'body'")

    if settings.dry_run_connectors:
        return {"status": "dry_run", "connector": "email", "to": to_addr, "subject": subject}

    if not settings.smtp_host or not settings.smtp_from:
        raise ConnectorError("SMTP_HOST and SMTP_FROM must be configured when DRY_RUN_CONNECTORS=false")

    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to_addr
    msg["Subject"] = subject
    msg.set_content(body)
    await asyncio.to_thread(_send_smtp_sync, msg)
    return {"status": "sent", "connector": "email", "to": to_addr, "subject": subject}


async def _connector_webhook(inputs: dict[str, Any]) -> dict[str, Any]:
    url = str(inputs.get("url", "")).strip()
    payload = inputs.get("payload")
    if not url:
        raise ConnectorError("webhook connector requires 'url'")
    if not isinstance(payload, dict):
        payload = {"instruction": inputs.get("instruction", "")}

    if settings.dry_run_connectors:
        return {"status": "dry_run", "connector": "webhook", "url": url, "payload": payload}

    headers: dict[str, str] = {"Content-Type": "application/json"}
    if settings.webhook_signing_secret:
        canonical = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
        digest = hmac.new(
            settings.webhook_signing_secret.encode("utf-8"),
            canonical,
            hashlib.sha256,
        ).hexdigest()
        headers["X-DigiTwin-Signature"] = f"sha256={digest}"

    final_url, status_code, ok, body = await safe_http_request(
        url,
        method="POST",
        headers=headers,
        json_body=payload,
        timeout=15.0,
    )
    if not ok:
        raise ConnectorError(f"webhook failed with status {status_code}: {body[:300]}")
    return {"status": "sent", "connector": "webhook", "url": final_url, "status_code": status_code}


async def _connector_whatsapp(inputs: dict[str, Any]) -> dict[str, Any]:
    to_phone = str(inputs.get("to", "")).strip()
    message = str(inputs.get("message") or inputs.get("body") or inputs.get("instruction") or "").strip()
    if not _E164_RE.match(to_phone):
        raise ConnectorError("whatsapp connector requires an E.164 recipient phone number in 'to'")
    if not message:
        raise ConnectorError("whatsapp connector requires non-empty 'message'")

    if settings.dry_run_connectors:
        return {"status": "dry_run", "connector": "whatsapp", "to": to_phone}

    if not settings.whatsapp_phone_number_id or not settings.whatsapp_access_token:
        raise ConnectorError("WHATSAPP_PHONE_NUMBER_ID and WHATSAPP_ACCESS_TOKEN must be configured")

    endpoint = f"https://graph.facebook.com/v20.0/{settings.whatsapp_phone_number_id}/messages"
    body = {
        "messaging_product": "whatsapp",
        "to": to_phone.lstrip("+"),
        "type": "text",
        "text": {"body": message[:4096]},
    }
    headers = {"Authorization": f"Bearer {settings.whatsapp_access_token}"}
    _url, status_code, ok, resp_body = await safe_http_request(
        endpoint,
        method="POST",
        headers=headers,
        json_body=body,
        timeout=15.0,
    )
    if not ok:
        raise ConnectorError(f"whatsapp API error {status_code}: {resp_body[:300]}")
    return {"status": "sent", "connector": "whatsapp", "to": to_phone, "status_code": status_code}


async def _connector_calendar_event(inputs: dict[str, Any]) -> dict[str, Any]:
    summary = str(inputs.get("summary") or inputs.get("title") or inputs.get("instruction") or "").strip()
    start_iso = str(inputs.get("start", "")).strip()
    end_iso = str(inputs.get("end", "")).strip()
    description = str(inputs.get("description", "")).strip()
    if not summary or not start_iso or not end_iso:
        raise ConnectorError("calendar_event connector requires 'summary', 'start', and 'end' (ISO-8601)")

    ics_content = _build_ics(summary, start_iso, end_iso, description)
    if settings.dry_run_connectors:
        return {"status": "dry_run", "connector": "calendar_event", "summary": summary, "ics": ics_content}

    if settings.google_calendar_access_token:
        endpoint = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
        event_body = {
            "summary": summary,
            "description": description,
            "start": {"dateTime": start_iso},
            "end": {"dateTime": end_iso},
        }
        headers = {"Authorization": f"Bearer {settings.google_calendar_access_token}"}
        _url, status_code, ok, resp_body = await safe_http_request(
            endpoint,
            method="POST",
            headers=headers,
            json_body=event_body,
            timeout=15.0,
        )
        if not ok:
            raise ConnectorError(f"google calendar API error {status_code}: {resp_body[:300]}")
        return {"status": "created", "connector": "calendar_event", "status_code": status_code}

    raise ConnectorError("GOOGLE_CALENDAR_ACCESS_TOKEN must be configured when DRY_RUN_CONNECTORS=false")


CONNECTORS = {
    "email": _connector_email,
    "webhook": _connector_webhook,
    "whatsapp": _connector_whatsapp,
    "calendar_event": _connector_calendar_event,
}


async def execute_external_action(inputs: dict[str, Any]) -> dict[str, Any]:
    connector_name = str(inputs.get("connector", "")).strip().lower()
    if not connector_name:
        if settings.dry_run_connectors:
            return {"status": "dry_run", "connector": "untyped", "details": inputs}
        raise ConnectorError("external_action requires a 'connector' field (email|webhook|whatsapp|calendar_event)")
    handler = CONNECTORS.get(connector_name)
    if handler is None:
        raise ConnectorError(f"unknown connector: {connector_name}")
    return await handler(inputs)
