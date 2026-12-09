"""Shared formatting, clock and credential-safe error helpers."""
from contextvars import ContextVar
import json
import re
import time


class ActionPreflightError(ValueError):
    """A local check rejected the action before delivery to the destination."""

action_dispatch = ContextVar('action_dispatch', default=None)


def record_action_dispatch():
    callback = action_dispatch.get()
    if callback is not None:
        callback()


def now_ms(): return int(time.time() * 1000)
def text(value, fallback=''): return value if isinstance(value, str) else fallback
def dump(value): return json.dumps(value, ensure_ascii=False, separators=(',', ':'))
def safe_error(error):
    message = re.sub(r'sk-[A-Za-z0-9_-]+', '[redacted]', str(error) or type(error).__name__)
    return re.sub(r'Bearer\s+\S+', 'Bearer [redacted]', message, flags=re.I)[:800]
