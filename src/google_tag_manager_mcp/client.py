"""The one place every Tag Manager API request goes through.

``execute()`` serialises calls, paces them under the per-project quota, retries
what is safe to retry, and turns every failure into a ``ToolError`` whose text
tells the model what to do next. A direct ``request.execute()`` anywhere else
is a bug.
"""

import contextlib
import http.client
import json
import logging
import os
import random
import threading
import time
from collections import deque
from collections.abc import Callable
from typing import Any

import anyio.from_thread
import google.auth.exceptions
import google_auth_httplib2
import httplib2
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import set_user_agent
from mcp.server.mcpserver.exceptions import ToolError

from google_tag_manager_mcp import auth, discovery, package_version

HTTP_TIMEOUT_SECONDS = 30
# GTM quota: 25 requests per 100 s sliding window per GCP project. The default
# capacity leaves room for other clients sharing the project.
WINDOW_SECONDS = 100.0
DEFAULT_REQUESTS_PER_WINDOW = 20
MAX_RETRIES = 5
MAX_SLEEP_SECONDS = 30.0
COOL_DOWN_INTERVAL_SECONDS = 4.0
# A proxy may answer with a whole HTML page.
MAX_DETAIL_CHARS = 500
# Legacy endpoints report rate limiting as 403 with one of these reasons;
# current ones use 429. Both are retried.
RETRYABLE_REASONS = frozenset(
    {'userRateLimitExceeded', 'quotaExceeded', 'rateLimitExceeded'}
)
# OAuth errors that another login with the same client cannot fix.
UNUSABLE_CLIENT = frozenset({'deleted_client', 'disabled_client', 'invalid_client'})
# Added when a write failed in a way that does not show whether it ran.
MAYBE_DONE = (
    ' The change may have been made all the same: read the target before you repeat'
    ' this call.'
)

log = logging.getLogger(__name__)

# Replaced by tests with a fake clock.
monotonic: Callable[[], float] = time.monotonic
sleep: Callable[[float], None] = time.sleep


class Pacer:
    """Sliding-window rate limiter with a cool-down after a rejected request."""

    def __init__(self, capacity: int, window: float = WINDOW_SECONDS) -> None:
        """Allows ``capacity`` requests per ``window`` seconds."""
        self.capacity = capacity
        self.window = window
        self.sent: deque[float] = deque()
        self.cool_down = False

    def wait(self) -> None:
        """Blocks until one more request fits the window, then records it."""
        now = monotonic()
        while self.sent and now - self.sent[0] >= self.window:
            self.sent.popleft()
        if len(self.sent) >= self.capacity:
            delay = self.window - (now - self.sent[0])
            log.info('quota window full; waiting %.1fs', delay)
            sleep(delay)
            now = monotonic()
            self.sent.popleft()
        if self.cool_down and self.sent:
            gap = COOL_DOWN_INTERVAL_SECONDS - (now - self.sent[-1])
            if gap > 0:
                sleep(gap)
                now = monotonic()
        self.sent.append(now)

    def rejected(self) -> None:
        """Switches to cool-down spacing for the rest of the process."""
        self.cool_down = True


def _capacity_from_env() -> int:
    return int(
        os.environ.get('GTM_MCP_REQUESTS_PER_WINDOW', DEFAULT_REQUESTS_PER_WINDOW)
    )


pacer = Pacer(_capacity_from_env())

_call_lock = threading.Lock()
_service_lock = threading.Lock()
_service: Any = None


def service() -> Any:
    """Returns the process-wide discovery client, building it on first use."""
    global _service
    with _service_lock:
        if _service is None:
            http = set_user_agent(
                httplib2.Http(timeout=HTTP_TIMEOUT_SECONDS),
                f'google-tag-manager-mcp/{package_version()}',
            )
            authorized = google_auth_httplib2.AuthorizedHttp(
                auth.credentials(), http=http
            )
            _service = build(
                discovery.SERVICE,
                discovery.VERSION,
                http=authorized,
                static_discovery=True,
                cache_discovery=False,
            )
        return _service


