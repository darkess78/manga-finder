# manga_finder/requests.py

"""Small HTTP helper used by the adapter base class.

The project originally depended on :mod:`requests`, but that dependency
was not declared consistently and caused the CLI to fail before the real
scraping logic even ran. This module keeps the public surface tiny and
uses only the Python standard library so imports stay cheap and
predictable.
"""

from __future__ import annotations

import logging
import ssl
import time
from typing import Mapping
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

__all__ = ["_request"]


def _request(
    url: str,
    *,
    params: Mapping[str, object] | None = None,
    headers: Mapping[str, str] | None = None,
    data: Mapping[str, object] | bytes | None = None,
    method: str = "GET",
    timeout: int = 10,
) -> str:
    """Return the response body as text.

    Retries up to 3 times with exponential back‑off (1, 2, 4 seconds).
    Raises ``RuntimeError`` if the request fails after the final attempt.
    """

    request_url = url
    if params:
        query = urlencode(params, doseq=True)
        separator = "&" if "?" in url else "?"
        request_url = f"{url}{separator}{query}"

    request_headers = dict(headers or {})

    body: bytes | None = None
    if isinstance(data, bytes):
        body = data
    elif data is not None:
        body = urlencode(data, doseq=True).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")

    ssl_context = ssl.create_default_context()
    ssl_context.check_hostname = False
    ssl_context.verify_mode = ssl.CERT_NONE

    backoff = 1
    for attempt in range(3):
        try:
            request = Request(request_url, data=body, headers=request_headers, method=method.upper())
            with urlopen(request, timeout=timeout, context=ssl_context) as response:
                charset = response.headers.get_content_charset() or "utf-8"
                return response.read().decode(charset, errors="replace")
        except HTTPError as exc:
            if 500 <= exc.code <= 599:
                logging.getLogger(__name__).warning("Transient HTTP error %s for %s", exc.code, request_url)
                if attempt == 2:
                    raise RuntimeError(f"Failed to {method.upper()} {request_url!r}: HTTP {exc.code}") from exc
                time.sleep(backoff)
                backoff *= 2
                continue
            logging.getLogger(__name__).warning("HTTP error %s for %s", exc.code, request_url)
            return ""
        except URLError as exc:
            if attempt == 2:
                raise RuntimeError(f"Failed to {method.upper()} {request_url!r}: {exc}") from exc
            time.sleep(backoff)
            backoff *= 2
        except Exception as exc:
            if attempt == 2:
                raise RuntimeError(f"Failed to {method.upper()} {request_url!r}: {exc}") from exc
            time.sleep(backoff)
            backoff *= 2
