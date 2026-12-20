"""Course labels must be visible during the hold, even in hand-named scenes."""
import tempfile
import unittest
from pathlib import Path

from prompt2render.harness.plugins.renderer_manim.motion_compiler import _inject_geometry_guard


class SafeFrameTest(unittest.TestCase):
    def test_course_labels(self):
        try:
            from manim import Text, tempconfig
        except ImportError:
            self.skipTest("Manim required")
        with tempfile.TemporaryDirectory() as tmp, tempconfig({"media_dir": tmp, "write_to_movie": False}):
            Path(tmp, "texts").mkdir(exist_ok=True)
            ns = {}
            exec(_inject_geometry_guard("from manim import *\nclass Lesson(Scene): pass\n"), ns)
            scene = ns["Lesson"]()
            for value in ["Wide heading " * 6, "Stack\n" * 14 + "End", "Label"]:
                scene.clear()
                label = Text(value).shift([7, 3.5, 0])
                aspect = label.width / label.height
                scene.add(label)
                scene.wait(0.2)
                self.assertLessEqual(abs(label.get_x()) + label.width / 2, scene.P2R_SAFE_X + 1e-6)
                self.assertLessEqual(abs(label.get_y()) + label.height / 2, scene.P2R_SAFE_Y + 1e-6)
                self.assertAlmostEqual(label.width / label.height, aspect)
                self.assertFalse(scene._p2r_contain_safe_area())
