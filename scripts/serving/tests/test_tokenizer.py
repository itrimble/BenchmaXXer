import unittest
from tokenizer import tokenize
class T(unittest.TestCase):
    def test_simple(self):
        self.assertEqual(tokenize("1 + 2*3"), ["1", "+", "2", "*", "3"])
        self.assertEqual(tokenize("max(a_1, 3.14)^2"), ["max", "(", "a_1", ",", "3.14", ")", "^", "2"])
        self.assertEqual(tokenize("  .5/x  "), [".5", "/", "x"])
    def test_minus_and_parens(self):
        self.assertEqual(tokenize("-(y-1)"), ["-", "(", "y", "-", "1", ")"])
        self.assertEqual(tokenize(""), [])
    def test_errors(self):
        for bad in ("1.2.3", "2x", "a $ b", "3 # 4"):
            with self.assertRaises(ValueError, msg=bad): tokenize(bad)
