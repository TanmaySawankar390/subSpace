import logging
import time
from collections import deque
from datetime import date

import requests

logger = logging.getLogger(__name__)

PROSPEO_BASE_URL = "https://api.prospeo.io"
NON_RETRYABLE_STATUS = {401, 402, 404}

# Prospeo plan limits (search + enrich share these per API key)
MAX_REQUESTS_PER_SECOND = 1
MAX_REQUESTS_PER_MINUTE = 20
MAX_REQUESTS_PER_DAY = 50
MIN_INTERVAL_SECONDS = 1.1
MAX_RATE_LIMIT_RETRIES = 8
INITIAL_RATE_LIMIT_BACKOFF = 5.0


class ProspeoAPIError(Exception):
    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        super().__init__(message)


class ProspeoRateLimited(Exception):
    pass


class ProspeoCreditsExhausted(RuntimeError):
    pass


class _KeyRateTracker:

    def __init__(self, key_label: str):
        self.key_label = key_label
        self.last_request_at: float = 0.0
        self.minute_requests: deque[float] = deque()
        self.day_date: date = date.today()
        self.day_count: int = 0
        self.blocked_until: float = 0.0

    def _reset_day_if_needed(self) -> None:
        today = date.today()
        if today != self.day_date:
            self.day_date = today
            self.day_count = 0

    def _prune_minute_window(self) -> None:
        cutoff = time.time() - 60.0
        while self.minute_requests and self.minute_requests[0] <= cutoff:
            self.minute_requests.popleft()

    @property
    def daily_remaining(self) -> int:
        self._reset_day_if_needed()
        return max(0, MAX_REQUESTS_PER_DAY - self.day_count)

    @property
    def minute_remaining(self) -> int:
        self._prune_minute_window()
        return max(0, MAX_REQUESTS_PER_MINUTE - len(self.minute_requests))

    def is_daily_exhausted(self) -> bool:
        self._reset_day_if_needed()
        return self.day_count >= MAX_REQUESTS_PER_DAY

    def wait_time_until_available(self) -> float:
        self._reset_day_if_needed()
        if self.is_daily_exhausted():
            return float("inf")

        wait = max(0.0, self.blocked_until - time.time())
        if self.last_request_at > 0:
            wait = max(wait, MIN_INTERVAL_SECONDS - (time.time() - self.last_request_at))

        self._prune_minute_window()
        if len(self.minute_requests) >= MAX_REQUESTS_PER_MINUTE:
            wait = max(wait, self.minute_requests[0] + 60.0 - time.time())

        return wait

    def acquire(self) -> bool:
        self._reset_day_if_needed()
        if self.is_daily_exhausted():
            logger.warning("Prospeo key %s: daily limit reached (%d/day)", self.key_label, MAX_REQUESTS_PER_DAY)
            return False

        while True:
            wait = self.wait_time_until_available()
            if wait == float("inf"):
                return False
            if wait > 0:
                logger.info("Prospeo key %s: waiting %.1fs before next request", self.key_label, wait)
                time.sleep(wait)

            self._prune_minute_window()
            if self.last_request_at <= 0 or (time.time() - self.last_request_at) >= MIN_INTERVAL_SECONDS:
                if len(self.minute_requests) < MAX_REQUESTS_PER_MINUTE:
                    break

        now = time.time()
        self.last_request_at = now
        self.minute_requests.append(now)
        self.day_count += 1
        return True

    def rollback_last_acquire(self) -> None:
        self.day_count = max(0, self.day_count - 1)
        if self.minute_requests:
            self.minute_requests.pop()

    def penalize(self, wait_seconds: float) -> None:
        self.blocked_until = max(self.blocked_until, time.time() + wait_seconds)


