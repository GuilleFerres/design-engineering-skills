"""Resource accounting and optional POSIX stream supervisor; not a sandbox."""
import json
import os
import selectors
import signal
import subprocess
import tempfile
import time
from contextlib import contextmanager

# No native mechanism has passed a version-specific capability test yet.
# Help text or an operator assertion alone must never populate this registry.
VERIFIED_NATIVE = frozenset()
MAX_LINE = 8 * 1024 * 1024
CHUNK = 65536
DRAIN_SECONDS = 1.0
EVENT_TYPES = frozenset(("system", "assistant", "user", "result",
                         "rate_limit_event", "tool_progress", "tool_use_summary"))


def turn_status(requested, reported):
    valid = type(requested) is int and requested > 0 and type(reported) is int and reported >= 0
    return {"requested": requested, "reported": reported,
            "status": ("exceeded" if reported > requested else "within_requested") if valid else "unknown",
            "enforcement_verified": False}


def native_verified(version, mode):
    return (version, mode) in VERIFIED_NATIVE


def preflight_reason(strict, version, mode, max_calls):
    if strict and not native_verified(version, mode):
        return "Límite nativo estricto no acreditado para esta versión"
    if max_calls is not None and os.name != "posix":
        return "Supervisor de herramientas requiere POSIX"
    return None


class Counter:
    """Count complete assistant tool_use blocks, not provider turns."""
    def __init__(self, limit):
        if type(limit) is not int or limit <= 0:
            raise ValueError("Presupuesto de herramientas inválido")
        self.limit = limit
        self.ids = set()
        self.pending = b""
        self.reason = None

    def stop(self, reason):
        if self.reason is None:
            self.reason = reason

    def line(self, line):
        if len(line) > MAX_LINE:
            self.stop("stream_line_too_large")
            return
        try:
            event = json.loads(line)
            if not isinstance(event, dict) or event.get("type") not in EVENT_TYPES:
                raise ValueError("evento desconocido")
            if event["type"] != "assistant":
                return
            message = event.get("message")
            blocks = message.get("content") if isinstance(message, dict) else None
            if not isinstance(blocks, list):
                raise ValueError("mensaje inválido")
            for block in blocks:
                if not isinstance(block, dict) or not isinstance(block.get("type"), str):
                    raise ValueError("bloque inválido")
                if block["type"] == "tool_use":
                    key = block.get("id")
                    if not isinstance(key, str) or not key or key in self.ids:
                        raise ValueError("ID inválido o duplicado")
                    self.ids.add(key)
            if len(self.ids) >= self.limit:
                self.stop("tool_call_threshold")
        except (ValueError, UnicodeError, TypeError, RecursionError):
            self.stop("stream_invalid")

    def feed(self, chunk):
        if self.reason is not None:
            return
        self.pending += chunk
        lines = self.pending.split(b"\n")
        self.pending = lines.pop()
        for line in lines:
            self.line(line)
            if self.reason is not None:
                return
        if len(self.pending) > MAX_LINE:
            self.stop("stream_line_too_large")

    def finish(self):
        if self.pending and self.reason is None:
            self.line(self.pending)
        self.pending = b""


def kill_group(proc):
    # The child has a new POSIX session. Never signal the caller's group.
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def _interrupt(signum, frame):
    raise KeyboardInterrupt


@contextmanager
def sigterm_as_interrupt():
    """Route SIGTERM through the KeyboardInterrupt cleanup path; restore on exit.

    Python's default SIGTERM kills the process without running cleanup, so a
    service-manager stop would orphan the agent tree and skip checkpoints.
    Must be entered from the main thread.
    """
    previous = signal.signal(signal.SIGTERM, _interrupt)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, previous)


def run_group(argv, cwd, env, prompt, stdout, stderr, timeout):
    """subprocess.run equivalent that stops the whole agent tree, not only the child.

    On POSIX the child gets its own session; on timeout or any interruption the
    group is killed and the exception is re-raised unchanged. Returns the exit code.
    """
    posix = os.name == "posix"
    started = []

    class Tracked(subprocess.Popen):
        # Registered before spawning, so cleanup covers an interruption that
        # lands after the fork but before Popen returns. Residual window: the
        # instant between fork and Popen storing its pid.
        def __init__(self, *args, **kwargs):
            started.append(self)
            super().__init__(*args, **kwargs)

    try:
        proc = Tracked(argv, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=stdout,
                       stderr=stderr, start_new_session=posix)
        proc.communicate(prompt, timeout=timeout)
    except BaseException:
        for spawned in started:
            if getattr(spawned, "pid", None) is None:
                continue
            if posix:
                kill_group(spawned)
            else:
                spawned.kill()
            spawned.wait()
            if spawned.stdin and not spawned.stdin.closed:
                spawned.stdin.close()
        raise
    return proc.returncode


def supervise(argv, cwd, env, prompt, stdout, stderr, timeout, max_calls):
    """Stop when observed call threshold is reached; preserve received raw bytes.

    stdout is streamed; stderr goes directly to disk. A temporary stdin file
    avoids blocking on a child that does not read. No shell or permissions change.
    """
    if os.name != "posix":
        raise ValueError("Supervisor requiere POSIX")
    counter = Counter(max_calls)
    reason = None
    eof = False
    drain_complete = False
    started = time.monotonic()
    with tempfile.TemporaryFile() as inp:
        inp.write(prompt)
        inp.seek(0)
        with subprocess.Popen(argv, cwd=cwd, env=env, stdin=inp,
                              stdout=subprocess.PIPE, stderr=stderr,
                              start_new_session=True, bufsize=0) as proc:
            try:
                fd = proc.stdout.fileno()
                os.set_blocking(fd, False)
                with selectors.DefaultSelector() as selector:
                    selector.register(fd, selectors.EVENT_READ)
                    while not eof and counter.reason is None:
                        remaining = timeout - (time.monotonic() - started)
                        if remaining <= 0:
                            reason = "timeout"
                            break
                        if not selector.select(remaining):
                            continue
                        chunk = os.read(fd, CHUNK)
                        if not chunk:
                            eof = True
                            counter.finish()
                            break
                        stdout.write(chunk)
                        stdout.flush()
                        counter.feed(chunk)
                    reason = reason or counter.reason
                    if reason is None:
                        # EOF is not proof of process exit.
                        try:
                            proc.wait(timeout=max(0, timeout - (time.monotonic() - started)))
                        except subprocess.TimeoutExpired:
                            reason = "timeout"
            except KeyboardInterrupt:
                reason = "interrupted"
            except BaseException:
                kill_group(proc)
                raise
            finally:
                if reason is not None:
                    kill_group(proc)
                # Reap the child. After cancellation drain available bytes with
                # a bounded deadline, even if a descendant retained the pipe.
                proc.wait()
                if not eof:
                    end = time.monotonic() + DRAIN_SECONDS
                    with selectors.DefaultSelector() as drain:
                        drain.register(proc.stdout.fileno(), selectors.EVENT_READ)
                        while time.monotonic() < end:
                            if not drain.select(max(0, end - time.monotonic())):
                                break
                            chunk = os.read(proc.stdout.fileno(), CHUNK)
                            if not chunk:
                                eof = True
                                break
                            stdout.write(chunk)
                    stdout.flush()
                drain_complete = eof
    return proc.returncode, reason, {
        "max_tool_calls": max_calls,
        "observed_unique_calls_until_stop": len(counter.ids),
        "stop_reason": reason,
        "stdout_eof_observed": drain_complete,
        "count_complete": reason is None and drain_complete,
        "enforcement_verified": False,
        "scope": "complete assistant tool_use blocks observed before stop",
    }
