"""Per-process bounded Wikipedia request queue, success cache and 429 cooldown.

No credentials, quota bypass or unbounded sleep/retry. Long cooldowns fail fast
so other providers can finish. A shared service is needed for multi-process limits.
"""
from collections import OrderedDict
from copy import deepcopy
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from threading import Lock
import time
import math
from urllib.error import HTTPError


class WikipediaTransport:
    def __init__(self, *, interval=1.0, ttl=3600, capacity=128, retries=1,
                 max_inline_wait=2.0, clock=time.monotonic, sleep=time.sleep, wall=time.time):
        self.interval=max(0., interval)
        self.ttl=max(0., ttl)
        self.capacity=max(1, capacity)
        self.retries=max(0, min(1, retries))
        self.max_inline_wait=max(0., min(5., max_inline_wait))
        self.clock,self.sleep,self.wall=clock,sleep,wall
        self.lock=Lock()
        self.cache=OrderedDict()
        self.next_request=0.
        self.cooldown=0.

    def retry_seconds(self, value):
        try:
            seconds=float(value)
            if not math.isfinite(seconds):return 2.
            return max(0., seconds)
        except (TypeError, ValueError):
            try:
                stamp=parsedate_to_datetime(value)
                if stamp.tzinfo is None:stamp=stamp.replace(tzinfo=timezone.utc)
                return max(0., stamp.timestamp()-self.wall())
            except (TypeError, ValueError, OverflowError):
                return 2.

    def get(self, url, loader):
        # Holding one lock also coalesces simultaneous identical successful calls.
        with self.lock:
            cached=self.cache.get(url)
            if cached and self.clock()-cached[0]<self.ttl:
                self.cache.move_to_end(url)
                return deepcopy(cached[1]), {'cache_hit':True,'requests':0,'fetched_at':cached[2]}
            if self.cooldown>self.clock():
                raise HTTPError(url,429,'Wikipedia cooldown',
                    {'Retry-After':str(max(1,int(self.cooldown-self.clock())+1))},None)
            for attempt in range(self.retries+1):
                wait=max(0.,self.next_request-self.clock())
                if wait:self.sleep(wait)
                self.next_request=self.clock()+self.interval
                try:
                    payload=loader()
                except HTTPError as error:
                    if error.code!=429:raise
                    delay=self.retry_seconds((error.headers or {}).get('Retry-After'))
                    self.cooldown=max(self.cooldown,self.clock()+max(delay,self.interval))
                    if attempt>=self.retries or delay>self.max_inline_wait:raise
                    self.sleep(max(0.,self.cooldown-self.clock()))
                    continue
                stamp=datetime.fromtimestamp(self.wall(),timezone.utc).isoformat()
                self.cache[url]=(self.clock(),deepcopy(payload),stamp)
                self.cache.move_to_end(url)
                while len(self.cache)>self.capacity:self.cache.popitem(last=False)
                return payload,{'cache_hit':False,'requests':attempt+1,'fetched_at':stamp}
