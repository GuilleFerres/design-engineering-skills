"""B01.3c: shared bounded capture policy for synthetic supervision."""
from dataclasses import dataclass
import math
from trial_resources import Counter


@dataclass(frozen=True)
class ResourcePolicy:
    timeout_seconds: float = 4.0
    max_output_bytes: int = 4096
    max_calls: int | None = None

    def __post_init__(self):
        if (type(self.timeout_seconds) not in (int, float)
                or not math.isfinite(self.timeout_seconds)
                or not 0 < self.timeout_seconds <= 300):
            raise ValueError("Invalid timeout")
        if type(self.max_output_bytes) is not int or not 0 < self.max_output_bytes <= 16*1024*1024:
            raise ValueError("Invalid output budget")
        if self.max_calls is not None and (type(self.max_calls) is not int or not 0 < self.max_calls <= 10000):
            raise ValueError("Invalid observed call budget")


class CaptureBudget:
    """Retain bounded raw prefixes; account only for observed complete calls.

    This object neither launches processes nor grants execution authority.
    A stop reason is sticky. Bytes drained after stopping are retained within
    the same cap, but do not enter the tool counter.
    """
    def __init__(self, policy):
        if type(policy) is not ResourcePolicy:
            raise ValueError("Invalid policy")
        self.policy = policy
        self.buffers = {"stdout": bytearray(), "stderr": bytearray()}
        self.reason = None
        self.overflow_stream = None
        self.total = 0
        self.eof = set()
        self.counter = Counter(policy.max_calls) if policy.max_calls is not None else None

    def stop(self, reason):
        if self.reason is None:
            self.reason = reason

    def feed(self, stream, chunk):
        if stream not in self.buffers or stream in self.eof or type(chunk) is not bytes:
            raise ValueError("Invalid stream input")
        if not chunk:
            raise ValueError("Use finish_stream for EOF")
        retained = chunk[:max(0, self.policy.max_output_bytes-self.total)]
        self.buffers[stream].extend(retained)
        self.total += len(retained)
        if len(retained) != len(chunk):
            if self.reason is None:
                self.overflow_stream = stream
                self.stop("output_limit")
        elif stream == "stdout" and self.counter is not None and self.reason is None:
            self.counter.feed(retained)
            if self.counter.reason is not None:
                self.stop(self.counter.reason)

    def finish_stream(self, stream):
        if stream not in self.buffers or stream in self.eof:
            raise ValueError("Invalid stream EOF")
        self.eof.add(stream)
        if stream == "stdout" and self.counter is not None and self.reason is None:
            self.counter.finish()
            if self.counter.reason is not None:
                self.stop(self.counter.reason)

    def result(self):
        return {"reason": self.reason, "overflow_stream": self.overflow_stream,
                "retained_bytes": self.total, "both_pipes_eof": len(self.eof) == 2,
                "stdout": bytes(self.buffers["stdout"]),
                "stderr": bytes(self.buffers["stderr"]),
                "observed_unique_calls_until_stop": len(self.counter.ids) if self.counter else None,
                "count_complete": self.counter is not None and self.reason is None and "stdout" in self.eof,
                "enforcement_verified": False}
