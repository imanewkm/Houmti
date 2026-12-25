"""How often one phone or one address may do something. Kept in memory: a restart starts again from zero."""
import time
from collections import defaultdict, deque

from fastapi import HTTPException

# Our choices. Many phones can share one address (an event's Wi-Fi, a mobile operator), so that limit is wide.
PHOTOS = 60, 10 * 60  # per address
REPORTS = 10, 60 * 60  # per phone
_seen = defaultdict(deque)


def allow(key, limit):
    most, seconds = limit
    now = time.time()
    if len(_seen) > 10_000:  # forget those who have been quiet for a long time
        for k in [k for k, times in _seen.items() if not times or now - times[-1] > 3600]:
            del _seen[k]
    times = _seen[key]
    while times and now - times[0] > seconds:
        times.popleft()
    if len(times) >= most:
        minutes = max(1, round((seconds - (now - times[0])) / 60))
        raise HTTPException(429, f"Too many in a short time. Try again in {minutes} min.")
    times.append(now)
