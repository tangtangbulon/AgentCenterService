import os
import socket
import threading
import time
import zlib


class Snowflake:
    EPOCH = 1700000000000

    def __init__(self, worker_id: int | None = None):
        if worker_id is None:
            env = os.environ.get("WORKER_ID")
            if env is not None:
                worker_id = int(env)
            else:
                worker_id = (zlib.crc32(socket.gethostname().encode()) ^ os.getpid()) & 0x3FF
        self.worker_id = worker_id & 0x3FF
        self._seq = 0
        self._last = -1
        self._lock = threading.Lock()

    def next_id(self) -> int:
        with self._lock:
            now = int(time.time() * 1000)
            if now < self._last:
                now = self._last
            if now == self._last:
                self._seq = (self._seq + 1) & 0xFFF
                if self._seq == 0:
                    while now <= self._last:
                        now = int(time.time() * 1000)
            else:
                self._seq = 0
            self._last = now
            return ((now - self.EPOCH) << 22) | (self.worker_id << 12) | self._seq
