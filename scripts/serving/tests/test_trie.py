import unittest
from trie import Trie
class T(unittest.TestCase):
    def test_all(self):
        t = Trie(); self.assertFalse(t.starts_with("")); self.assertFalse(t.search(""))
        for w in ("apple", "app", "apply", "banana", "app"): t.insert(w)
        self.assertTrue(t.search("app")); self.assertFalse(t.search("ap")); self.assertTrue(t.starts_with("ap"))
        self.assertTrue(t.starts_with("")); self.assertFalse(t.starts_with("c"))
        self.assertEqual(t.words_with_prefix("app"), ["app", "apple", "apply"])
        self.assertEqual(t.words_with_prefix(""), ["app", "apple", "apply", "banana"])
        self.assertEqual(t.words_with_prefix("x"), [])
    def test_empty_word(self):
        t = Trie(); t.insert(""); self.assertTrue(t.search("")); self.assertEqual(t.words_with_prefix(""), [""])
