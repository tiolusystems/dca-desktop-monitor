"""Rate-limited discovery for the official GitHub release channel."""
from datetime import timezone
from email.utils import parsedate_to_datetime
import json
import math
import re
from threading import Lock
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


RELEASE_REPO = "tiolusystems/dca-desktop-monitor"
RELEASE_ENDPOINT = f"https://api.github.com/repos/{RELEASE_REPO}/releases/latest"
RELEASE_PAGE = f"https://github.com/{RELEASE_REPO}/releases/latest"
VERSION_PATTERN = re.compile(r"^v?([0-9]+\.[0-9]+\.[0-9]+)$")
HEADERS = {"User-Agent": "DCA-Monitor-Desktop"}
CACHE_SECONDS = 300
RETRY_SECONDS = 60
NETWORK_ERRORS = (URLError, OSError, ValueError)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _open(request):
    return build_opener(_NoRedirect()).open(request, timeout=8)


def _latest_web_version():
    try:
        with _open(Request(RELEASE_PAGE, headers=HEADERS, method="HEAD")):
            return None
    except HTTPError as exc:
        with exc:
            if exc.code not in (301, 302, 303, 307, 308):
                return None
            location = (exc.headers or {}).get("Location", "")
            match = re.fullmatch(
                rf"https://github\.com/{re.escape(RELEASE_REPO)}/releases/tag/v([0-9]+\.[0-9]+\.[0-9]+)",
                location,
            )
            return match.group(1) if match else None
    except NETWORK_ERRORS:
        return None


def _retry_delay(headers, now):
    delays = [RETRY_SECONDS]
    retry = headers.get("Retry-After", "").strip()
    if retry.isascii() and retry.isdecimal():
        try:
            delays.append(float(retry))
        except ValueError:
            pass
    elif retry:
        try:
            date = parsedate_to_datetime(retry)
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            delays.append(date.timestamp() - now)
        except (ValueError, OverflowError, OSError):
            pass
    if headers.get("X-RateLimit-Remaining") == "0":
        try:
            delays.append(float(headers["X-RateLimit-Reset"]) - now)
        except (KeyError, ValueError):
            pass
    return math.ceil(max(delay for delay in delays if math.isfinite(delay)))


def http_problem(exc):
    headers = exc.headers or {}
    if exc.code == 404:
        return "sem_release", "Nenhuma versão estável publicada no canal oficial."
    if exc.code in (403, 429):
        primary = headers.get("X-RateLimit-Remaining") == "0"
        limited = exc.code == 429 or primary or headers.get("Retry-After") is not None
        if not limited:
            try:
                body = exc.read(8192).lower() if exc.fp else b""
            except OSError:
                body = b""
            limited = b"rate limit" in body or b"abuse detection" in body
        if limited:
            detail = "cota da API esgotada" if primary else "limite de requisições da API"
            return "limite_api", f"HTTP {exc.code}: {detail} do GitHub atingido."
        return "acesso_negado", "HTTP 403: acesso à API do GitHub negado sem indicação de limite."
    return "erro_rede", f"HTTP {exc.code}: verificação não concluída."


class ReleaseChannel:
    """Share one request and cooldown across windows in the running process."""

    def __init__(self):
        self._lock = Lock()
        self._deadline = 0
        self._result = (None, None)
        self._raw = None
        self._etag = None

    def consultar(self):
        with self._lock:
            if time.monotonic() >= self._deadline:
                self._refresh()
            raw, problem = self._result
            return raw, problem.copy() if problem else None

    def _refresh(self):
        headers = {**HEADERS, "Accept": "application/vnd.github+json"}
        if self._etag:
            headers["If-None-Match"] = self._etag
        request = Request(RELEASE_ENDPOINT, headers=headers)
        try:
            with _open(request) as response:
                self._raw = json.loads(response.read(500_000).decode("utf-8"))
                self._etag = response.headers.get("ETag")
                self._record_success(response.headers)
        except HTTPError as exc:
            with exc:
                if exc.code == 304 and self._etag:
                    self._record_success(exc.headers or {})
                    return
                state, message = http_problem(exc)
                delay = _retry_delay(exc.headers or {}, time.time())
                self._record_problem(state, message, delay)
        except NETWORK_ERRORS:
            self._record_problem("offline", "Não foi possível consultar a API do GitHub.", RETRY_SECONDS)

    def _record_success(self, headers):
        delay = CACHE_SECONDS
        if headers.get("X-RateLimit-Remaining") == "0":
            delay = max(delay, _retry_delay(headers, time.time()))
        self._deadline = time.monotonic() + delay
        self._result = self._raw, None

    def _record_problem(self, state, message, delay):
        self._deadline = time.monotonic() + delay
        problem = {
            "estado": state, "mensagem": message,
            "pagina": RELEASE_PAGE, "download_disponivel": False,
        }
        if state != "sem_release":
            version = _latest_web_version()
            if version:
                problem["versao_publicada"] = version
                problem["mensagem"] += f" A página oficial indica a versão {version}."
            problem["mensagem"] += " Para baixar manualmente, abra os downloads oficiais."
        if state == "limite_api":
            problem["mensagem"] += " Novas consultas à API respeitam o intervalo indicado pelo GitHub."
        self._result = None, problem


CHANNEL = ReleaseChannel()
