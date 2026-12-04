import unittest
from matrix import Matrix
class T(unittest.TestCase):
    def test_shape_add_mul(self):
        a = Matrix([[1, 2], [3, 4]]); b = Matrix([[5, 6], [7, 8]])
        self.assertEqual(a.shape, (2, 2)); self.assertEqual((a + b).to_list(), [[6, 8], [10, 12]])
        self.assertEqual((a * b).to_list(), [[19, 22], [43, 50]]); self.assertEqual((a * 2).to_list(), [[2, 4], [6, 8]])
        self.assertEqual((a * 0.5).to_list(), [[0.5, 1.0], [1.5, 2.0]])
    def test_rect(self):
        a = Matrix([[1, 2, 3]]); b = Matrix([[1], [2], [3]])
        self.assertEqual((a * b).to_list(), [[14]]); self.assertEqual((b * a).shape, (3, 3))
        self.assertEqual(a.transpose(), b); self.assertNotEqual(a, b)
    def test_errors(self):
        for bad in ([], [[]], [[1, 2], [3]]):
            with self.assertRaises(ValueError): Matrix(bad)
        with self.assertRaises(ValueError): Matrix([[1, 2]]) + Matrix([[1], [2]])
        with self.assertRaises(ValueError): Matrix([[1, 2]]) * Matrix([[1, 2]])
    def test_copies(self):
        rows = [[1, 2]]; m = Matrix(rows); rows[0][0] = 99; self.assertEqual(m.to_list(), [[1, 2]])
        out = m.to_list(); out[0][0] = 7; self.assertEqual(m.to_list(), [[1, 2]])
