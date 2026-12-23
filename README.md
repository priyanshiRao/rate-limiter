# Rate limiter

Allows at most `N` calls per second, shared safely between threads. Python 3, no dependencies.

```python
from rate_limiter import RateLimiter

limiter = RateLimiter(10)       # one shared instance per sales channel

if limiter.allow_request():     # allowRequest() also works
    call_channel_api()
else:
    ...                         # over the limit: retry later or queue
```

Run the tests with `python3 -m unittest -v` (about 5 seconds).

## How it works

The limiter remembers the times of the last `N` allowed calls. If the oldest of
them is less than one second old, all `N` slots are in use and the call is
rejected. Otherwise the oldest time is dropped, the new one is stored, and the
call is allowed. Each decision takes constant time; memory is `N` timestamps.

I chose this over a counter that resets every second. With a counter, `N` calls
at 0.9s and `N` more at 1.1s would both pass: `2N` calls within 0.2 seconds.
Here, no one-second window can contain more than `N` allowed calls, wherever it starts.

## How it is safe for many threads

The danger is "check, then act": two threads both see one free slot and both
take it. To prevent that, reading the clock, checking the limit and recording
the call all happen while holding one lock, so only one thread decides at a time.

- The clock is read *inside* the lock. Otherwise a thread could read the time,
  wait for the lock, and store an old timestamp after a newer one.
- The clock is monotonic, so changes to the system time cannot affect the limit.
- The lock covers only the decision, never the API call, so it is held briefly.
- I did not rely on Python's GIL: it does not make a sequence of steps atomic.

The tests race 50 threads for 5 slots, and show that the same race goes over
the limit when the lock is removed. Another runs 32 threads against the real
clock and checks every one-second window.

## What I was unsure about

- **Meaning of "a single second".** I read it as any one-second window, the
  strict reading. If the channel counts per calendar second, this is still safe,
  but may reject some calls the channel would have accepted.
- **Decision time versus arrival time.** The limit applies when a call is
  *allowed*. Network delays can bunch calls up so that the channel sees slightly
  more than `N` in a second. Setting `N` a little below the real limit helps.
- **Several processes or servers.** Each process has its own limiter, so together
  they could exceed the limit. That would need shared state, such as Redis.
- **Fairness.** When threads compete, there is no guarantee about which one wins.
- **Rejected calls.** The method returns `False` immediately and does not wait;
  retrying is left to the caller. Rejected calls do not use up the limit.
