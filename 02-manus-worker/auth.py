from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any
from uuid import UUID, uuid4

from config import settings

try:
    import jwt as _pyjwt  # type: ignore[import-not-found]
    from jwt import PyJWKClient  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - optional for OIDC/RS256
    _pyjwt = None
    PyJWKClient = None  # type: ignore[assignment]

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1
_MIN_SECRET_LEN = 32
_jwks_client: Any = None


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def hash_password(password: str) -> str:
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters.")
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=32,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${_b64url_encode(salt)}${_b64url_encode(dk)}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    if not stored_hash or not stored_hash.startswith("scrypt$"):
        return False
    parts = stored_hash.split("$")
    if len(parts) != 6:
        return False
    _, n_s, r_s, p_s, salt_b64, expected_b64 = parts
    try:
        salt = _b64url_decode(salt_b64)
        expected = _b64url_decode(expected_b64)
        dk = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(expected),
        )
    except Exception:
        return False
    return hmac.compare_digest(dk, expected)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def _require_jwt_secret() -> bytes:
    secret = settings.jwt_secret
    if not secret:
        raise RuntimeError("JWT_SECRET is not configured")
    if len(secret) < _MIN_SECRET_LEN:
        raise RuntimeError(f"JWT_SECRET must be at least {_MIN_SECRET_LEN} characters")
    return secret.encode("utf-8")


def create_access_token(
    user_id: UUID | str,
    email: str,
    *,
    ttl_seconds: int | None = None,
    now_ts: int | None = None,
) -> tuple[str, int]:
    secret = _require_jwt_secret()
    iat = int(time.time()) if now_ts is None else int(now_ts)
    ttl = settings.jwt_access_ttl_seconds if ttl_seconds is None else int(ttl_seconds)
    exp = iat + ttl

    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(user_id),
        "email": email,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": iat,
        "exp": exp,
        "jti": str(uuid4()),
        "typ": "access",
    }
    signing_input = (
        f"{_b64url_encode(json.dumps(header, separators=(',', ':')).encode('utf-8'))}."
        f"{_b64url_encode(json.dumps(payload, separators=(',', ':')).encode('utf-8'))}"
    )
    sig = hmac.new(secret, signing_input.encode("ascii"), hashlib.sha256).digest()
    return f"{signing_input}.{_b64url_encode(sig)}", ttl


def _verify_hs256_token(token: str, *, now_ts: int | None = None) -> dict[str, Any]:
    secret = _require_jwt_secret()
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("malformed JWT")
    header_b64, payload_b64, sig_b64 = parts
    try:
        header = json.loads(_b64url_decode(header_b64))
        payload = json.loads(_b64url_decode(payload_b64))
        provided_sig = _b64url_decode(sig_b64)
    except Exception as exc:
        raise ValueError("invalid JWT encoding") from exc

    if header.get("alg") != "HS256":
        raise ValueError("unsupported JWT algorithm")

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(secret, signing_input, hashlib.sha256).digest()
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise ValueError("invalid JWT signature")

    now = int(time.time()) if now_ts is None else int(now_ts)
    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or exp <= now:
        raise ValueError("JWT expired")
    nbf = payload.get("nbf")
    if isinstance(nbf, (int, float)) and nbf > now:
        raise ValueError("JWT not yet valid")
    if payload.get("iss") != settings.jwt_issuer:
        raise ValueError("invalid JWT issuer")
    aud = payload.get("aud")
    if isinstance(aud, list):
        if settings.jwt_audience not in aud:
            raise ValueError("invalid JWT audience")
    elif aud != settings.jwt_audience:
        raise ValueError("invalid JWT audience")
    if payload.get("typ") != "access":
        raise ValueError("invalid token type")
    if not payload.get("sub"):
        raise ValueError("JWT missing sub claim")
    return payload


def _verify_oidc_token(token: str) -> dict[str, Any]:
    global _jwks_client
    if _pyjwt is None or PyJWKClient is None:
        raise RuntimeError("PyJWT[crypto] is required for OIDC_JWKS_URL verification")
    if _jwks_client is None:
        _jwks_client = PyJWKClient(settings.oidc_jwks_url)
    signing_key = _jwks_client.get_signing_key_from_jwt(token)
    options = {"require": ["exp", "sub"]}
    kwargs: dict[str, Any] = {"algorithms": ["RS256", "ES256"], "options": options}
    if settings.oidc_audience:
        kwargs["audience"] = settings.oidc_audience
    if settings.oidc_issuer:
        kwargs["issuer"] = settings.oidc_issuer
    claims = _pyjwt.decode(token, signing_key.key, **kwargs)
    return dict(claims)


def verify_access_token(token: str, *, now_ts: int | None = None) -> dict[str, Any]:
    # Prefer local HS256 when iss matches or OIDC is not configured.
    if settings.oidc_jwks_url:
        try:
            header = json.loads(_b64url_decode(token.split(".", 1)[0]))
        except Exception as exc:
            raise ValueError("malformed JWT") from exc
        if header.get("alg") in ("RS256", "ES256"):
            return _verify_oidc_token(token)
    return _verify_hs256_token(token, now_ts=now_ts)
