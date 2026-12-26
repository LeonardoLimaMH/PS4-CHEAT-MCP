"""In-process ps4debug stand-in: same packets, status codes and failure behaviour."""
import socket
import struct
import threading

OK = struct.pack("<I", 0x80000000)
ERR = struct.pack("<I", 0xF0000001)
CODE, DATA, HEAP = 0x400000, 0x800000, 0x200000000
PID = 77


class FakePS4:
    def __init__(self):
        self.mem = {CODE: bytearray(0x8000), DATA: bytearray(0x4000), HEAP: bytearray(6 << 20)}
        self.names = {CODE: ("executable", 5), DATA: ("executable", 3), HEAP: ("anon:heap", 3)}
        self.debug_port, self.watch, self.events = 0, None, None
        self.resumes = 0
        self.hit_rips = []
        self.srv = socket.create_server(("127.0.0.1", 0))
        self.port = self.srv.getsockname()[1]
        threading.Thread(target=self.accept, daemon=True).start()

    def close(self):
        self.srv.close()

    def put(self, at, data):
        self.rw(at, len(data), data)

    def rw(self, at, size, data=None):
        for start, m in self.mem.items():
            if start <= at < start + len(m):
                i = at - start
                if data is not None:
                    m[i:i + size] = data
                return bytes(m[i:i + size]).ljust(size, b"\0")
        return bytes(size)  # the real server also hides bad addresses

    def accept(self):
        while True:
            try:
                s, _ = self.srv.accept()
            except OSError:
                return
            threading.Thread(target=self.serve, args=(s,), daemon=True).start()

    def recv(self, s, n):
        out = b""
        while len(out) < n:
            part = s.recv(n - len(out))
            if not part:
                raise ConnectionError
            out += part
        return out

    def interrupt(self):
        if self.watch and self.hit_rips:
            raw = bytearray(0x4A0)
            struct.pack_into("<II40s", raw, 0, 5, 0, b"MainThread")
            struct.pack_into("<Q", raw, 48 + 14 * 8, 1234)               # rax
            struct.pack_into("<Q", raw, 48 + 136, self.hit_rips.pop(0))   # rip
            struct.pack_into("<f", raw, 224 + 160 + 16, 1.5)              # xmm1
            self.events.sendall(raw)

    def serve(self, s):
        try:
            while True:
                magic, cmd, n = struct.unpack("<III", self.recv(s, 12))
                assert magic == 0xFFAABBCC
                b = self.recv(s, n)
                if cmd == 0xBD000001:
                    s.sendall(struct.pack("<I", 3) + b"1.3")
                elif cmd == 0xBDAA0001:
                    s.sendall(OK + struct.pack("<I", 2) + struct.pack("<32si", b"SceShellUI", 9)
                              + struct.pack("<32si", b"eboot.bin", PID))
                elif cmd == 0xBDAA0002:
                    _, at, size = struct.unpack("<IQI", b)
                    s.sendall(OK + self.rw(at, size))
                elif cmd == 0xBDAA0003:
                    _, at, size = struct.unpack("<IQI", b)
                    s.sendall(OK)
                    self.rw(at, size, self.recv(s, size))
                    s.sendall(OK)
                elif cmd == 0xBDAA0004:
                    if struct.unpack("<I", b)[0] != PID:
                        s.sendall(ERR)
                        return
                    s.sendall(OK + struct.pack("<I", len(self.mem) + 1)
                              + struct.pack("<32sQQQH", b"", 0x4000, 1 << 47, 0, 0) + b"".join(
                        struct.pack("<32sQQQH", self.names[a][0].encode(), a, a + len(m), 0, self.names[a][1])
                        for a, m in self.mem.items()))
                elif cmd == 0xBDAA000A:
                    s.sendall(OK + struct.pack("<I40s64s16s64s", PID, b"eboot.bin", b"/app0", b"CUSA00001", b""))
                elif cmd == 0xBDBB0001:
                    self.events = socket.create_connection(("127.0.0.1", self.debug_port), 5)
                    s.sendall(OK)
                elif cmd == 0xBDBB0002:
                    self.events.close()
                    s.sendall(OK)
                elif cmd == 0xBDBB0004:
                    i, on, length, kind, at = struct.unpack("<IIIIQ", b)
                    self.watch = (at, length, kind) if on else None
                    s.sendall(OK)
                    self.interrupt()
                elif cmd == 0xBDBB0010:
                    self.resumes += 1
                    s.sendall(OK)
                    self.interrupt()
                else:
                    s.sendall(ERR)
                    return
        except (OSError, ConnectionError):
            pass
        finally:
            s.close()
