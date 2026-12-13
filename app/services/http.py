"""Outbound HTTP with caching, and a clearly labelled stale-cache fallback."""
import hashlib
import json
import logging
import time
from datetime import timedelta
from urllib.parse import urlsplit

import requests
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import CachedData, iso, utcnow

log = logging.getLogger(__name__)
_session = requests.Session()
_session.headers["User-Agent"] = "climate-monitor-client/1.0"

SECRET_PARAMS = {"appid", "key"}
RETRY_AFTER = 120  # seconds a failed request is not repeated
_failed: dict[str, tuple[float, str]] = {}
# Hosts that answered "too many requests": host -> (do not call before, message).
_limited: dict[str, tuple[float, str]] = {}


class UpstreamError(RuntimeError):
    """An external data source failed and no cached copy exists."""


def cache_get(key: str) -> CachedData | None:
    return db.session.get(CachedData, key)


def cache_put(key: str, payload) -> None:
    row = cache_get(key) or CachedData(key=key)
    row.payload, row.fetched_at = payload, utcnow()
    db.session.add(row)
    try:
        db.session.commit()
    except IntegrityError:  # another thread stored the same response first
        db.session.rollback()


def fetch_json(url: str, params: dict | None = None, ttl: int = 600, timeout: int = 25):
    """Return ``(payload, meta)``.

    A cached copy younger than ``ttl`` seconds is reused. If the source fails, an
    older copy is returned with ``meta["stale"] = True`` so callers can say so.
    """
    public = {k: v for k, v in (params or {}).items() if k not in SECRET_PARAMS}
    host = urlsplit(url).netloc
    key = host + ":" + hashlib.sha256(json.dumps([url, public], sort_keys=True).encode()).hexdigest()
    cached = cache_get(key)
    if cached and utcnow() - cached.fetched_at < timedelta(seconds=ttl):
        return cached.payload, {"fetched_at": iso(cached.fetched_at), "stale": False}

    until, reason = _limited.get(host, (0.0, ""))
    if time.monotonic() < until:
        return _fallback(cached, reason)

    when, reason = _failed.get(key, (0.0, ""))
    if time.monotonic() - when < RETRY_AFTER:
        return _fallback(cached, reason)

    try:
        response = _session.get(url, params=params, timeout=timeout)
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        # Never log the exception text: it can contain the full URL with API keys.
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status == 429:
            return _fallback(cached, _pause_host(host, exc.response))
        reason = f"{host} {'HTTP ' + str(status) if status else exc.__class__.__name__}"
        log.warning("Request failed: %s", reason)
        _failed[key] = (time.monotonic(), reason)
        return _fallback(cached, reason)

    _failed.pop(key, None)
    cache_put(key, payload)
    return payload, {"fetched_at": iso(utcnow()), "stale": False}


def _pause_host(host: str, response) -> str:
    """Stop calling a host that refused us for being too busy, and say so once."""
    try:
        detail = str(response.json().get("reason", ""))
    except (ValueError, AttributeError):
        detail = ""
    if "Daily" in detail:  # check again hourly; it clears when the provider's day rolls over
        seconds, limit = 3600, "daily request limit reached, try again tomorrow"
    elif "Hourly" in detail:
        seconds, limit = 600, "hourly request limit reached, try again within the hour"
    else:
        seconds, limit = 70, "too many requests, try again in a minute"
    message = f"{host}: {limit}"
    _limited[host] = (time.monotonic() + seconds, message)
    log.warning("%s. Using saved data where available; not asking again for %d min.",
                message, max(1, seconds // 60))
    return message


def _fallback(cached: CachedData | None, reason: str):
    """The last good copy, marked stale, or an error when there is none."""
    if cached:
        return cached.payload, {"fetched_at": iso(cached.fetched_at), "stale": True}
    raise UpstreamError(reason)


def fetch_text(url: str, timeout: int = 25) -> str:
    """Uncached text download (used for CSV feeds). Errors never expose the URL."""
    try:
        response = _session.get(url, timeout=timeout)
        response.raise_for_status()
        return response.text
    except requests.RequestException as exc:
        raise UpstreamError(f"{urlsplit(url).netloc} {exc.__class__.__name__}") from None
