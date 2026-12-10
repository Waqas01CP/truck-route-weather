"""Signatures on what the server issues, so the weather calls spend the shared
weather allowance only on plans this server made.

The routes call signs the checkpoints of every route and the drawing lines;
the risk and heatmap calls accept only checkpoints and lines that match those
signatures. Weather sent back for a retry carries its own signature, so a
client cannot substitute its own weather. Signing uses Django's signer with
the server's secret key and stays stateless: nothing is stored on the server.

What is signed is a SHA-256 digest of a canonical form in which every number
is a float, so values survive the trip through JSON in the browser unchanged
(an integer-valued float such as 0.0 comes back as 0).
"""
from __future__ import annotations

import hashlib
import json

from django.core import signing
from rest_framework import status

from .errors import ApiError

MAX_AGE_S = 12 * 3600  # a plan older than this is planned again


def _canonical(value):
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return repr(float(value))
    if isinstance(value, dict):
        return {str(k): _canonical(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_canonical(v) for v in value]
    raise TypeError(f"cannot sign a {type(value).__name__}")


def digest(value) -> str:
    text = json.dumps(_canonical(value), separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


def sign(kind: str, value) -> str:
    return signing.TimestampSigner(salt=f"plan.{kind}").sign(digest(value))


def verify(kind: str, value, token) -> None:
    """Raise an ApiError unless `token` is this server's signature of `value`."""
    if not isinstance(token, str) or not token:
        raise ApiError("This request does not carry the plan's signature; plan the trip again.",
                       code="unsigned_plan", status_code=status.HTTP_400_BAD_REQUEST)
    try:
        signed = signing.TimestampSigner(salt=f"plan.{kind}").unsign(token, max_age=MAX_AGE_S)
    except signing.SignatureExpired:
        raise ApiError("This plan is more than 12 hours old; plan the trip again.",
                       code="plan_expired", status_code=status.HTTP_400_BAD_REQUEST) from None
    except signing.BadSignature:
        raise ApiError("This plan was not issued by this server; plan the trip again.",
                       code="unsigned_plan", status_code=status.HTTP_400_BAD_REQUEST) from None
    if signed != digest(value):
        raise ApiError("This plan was not issued by this server; plan the trip again.",
                       code="unsigned_plan", status_code=status.HTTP_400_BAD_REQUEST)


def checkpoints_value(routes) -> list:
    """What the checkpoints signature covers: each route's id and, for each
    spacing, every checkpoint's lat, lon, mile, miles and t."""
    out = []
    for route in routes:
        cps = route["checkpoints"]
        by_spacing = []
        for spacing in (10, 25, 50):
            items = cps.get(spacing, cps.get(str(spacing)))
            by_spacing.append([[c["lat"], c["lon"], c["mile"], c["miles"], c["t"]] for c in items])
        out.append([route["id"], by_spacing])
    return out
