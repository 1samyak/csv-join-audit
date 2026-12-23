from collections import Counter
import unittest
from join_audit import audit


class JoinTests(unittest.TestCase):
    def test_many_many(self):
        result = audit(Counter(a=2), Counter(a=3))
        self.assertEqual(result["inner_rows"], 6)
        self.assertEqual(result["relation"], "many-to-many")

    def test_one_many(self):
        self.assertEqual(audit(Counter(a=1), Counter(a=3))["relation"], "one-to-many")

    def test_many_one(self):
        self.assertEqual(audit(Counter(a=3), Counter(a=1))["relation"], "many-to-one")

    def test_unmatched(self):
        result = audit(Counter(a=1, b=2), Counter(a=1, c=3), 4, 5)
        self.assertEqual(result["left_join_rows"], 7)
        self.assertEqual(result["right_unmatched_rows"], 8)
        self.assertEqual(result["relation"], "one-to-one")

    def test_no_overlap(self):
        self.assertEqual(audit(Counter(a=1), Counter())["relation"], "no-match")


if __name__ == "__main__":
    unittest.main()
