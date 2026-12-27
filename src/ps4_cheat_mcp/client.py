"""Clean client for the ps4debug wire protocol (TCP 744, debugger events on 755)."""
from __future__ import annotations

import socket
import struct
import threading
import time
from dataclasses import dataclass

MAGIC = 0xFFAABBCC
SUCCESS = 0x80000000
ERRORS = {
    0xF0000001: "generic error",
    0xF0000002: "too much data",
    0xF0000003: "no data",
    0xF0000004: "a debugger is already attached",
    0xF0000005: "invalid index",
}
VERSION, PROC_LIST, PROC_READ, PROC_WRITE, PROC_MAPS, PROC_INFO = (
    0xBD000001, 0xBDAA0001, 0xBDAA0002, 0xBDAA0003, 0xBDAA0004, 0xBDAA000A)
ATTACH, DETACH, WATCHPOINT, STOPGO = 0xBDBB0001, 0xBDBB0002, 0xBDBB0004, 0xBDBB0010

INTERRUPT_SIZE = 0x4A0
REG_FORMAT = "<15QI2HI2H5Q"
REG_NAMES = ("r15 r14 r13 r12 r11 r10 r9 r8 rdi rsi rbp rbx rdx rcx rax trapno fs gs err es ds "
             "rip cs rflags rsp ss").split()
WATCH_LENGTH = {1: 0, 2: 1, 4: 3, 8: 2}
WATCH_TYPE = {"execute": 0, "write": 1, "access": 3}


class PS4Error(RuntimeError):
    pass


def _text(raw: bytes) -> str:
    return raw.split(b"\0", 1)[0].decode("utf-8", "replace")


@dataclass(frozen=True)
class Region:
    name: str
    start: int
    end: int
    offset: int
    prot: int

    @property
    def size(self) -> int:
        return self.end - self.start

    @property
    def flags(self) -> str:
        return "".join(c if self.prot & bit else "-" for c, bit in (("r", 1), ("w", 2), ("x", 4)))