class ProspeoClient:

    def __init__(self, api_keys: list[str]):
        keys = [k.strip() for k in api_keys if k and k.strip()]
        if not keys:
            raise ValueError("At least one Prospeo API key is required")
        self.keys = keys
        self._index = 0
        self._trackers = [_KeyRateTracker(f"#{i + 1}") for i in range(len(keys))]
        logger.info(
            "Prospeo client initialized (%d key(s), %d/s, %d/min, %d/day per key)",
            len(self.keys),
            MAX_REQUESTS_PER_SECOND,
            MAX_REQUESTS_PER_MINUTE,
            MAX_REQUESTS_PER_DAY,
        )

    @property
    def active_key_index(self) -> int:
        return self._index

    def _tracker(self) -> _KeyRateTracker:
        return self._trackers[self._index]

    def _current_key(self) -> str:
        return self.keys[self._index]

    def _is_rate_limited_response(self, resp: requests.Response) -> bool:
        if resp.status_code == 429:
            return True
        if resp.status_code == 400:
            try:
                return resp.json().get("error_code") == "RATE_LIMITED"
            except (ValueError, requests.exceptions.JSONDecodeError):
                pass
        return False

    def _retry_after_seconds(self, resp: requests.Response, attempt: int) -> float:
        retry_after = resp.headers.get("Retry-After")
        if retry_after:
            try:
                return max(float(retry_after), MIN_INTERVAL_SECONDS)
            except ValueError:
                pass
        return INITIAL_RATE_LIMIT_BACKOFF * (2 ** min(attempt, 4))

    def _find_best_key_index(self) -> int | None:
        best_idx: int | None = None
        best_wait = float("inf")

        for i, tracker in enumerate(self._trackers):
            if tracker.is_daily_exhausted():
                continue
            wait = tracker.wait_time_until_available()
            if wait < best_wait:
                best_wait = wait
                best_idx = i

        return best_idx

    def rotate_key(self, reason: str = "rate limit") -> bool:
        if len(self.keys) < 2:
            return False
        start = self._index
        for _ in range(len(self.keys) - 1):
            self._index = (self._index + 1) % len(self.keys)
            if not self._trackers[self._index].is_daily_exhausted():
                logger.warning(
                    "Prospeo %s: switched to API key %d/%d",
                    reason,
                    self._index + 1,
                    len(self.keys),
                )
                return True
            if self._index == start:
                break
        return False

    def _acquire_slot(self) -> None:
        best = self._find_best_key_index()
        if best is None:
            raise ProspeoRateLimited(
                f"All Prospeo keys exhausted daily limit ({MAX_REQUESTS_PER_DAY}/day each)"
            )

        self._index = best
        if not self._trackers[self._index].acquire():
            if self.rotate_key("daily limit on current key"):
                if not self._trackers[self._index].acquire():
                    raise ProspeoRateLimited("Could not acquire slot after key rotation")
            else:
                raise ProspeoRateLimited(
                    f"All Prospeo keys exhausted daily limit ({MAX_REQUESTS_PER_DAY}/day each)"
                )

    def post(self, path: str, payload: dict) -> dict:
        path = path if path.startswith("/") else f"/{path}"
        rate_limit_attempt = 0

        while True:
            self._acquire_slot()
            tracker = self._tracker()

            headers = {"X-KEY": self._current_key(), "Content-Type": "application/json"}
            resp = requests.post(
                f"{PROSPEO_BASE_URL}{path}",
                headers=headers,
                json=payload,
                timeout=30,
            )

            if self._is_rate_limited_response(resp):
                tracker.rollback_last_acquire()
                rate_limit_attempt += 1

                if rate_limit_attempt > MAX_RATE_LIMIT_RETRIES:
                    raise ProspeoRateLimited(
                        f"Prospeo rate limited after {MAX_RATE_LIMIT_RETRIES} retries"
                    )

                wait = self._retry_after_seconds(resp, rate_limit_attempt)
                tracker.penalize(wait)
                logger.warning(
                    "Prospeo rate limited on key %d/%d, backing off %.1fs (retry %d/%d)",
                    self._index + 1,
                    len(self.keys),
                    wait,
                    rate_limit_attempt,
                    MAX_RATE_LIMIT_RETRIES,
                )
                time.sleep(wait)

                if rate_limit_attempt % 2 == 0:
                    self.rotate_key("API rate limit response")
                continue

            if resp.status_code in NON_RETRYABLE_STATUS:
                tracker.rollback_last_acquire()
                raise ProspeoAPIError(resp.status_code, resp.text)

            if resp.status_code == 400:
                return resp.json()

            if resp.status_code >= 400:
                tracker.rollback_last_acquire()
                resp.raise_for_status()

            return resp.json()

    def usage_summary(self) -> str:
        parts = []
        for i, tracker in enumerate(self._trackers):
            tracker._reset_day_if_needed()
            tracker._prune_minute_window()
            parts.append(
                f"key{i + 1}: {tracker.day_count}/{MAX_REQUESTS_PER_DAY} day, "
                f"{len(tracker.minute_requests)}/{MAX_REQUESTS_PER_MINUTE} min"
            )
        return "; ".join(parts)
