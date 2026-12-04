import unittest
from difflines import diff_lines
def lcs_len(a, b):
    d = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a) - 1, -1, -1):
        for j in range(len(b) - 1, -1, -1):
            d[i][j] = d[i + 1][j + 1] + 1 if a[i] == b[j] else max(d[i + 1][j], d[i][j + 1])
    return d[0][0]
class T(unittest.TestCase):
    def check(self, a, b):
        out = diff_lines(a, b)
        for line in out: self.assertIn(line[:2], ("  ", "- ", "+ "), line)
        self.assertEqual([l[2:] for l in out if l[:2] in ("  ", "- ")], a)
        self.assertEqual([l[2:] for l in out if l[:2] in ("  ", "+ ")], b)
        self.assertEqual(sum(1 for l in out if l[:2] == "  "), lcs_len(a, b))
        for i in range(1, len(out)):   # inside a changed region, deletions come before insertions
            self.assertFalse(out[i - 1][:2] == "+ " and out[i][:2] == "- ", out)
        return out
    def test_cases(self):
        self.assertEqual(self.check(["a", "b", "c"], ["a", "x", "c"]), ["  a", "- b", "+ x", "  c"])
        self.check([], ["x", "y"]); self.check(["x"], []); self.check([], [])
        self.check(list("abcabba"), list("cbabac")); self.check(["same"] * 3, ["same"] * 3)
        self.check(["1", "2", "3", "4", "5"], ["0", "2", "3", "5", "6"])
