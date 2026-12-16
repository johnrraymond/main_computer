"""Shared Coolify HTTP transport; no deployment, Git or CLI dependencies."""
from __future__ import annotations

import json
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

DEFAULT_TIMEOUT_S = 25.0
DEFAULT_RETRIES = 1
DEFAULT_RETRY_SLEEP_S = 2.0


class CoolifyHubDeployError(RuntimeError):
    """Raised when the Hub service cannot be safely planned or applied."""


@dataclass(frozen=True)
class CoolifyResponse:
    ok: bool
    status: int
    method: str
    path: str
    body: Any
    retry_after_s: float | None = None


class CoolifyClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        retries: int = DEFAULT_RETRIES,
        retry_sleep_s: float = DEFAULT_RETRY_SLEEP_S,
    ) -> None:
        clean = str(base_url or "").strip().rstrip("/")
        if not clean.startswith(("http://", "https://")):
            raise CoolifyHubDeployError(f"Coolify URL must start with http:// or https://, got {base_url!r}.")
        self.base_url = clean
        self.token = str(token or "").strip()
        self.timeout_s = float(timeout_s)
        self.retries = max(0, int(retries))
        self.retry_sleep_s = max(0.0, float(retry_sleep_s))

    def request(self, method: str, path: str, payload: Any | None = None) -> CoolifyResponse:
        api_path = path if path.startswith("/") else f"/{path}"
        url = self.base_url + api_path
        data = None
        headers = {
            "Accept": "application/json,text/plain,*/*",
            "Authorization": f"Bearer {self.token}",
        }
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"

        attempts = self.retries + 1
        last_error: BaseException | None = None
        for attempt in range(1, attempts + 1):
            request = urllib.request.Request(url, data=data, headers=headers, method=method.upper())
            try:
                with urllib.request.urlopen(request, timeout=self.timeout_s) as response:
                    raw = response.read().decode("utf-8", errors="replace")
                    return CoolifyResponse(
                        ok=200 <= int(response.status) < 300,
                        status=int(response.status),
                        method=method.upper(),
                        path=api_path,
                        body=parse_response_body(raw),
                    )
            except urllib.error.HTTPError as exc:
                raw = exc.read().decode("utf-8", errors="replace")
                retry_after_s = None
                if int(exc.code) == 429:
                    retry_after = str(exc.headers.get("Retry-After") or "").strip() if exc.headers else ""
                    retry_after_s = parse_retry_after(retry_after)
                return CoolifyResponse(
                    ok=False,
                    status=int(exc.code),
                    method=method.upper(),
                    path=api_path,
                    body=parse_response_body(raw),
                    retry_after_s=retry_after_s,
                )
            except (urllib.error.URLError, TimeoutError, socket.timeout, OSError) as exc:
                last_error = exc
                if attempt < attempts:
                    time.sleep(self.retry_sleep_s)

        return CoolifyResponse(
            ok=False,
            status=0,
            method=method.upper(),
            path=api_path,
            body={
                "error": "request_failed",
                "message": f"Coolify API request failed: {url}: {last_error}",
                "error_type": type(last_error).__name__ if last_error is not None else "unknown",
            },
        )


def parse_response_body(raw: str) -> Any:
    if not raw:
        return ""
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


def parse_retry_after(value: str, now: datetime | None = None) -> float | None:
    """HTTP delay-seconds or HTTP-date, using the shared UTC datetime subset.

    Accept the three HTTP date representations, not general mail dates.
    Preserve numeric delay handling and clamp expired dates to zero.
    """
    value = value.strip()
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    if now is None:
        now = datetime.now(timezone.utc)
    parts = value.split()
    months = {"Jan": "01", "Feb": "02", "Mar": "03", "Apr": "04",
              "May": "05", "Jun": "06", "Jul": "07", "Aug": "08",
              "Sep": "09", "Oct": "10", "Nov": "11", "Dec": "12"}
    obsolete_year = False
    if len(parts) == 6 and parts[0].endswith(",") and parts[5] == "GMT":
        # IMF-fixdate: Sun, 06 Nov 1994 08:49:37 GMT.
        day, month, year, clock = parts[1], parts[2], parts[3], parts[4]
    elif len(parts) == 4 and parts[0].endswith(",") and parts[3] == "GMT":
        # Obsolete RFC 850: Sunday, 06-Nov-94 08:49:37 GMT.
        date = parts[1].split("-")
        if len(date) != 3 or len(date[2]) != 2 or not date[2].isdigit():
            return None
        day, month, clock = date[0], date[1], parts[2]
        obsolete_year = True
        current_year = int(now.isoformat()[:4])
        full_year = current_year // 100 * 100 + int(date[2])
        if full_year < current_year - 49:
            full_year += 100
        if full_year > current_year + 50:
            full_year -= 100
        year = str(full_year)
    elif len(parts) == 5 and not parts[0].endswith(","):
        # Obsolete asctime: Sun Nov  6 08:49:37 1994 (UTC in HTTP).
        day, month, year, clock = parts[2], parts[1], parts[4], parts[3]
    else:
        return None
    if len(day) == 1:
        day = "0" + day
    if month not in months or len(year) != 4 or len(day) != 2 or len(clock) != 8:
        return None
    if not year.isdigit() or not day.isdigit() or clock[2] != ":" or clock[5] != ":":
        return None
    if not clock[:2].isdigit() or not clock[3:5].isdigit() or not clock[6:].isdigit():
        return None
    date_suffix = "-" + months[month] + "-" + day + "T" + clock
    if obsolete_year:
        now_text = now.isoformat()
        # Resolve the exact 50-year boundary using month, day and time.
        if int(year) == int(now_text[:4]) + 50 and date_suffix > now_text[4:19]:
            year = str(int(year) - 100)
    try:
        date = datetime.fromisoformat(year + date_suffix + "+00:00")
        return max(0.0, (date - now).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None
