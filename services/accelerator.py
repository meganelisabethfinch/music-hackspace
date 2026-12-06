"""Serialize access to the process-wide accelerator."""

from contextvars import ContextVar
from threading import Condition, get_ident


request_priority = ContextVar("accelerator_request_priority", default=(False, 0))


class AcceleratorLock:
    """Give waiting foreground requests priority, then prefer newer requests."""

    def __init__(self):
        self._condition = Condition()
        self._owner = None
        self._depth = 0
        self._waiting = []

    def __enter__(self):
        owner = get_ident()
        with self._condition:
            if self._owner != owner:
                ticket = (request_priority.get(), object())
                self._waiting.append(ticket)
                try:
                    self._condition.wait_for(
                        lambda: self._owner is None and max(self._waiting, key=lambda item: item[0]) is ticket
                    )
                    self._owner = owner
                finally:
                    self._waiting.remove(ticket)
                    self._condition.notify_all()
            self._depth += 1

    def __exit__(self, *_):
        with self._condition:
            self._depth -= 1
            if not self._depth:
                self._owner = None
                self._condition.notify_all()
