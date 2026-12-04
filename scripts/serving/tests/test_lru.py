import unittest
from lru import LRUCache
class T(unittest.TestCase):
    def test_basic(self):
        c = LRUCache(2); c.put(1, "a"); c.put(2, "b")
        self.assertEqual(c.get(1), "a"); c.put(3, "c")          # 2 is least recent now
        self.assertEqual(c.get(2), -1); self.assertEqual(c.get(3), "c"); self.assertEqual(c.get(1), "a")
    def test_update_refreshes(self):
        c = LRUCache(2); c.put("x", 1); c.put("y", 2); c.put("x", 10); c.put("z", 3)
        self.assertEqual(c.get("y"), -1); self.assertEqual(c.get("x"), 10)
    def test_capacity_one(self):
        c = LRUCache(1); c.put(1, 1); c.put(2, 2)
        self.assertEqual(c.get(1), -1); self.assertEqual(c.get(2), 2)
    def test_get_missing_and_none_value(self):
        c = LRUCache(3); self.assertEqual(c.get("nope"), -1); c.put("n", None); self.assertIsNone(c.get("n"))
    def test_many(self):
        c = LRUCache(100)
        for i in range(1000): c.put(i, i * i)
        self.assertEqual(c.get(899), -1); self.assertEqual(c.get(999), 998001); self.assertEqual(c.get(900), 810000)
