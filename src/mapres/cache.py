class LRUCache:
    def __init__(self, max_size: int = 1024):
        self.max_size = max_size
        self.data = {}  # least recently used first

    def get(self, key):
        value = self.data.pop(key, None)
        if value is not None:
            self.data[key] = value
        return value

    def set(self, key, value):
        self.data.pop(key, None)
        while self.data and len(self.data) >= self.max_size:
            self.data.pop(next(iter(self.data)))
        if self.max_size > 0:
            self.data[key] = value
