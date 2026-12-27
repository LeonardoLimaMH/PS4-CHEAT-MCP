"""Value scanner. Runs on the PC: ps4debug 1.2's built-in scan re-reads the same page."""
from __future__ import annotations

import os
import queue
import re
import sys
import tempfile
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import numpy as np

from .client import PS4Client, PS4Error, Region

TYPES = {"u8": "<u1", "i8": "<i1", "u16": "<u2", "i16": "<i2", "u32": "<u4", "i32": "<i4",
         "u64": "<u8", "i64": "<i8", "f32": "<f4", "f64": "<f8"}
ABSOLUTE = {"equal", "not_equal", "greater", "less", "between"}
RELATIVE = {"changed", "unchanged", "increased", "decreased", "increased_by", "decreased_by"}
CHUNK = 4 << 20
MAX_MATCHES = 30_000_000
# Measured on a real console: 3 is up to ~2x one connection, no gain beyond this. Android defaults to 1,
# slower but gentler on ps4debug (a kernel panic of unconfirmed cause happened while testing there).
CONNECTIONS = max(1, int(os.environ.get("PS4_MCP_CONNECTIONS") or
                         (1 if hasattr(sys, "getandroidapilevel") else 3)))


def data_regions(regions: list[Region], include_all: bool = False) -> list[Region]:
    # 0x10/0x20 mark GPU-mapped memory. A game hit a GPU page fault while a scan was reading it (cause not
    # proven), and the values found so far all live in CPU-only memory, so it is skipped by default.
    return [r for r in regions if r.prot & 3 == 3 and
            (include_all or not (r.prot & 0x34 or r.name.lower().endswith((".sprx", ".prx"))))]


def code_regions(regions: list[Region], include_all: bool = False) -> list[Region]:
    return [r for r in regions if r.prot & 5 == 5 and
            (include_all or not r.name.lower().endswith((".sprx", ".prx")))]


def merge(regions: list[Region]) -> list[Region]:
    """Join adjacent regions: games map tens of thousands of small ones, and each request is slow."""
    out: list[Region] = []
    for r in sorted(regions, key=lambda r: r.start):
        if out and out[-1].end == r.start:
            out[-1] = replace(out[-1], end=r.end)
        else:
            out.append(r)
    return out


def compare(op: str, new, old, dtype, value=None, value2=None, tolerance: float = 0.01):
    is_float = dtype.kind == "f"

    def cast(v):
        if v is None:
            raise ValueError(f"'{op}' needs a value")
        if not is_float and float(v) != int(v):
            raise ValueError("integer types need a whole number")
        return np.array(v if is_float else int(v), dtype=dtype)

    def same(a, b):
        return np.abs(a - b) <= tolerance if is_float else a == b

    with np.errstate(all="ignore"):
        match op:
            case "equal": return same(new, cast(value))
            case "not_equal": return ~same(new, cast(value))
            case "greater": return new > cast(value)
            case "less": return new < cast(value)
            case "between": return (new >= cast(value)) & (new <= cast(value2))
            case "changed": return new != old
            case "unchanged": return new == old
            case "increased": return new > old
            case "decreased": return new < old
            case "increased_by": return same(new, old + cast(value))
            case "decreased_by": return same(new, old - cast(value))
    raise ValueError(f"unknown comparison '{op}'; use {sorted(ABSOLUTE | RELATIVE)}")


