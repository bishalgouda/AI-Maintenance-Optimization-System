"""Single-process login throttling and password-bound sessions."""
from collections import OrderedDict, deque
from hashlib import sha256
import hmac
from threading import Lock
from time import monotonic

from fastapi import HTTPException


def session_tag(secret, user):
    return hmac.new(secret.encode(), ("session:"+user.password_hash).encode(), sha256).hexdigest()


class LoginLimiter:
    def __init__(self):
        self.lock = Lock()
        self.buckets = OrderedDict()

    def reserve(self, address, username):
        keys = (("address",address), ("account",sha256(username.encode()).digest()))
        with self.lock:
            now = monotonic()
            for key, limit in zip(keys, (40, 5)):
                queue = self.buckets.setdefault(key, deque())
                self.buckets.move_to_end(key)
                while queue and queue[0] <= now-60:
                    queue.popleft()
                if len(queue) >= limit:
                    raise HTTPException(429, "Too many login attempts. Retry later.",
                                        headers={"Retry-After":str(max(1,int(queue[0]+61-now)))})
            for key in keys:
                self.buckets[key].append(now)
            while len(self.buckets)>10000:
                self.buckets.popitem(last=False)
        return keys, now

    def success(self, reservation):
        keys, stamp = reservation
        with self.lock:
            self.buckets.pop(keys[1], None)
            address = self.buckets.get(keys[0])
            if address and stamp in address:
                address.remove(stamp)
