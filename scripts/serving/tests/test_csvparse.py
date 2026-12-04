import unittest
from csvparse import parse_csv
class T(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(parse_csv("a,b,c\n1,2,3\n"), [["a", "b", "c"], ["1", "2", "3"]])
        self.assertEqual(parse_csv("a,b\r\nc,d"), [["a", "b"], ["c", "d"]])
        self.assertEqual(parse_csv(""), [])
    def test_quotes(self):
        self.assertEqual(parse_csv('"a,b","say ""hi""",c\n'), [["a,b", 'say "hi"', "c"]])
        self.assertEqual(parse_csv('x,"line1\nline2",y\nz,,\n'), [["x", "line1\nline2", "y"], ["z", "", ""]])
    def test_no_trim_and_empty_fields(self):
        self.assertEqual(parse_csv(" a , b \n,\n"), [[" a ", " b "], ["", ""]])
        self.assertEqual(parse_csv('""\n'), [[""]])
    def test_unterminated(self):
        with self.assertRaises(ValueError): parse_csv('a,"oops\n')