class _SendOnce(httplib2.HTTPSConnectionWithTimeout):  # type: ignore[misc]
    """A connection that reports a missing answer instead of asking again.

    httplib2 takes these two errors for a stale connection and sends the request
    once more, whatever its method and ``httplib2.RETRIES``.
    """

    def getresponse(self) -> Any:
        """Reads the answer, with an error that httplib2 does not retry."""
        try:
            return super().getresponse()
        except (http.client.BadStatusLine, http.client.ResponseNotReady) as error:
            raise ConnectionError(str(error)) from error


class _WriteTransport:
    """Sends an API request at most once, on a connection of its own.

    A kept connection may have gone stale, and without the resend a write on it
    would fail for no reason. Token refreshes inside the wrapped transport keep
    the resend, because they change nothing in Tag Manager.
    """

    def __init__(self, transport: Any) -> None:
        """Wraps the authorized transport of a request."""
        self._transport = transport

    def request(self, *args: Any, **kwargs: Any) -> Any:
        """Forwards one request, with fresh connections before and after it."""
        self._transport.close()
        try:
            return self._transport.request(*args, connection_type=_SendOnce, **kwargs)
        finally:
            # Reads keep the resend, so they must not reuse this connection.
            self._transport.close()


def _forget_credentials() -> None:
    """Drops the client and its credentials, so a new login needs no restart."""
    global _service
    with _service_lock:
        _service = None
        auth.forget()


def request(method_id: str, **kwargs: Any) -> Any:
    """Builds the ``HttpRequest`` for a method id with the API's keyword arguments.

    The discovery client validates parameter names and enum values itself and
    raises ``TypeError``; that becomes a ``ToolError`` so the model sees it.
    """
    try:
        return discovery.bind(service(), method_id)(**kwargs)
    except TypeError as error:
        raise ToolError(f'Invalid arguments for {method_id}: {error}') from error


def execute(http_request: Any, *, mutating: bool) -> dict[str, Any]:
    """Runs a request under the lock, the pacer, and the retry policy.

    With ``mutating=True`` only rate-limit rejections are retried, because the
    API has no idempotency key and a retried 5xx could duplicate a write.
    """
    transport = http_request.http
    doubt = ''
    if mutating:
        transport = _WriteTransport(transport)
        doubt = MAYBE_DONE
    with _call_lock:
        for attempt in range(MAX_RETRIES + 1):
            pacer.wait()
            _stop_if_cancelled()
            try:
                response = http_request.execute(http=transport, num_retries=0)
            except google.auth.exceptions.RefreshError as error:
                raise ToolError(_refresh_failure(error)) from error
            except google.auth.exceptions.TransportError as error:
                # Only a token request raises this, so no write can have run.
                raise ToolError(
                    f'Network error while getting a Google access token: {error}.'
                    ' Check connectivity and proxy settings, then retry; no new login'
                    ' is needed.'
                ) from error
            except (
                OSError,
                http.client.HTTPException,
                httplib2.HttpLib2Error,
            ) as error:
                raise ToolError(
                    f'Network error reaching tagmanager.googleapis.com: {error!r}.'
                    f' Check connectivity and proxy settings.{doubt}'
                ) from error
            except UnicodeDecodeError as error:
                raise ToolError(_not_json(error.object) + doubt) from error
            except HttpError as error:
                status = int(error.status_code)
                reasons = _reasons(error)
                if not _should_retry(status, reasons, mutating):
                    text = _message(status, reasons, error, http_request)
                    if status >= 500:
                        text = f'{text}.{doubt}'
                    raise ToolError(text) from error
                if status < 500:
                    pacer.rejected()
                if attempt == MAX_RETRIES:
                    raise ToolError(
                        f'Tag Manager API kept failing (HTTP {status}) through'
                        f' {MAX_RETRIES} retries. The quota is 25 requests per 100'
                        ' seconds per project; wait a minute and retry.'
                    ) from error
                delay = _retry_delay(error, attempt)
                log.info(
                    'HTTP %s on attempt %d; retrying in %.1fs',
                    status,
                    attempt + 1,
                    delay,
                )
                sleep(delay)
            else:
                answer = _json_object(response)
                if answer is None:
                    raise ToolError(_not_json(response) + doubt)
                return answer
    raise AssertionError('unreachable')