class Scan:
    """A scan session: first() then any number of next(), each in a background thread."""

    def __init__(self, client: PS4Client, pid: int, type_name: str):
        if type_name not in TYPES:
            raise ValueError(f"type must be one of {list(TYPES)}")
        self.client, self.pid, self.type_name = client, pid, type_name
        self.dtype = np.dtype(TYPES[type_name])
        self.addresses = np.empty(0, np.uint64)
        self.values = np.empty(0, self.dtype)
        self.snapshot = None          # temp file holding memory for an unknown-value scan
        self.blocks: list[tuple[int, int, int]] = []  # address, file offset, size
        self.done = self.total = self.passes = 0
        self.error: str | None = None
        self.cancel = threading.Event()
        self.thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return bool(self.thread and self.thread.is_alive())

    @property
    def count(self) -> int:
        if self.snapshot:
            return sum(b[2] for b in self.blocks) // self.dtype.itemsize
        return len(self.addresses)

    def _start(self, target, *args) -> None:
        if self.running:
            raise PS4Error("a scan is still running")
        self.error, self.done, self.total = None, 0, 0
        self.started = time.monotonic()
        self.cancel.clear()

        def run():
            try:
                target(*args)
                self.passes += 1
            except Exception as e:  # reported through status; previous results are kept
                self.error = str(e) or type(e).__name__
        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.cancel.set()
        if self.thread:
            self.thread.join(self.client.timeout * 2)
        if self.snapshot and not self.running:
            self.snapshot.close()
            self.snapshot = None

    def _stream(self, spans):
        """Yield (span, bytes) in order, reading ahead over several connections."""
        clients = [PS4Client(self.client.host, self.client.port, timeout=self.client.timeout)
                   for _ in range(CONNECTIONS)]
        idle: queue.SimpleQueue = queue.SimpleQueue()
        for c in clients:
            idle.put(c)

        def read(span):
            c = idle.get()
            try:
                return c.read(self.pid, span[0], span[-1])
            finally:
                idle.put(c)
        pool, pending, spans = ThreadPoolExecutor(CONNECTIONS), deque(), iter(spans)
        try:
            while True:
                while len(pending) < CONNECTIONS and (span := next(spans, None)):
                    pending.append((span, pool.submit(read, span)))
                if not pending:
                    return
                span, job = pending.popleft()
                yield span, job.result()
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
            for c in clients:
                c.close()

    def _step(self, size: int) -> None:
        self.done += size
        if self.cancel.is_set():
            raise PS4Error("scan cancelled")

    def first(self, regions: list[Region], op: str, value=None, value2=None,
              tolerance: float = 0.01, max_mb: int = 8192) -> None:
        if op != "unknown" and op not in ABSOLUTE:
            raise ValueError("a first scan must be 'unknown' or one of " + str(sorted(ABSOLUTE)))
        if op != "unknown":
            compare(op, np.zeros(1, self.dtype), None, self.dtype, value, value2, tolerance)
        regions = merge(regions)
        total = sum(r.size for r in regions)
        if not total:
            raise ValueError("no matching memory regions")
        if total > max_mb << 20:
            raise ValueError(f"{total >> 20} MB to scan exceeds max_mb={max_mb}; "
                             "narrow it with region_name or raise max_mb")
        self._start(self._first, regions, op, value, value2, tolerance, total)

    def _first(self, regions, op, value, value2, tolerance, total):
        self.total = total
        snap = tempfile.TemporaryFile() if op == "unknown" else None
        blocks, addrs, vals, found = [], [], [], 0
        try:
            spans = ((start, min(CHUNK, r.end - start))
                     for r in regions for start in range(r.start, r.end, CHUNK))
            for (start, _), raw in self._stream(spans):
                if snap:
                    blocks.append((start, snap.tell(), len(raw)))
                    snap.write(raw)
                else:
                    found = self._collect(raw, start, None, op, value, value2, tolerance,
                                          addrs, vals, found)
                self._step(len(raw))
        except BaseException:
            if snap:
                snap.close()
            raise
        if snap:
            self.snapshot, self.blocks = snap, blocks
        else:
            self._commit(addrs, vals)

    def _collect(self, raw, start, old_raw, op, value, value2, tolerance, addrs, vals, found):
        n = len(raw) // self.dtype.itemsize
        new = np.frombuffer(raw, self.dtype, n)
        old = np.frombuffer(old_raw, self.dtype, n) if old_raw is not None else None
        hit = np.flatnonzero(compare(op, new, old, self.dtype, value, value2, tolerance))
        return self._add(hit.astype(np.uint64) * np.uint64(self.dtype.itemsize) + np.uint64(start),
                         new[hit], addrs, vals, found)

    @staticmethod
    def _add(a, v, addrs, vals, found):
        found += len(a)
        if found > MAX_MATCHES:
            raise PS4Error(f"more than {MAX_MATCHES:,} matches; use a more specific comparison "
                           "(previous results were kept)")
        if len(a):
            addrs.append(a)
            vals.append(v.copy())
        return found

    def _commit(self, addrs, vals):
        self.addresses = np.concatenate(addrs) if addrs else np.empty(0, np.uint64)
        self.values = np.concatenate(vals) if vals else np.empty(0, self.dtype)

    def next(self, op: str, value=None, value2=None, tolerance: float = 0.01) -> None:
        if not self.passes:
            raise PS4Error("no completed first scan")
        one = np.zeros(1, self.dtype)
        compare(op, one, one, self.dtype, value, value2, tolerance)
        self._start(self._next, op, value, value2, tolerance)

    def _next(self, op, value, value2, tolerance):
        addrs, vals, found = [], [], 0
        if self.snapshot:
            self.total = sum(b[2] for b in self.blocks)
            for (start, offset, size), raw in self._stream(self.blocks):
                self.snapshot.seek(offset)
                old = self.snapshot.read(size)
                found = self._collect(raw, start, old, op, value, value2, tolerance,
                                      addrs, vals, found)
                self._step(size)
            self._commit(addrs, vals)
            self.snapshot.close()
            self.snapshot = None
            return
        self.total, i, size = len(self.addresses), 0, self.dtype.itemsize
        while i < len(self.addresses):
            # Each request costs ~25 ms on the console, so read nearby matches together.
            window = self.addresses[i:i + CHUNK // size]
            j = int(np.searchsorted(window, window[0] + np.uint64(CHUNK - size), "right"))
            gaps = np.flatnonzero(np.diff(window[:j]) > np.uint64(1 << 20))
            j = int(gaps[0]) + 1 if len(gaps) else j
            start = int(window[0])
            raw = self.client.read(self.pid, start, int(window[j - 1]) - start + size)
            pos = ((window[:j] - window[0]) // np.uint64(size)).astype(np.int64)
            new = np.frombuffer(raw, self.dtype)[pos]
            ok = compare(op, new, self.values[i:i + j], self.dtype, value, value2, tolerance)
            found = self._add(window[:j][ok], new[ok], addrs, vals, found)
            self._step(j)
            i += j
        self._commit(addrs, vals)


def compile_pattern(text: str) -> tuple[re.Pattern, int]:
    tokens = text.split()
    if len(tokens) == 1 and len(text) > 2:
        tokens = [text[i:i + 2] for i in range(0, len(text), 2)]
    out = b""
    for t in tokens:
        if t in ("?", "??"):
            out += b"."
        elif re.fullmatch(r"[0-9A-Fa-f]{2}", t):
            out += re.escape(bytes([int(t, 16)]))
        else:
            raise ValueError(f"bad pattern byte '{t}'; example: 48 8B ?? 10")
    if all(t in ("?", "??") for t in tokens):
        raise ValueError("pattern has no fixed bytes")
    return re.compile(b"(?=(" + out + b"))", re.DOTALL), len(tokens)


def find_pattern(client: PS4Client, pid: int, regions: list[Region], text: str,
                 limit: int = 50) -> list[int]:
    pattern, size = compile_pattern(text)
    hits: list[int] = []
    for r in regions:
        for start in range(r.start, r.end, CHUNK):
            raw = client.read(pid, start, min(CHUNK + size - 1, r.end - start))
            for m in pattern.finditer(raw):
                hits.append(start + m.start())
                if len(hits) >= limit:
                    return hits
    return hits


def find_pointers(client: PS4Client, pid: int, regions: list[Region], target: int,
                  max_offset: int, limit: int) -> list[tuple[int, int]]:
    hits = []
    for r in regions:
        for start in range(r.start, r.end, CHUNK):
            raw = client.read(pid, start, min(CHUNK, r.end - start))
            v = np.frombuffer(raw, "<u8", len(raw) // 8)
            for i in np.flatnonzero((v <= target) & (v >= max(target - max_offset, 1))):
                hits.append((start + int(i) * 8, target - int(v[i])))
    return sorted(hits, key=lambda h: h[1])[:limit]


def find_code_references(client: PS4Client, pid: int, regions: list[Region], target: int,
                         limit: int) -> list[int]:
    """Addresses of 32-bit RIP-relative displacements that resolve to target."""
    hits = []
    for r in regions:
        for start in range(r.start, r.end, CHUNK):
            raw = client.read(pid, start, min(CHUNK + 3, r.end - start))
            for shift in range(4):
                n = (len(raw) - shift) // 4
                if n <= 0:
                    continue
                disp = np.frombuffer(raw, "<i4", n, shift).astype(np.int64)
                at = start + shift + np.arange(n, dtype=np.int64) * 4
                delta = target - (at + 4 + disp)  # bytes of immediate after the displacement
                hits += [int(a) for a in at[np.isin(delta, (0, 1, 2, 4))]]
    return sorted(set(hits))[:limit]
