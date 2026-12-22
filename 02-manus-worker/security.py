from __future__ import annotations

import json
from typing import Any, Literal

import httpx

from config import settings
from egress_proxy import MAX_BODY_BYTES, MAX_REDIRECTS, pinned_http_request, resolve_and_validate_url


def validate_public_http_url(url: str, *, allow_private: bool | None = None) -> str:
    cleaned, _scheme, _port, _host, _ips = resolve_and_validate_url(url, allow_private=allow_private)
    return cleaned


async def safe_http_request(
    url: str,
    *,
    method: Literal["GET", "POST"] = "GET",
    headers: dict[str, str] | None = None,
    json_body: dict[str, Any] | None = None,
    timeout: float = 10.0,
    max_bytes: int = MAX_BODY_BYTES,
    max_redirects: int = MAX_REDIRECTS,
) -> tuple[str, int, bool, str]:
    """Route outbound HTTP through the dedicated connect-time IP-pinning egress proxy
    when EGRESS_PROXY_URL is configured; otherwise use the same IP-pinning client in-process.
    """
    if settings.egress_proxy_url:
        proxy_url = settings.egress_proxy_url.rstrip("/") + "/fetch"
        proxy_headers: dict[str, str] = {"Content-Type": "application/json"}
        if settings.egress_proxy_token:
            proxy_headers["Authorization"] = f"Bearer {settings.egress_proxy_token}"
        payload = {
            "url": url,
            "method": method,
            "headers": headers or {},
            "json_body": json_body,
            "timeout_seconds": timeout,
            "max_bytes": max_bytes,
            "max_redirects": max_redirects,
        }
        async with httpx.AsyncClient(timeout=timeout + 5.0) as client:
            resp = await client.post(proxy_url, headers=proxy_headers, json=payload)
            if not resp.is_success:
                raise ValueError(f"egress proxy rejected request ({resp.status_code}): {resp.text[:300]}")
            data = resp.json()
            return str(data["url"]), int(data["status_code"]), bool(data["ok"]), str(data["body"])

    req_headers = dict(headers or {})
    body_bytes = b""
    if json_body is not None:
        body_bytes = json.dumps(json_body).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    return await pinned_http_request(
        url,
        method=method,
        headers=req_headers,
        body_bytes=body_bytes,
        timeout=timeout,
        max_bytes=max_bytes,
        max_redirects=max_redirects,
    )


async def safe_http_get(
    url: str,
    *,
    timeout: float = 10.0,
    max_bytes: int = MAX_BODY_BYTES,
    max_redirects: int = MAX_REDIRECTS,
) -> tuple[str, int, bool, str]:
    return await safe_http_request(
        url,
        method="GET",
        timeout=timeout,
        max_bytes=max_bytes,
        max_redirects=max_redirects,
    )