def _stop_if_cancelled() -> None:
    """Ends a call that the client gave up on, before its request is sent.

    A call can wait for the quota longer than the client waits for the call. The
    client then cancels it, but the SDK cannot stop the thread that a tool runs in.
    """
    # Without the SDK, as in the test call of the login command, it raises this.
    with contextlib.suppress(RuntimeError):
        anyio.from_thread.check_cancelled()


def _refresh_failure(error: google.auth.exceptions.RefreshError) -> str:
    """Explains why Google issued no access token, and what helps."""
    # str(error) would add the parsed response to the message.
    reason = str(error.args[0] if error.args else error)
    reason = reason.strip()[:MAX_DETAIL_CHARS].rstrip('.')
    # google-auth marks an empty answer or an HTML page as final, whatever its status.
    # Google rejects a login with JSON, so those come from an outage or a proxy.
    if error.retryable or not reason or reason.startswith('<'):
        return (
            'Google could not issue an access token just now:'
            f' {reason or "the answer was empty"}. Retry in a minute, and check the'
            ' proxy settings if it keeps failing; no new login is needed.'
        )
    _forget_credentials()
    # google-auth puts the OAuth error code first.
    if reason.partition(':')[0] in UNUSABLE_CLIENT and not auth.uses_variable():
        return (
            f'The OAuth client of this login no longer works: {reason}. Logging in'
            f' again needs a new one. {auth.SETUP_HINT}'
        )
    return (
        f'Google credentials could not be refreshed: {reason}. They may have expired'
        f' or been revoked. {auth.renew_hint()}'
    )


def _json_object(response: Any) -> dict[str, Any] | None:
    """Returns the object in a response, ``{}`` for an empty one, None for the rest.

    The discovery client leaves a body unparsed when it is not JSON, and as bytes
    when the method declares no response, which is how deletes answer.
    """
    if isinstance(response, bytes):
        response = response.decode('utf-8', 'replace')
    if isinstance(response, str):
        try:
            response = json.loads(response) if response.strip() else {}
        except ValueError:
            return None
    if response is None:
        return {}
    return response if isinstance(response, dict) else None


def _not_json(response: Any) -> str:
    """Explains a success status whose body cannot come from the API."""
    if isinstance(response, bytes):
        response = response.decode('utf-8', 'replace')
    page = str(response).strip()[:MAX_DETAIL_CHARS]
    return (
        'The answer is not a JSON object, so a proxy or a sign-in page may have sent it'
        f' instead of tagmanager.googleapis.com: {page!r}. Check connectivity and proxy'
        ' settings.'
    )


def _reasons(error: HttpError) -> set[str]:
    """Collects machine-readable reason codes from an error body.

    The body is untrusted input (proxies return HTML, payloads vary), so any
    parse failure yields whatever was collected so far.
    """
    reasons: set[str] = set()
    try:
        payload = json.loads(error.content.decode('utf-8'))['error']
        reasons.add(str(payload.get('status', '')))
        for item in payload.get('errors', []) + payload.get('details', []):
            reasons.add(str(item.get('reason', '')))
    except ValueError, KeyError, TypeError, AttributeError:
        pass
    reasons.discard('')
    return reasons


def _should_retry(status: int, reasons: set[str], mutating: bool) -> bool:
    if status == 429:
        return True
    if status >= 500:
        return not mutating
    return status == 403 and bool(reasons & RETRYABLE_REASONS)


def _retry_delay(error: HttpError, attempt: int) -> float:
    retry_after = error.resp.get('retry-after') if error.resp else None
    if retry_after:
        try:
            return min(float(retry_after), MAX_SLEEP_SECONDS)
        except ValueError:
            pass
    return min(2.0**attempt + random.uniform(0, 1), MAX_SLEEP_SECONDS)


