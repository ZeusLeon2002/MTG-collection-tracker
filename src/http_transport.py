"""Shared request pacing and reusable connections for Scryfall."""
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
import requests
from requests.adapters import HTTPAdapter
from i18n import tr
_local = threading.local()
_condition = threading.Condition()
_api_next = 0.0
_image_next = 0.0
_active = 0
_bulk_active = 0
_window = 4
_successes = 0
_blocked = {'api': 0.0, 'image': 0.0, 'other': 0.0}

class ServiceRestricted(requests.RequestException):
    """The service asked us to stop sending requests."""

    def __init__(self, status, seconds):
        self.status = status
        self.seconds = seconds
        super().__init__(tr('Scryfall rate limited requests (HTTP {status}). Wait at least {seconds} seconds before retrying.').format(status=status, seconds=f'{seconds:.0f}'))

class RequestCancelled(requests.RequestException):
    pass

def _kind(url):
    host = (urlsplit(url).hostname or '').lower()
    if host == 'api.scryfall.com':
        return 'api'
    if host in {'cards.scryfall.io', 'c1.scryfall.com'}:
        return 'image'
    return 'other'

def pooled_get(url, **kwargs):
    """Each worker owns its session, allowing HTTP keep-alive without sharing cookies."""
    if not hasattr(_local, 'session'):
        session = requests.Session()
        session.mount('https://', HTTPAdapter(pool_connections=4, pool_maxsize=2, max_retries=0))
        _local.session = session
    return _local.session.get(url, **kwargs)

def _retry_seconds(value, default):
    try:
        return max(default, float(value))
    except (TypeError, ValueError):
        try:
            date = parsedate_to_datetime(value)
            return max(default, (date - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return default

def check_restriction(url, response):
    global _window, _successes
    status = response.status_code
    if not isinstance(status, int) or status not in (403, 429):
        return
    kind = _kind(url)
    seconds = _retry_seconds(response.headers.get('Retry-After'), 60 if status == 429 else 300)
    with _condition:
        _blocked[kind] = max(_blocked[kind], time.monotonic() + seconds)
        if kind == 'image':
            _window = max(1, _window // 2)
            _successes = 0
        _condition.notify_all()
    raise ServiceRestricted(status, seconds)

@contextmanager
def request_slot(url, bulk=False, cancel=None):
    """Limit API starts, adapt image concurrency, and reserve capacity for previews."""
    global _api_next, _image_next, _active, _bulk_active, _window, _successes
    kind = _kind(url)
    acquired = False
    with _condition:
        while True:
            if cancel is not None and cancel.is_set():
                raise RequestCancelled('Request canceled.')
            now = time.monotonic()
            if _blocked[kind] > now:
                raise ServiceRestricted(429, _blocked[kind] - now)
            if kind == 'api':
                delay = _api_next - now
                if delay <= 0:
                    _api_next = now + 0.125
                    break
            elif kind == 'image':
                bulk_limit = max(1, _window - 2)
                capacity = _active < _window and (not bulk or _bulk_active < bulk_limit)
                delay = _image_next - now
                if capacity and delay <= 0:
                    _active += 1
                    _bulk_active += int(bulk)
                    _image_next = now + 0.02
                    acquired = True
                    break
                if not capacity:
                    delay = 0.1
            else:
                break
            _condition.wait(min(max(delay, 0.001), 0.1))
    try:
        yield
    finally:
        if acquired:
            with _condition:
                _active -= 1
                _bulk_active -= int(bulk)
                _condition.notify_all()

def record_success(url):
    global _window, _successes
    if _kind(url) != 'image':
        return
    with _condition:
        _successes += 1
        if _successes >= 24 and _window < 16:
            _window += 1
            _successes = 0
            _condition.notify_all()