class PS4Client:
    def __init__(self, host: str, port: int = 744, debug_port: int = 755, timeout: float = 15):
        self.host, self.port, self.debug_port, self.timeout = host, port, debug_port, timeout
        self.sock: socket.socket | None = None
        self.events: socket.socket | None = None
        self.lock = threading.RLock()

    # --- transport
    def connect(self) -> None:
        with self.lock:
            if self.sock:
                return
            try:
                sock = socket.create_connection((self.host, self.port), self.timeout)
            except OSError as e:
                raise PS4Error(f"cannot connect to ps4debug at {self.host}:{self.port}: {e}") from e
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            self.sock = sock

    def close(self) -> None:
        # ps4debug detaches the debugger by itself when this connection drops.
        with self.lock:
            for s in (self.sock, self.events):
                if s:
                    s.close()
            self.sock = self.events = None

    @property
    def debugging(self) -> bool:
        return self.events is not None

    @staticmethod
    def _recv(sock: socket.socket, size: int) -> bytes:
        out = bytearray(size)
        view, got = memoryview(out), 0
        while got < size:
            n = sock.recv_into(view[got:])
            if not n:
                raise ConnectionError("connection closed by the PS4")
            got += n
        return bytes(out)

    def _status(self) -> None:
        code = struct.unpack("<I", self._recv(self.sock, 4))[0]
        if code != SUCCESS:
            raise PS4Error(f"ps4debug: {ERRORS.get(code, 'unexpected status')} (0x{code:08X})")

    def _run(self, cmd: int, body: bytes, handler, retry: bool):
        """One request at a time. Any failure drops the socket so the stream can't desync."""
        with self.lock:
            for attempt in (0, 1):
                self.connect()
                try:
                    self.sock.sendall(struct.pack("<III", MAGIC, cmd, len(body)) + body)
                    return handler()
                except PS4Error:
                    self.close()
                    raise
                except OSError as e:
                    was_debugging = self.debugging
                    self.close()
                    if attempt or not retry or was_debugging:
                        raise PS4Error(f"connection to the PS4 lost: {e}") from e

    def _u32(self) -> int:
        return struct.unpack("<I", self._recv(self.sock, 4))[0]

    # --- commands
    def version(self) -> str:
        def handler():
            size = self._u32()
            if size > 256:
                raise PS4Error("unexpected version reply; is this really ps4debug?")
            return self._recv(self.sock, size).decode("ascii", "replace")
        return self._run(VERSION, b"", handler, True)

    def processes(self) -> list[tuple[int, str]]:
        def handler():
            self._status()
            raw = self._recv(self.sock, self._u32() * 36)
            return [(pid, _text(name)) for name, pid in struct.iter_unpack("<32si", raw)]
        return self._run(PROC_LIST, b"", handler, True)

    def maps(self, pid: int) -> list[Region]:
        def handler():
            self._status()
            raw = self._recv(self.sock, self._u32() * 58)
            return sorted((Region(_text(n), s, e, o, p) for n, s, e, o, p in
                           struct.iter_unpack("<32sQQQH", raw)), key=lambda r: r.start)
        return self._run(PROC_MAPS, struct.pack("<I", pid), handler, True)

    def info(self, pid: int) -> dict:
        def handler():
            self._status()
            _, name, path, title, content = struct.unpack("<I40s64s16s64s", self._recv(self.sock, 188))
            return {"name": _text(name), "path": _text(path), "title_id": _text(title),
                    "content_id": _text(content)}
        return self._run(PROC_INFO, struct.pack("<I", pid), handler, True)

    def read(self, pid: int, address: int, size: int) -> bytes:
        def handler():
            self._status()
            return self._recv(self.sock, size)
        return self._run(PROC_READ, struct.pack("<IQI", pid, address, size), handler, True)

    def write(self, pid: int, address: int, data: bytes) -> None:
        def handler():
            self._status()
            self.sock.sendall(data)
            self._status()
        self._run(PROC_WRITE, struct.pack("<IQI", pid, address, len(data)), handler, False)

    # --- debugger
    def attach(self, pid: int) -> None:
        with self.lock:
            if self.debugging:
                raise PS4Error("debugger already attached")
            listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                try:
                    listener.bind(("0.0.0.0", self.debug_port))
                except PermissionError as e:
                    raise PS4Error(
                        f"no permission to open local port {self.debug_port}. Android and Linux reserve ports "
                        "below 1024 for root, and ps4debug always calls back on 755, so the debugger needs "
                        "root here. Everything else works without it") from e
                except OSError as e:
                    raise PS4Error(f"local port {self.debug_port} is unavailable: {e}") from e
                listener.listen(1)
                listener.settimeout(self.timeout)

                def handler():
                    self._status()
                    while True:
                        conn, peer = listener.accept()
                        if peer[0] == self.sock.getpeername()[0]:
                            return conn
                        conn.close()
                self.events = self._run(ATTACH, struct.pack("<I", pid), handler, False)
            finally:
                listener.close()

    def detach(self) -> None:
        with self.lock:
            if self.debugging:
                try:
                    self._run(DETACH, b"", self._status, False)
                finally:
                    if self.events:
                        self.events.close()
                    self.events = None

    def watchpoint(self, index: int, enabled: bool, address: int = 0, size: int = 1,
                   kind: str = "write") -> None:
        body = struct.pack("<IIIIQ", index, enabled, WATCH_LENGTH[size], WATCH_TYPE[kind], address)
        self._run(WATCHPOINT, body, self._status, False)

    def resume(self) -> None:
        self._run(STOPGO, struct.pack("<I", 0), self._status, False)

    def wait_event(self, timeout: float) -> dict | None:
        """Next debugger stop. The game stays paused until resume()."""
        if not self.events:
            raise PS4Error("debugger is not attached")
        self.events.settimeout(max(timeout, 0.01))
        try:
            first = self.events.recv(1)
        except TimeoutError:
            return None
        except OSError as e:
            self.close()
            raise PS4Error(f"debugger connection lost: {e}") from e
        try:
            if not first:
                raise ConnectionError("closed by the PS4")
            self.events.settimeout(self.timeout)
            raw = first + self._recv(self.events, INTERRUPT_SIZE - 1)
        except OSError as e:
            self.close()
            raise PS4Error(f"debugger connection lost: {e}") from e
        regs = dict(zip(REG_NAMES, struct.unpack_from(REG_FORMAT, raw, 48)))
        # savefpu starts at 224; its xmm registers come after a 32-byte header and 8 x87 slots.
        xmm = [raw[224 + 160 + i * 16:224 + 176 + i * 16] for i in range(16)]
        return {"thread": struct.unpack_from("<I", raw)[0], "thread_name": _text(raw[8:48]),
                "regs": regs, "xmm": xmm}


def local_ips() -> set[str]:
    """This device's IPv4 addresses. On Android and many Linux systems the hostname only gives 127.0.0.1,
    so also ask which address the default route uses (a UDP connect sends no packet)."""
    ips = set()
    try:
        ips = {i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        pass
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))
            ips.add(s.getsockname()[0])
        except OSError:
            pass
    return {ip for ip in ips if not ip.startswith("127.")}


def discover(seconds: float = 4, port: int = 1010) -> list[str]:
    """ps4debug's own LAN discovery: a broadcast that the console echoes back."""
    magic = struct.pack("<I", 0xFFFFAAAA)
    locals_ = local_ips()
    socks, found, end = [], set(), time.monotonic() + seconds
    try:
        for ip in locals_:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.settimeout(0.3)
            socks.append(s)
            s.bind((ip, 0))
        while time.monotonic() < end and not found:
            for s in socks:
                ip = s.getsockname()[0]
                try:
                    s.sendto(magic, (ip.rsplit(".", 1)[0] + ".255", port))
                    data, peer = s.recvfrom(64)
                    if data[:4] == magic and peer[0] not in locals_:
                        found.add(peer[0])
                except OSError:
                    pass
    finally:
        for s in socks:
            s.close()
    return sorted(found)