def _method_for(http_request: Any) -> discovery.Method | None:
    method_id = getattr(http_request, 'methodId', None)
    if not method_id:
        return None
    return discovery.methods().get(str(method_id).removeprefix(discovery.SERVICE + '.'))


def _api_text(error: HttpError) -> str:
    """Returns what the API said: its message, and details that add to it.

    ``str(error)`` also has the request URL and usually says the message twice.
    """
    details = error.error_details
    parts: list[str] = []
    for part in [error.reason, *(details if isinstance(details, list) else [details])]:
        if isinstance(part, dict):
            part = part.get('message') or json.dumps(part)
        text = str(part).strip()[:MAX_DETAIL_CHARS]
        if text and text not in parts:
            parts.append(text)
    return '; '.join(parts).rstrip('.') or 'no message'


def _message(
    status: int, reasons: set[str], error: HttpError, http_request: Any
) -> str:
    """Maps an API error to a message that tells the caller what to do."""
    spec = _method_for(http_request)
    text = _api_text(error)
    reason = str(error.reason).lower()
    if (
        'ACCESS_TOKEN_SCOPE_INSUFFICIENT' in reasons
        or 'authentication scopes' in reason
    ):
        needed = (
            ', '.join(scope.removeprefix(auth.SCOPE_PREFIX) for scope in spec.scopes)
            if spec
            else 'tagmanager.*'
        )
        _forget_credentials()
        return (
            f'The credentials lack a scope this call needs (one of: {needed}).'
            f' {auth.renew_hint(every_scope=True)}'
        )
    if 'accessNotConfigured' in reasons or 'SERVICE_DISABLED' in reasons:
        return (
            'The Tag Manager API is not enabled on the quota project, or the'
            f' quota project points at the wrong GCP project: {error.reason}\n'
            f'Enable it in that project: {auth.ENABLE_API_URL}\n'
            'With gcloud credentials, setting GOOGLE_CLOUD_QUOTA_PROJECT to a'
            ' project that has it enabled works too.'
        )
    if status == 412 or (status == 400 and 'fingerprint' in reason):
        return (
            'The entity changed on the server between read and write (fingerprint'
            ' mismatch). Re-read it and apply the change again.'
        )
    if status == 400:
        return f'Invalid request (HTTP 400): {text}{_diagnose_body(spec, http_request)}'
    if status == 404:
        return (
            f'Not found (HTTP 404): {text}. Check the path against gtm_list output;'
            ' every locator is the full API path such as accounts/1/containers/2.'
        )
    if status == 403:
        return (
            f'Permission denied (HTTP 403): {text}. Verify that the Google account'
            ' has access to this GTM resource (Admin > User management).'
        )
    return f'Tag Manager API error (HTTP {status}): {text}'


def _diagnose_body(spec: discovery.Method | None, http_request: Any) -> str:
    """Compares the sent body with the discovery schema, only after a 400."""
    if spec is None or spec.request_schema is None:
        return ''
    raw = getattr(http_request, 'body', None)
    if not raw:
        return ''
    try:
        body = json.loads(raw)
    except ValueError:
        return ''
    if not isinstance(body, dict):
        return ''
    properties = discovery.schema(spec.request_schema).get('properties', {})
    notes: list[str] = []
    unknown = sorted(key for key in body if key not in properties)
    if unknown:
        notes.append(f'unknown fields for {spec.request_schema}: {", ".join(unknown)}')
    for key, value in body.items():
        prop = properties.get(key, {})
        allowed = prop.get('enum') or prop.get('items', {}).get('enum')
        if not allowed:
            continue
        values = value if isinstance(value, list) else [value]
        bad = [str(item) for item in values if item not in allowed]
        if bad:
            notes.append(
                f'{key} must be one of {", ".join(allowed)}; got {", ".join(bad)}'
            )
    if not notes:
        return ''
    return (
        '\nBody check: '
        + '; '.join(notes)
        + f". See gtm_describe_schema('{spec.request_schema}')."
    )
