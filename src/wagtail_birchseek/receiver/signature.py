import hashlib
import hmac
import time

TOLERANCE_SECONDS = 300


def verify_signature(body: bytes, header: str, secret: str, now: float | None = None) -> bool:
    """Checks the X-BirchSeek-Signature header, `t=<unix seconds>,v1=<hex>`, against the raw body."""
    timestamp = ""
    signatures = []
    for part in header.split(","):
        key, _, value = part.strip().partition("=")
        if key == "t":
            timestamp = value
        elif key == "v1":
            signatures.append(value)

    if not secret or not (timestamp.isascii() and timestamp.isdigit()):
        return False
    if abs((time.time() if now is None else now) - int(timestamp)) > TOLERANCE_SECONDS:
        return False

    message = timestamp.encode() + b"." + body
    expected = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest().encode()
    return any(hmac.compare_digest(expected, signature.encode()) for signature in signatures)
