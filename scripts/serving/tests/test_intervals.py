import unittest
from intervals import merge_intervals
class T(unittest.TestCase):
    def test_examples(self):
        self.assertEqual(merge_intervals([[1, 3], [2, 6], [8, 10], [15, 18]]), [[1, 6], [8, 10], [15, 18]])
        self.assertEqual(merge_intervals([[1, 3], [3, 5]]), [[1, 5]])
        self.assertEqual(merge_intervals([[3, 4], [1, 2]]), [[1, 2], [3, 4]])
    def test_empty_single_nested(self):
        self.assertEqual(merge_intervals([]), []); self.assertEqual(merge_intervals([[5, 5]]), [[5, 5]])
        self.assertEqual(merge_intervals([[1, 10], [2, 3], [4, 5]]), [[1, 10]])
    def test_negative_and_unsorted(self):
        self.assertEqual(merge_intervals([[0, 0], [-5, -1], [-1, 0], [7, 9], [6, 6]]), [[-5, 0], [6, 6], [7, 9]])
    def test_input_untouched(self):
        data = [[4, 6], [1, 5]]; merge_intervals(data); self.assertEqual(data, [[4, 6], [1, 5]])
