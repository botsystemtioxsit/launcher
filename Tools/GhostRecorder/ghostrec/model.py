import collections
import dataclasses
import time


@dataclasses.dataclass
class CallState:
    call_id: int
    access_hash: int
    recording: bool = False
    record_start: int = 0          # серверное время начала записи (unix, секунды)
    video: bool = False
    participants: int = 0


class Timeline:
    """Последние события вокруг звонка — читаем их, когда запись останавливается не по нашей воле."""

    def __init__(self, size=80):
        self.items = collections.deque(maxlen=size)

    def add(self, text, ts=None):
        self.items.append((int(ts if ts is not None else time.time()), str(text)))

    def tail(self, n=20):
        return list(self.items)[-n:]
