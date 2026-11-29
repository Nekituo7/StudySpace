import unittest

from studyspace_app.validation import grade_color


class GradeColorTests(unittest.TestCase):
    def test_supported_scales_and_unknown_grades(self):
        for value, expected in [("5", "excellent"), ("4", "good"), ("3", "fair"), ("2", "low"),
                                ("95%", "excellent"), ("75%", "good"), ("55%", "fair"), ("20%", "low"),
                                ("3/4", "good"), ("Зачёт", "neutral"), ("120%", "neutral")]:
            with self.subTest(value=value):
                self.assertEqual(grade_color(value), "grade-" + expected)
        self.assertEqual(grade_color(3, 4), "grade-good")
        self.assertEqual(grade_color(0, 0), "grade-neutral")
