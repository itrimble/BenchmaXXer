import unittest
from ratelimit import TokenBucket
class Clock:
    def __init__(self): self.t = 100.0
    def __call__(self): return self.t
class T(unittest.TestCase):
    def test_starts_full_and_drains(self):
        c = Clock(); b = TokenBucket(1, 3, clock=c)
        self.assertTrue(b.allow()); self.assertTrue(b.allow()); self.assertTrue(b.allow()); self.assertFalse(b.allow())
    def test_refill_and_cap(self):
        c = Clock(); b = TokenBucket(2, 4, clock=c)
        self.assertTrue(b.allow(4)); self.assertFalse(b.allow(1))
        c.t += 0.5; self.assertTrue(b.allow(1)); self.assertFalse(b.allow(1))
        c.t += 100; self.assertTrue(b.allow(4)); self.assertFalse(b.allow(0.5))
    def test_failed_request_takes_nothing(self):
        c = Clock(); b = TokenBucket(1, 5, clock=c)
        self.assertFalse(b.allow(6)); self.assertTrue(b.allow(5))
    def test_fractional(self):
        c = Clock(); b = TokenBucket(0.5, 1, clock=c)
        self.assertTrue(b.allow()); c.t += 1; self.assertFalse(b.allow()); c.t += 1; self.assertTrue(b.allow())
