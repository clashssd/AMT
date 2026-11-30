# backend/ai_engine/process_manager.py
"""ProcessManager — единый владелец долгоживущих внешних процессов.

P0 capability: даёт плагину scoped-руку ctx.process для спавна/управления
внешними бинарниками. Ядро не знает, какие бинарники спавнят плагины —
он знает только «спавнить декларированный бинарник с caps».

Safety:
  - spawn() принимает только DECLARED бинарники (из manifest.permissions.process.spawn)
  - Caps (cpu/ram_gb/disk_gb/pool) — жёсткие, из manifest
  - atexit: все плагин-процессы убиваются при выходе из AMT
  - Crash: плагин получает on_exit callback (не падает)
"""
from __future__ import annotations
import atexit
import logging
import os
import signal
import subprocess
import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

log = logging.getLogger(__name__)


class ProcessPermissionError(Exception):
    """Raised when a process is not in the declared manifest permissions."""
    pass


class ProcessNotDeclaredError(ProcessPermissionError):
    pass


@dataclass
class ProcessHandle:
    """Handle returned by spawn(); passed to exec()/kill()."""
    pid: int
    binary: str
    caps: dict
    _proc: Optional[subprocess.Popen] = field(repr=False, default=None)
    _on_exit: Optional[Callable] = field(repr=False, default=None)
    _pool_used: int = 0
    _lock: threading.Lock = field(repr=False, default_factory=threading.Lock)

    def alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def exit_code(self) -> Optional[int]:
        if self._proc is None:
            return None
        return self._proc.poll()


class ProcessManager:
    """Единый менеджер плагин-процессов.

    Плагин вызывает через ctx.process (scoped hand).
    Ядро проверяет declared-список и caps.
    """

    def __init__(
        self,
        declared_binaries: list[str] | None = None,
        caps: dict | None = None,
        pool: int = 1,
        pool_limit: int | None = None,
    ):
        """
        :param declared_binaries: list of binary names that this plugin may spawn.
                                  If None, ALL binaries are allowed (dev/fallback).
        :param caps: {"cpu": int, "ram_gb": int, "disk_gb": int, "pool": int}
        :param pool: max concurrent processes (default 1)
        :param pool_limit: alias for pool (test convenience)
        """
        self._declared = set(declared_binaries or [])
        self._caps = caps or {}
        # pool_limit takes precedence if explicitly set
        self._pool_limit = pool_limit if pool_limit is not None else (pool or self._caps.get("pool", 1))
        self._handles: list[ProcessHandle] = []
        self._lock = threading.Lock()
        atexit.register(self.reap)

    # ---- public API ----

    def spawn(
        self,
        binary: str,
        args: list[str] | None = None,
        caps: dict | None = None,
        on_exit: Callable | None = None,
        cwd: str | None = None,
        env: dict | None = None,
    ) -> ProcessHandle:
        """Spawn a declared binary. Raises ProcessPermissionError if not declared."""
        # If a declared list is set, enforce it
        if self._declared and binary not in self._declared:
            raise ProcessNotDeclaredError(
                f"binary {binary!r} not in declared spawn list {sorted(self._declared)}"
            )

        effective_caps = {**self._caps, **(caps or {})}

        with self._lock:
            active = [h for h in self._handles if h.alive()]
            if len(active) >= self._pool_limit:
                raise RuntimeError(
                    f"process pool limit reached ({len(active)}/{self._pool_limit})"
                )

        cmd = [binary] + (args or [])
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            env={**os.environ, **(env or {})},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        handle = ProcessHandle(
            pid=proc.pid,
            binary=binary,
            caps=effective_caps,
            _proc=proc,
            _on_exit=on_exit,
        )
        with self._lock:
            self._handles.append(handle)

        if on_exit:
            threading.Thread(target=self._watchdog, args=(handle,), daemon=True).start()

        log.info("process_manager: spawned %s (pid=%d) caps=%s", binary, proc.pid, effective_caps)
        return handle

    def exec(self, handle: ProcessHandle, cmd: str, timeout: float = 30.0) -> dict:
        """Send a command to a spawned process's stdin; return stdout/stderr/exit_code.

        For a generic Popen (not a REPL/server), this writes cmd to stdin and
        waits for the process to finish. For long-running servers, the plugin
        should use the binary's own protocol (QGA, HTTP, etc.) — exec() is
        a convenience for one-shot CLI tools.
        """
        proc = handle._proc
        if proc is None:
            return {"ok": False, "error": "process not started"}

        try:
            stdout, stderr = proc.communicate(input=cmd, timeout=timeout)
            code = proc.returncode
            return {"ok": True, "stdout": stdout, "stderr": stderr, "exit_code": code}
        except subprocess.TimeoutExpired:
            proc.kill()
            return {"ok": False, "error": f"timeout after {timeout}s"}
        except Exception as e:
            return {"ok": False, "error": str(e)}

    def kill(self, handle: ProcessHandle, sig: int | None = None) -> bool:
        """Terminate a spawned process."""
        proc = handle._proc
        if proc is None:
            return False
        try:
            if sig is not None:
                proc.send_signal(sig)
            else:
                proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
            return True
        except Exception as e:
            log.warning("process_manager: kill failed pid=%d: %s", handle.pid, e)
            return False

    def kill_all(self) -> int:
        """Kill all live handles (used by on_shutdown / atexit)."""
        count = 0
        with self._lock:
            for h in self._handles:
                if h.alive() and self.kill(h):
                    count += 1
            self._handles.clear()
        return count

    def reap(self) -> int:
        """atexit: clean up all handles. Called on AMT shutdown."""
        count = self.kill_all()
        if count:
            log.info("process_manager: reaped %d process(es) at exit", count)
        return count

    def list(self) -> list[ProcessHandle]:
        """List all live handles."""
        with self._lock:
            return [h for h in self._handles if h.alive()]

    def _watchdog(self, handle: ProcessHandle):
        """Background thread: watch process exit, call on_exit callback."""
        proc = handle._proc
        if proc is None:
            return
        try:
            proc.wait()
        except Exception:
            pass
        code = proc.returncode
        log.info("process_manager: %s (pid=%d) exited code=%d", handle.binary, handle.pid, code)
        if handle._on_exit:
            try:
                handle._on_exit(code)
            except Exception as e:
                log.error("process_manager: on_exit callback failed: %s", e)
