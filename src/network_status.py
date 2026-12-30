"""Track Scryfall connectivity without background internet probes."""
import threading
import time
from contextlib import contextmanager
import requests
from download_progress import ProgressResponse, activity, request_label
from http_transport import check_restriction, record_success, request_slot
_lock = threading.Lock()
_failed = False
_retry_after = 0.0
_COOLDOWN = 20.0
_MESSAGE = 'Scryfall is offline. You can continue using saved data and images.'

class NetworkUnavailable(requests.ConnectionError):
    """A connection failure or a request suppressed during the retry cooldown."""

def network_failed():
    with _lock:
        return _failed

def _mark_failed():
    global _failed, _retry_after
    with _lock:
        _failed = True
        _retry_after = time.monotonic() + _COOLDOWN

def _mark_reachable():
    global _failed, _retry_after
    with _lock:
        _failed = False
        _retry_after = 0.0

@contextmanager
def tracked_request(method, *args, force=False, bulk=False, cancel=None, **kwargs):
    """Track connection failures, including failures while streaming a response."""
    with _lock:
        cooling_down = _failed and time.monotonic() < _retry_after
    if cooling_down and (not force):
        raise NetworkUnavailable(_MESSAGE)
    try:
        url = str(args[0] if args else kwargs.get('url', ''))
        with request_slot(url, bulk=bulk, cancel=cancel), activity(request_label(url)) as item:
            with method(*args, **kwargs) as response:
                check_restriction(url, response)
                _mark_reachable()
                try:
                    size = int(response.headers.get('Content-Length') or 0)
                except (TypeError, ValueError, AttributeError):
                    size = 0
                item.update(0, size)
                yield ProgressResponse(response, item)
                if isinstance(response.status_code, int) and response.status_code < 400:
                    record_success(url)
    except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError) as error:
        _mark_failed()
        raise NetworkUnavailable(_MESSAGE) from error
