"""Thread-safe download activity reporting for the desktop interface."""
import itertools
import threading
import time
from contextlib import contextmanager
from typing import Any
_lock = threading.Lock()
_ids = itertools.count(1)
_active = {}

def format_bytes(value):
    value = max(0, value)
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if value < 1000 or unit == 'TB':
            return f'{value:.1f} {unit}' if unit != 'B' else f'{value:.0f} B'
        value /= 1000
    return ''

class Activity:

    def __init__(self, label, total=0, unit='bytes', priority=0):
        self.id = next(_ids)
        self.label = label
        self.total = max(0, total)
        self.unit = unit
        self.priority = priority
        self.done = 0
        self.detail = ''
        self.started = time.monotonic()

    def update(self, done, total=None, detail=None):
        with _lock:
            self.done = max(0, done)
            if total is not None:
                self.total = max(0, total)
            if detail is not None:
                self.detail = detail

    def advance(self, amount):
        with _lock:
            self.done += max(0, amount)

@contextmanager
def activity(label, total=0, unit='bytes', priority=0):
    item = Activity(label, total, unit, priority)
    with _lock:
        _active[item.id] = item
    try:
        yield item
    finally:
        with _lock:
            _active.pop(item.id, None)

def current_activity():
    """Prefer a batch operation over its individual HTTP requests."""
    with _lock:
        if not _active:
            return None
        item = max(_active.values(), key=lambda a: (a.priority, -a.id))
        return (item.label, item.done, item.total, item.unit, item.detail)

def request_label(url):
    if 'bulk-data' in url:
        return 'Checking catalog'
    if 'data.scryfall.io' in url:
        return 'Downloading catalog'
    if 'cards.scryfall.io' in url or 'c1.scryfall.com' in url:
        return 'Downloading image'
    if '/cards/collection' in url:
        return 'Downloading rules'
    return 'Checking Scryfall'

class _ProgressRaw:

    def __init__(self, raw, item):
        self.raw = raw
        self.item = item

    def read(self, *args, **kwargs):
        data = self.raw.read(*args, **kwargs)
        if data:
            self.item.advance(len(data))
        return data

    def __getattr__(self, name):
        return getattr(self.raw, name)

class ProgressResponse:
    """Delegate response methods while measuring streamed bytes."""

    def __init__(self, response, item):
        self.response = response
        self.item = item

    @property
    def raw(self) -> Any:
        return _ProgressRaw(self.response.raw, self.item)

    def iter_content(self, *args, **kwargs):
        for chunk in self.response.iter_content(*args, **kwargs):
            if chunk:
                self.item.advance(len(chunk))
            yield chunk

    def __getattr__(self, name):
        return getattr(self.response, name)
