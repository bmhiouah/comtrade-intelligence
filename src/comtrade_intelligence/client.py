"""Official HTTP API with bounded retries, header-only authentication and no body logs."""

from __future__ import annotations

import logging
import random
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Callable

from .config import ApiConfig

BASE_URL = "https://comtradeapi.un.org"
REFERENCE_PATH = "/files/v1/app/reference/"
log = logging.getLogger(__name__)


class ApiError(RuntimeError):
    pass


class AuthenticationError(ApiError):
    pass


@dataclass(frozen=True)
class Response:
    url: str
    body: bytes
    fetched_at: str
    status: int = 200


def retry_after(value: str | None, now: datetime | None = None) -> float:
    if not value:
        return 0.0
    try:
        return max(0.0, float(value))
    except ValueError:
        try:
            return max(0.0, (parsedate_to_datetime(value) - (now or datetime.now(UTC))).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return 0.0


class Client:
    def __init__(self, api: ApiConfig, key: str | None, reserve: Callable[[], float],
                 opener: Callable | None = None, sleep: Callable = time.sleep):
        self.api, self._key, self._reserve = api, key, reserve
        if key and any(not 33 <= ord(c) <= 126 for c in key):
            raise AuthenticationError("Format de clé invalide; valeur masquée")
        self._open, self._sleep = opener or official_opener(), sleep

    def get(self, path: str, params: dict | None = None, authenticated: bool = False) -> Response:
        if not path.startswith(("/public/v1/", "/data/v1/", REFERENCE_PATH)):
            raise ApiError("Chemin API non autorisé")
        if authenticated and not self._key:
            raise AuthenticationError("Clé COMTRADE_API_KEY absente")
        url = BASE_URL + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        headers = {"Accept": "application/json", "User-Agent": "comtrade-intelligence/0.1.0"}
        if authenticated:
            headers["Ocp-Apim-Subscription-Key"] = self._key
        for attempt in range(self.api.max_attempts):
            delay = self._reserve()
            if delay > 0:
                log.info("Régulation API: attente %.1f s", delay)
                self._sleep(delay)
            try:
                # No redirects: never forward a subscription header to another host.
                with self._open(urllib.request.Request(url, headers=headers),
                                timeout=self.api.timeout_seconds) as r:
                    return Response(url, r.read(), datetime.now(UTC).isoformat(), r.status)
            except urllib.error.HTTPError as e:
                status = e.code
                after = retry_after(e.headers.get("Retry-After"))
                e.close()
                if status in {401, 403}:
                    raise AuthenticationError(f"Authentification refusée (HTTP {status}); vérifier la clé et l’abonnement") from None
                if status not in {408, 429, 500, 502, 503, 504}:
                    raise ApiError(f"Requête refusée (HTTP {status})") from None
            except (urllib.error.URLError, TimeoutError, OSError):
                status, after = "réseau", 0.0
            if attempt + 1 == self.api.max_attempts:
                raise ApiError(f"API indisponible après {self.api.max_attempts} tentatives ({status})") from None
            delay = max(after, min(60.0, 2 ** (attempt + 1)) + random.uniform(0, 0.5))
            if delay > 900:
                raise ApiError("Retry-After > 15 minutes: relancer plus tard pour reprendre")
            log.warning("API %s, nouvelle tentative dans %.1f s", status, delay)
            self._sleep(delay)
        raise AssertionError("unreachable")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def official_opener():
    return urllib.request.build_opener(NoRedirect()).open
