"""Require a session for application routes, with explicit public exceptions."""

import asyncio
from concurrent.futures import ThreadPoolExecutor

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import RedirectResponse, JSONResponse

from server.config import cfg

# Dedicated executor for auth lookups. Using `asyncio.to_thread` directly
# would share the default executor with every other blocking call in the
# process, so a burst of unrelated work could queue auth lookups behind it.
# Sizing mirrors the configured auth DB pool (see KB-435).
_auth_executor = ThreadPoolExecutor(
    max_workers=cfg.auth_executor_max_workers,
    thread_name_prefix="auth-lookup",
)

# Admission control: bound the number of auth lookups that can be in-flight
# (running or queued) at once. Without this, a DB stall turns into an
# unbounded queue that grows request memory until the pod OOMs. When the
# semaphore is saturated we immediately return 503 instead of enqueueing,
# letting clients retry with the Retry-After header rather than piling on.
# Capacity = executor workers * 2 so brief bursts can queue up to one extra
# batch, but sustained pressure sheds load fast.
_auth_inflight = asyncio.Semaphore(cfg.auth_executor_max_workers * 2)

# Bound request latency; a stuck worker retains its admission slot until it ends.
_AUTH_LOOKUP_TIMEOUT_S = 8.0

_PUBLIC_PREFIXES = ("/static/", "/api/auth/")
_PUBLIC_ROUTES = {
    ("GET", "/login"),
    ("GET", "/favicon.ico"),
    ("GET", "/health"),
    ("GET", "/api/health"),
    ("GET", "/ready"),
    ("GET", "/metrics"),
    ("GET", "/metrics/"),
    ("GET", "/api/integrations/schema"),
    ("POST", "/api/analytics/track"),
}


class SessionGateMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        route = (request.method, path)

        if route in _PUBLIC_ROUTES or path.startswith(_PUBLIC_PREFIXES):
            return await call_next(request)

        # The order creation handler validates the service key before accessing data.
        if route == ("POST", "/api/orders") and "x-internal-service-key" in request.headers:
            return await call_next(request)

        # Check session cookie. `get_current_user` raises
        # `SessionLookupUnavailable` when the session store itself is
        # unreachable — we MUST NOT treat that as "no session", because doing
        # so turns any DB outage (e.g. ATP credential rotation, see KB-435)
        # into a fleet-wide forced logout. Return 503 instead so users remain
        # signed in once the backend recovers.
        from server.modules.auth import get_current_user, SessionLookupUnavailable
        accept = request.headers.get("accept", "")
        wants_json = "application/json" in accept or path.startswith("/api/")

        def _unavailable(reason: str):
            return JSONResponse(
                {"error": "Authentication service temporarily unavailable", "reason": reason},
                status_code=503,
                headers={"Retry-After": "5"},
            )

        # Admission control: if we can't acquire a slot within 500ms, the
        # auth path is saturated — return 503 now rather than let the queue
        # grow unbounded during a DB incident.
        try:
            await asyncio.wait_for(_auth_inflight.acquire(), timeout=0.5)
        except asyncio.TimeoutError:
            return _unavailable("auth_saturated")

        loop = asyncio.get_running_loop()
        try:
            future = _auth_executor.submit(get_current_user, request)
        except BaseException:
            _auth_inflight.release()
            raise

        # A timed-out or cancelled request does not stop a running thread.
        # Release capacity only when its actual work has ended.
        semaphore = _auth_inflight
        def release_slot(_future):
            try:
                loop.call_soon_threadsafe(semaphore.release)
            except RuntimeError:
                pass  # The event loop is already closed.

        future.add_done_callback(release_slot)
        wrapped = asyncio.wrap_future(future)
        # Retrieve late exceptions after a request has timed out or disconnected.
        wrapped.add_done_callback(lambda result: None if result.cancelled() else result.exception())
        try:
            user = await asyncio.wait_for(
                asyncio.shield(wrapped),
                timeout=_AUTH_LOOKUP_TIMEOUT_S,
            )
        except asyncio.TimeoutError:
            return _unavailable("auth_timeout")
        except SessionLookupUnavailable:
            return _unavailable("auth_backend_error")

        if user:
            request.state.current_user = user
            return await call_next(request)

        # API calls get a 401 JSON response
        if wants_json:
            return JSONResponse({"error": "Authentication required"}, status_code=401)

        # Browser page requests get redirected to login
        return RedirectResponse(url="/login", status_code=302)
