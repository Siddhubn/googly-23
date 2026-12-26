"""Bounded per-source TCP admission before TLS authentication."""
from collections import OrderedDict
import time


class SourceRateLimiter:
    def __init__(self, rate=64, burst=128, max_sources=256):
        self.rate = rate
        self.burst = burst
        self.max_sources = max_sources
        self.sources = OrderedDict()

    def allow(self, source, now=None):
        now = time.monotonic() if now is None else now
        previous = self.sources.pop(source, None)
        tokens = self.burst if previous is None else min(
            self.burst, previous[0] + max(0, now - previous[1]) * self.rate)
        allowed = tokens >= 1
        self.sources[source] = (tokens - 1 if allowed else tokens, now)
        if len(self.sources) > self.max_sources:
            self.sources.popitem(last=False)
        return allowed
