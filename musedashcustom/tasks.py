"""Optional worker controls. Core code remains usable without a Qt event loop."""

import os
import subprocess
import sys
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


def system_environment():
    """Keep system codecs separate from the bundled Qt libraries on Linux."""
    if not getattr(sys, "frozen", False):
        return None
    env = os.environ.copy()
    if sys.platform.startswith("linux"):
        if "LD_LIBRARY_PATH_ORIG" in env:
            env["LD_LIBRARY_PATH"] = env["LD_LIBRARY_PATH_ORIG"]
        else:
            env.pop("LD_LIBRARY_PATH", None)
    return env


def run_tool(command, *, timeout, **options):
    """Wait for an external process, reaping it even on cancellation or timeout."""
    checkpoint()
    options.setdefault("stdin", subprocess.DEVNULL)
    if "env" not in options:
        options["env"] = system_environment()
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
