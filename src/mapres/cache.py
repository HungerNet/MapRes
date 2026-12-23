from threading import Lock


class LRUCache:
    def __init__(self, max_size: int = 1024):
        self.max_size = max_size
        self.data = {}  # least recently used first
        self._lock = Lock()

    def __getstate__(self):
        # locks cannot be copied or pickled
        with self._lock:
            return {'max_size': self.max_size, 'data': dict(self.data)}

    def __setstate__(self, state):
        self.__dict__.update(state)
        self._lock = Lock()

    def get(self, key):
        with self._lock:
            value = self.data.pop(key, None)
            if value is not None:
                self.data[key] = value
            return value

    def set(self, key, value):
        with self._lock:
            self.data.pop(key, None)
            while self.data and len(self.data) >= self.max_size:
                self.data.pop(next(iter(self.data)))
            if self.max_size > 0:
                self.data[key] = value
