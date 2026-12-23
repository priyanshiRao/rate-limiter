import threading
import time
import unittest
from collections import deque

from rate_limiter import WINDOW_NS, RateLimiter


class FakeClock:
    def __init__(self):
        self.now = 0

    def __call__(self):
        return self.now


class NoLock:
    """Stands in for the real lock to show what happens without one."""

    def __enter__(self):
        pass

    def __exit__(self, *exc):
        pass


def run_threads(count, work):
    """Start `count` threads together, wait for them, and re-raise any error."""
    barrier = threading.Barrier(count)
    errors = []

    def runner():
        try:
            barrier.wait()
            work()
        except Exception as e:
            errors.append(e)

    threads = [threading.Thread(target=runner) for _ in range(count)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if errors:
        raise errors[0]


class SingleThreadTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()

    def test_allows_n_then_rejects(self):
        limiter = RateLimiter(3, self.clock)
        self.assertEqual([limiter.allow_request() for _ in range(5)],
                         [True, True, True, False, False])

    def test_allows_again_after_exactly_one_second(self):
        limiter = RateLimiter(1, self.clock)
        self.assertTrue(limiter.allow_request())
        self.clock.now = WINDOW_NS - 1
        self.assertFalse(limiter.allow_request())
        self.clock.now = WINDOW_NS
        self.assertTrue(limiter.allow_request())

    def test_no_double_burst_across_a_second_boundary(self):
        # A counter reset every second would allow 10 calls within 0.2s here.
        limiter = RateLimiter(5, self.clock)
        self.clock.now = int(0.9 * WINDOW_NS)
        self.assertEqual(sum(limiter.allow_request() for _ in range(5)), 5)
        self.clock.now = int(1.1 * WINDOW_NS)
        self.assertEqual(sum(limiter.allow_request() for _ in range(5)), 0)

    def test_rejected_calls_do_not_use_up_the_limit(self):
        limiter = RateLimiter(1, self.clock)
        limiter.allow_request()
        for ms in range(1, 1000):
            self.clock.now = ms * 1_000_000
            self.assertFalse(limiter.allow_request())
        self.clock.now = WINDOW_NS
        self.assertTrue(limiter.allow_request())

    def test_invalid_limits(self):
        for bad in (0, -1, 1.5, "5", None, True):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                RateLimiter(bad)

    def test_name_from_problem_statement(self):
        self.assertTrue(RateLimiter(1).allowRequest())


class ConcurrencyTests(unittest.TestCase):
    @staticmethod
    def allowed_with_slow_clock(remove_lock):
        """50 threads, limit 5, time frozen. The clock pauses mid-decision, which
        invites other threads in at the worst possible moment."""
        def slow_clock():
            time.sleep(0.001)
            return 0

        limiter = RateLimiter(5, slow_clock)
        if remove_lock:
            limiter._lock = NoLock()
            # Without a lock the check and the append can interleave.
            class PausingDeque(deque):
                def append(self, item):
                    time.sleep(0.001)
                    super().append(item)
            limiter._allowed = PausingDeque()

        results = []
        run_threads(50, lambda: results.append(limiter.allow_request()))
        return sum(results)

    def test_exactly_n_allowed_when_threads_race(self):
        for _ in range(20):
            self.assertEqual(self.allowed_with_slow_clock(remove_lock=False), 5)

    def test_same_race_breaks_the_limit_without_the_lock(self):
        # Shows the lock is needed and that the test above can detect its absence.
        self.assertGreater(self.allowed_with_slow_clock(remove_lock=True), 5)

    def test_real_clock_never_exceeds_n_in_any_second(self):
        limit, seconds = 100, 3.5
        allowed_at = []

        limiter = RateLimiter(limit)

        class RecordingDeque(deque):
            def append(self, item):
                allowed_at.append(item)
                super().append(item)

        limiter._allowed = RecordingDeque()
        deadline = time.monotonic() + seconds

        def hammer():
            while time.monotonic() < deadline:
                limiter.allow_request()

        run_threads(32, hammer)

        for first, later in zip(allowed_at, allowed_at[limit:]):
            self.assertGreaterEqual(later - first, WINDOW_NS)
        # It must also not be needlessly strict: 4 full windows start in 3.5s.
        self.assertEqual(len(allowed_at), 4 * limit)


if __name__ == "__main__":
    unittest.main()
