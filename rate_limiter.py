"""Thread-safe rate limiter: at most N allowed calls in any one-second window."""

import threading
import time
from collections import deque

WINDOW_NS = 1_000_000_000  # one second


class RateLimiter:
    """Share one instance per sales channel between all threads calling it."""

    def __init__(self, limit, clock=time.monotonic_ns):
        """
        limit: maximum allowed calls per second (N), a positive integer.
        clock: returns nanoseconds and never goes backwards; replaceable in tests.
        """
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("limit must be a positive integer")
        self._limit = limit
        self._clock = clock
        self._lock = threading.Lock()
        self._allowed = deque()  # times of the most recent allowed calls, oldest first

    def allow_request(self):
        """Return True if the call may go ahead now, False if it would exceed the limit."""
        with self._lock:
            # Read the clock inside the lock, so timestamps are stored in order.
            now = self._clock()

            if len(self._allowed) == self._limit:
                # The oldest of the last N allowed calls decides: if it is less
                # than a second old, all N are, and one more would be too many.
                if now - self._allowed[0] < WINDOW_NS:
                    return False
                self._allowed.popleft()

            self._allowed.append(now)
            return True

    allowRequest = allow_request  # the name used in the problem statement
