"""Optional worker controls. Core code remains usable without a Qt event loop."""

import subprocess
import time
from contextlib import contextmanager
from contextvars import ContextVar

_control = ContextVar("media_task", default=None)


class Cancelled(Exception):
    def __init__(self):
        super().__init__("任务已取消")


@contextmanager
def controlled(cancelled, progress=None):
    token = _control.set((cancelled, progress))
    try:
        checkpoint()
        yield
    finally:
        _control.reset(token)


def checkpoint(message=None):
    control = _control.get()
    if control is None:
        return
    cancelled, progress = control
    if cancelled():
        raise Cancelled()
    if message and progress:
        progress(message)


def run_tool(command, *, timeout, **options):
    """Wait for an external process, reaping it even on cancellation or timeout."""
    checkpoint()
    options.setdefault("stdin", subprocess.DEVNULL)
    if _control.get() is None:
        return subprocess.run(command, timeout=timeout, **options)
    deadline = time.monotonic() + timeout
    with subprocess.Popen(command, **options) as child:
        try:
            while True:
                checkpoint()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(command, timeout)
                try:
                    out, err = child.communicate(timeout=min(0.2, remaining))
                except subprocess.TimeoutExpired:
                    continue
                checkpoint()
                return subprocess.CompletedProcess(command, child.returncode, out, err)
        except BaseException:
            if child.poll() is None:
                child.kill()
            child.communicate()
            raise
