"""HTTP GET for the data sources: retries brief network failures, then raises."""

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

# BPstat answers Python's default user agent with 403, so send a browser-like one.
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; mare-dashboard)", "Accept": "application/json"}
WAITS = (5, 30)  # seconds before the second and third attempts
# Hosts that gave no answer to every attempt earlier in this process (one fetch run). A later request to one of them
# fails at once: three justice-statistics series whose host was down took about 305 s each on 15 Dec 2026, which
# spent the run's fetch budget, so patents and a dozen other series were never fetched.
DEAD_HOSTS: set[str] = set()


def get_bytes(url: str, params: dict | list | None = None, timeout: int = 90, waits: tuple = WAITS) -> bytes:
    """`waits` sets the retries; news feeds pass short ones, since the next run catches up."""
    if params:
        url = f"{url}?{urllib.parse.urlencode(params, doseq=True)}"
    host = urllib.parse.urlsplit(url).hostname or ""
    if host in DEAD_HOSTS:
        raise RuntimeError(f"no answer from {url}: {host} gave no answer earlier in this run")
    for attempt in range(len(waits) + 1):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            # 429 (too many requests) and 5xx pass with time; other codes do not.
            if (e.code < 500 and e.code != 429) or attempt == len(waits):
                raise RuntimeError(f"HTTP {e.code} from {url}") from e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if attempt == len(waits):
                DEAD_HOSTS.add(host)
                raise RuntimeError(f"no answer from {url}: {e}") from e
        time.sleep(waits[attempt])
    raise AssertionError("unreachable")


def get_json(url: str, params: dict | list | None = None) -> Any:
    return json.loads(get_bytes(url, params).decode("utf-8"))
