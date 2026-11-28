"""ASGI request bounds, security headers and route-template telemetry."""
import asyncio
from secrets import token_hex
from threading import BoundedSemaphore
from time import monotonic
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from app.config import settings
from app.core.telemetry import event, incoming_trace, metrics, request_id, span_id, trace_context, trace_id, tracer


class OperationalMiddleware:
    def __init__(self, app):
        self.app = app
        self.chats = BoundedSemaphore(settings.MAX_ACTIVE_CHATS)
        self.uploads = BoundedSemaphore(settings.MAX_ACTIVE_UPLOADS)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        parent = trace_context.extract({"traceparent": headers.get("traceparent", "")})
        with tracer.start_as_current_span("alex.http", context=parent, record_exception=False,
                                          set_status_on_exception=False) as span:
            await self._handle(scope, receive, send, headers, span)

    async def _handle(self, scope, receive, send, headers, span):
        start = monotonic()
        context = span.get_span_context()
        ids = ((request_id, request_id.set(uuid4().hex)),
               (trace_id, trace_id.set(f"{context.trace_id:032x}" if context.is_valid else
                                       incoming_trace(headers.get("traceparent", "")))),
               (span_id, span_id.set(f"{context.span_id:016x}" if span.is_recording() else token_hex(8))))
        path = scope["path"]
        method = scope["method"]
        api = settings.API_V1_STR
        upload = method == "POST" and path.rstrip("/") == f"{api}/documents/upload"
        chat_paths = {f"{api}/chat", f"{api}/chat/stream", f"{api}/chat/general"}
        chat = method == "POST" and path.rstrip("/") in chat_paths
        gate = self.uploads if upload else self.chats if chat else None
        limit = settings.MAX_UPLOAD_SIZE_MB * 1024**2 + 65536 if upload else settings.REQUEST_MAX_JSON_BYTES
        length = headers.get("content-length")
        status, consumed, first_byte, body_complete, acquired = 500, 0, None, False, False

        async def bounded_receive():
            nonlocal consumed, body_complete
            if body_complete:
                return await receive()
            try:
                async with asyncio.timeout_at(deadline):
                    message = await receive()
            except TimeoutError as exc:
                raise HTTPException(408, "Request body timed out.") from exc
            if message["type"] == "http.request":
                consumed += len(message.get("body", b""))
                if consumed > limit:
                    raise HTTPException(413, "Request body exceeds the size limit.")
                body_complete = not message.get("more_body", False)
            return message

        async def observed_send(message):
            nonlocal status, first_byte
            if message["type"] == "http.response.start":
                first_byte = monotonic() - start
                status = message["status"]
                response_headers = MutableHeaders(scope=message)
                response_headers["X-Request-ID"] = request_id.get()
                response_headers["X-Content-Type-Options"] = "nosniff"
                response_headers["Referrer-Policy"] = "no-referrer"
                response_headers["X-Frame-Options"] = "DENY"
                if path.startswith(api + "/") or path in {"/ready", "/metrics"}:
                    response_headers.setdefault("Cache-Control", "no-store")
            await send(message)

        try:
            if length is not None and (not length.isascii() or not length.isdecimal()
                                       or len(length) > 10 or int(length) > limit):
                await JSONResponse({"detail": "Request body exceeds the size limit."}, 413)(scope, receive, observed_send)
            elif gate is not None and not (acquired := gate.acquire(blocking=False)):
                await JSONResponse({"detail": "Server is busy. Retry shortly."}, 503,
                                   headers={"Retry-After": "2"})(scope, receive, observed_send)
            else:
                deadline = asyncio.get_running_loop().time() + settings.REQUEST_BODY_TIMEOUT_SECONDS
                await self.app(scope, bounded_receive, observed_send)
        except Exception as exc:
            event("http_unhandled_error", error_type=type(exc).__name__)
            if first_byte is not None:
                raise
            await JSONResponse({"detail": "The server could not complete the request."}, 500)(
                scope, receive, observed_send,
            )
        finally:
            if acquired:
                gate.release()
            matched = scope.get("route")
            route = getattr(matched, "path", "unmatched")
            if matched is not None and path.startswith(api + "/") and not route.startswith(api + "/"):
                # Newer FastAPI versions expose an included router's unprefixed route.
                endpoint = matched.endpoint
                group = endpoint.__module__.rsplit(".", 1)[-1]
                route = f"{api}/{group}{route}"
            safe_method = method if method in {"GET", "HEAD", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"} else "OTHER"
            elapsed = monotonic() - start
            span.set_attributes({"http.route": route, "http.request.method": safe_method,
                                 "http.response.status_code": status})
            metrics.increment("alex_http_requests_total", method=safe_method, route=route, status=status)
            metrics.observe("alex_http_duration_seconds", elapsed, method=safe_method, route=route)
            if first_byte is not None:
                metrics.observe("alex_http_response_start_seconds", first_byte, route=route)
            if path not in {"/health", "/ready", "/metrics"} or status >= 400:
                event("http_request", method=safe_method, route=route, status=status, duration_ms=round(elapsed * 1000, 2))
            for variable, token in reversed(ids):
                variable.reset(token)
