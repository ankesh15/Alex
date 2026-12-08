"""Process-local metrics and data-minimizing structured logs."""
from bisect import bisect_left
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
import re
from secrets import token_hex
from threading import Lock
from time import monotonic

from opentelemetry import trace
from opentelemetry.trace.propagation.tracecontext import TraceContextTextMapPropagator

request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
trace_id: ContextVar[str | None] = ContextVar("trace_id", default=None)
span_id: ContextVar[str | None] = ContextVar("span_id", default=None)
job_id: ContextVar[str | None] = ContextVar("job_id", default=None)
_TRACEPARENT = re.compile(r"00-([0-9a-f]{32})-([0-9a-f]{16})-[0-9a-f]{2}")
logger = logging.getLogger("alex")
_BUCKETS = (0.01, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 15, 60, 180)
tracer = trace.get_tracer("alex")
trace_context = TraceContextTextMapPropagator()


def incoming_trace(header: str) -> str:
    match = _TRACEPARENT.fullmatch(header)
    if match and int(match[1], 16) and int(match[2], 16):
        return match[1]
    return token_hex(16)


class JsonFormatter(logging.Formatter):
    def format(self, record):
        payload = {"timestamp": datetime.fromtimestamp(record.created, timezone.utc).isoformat(),
                   "level": record.levelname, "logger": record.name}
        # A third-party message or traceback can include credentials, headers, or private contents.
        payload.update(getattr(record, "alex_event", {"event": "library_message"}))
        for field, variable in (("request_id", request_id), ("trace_id", trace_id), ("span_id", span_id), ("job_id", job_id)):
            value = variable.get()
            if value:
                payload[field] = value
        return json.dumps(payload, ensure_ascii=True)


def configure_logging():
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(logging.INFO)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        target = logging.getLogger(name)
        target.handlers.clear()
        target.propagate = True
    logging.getLogger("uvicorn.access").disabled = True
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)


def event(name: str, level=logging.INFO, **fields):
    logger.log(level, name, extra={"alex_event": {"event": name, **fields}})


class Metrics:
    def __init__(self):
        self._lock = Lock()
        self._counts = Counter()
        self._hist = {}

    def increment(self, name, amount=1, **labels):
        with self._lock:
            self._counts[(name, tuple(sorted(labels.items())))] += amount

    def observe(self, name, seconds, **labels):
        key = name, tuple(sorted(labels.items()))
        with self._lock:
            values, total = self._hist.get(key, ([0] * (len(_BUCKETS) + 1), 0.0))
            values[bisect_left(_BUCKETS, seconds)] += 1
            self._hist[key] = (values, total + seconds)

    def prometheus(self):
        def series(name, pairs, value):
            labels = ",".join(f'{key}={json.dumps(str(val))}' for key, val in pairs)
            return f"{name}{{{labels}}} {value}" if labels else f"{name} {value}"

        lines = []
        with self._lock:
            counter_types, hist_types = set(), set()
            for (name, labels), value in sorted(self._counts.items()):
                if name not in counter_types:
                    lines.append(f"# TYPE {name} counter")
                    counter_types.add(name)
                lines.append(series(name, labels, value))
            for (name, labels), (values, total) in sorted(self._hist.items()):
                if name not in hist_types:
                    lines.append(f"# TYPE {name} histogram")
                    hist_types.add(name)
                count = 0
                for bound, value in zip((*_BUCKETS, "+Inf"), values, strict=True):
                    count += value
                    lines.append(series(name + "_bucket", (*labels, ("le", bound)), count))
                lines.append(series(name + "_count", labels, count))
                lines.append(series(name + "_sum", labels, round(total, 6)))
        return "\n".join(lines) + "\n"


metrics = Metrics()


@contextmanager
def measure(name, **labels):
    start = monotonic()
    with tracer.start_as_current_span(name, record_exception=False, set_status_on_exception=False):
        try:
            yield
        finally:
            metrics.observe(name, monotonic() - start, **labels)


def model_usage(usage):
    usage = usage or {}
    for key in ("prompt_tokens", "completion_tokens"):
        metrics.increment("alex_model_tokens_total", usage.get(key, 0), kind=key)
