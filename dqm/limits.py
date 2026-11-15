"""Process-local sliding-window rate limits. ponytail: per process, so N API workers allow N x the limit;
move the counters to PostgreSQL/Redis if you scale out."""
import collections, os, time

_b: dict[str, collections.deque] = collections.defaultdict(collections.deque)


def env(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


def _prune(key: str, window: float) -> collections.deque:
    q, now = _b[key], time.monotonic()
    while q and now - q[0] > window:
        q.popleft()
    if not q:
        _b.pop(key, None)  # don't keep idle keys forever
    return q


def count(key: str, window: float = 60.0) -> int:
    return len(_prune(key, window))


def record(key: str):
    _b[key].append(time.monotonic())


def _sweep(window: float):
    now = time.monotonic()
    for k in [k for k, q in _b.items() if not q or now - q[-1] > window]:
        del _b[k]


def hit(key: str, limit: float, window: float = 60.0) -> float | None:
    """Record a request. None if allowed, else seconds until a slot frees up."""
    if len(_b) > 5000:  # idle keys are only dropped when touched again; clear them in bulk so rotating IPs cannot grow this forever
        _sweep(window)
    q = _prune(key, window)
    if len(q) >= limit:
        return max(1.0, window - (time.monotonic() - q[0]))
    record(key)
    return None


def reset():
    _b.clear()
