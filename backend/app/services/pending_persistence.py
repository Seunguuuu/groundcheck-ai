"""Bounded, temporary retention of final responses after a failed SQL save.

This is NOT a durable queue: restart/expiry/eviction loses retained responses.
Keep a browser JSON backup. No inference, network, SQL, credentials or disk I/O.
"""
from collections import OrderedDict
from copy import deepcopy
import json
from threading import Lock
import time


class PendingRunStore:
    def __init__(self, *, max_entries=100, max_bytes=32_000_000, ttl=3600, clock=time.monotonic):
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        self.ttl = ttl
        self._clock = clock
        self._lock = Lock()
        self._items = OrderedDict()
        self._bytes = 0

    def _discard(self, key):
        item = self._items.pop(key, None)
        if item is not None:
            self._bytes -= item[2]

    def _expire(self):
        now = self._clock()
        for key, item in list(self._items.items()):
            if now >= item[0]:
                self._discard(key)

    def put(self, state):
        try:
            frozen = deepcopy(state)
            key = frozen['thread_id']
            size = len(json.dumps(frozen, ensure_ascii=False).encode('utf-8'))
        except (KeyError, TypeError, ValueError):
            return False
        if size > self.max_bytes or self.max_entries < 1:
            return False
        with self._lock:
            self._expire()
            self._discard(key)
            while self._items and (len(self._items) >= self.max_entries or self._bytes + size > self.max_bytes):
                self._discard(next(iter(self._items)))
            self._items[key] = (self._clock() + self.ttl, frozen, size)
            self._bytes += size
        return True

    def get(self, thread_id):
        with self._lock:
            self._expire()
            item = self._items.get(thread_id)
            return deepcopy(item[1]) if item is not None else None

    def discard(self, thread_id):
        with self._lock:
            self._discard(thread_id)

    def clear(self):
        with self._lock:
            self._items.clear()
            self._bytes = 0
