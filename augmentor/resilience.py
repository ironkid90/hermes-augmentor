"""Small, dependency-free reliability primitives used by the Augmentor guards.

The helpers in this module deliberately preserve the original file when a write,
parse, or approval operation fails.  They are safe to use from Hermes Desktop,
the CLI, and test sandboxes on Windows.
"""

from __future__ import annotations

import json
import errno
import os
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any, Callable


class ApprovalTimeout(TimeoutError):
    """Raised when a protected-file approval does not arrive in time."""


def normalize_path(value: str | os.PathLike) -> Path:
    """Normalize native and common MSYS paths without touching the filesystem."""
    raw = os.fspath(value)
    # Git Bash commonly passes /c/Users/... to a native Windows process.
    m = re.match(r"^/([A-Za-z])/(.*)$", raw.replace("\\", "/"))
    if os.name == "nt" and m:
        raw = f"{m.group(1).upper()}:/{m.group(2)}"
    return Path(raw).expanduser()


def atomic_write(path: str | os.PathLike, data: bytes | str, *, encoding: str = "utf-8") -> None:
    """Write and replace a file atomically, keeping the temp file beside it."""
    target = normalize_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = data.encode(encoding) if isinstance(data, str) else bytes(data)
    fd, name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, target)
    except Exception:
        try:
            os.unlink(name)
        except OSError:
            pass
        raise


def backup(path: str | os.PathLike, *, stamp: str | None = None) -> Path | None:
    """Create a timestamped sibling backup.  Return ``None`` for a missing file."""
    source = normalize_path(path)
    if not source.exists():
        return None
    stamp = stamp or time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    destination = source.with_name(f"{source.name}.bak-{stamp}")
    index = 1
    while destination.exists():
        destination = source.with_name(f"{source.name}.bak-{stamp}-{index}")
        index += 1
    shutil.copy2(source, destination)
    return destination


def load_json(path: str | os.PathLike, default: Any = None, *, quarantine: bool = True) -> tuple[Any, str | None]:
    """Load JSON and quarantine malformed files instead of erasing their evidence."""
    target = normalize_path(path)
    if not target.exists():
        return default, None
    try:
        return json.loads(target.read_text(encoding="utf-8")), None
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        quarantined = None
        if quarantine:
            try:
                quarantined_path = target.with_name(
                    f"{target.name}.corrupt-{time.strftime('%Y%m%d-%H%M%S', time.gmtime())}"
                )
                os.replace(target, quarantined_path)
                quarantined = str(quarantined_path)
            except OSError:
                quarantined = None
        return default, f"{type(exc).__name__}: {exc}" + (f"; quarantined={quarantined}" if quarantined else "")


def pid_alive(pid: int | str | None) -> bool | None:
    """Return process liveness where the host permits a non-invasive check."""
    try:
        value = int(pid)
        if value <= 0:
            return False
        # PID 1 is a valid sentinel in fixture locks and does not map to a
        # normal desktop process on Windows. Treat it as unknown.
        if value == 1 and os.name == "nt":
            return None
        if os.name == "nt":
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(0x1000, False, value)  # QUERY_LIMITED_INFORMATION
            if not handle:
                return False
            try:
                code = ctypes.c_ulong()
                if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                    return None
                return code.value == 259  # STILL_ACTIVE
            finally:
                kernel32.CloseHandle(handle)
        os.kill(value, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError as exc:
        if getattr(exc, "errno", None) == errno.ESRCH or getattr(exc, "winerror", None) in (6, 1168):
            return False
        return None
    except (TypeError, ValueError):
        return None


def retry_call(
    operation: Callable[[], Any],
    *,
    attempts: int = 3,
    retryable: Callable[[Exception], bool] | None = None,
    backoff: float = 0.25,
    sleep: Callable[[float], None] = time.sleep,
) -> Any:
    """Retry only classified transient failures with bounded exponential backoff."""
    attempts = max(1, int(attempts))
    last: Exception | None = None
    for index in range(attempts):
        try:
            return operation()
        except Exception as exc:
            last = exc
            if index + 1 >= attempts or (retryable and not retryable(exc)):
                raise
            sleep(max(0.0, float(backoff)) * (2 ** index))
    assert last is not None
    raise last


def wait_for_approval(
    approve: Callable[[], bool], *, timeout: float = 30.0, poll_interval: float = 0.25,
    clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
) -> bool:
    """Wait for a protected-file approval and fail closed on timeout."""
    deadline = clock() + max(0.0, float(timeout))
    while clock() <= deadline:
        if approve():
            return True
        sleep(max(0.0, float(poll_interval)))
    raise ApprovalTimeout(f"approval timed out after {timeout:g}s")
